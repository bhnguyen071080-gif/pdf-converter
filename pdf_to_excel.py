"""PDF -> Excel. Hỗ trợ PDF có lớp chữ (pdfplumber) và PDF scan (OCR + nhận diện bảng bằng đường kẻ).

Mô hình dữ liệu trung gian (dùng chung cho xem trước và xuất xlsx):
    PageResult = {"page": int, "method": "text"|"ocr", "angle": float, "items": [Item]}
    Item văn bản: {"type": "text", "y": int, "x": int, "segments": [(x, str)]}
    Item bảng:    {"type": "table", "y": int, "x": int, "x_edges": [..], "cells": [[str]],
                   "spans": [(r, c, rowspan, colspan)], "header_rows": int}
"""
from __future__ import annotations

import os
import time

import io
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

import cv2
import numpy as np
import pymupdf
from openpyxl import Workbook
from openpyxl.drawing.image import Image as XLImage
from openpyxl.drawing.spreadsheet_drawing import AnchorMarker, OneCellAnchor
from openpyxl.drawing.xdr import XDRPositiveSize2D
from openpyxl.styles import Alignment, Border, Font, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.properties import PageSetupProperties

import checkbox_utils as cb
import mark_utils as mk
import ocr_utils as ou
import ocr_fix as of
import template_utils as tu
import form_utils as fu

# ---------------------------------------------------------------- nhận diện bảng
def _cluster(vals: list[int], gap: int = 10) -> list[int]:
    """Gộp các vị trí gần nhau thành một đường (lấy trung bình)."""
    if not len(vals):
        return []
    vals = sorted(vals)
    groups, cur = [], [vals[0]]
    for v in vals[1:]:
        if v - cur[-1] <= gap:
            cur.append(v)
        else:
            groups.append(cur)
            cur = [v]
    groups.append(cur)
    return [int(round(sum(g) / len(g))) for g in groups]


def _line_masks(binary: np.ndarray):
    inv = 255 - binary
    h, w = inv.shape
    hk = cv2.getStructuringElement(cv2.MORPH_RECT, (max(60, w // 40), 1))
    vk = cv2.getStructuringElement(cv2.MORPH_RECT, (1, max(40, h // 80)))
    hmask = cv2.morphologyEx(inv, cv2.MORPH_OPEN, hk)
    vmask = cv2.morphologyEx(inv, cv2.MORPH_OPEN, vk)
    return hmask, vmask


def find_table_regions(binary: np.ndarray, hmask, vmask) -> list[tuple[int, int, int, int]]:
    """Tìm khung bảng (x, y, w, h) từ giao của đường ngang và dọc."""
    grid = cv2.dilate(cv2.bitwise_or(hmask, vmask), np.ones((7, 7), np.uint8))
    cnts, _ = cv2.findContours(grid, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    H, W = binary.shape
    regs = []
    for c in cnts:
        x, y, w, h = cv2.boundingRect(c)
        if w > W * 0.25 and h > 120:
            # phải có đủ cả đường dọc lẫn ngang bên trong mới là bảng
            if cv2.countNonZero(vmask[y:y + h, x:x + w]) > 100 and cv2.countNonZero(hmask[y:y + h, x:x + w]) > 300:
                regs.append((x, y, w, h))
    regs.sort(key=lambda r: r[1])
    return regs


def _edges(proj: np.ndarray, thresh: float, gap: int = 12) -> list[int]:
    idx = np.where(proj >= thresh)[0]
    return _cluster(list(idx), gap)


def build_grid(region, hmask, vmask, gray=None):
    """Dựng lưới ô và gộp ô (merge) theo việc có đường kẻ ngăn cách hay không.
    gray (tùy chọn): ảnh xám cả trang, để nhận nét kẻ mờ/đứt mà bước lọc đường kẻ chỉ giữ được một phần (R53)."""
    x, y, w, h = region
    hm = hmask[y:y + h, x:x + w]
    vm = vmask[y:y + h, x:x + w]
    ink = (gray[y:y + h, x:x + w] < 160) if gray is not None else None
    ys = _edges((hm > 0).sum(axis=1), w * 0.30)
    xs = _edges((vm > 0).sum(axis=0), 35)
    if len(ys) < 2 or len(xs) < 2:
        return None
    nr, nc = len(ys) - 1, len(xs) - 1

    def _cov_v(r, c):
        xx = xs[c + 1]
        seg = vm[ys[r] + 6: ys[r + 1] - 6, max(0, xx - 6): xx + 7]
        return (seg.max(axis=1) > 0).mean() if seg.size else 0.0

    def _cov_h(r, c):
        yy = ys[r + 1]
        seg = hm[max(0, yy - 6): yy + 7, xs[c] + 6: xs[c + 1] - 6]
        return (seg.max(axis=0) > 0).mean() if seg.size else 0.0

    def has_vline(r, c):  # đường dọc bên phải ô (r, c)
        cov = _cov_v(r, c)
        if cov > 0.6:
            return True
        # nét kẻ mờ/đứt quãng (bản scan): bộ lọc chỉ giữ được một phần, mực thật chạy gần suốt chiều cao ô, và đúng
        # đường dọc đó có rõ ở ô ngay phía trên -> vẫn là đường kẻ, không gộp ô (23-9 tr.8: "8 | Bép kim phun" bị gộp).
        # Dòng 0 (tiêu đề gộp ngang như "Thời gian") không áp dụng (R53)
        if ink is None or r == 0 or cov < 0.3 or _cov_v(r - 1, c) <= 0.6:
            return False
        xx = xs[c + 1]
        return bool(ink[ys[r] + 6: ys[r + 1] - 6, max(0, xx - 6): xx + 7].max(axis=1).mean() > 0.75)

    def has_hline(r, c):  # đường ngang phía dưới ô (r, c)
        cov = _cov_h(r, c)
        if cov > 0.6:
            return True
        if ink is None or c == 0 or cov < 0.3 or _cov_h(r, c - 1) <= 0.6:
            return False
        yy = ys[r + 1]
        return bool(ink[max(0, yy - 6): yy + 7, xs[c] + 6: xs[c + 1] - 6].max(axis=0).mean() > 0.75)

    parent = {(r, c): (r, c) for r in range(nr) for c in range(nc)}

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    for r in range(nr):
        for c in range(nc):
            if c + 1 < nc and not has_vline(r, c):
                parent[find((r, c))] = find((r, c + 1))
            if r + 1 < nr and not has_hline(r, c):
                parent[find((r, c))] = find((r + 1, c))
    groups: dict = {}
    for k in parent:
        groups.setdefault(find(k), []).append(k)
    spans = []
    for cells in groups.values():
        rs = [a for a, _ in cells]
        cs = [b for _, b in cells]
        spans.append((min(rs), min(cs), max(rs) - min(rs) + 1, max(cs) - min(cs) + 1))
    spans.sort()
    return {"ys": [y + v for v in ys], "xs": [x + v for v in xs], "spans": spans}


def _cell_crop(gray, lines_mask, box, thr: int = 140, min_ink: int = 30):
    x1, y1, x2, y2 = box
    pad = 5
    crop = gray[y1 + pad:y2 - pad, x1 + pad:x2 - pad].copy()
    lm = lines_mask[y1 + pad:y2 - pad, x1 + pad:x2 - pad]
    crop[lm > 0] = 255  # xóa đường kẻ để Tesseract không đọc thành "|"
    if crop.size == 0 or (crop < thr).sum() < min_ink:
        return None
    return cv2.copyMakeBorder(crop, 12, 12, 12, 12, cv2.BORDER_CONSTANT, value=255)


REVIEW_CONF = 85  # dòng/ô có độ tin cậy dưới mức này sẽ được đánh dấu "chưa chắc chắn" kèm ảnh để người dùng đối chiếu


def _ocr_cell_conf(crop) -> tuple[str, float]:
    """(chữ, độ tin cậy) của một ô bảng; ô trống trả độ tin cậy 100."""
    if crop is None:
        return "", 100.0
    # ô thấp mà có 2 dòng chữ (vd. tiêu đề "Số / lượng", "Bảo hành / (tháng)") phải đọc nhiều dòng, nếu không ra chữ rác (R50)
    single = crop.shape[0] < 130 and ou.count_text_lines(crop) <= 1
    txt, conf = ou.ocr_text_conf(crop, psm=7 if single else 6)
    if not txt:
        txt, conf = ou.ocr_text_conf(crop, psm=8 if single else 6)
    txt = ou.clean_text(txt).replace("\n", " ") if single else ou.clean_text(txt)
    return txt, (conf if txt else 100.0)


def _cell_align(crop, border: int = 12) -> str | None:
    """Canh lề chữ trong ô theo bản gốc (R54): 'center' nếu khoảng trống hai bên gần bằng nhau, 'right' nếu chữ sát phải,
    còn lại 'left'. crop: ảnh ô đã cắt (có viền trắng `border` thêm vào); None nếu ô trống."""
    if crop is None:
        return None
    bw = (crop < 140).astype(np.uint8)
    n, _, st, _ = cv2.connectedComponentsWithStats(bw, connectivity=8)
    comps = [st[i] for i in range(1, n) if st[i][4] >= 6]
    if not comps:
        return None
    # chỉ tính nét cao cỡ chữ: bỏ nét thấp (dấu tích tay "‿", "~", dấu chấm) để không làm lệch phép đo
    hmed = float(np.median([c[3] for c in comps]))
    comps = [c for c in comps if c[3] >= 0.5 * hmed] or comps
    x0 = min(c[0] for c in comps)
    x1 = max(c[0] + c[2] for c in comps) - 1
    w = crop.shape[1] - 2 * border
    left, right = x0 - border, w - (x1 - border) - 1
    if w <= 0 or left + right < 0.12 * w:  # chữ gần kín ô: không phân biệt được -> để mặc định
        return None
    if abs(left - right) <= max(25, 0.2 * (left + right)):
        return "center"
    return "right" if right < left * 0.4 else "left"


def _table_align(crops: dict, nr: int, nc: int, hdr: int) -> list[list]:
    """Canh lề từng ô; phần thân bảng lấy theo đa số trong cột (≥ 60%) để nét bút tay cạnh chữ (dấu tích) không làm
    lệch một vài ô (T12: cột Hạng mục)."""
    al = [[_cell_align(crops.get((r, c))) for c in range(nc)] for r in range(nr)]
    for c in range(nc):
        vals = [al[r][c] for r in range(hdr, nr) if al[r][c]]
        if vals:
            top = max(set(vals), key=vals.count)
            if vals.count(top) >= 0.6 * len(vals):
                for r in range(hdr, nr):
                    if al[r][c]:
                        al[r][c] = top
    return al


# ---------------------------------------------------------------- ô nghi ngờ: phóng to + danh mục thiết bị (R55)
ZOOM = 3.0
_CONFUSE = str.maketrans({"T": "1", "I": "1", "L": "1", "|": "1", "]": "1", "[": "1", "!": "1", "O": "0", "Q": "0",
                          "D": "0", "S": "5", "B": "8", "Z": "2"})


def _equip_key(s: str) -> str:
    """Khóa so tên thiết bị: chữ hoa, bỏ khoảng trắng/gạch/chấm ("RTG 21" -> "RTG21")."""
    return re.sub(r"[\s\-\.]", "", s.upper())


_EQUIP: dict | None = None


def equipment_names() -> dict:
    """Danh mục tên phương tiện/thiết bị đã biết (lấy từ mẫu kế hoạch BD): khóa -> tên chuẩn."""
    global _EQUIP
    if _EQUIP is None:
        _EQUIP = {}
        for t in tu.load_templates():
            for r in t.get("rows", []):
                if r.get("name"):
                    _EQUIP.setdefault(_equip_key(r["name"]), r["name"])
    return _EQUIP


def match_equipment(txt: str) -> str | None:
    """Tên thiết bị chuẩn nếu `txt` khớp danh mục; nếu không khớp thẳng thì thử theo nhóm ký tự hay nhầm (1/T/I/], 0/O…),
    chỉ nhận khi ra đúng MỘT tên ("R1G2]" -> "RTG 21")."""
    eq = equipment_names()
    k = _equip_key(txt)
    if not k:
        return None
    if k in eq:
        return eq[k]
    hits = {v for kk, v in eq.items() if kk.translate(_CONFUSE) == k.translate(_CONFUSE)}
    return hits.pop() if len(hits) == 1 else None


def zoom_crop(crop, zoom: float = ZOOM):
    """Phóng to ô (mặc định 3 lần) và làm nét (unsharp mask) để đọc lại / hiện cho người dùng xem."""
    big = cv2.resize(crop, None, fx=zoom, fy=zoom, interpolation=cv2.INTER_CUBIC)
    blur = cv2.GaussianBlur(big, (0, 0), 2.0)
    return cv2.addWeighted(big, 1.6, blur, -0.6, 0)


def _reread_zoom(crop) -> list[tuple[float, str]]:
    """Đọc lại ô ở ảnh phóng to + làm nét (xám và đen trắng Otsu); trả các bản đọc (độ tin cậy, chữ)."""
    z = zoom_crop(crop)
    out = []
    for v in (z, cv2.threshold(z, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)[1]):
        lines = ou._ocr_variant(v, 7, ZOOM)
        if lines:
            n = sum(len(l["text"]) for l in lines) or 1
            out.append((sum(l["conf"] * len(l["text"]) for l in lines) / n, ou.clean_text(" ".join(l["text"] for l in lines))))
    return out


def _recheck_suspects(cells, spans, crops, got, hdr, review, pool, lang):
    """Ô nghi ngờ = tin cậy < REVIEW_CONF, có ký tự lạ trong từ, hoặc nằm ở cột tên thiết bị mà không khớp danh mục.
    Cắt riêng ô, phóng to 3 lần, làm nét, đọc lại; cột tên thiết bị thì đối chiếu danh mục. Sửa được chắc chắn thì thay và
    bỏ khỏi danh sách hỏi; vẫn chưa chắc thì hỏi người dùng kèm ẢNH PHÓNG TO của ô (R55)."""
    conf = {(r, c): cf for (r, c, rs, cs), (t, cf) in zip(spans, got)}
    nr, nc = len(cells), len(cells[0])
    equip_cols = set()
    for c in range(nc):
        vals = [cells[r][c] for r in range(hdr, nr) if cells[r][c].strip()]
        if len(vals) >= 2 and sum(1 for v in vals if match_equipment(v)) >= 0.5 * len(vals):
            equip_cols.add(c)
    # kiểu viết của tài liệu: đa số ô trong cột có khoảng trắng ("RTG 21") hay viết liền ("RTG21")
    spaced = {c: sum(" " in cells[r][c].strip() for r in range(hdr, nr) if cells[r][c].strip()) * 2
              >= sum(1 for r in range(hdr, nr) if cells[r][c].strip()) for c in equip_cols}
    todo = []
    for (r, c, rs, cs) in spans:
        t = cells[r][c].strip()
        cr = crops.get((r, c))
        if r < hdr or not t or cr is None or _NUMLIKE.match(t):
            continue
        in_eq = c in equip_cols and len(_equip_key(t)) <= 12  # ô ghi nhiều thiết bị ("RTG17-RTG18-…") không xét
        if in_eq and _equip_key(t) in equipment_names():
            continue
        if in_eq or conf.get((r, c), 100) < REVIEW_CONF or ou._SUSPECT.search(t):
            todo.append((r, c, in_eq))
    if not todo:
        return
    rereads = list(pool.map(lambda a: _in_lang(lang, _reread_zoom, crops[(a[0], a[1])]), todo))
    for (r, c, in_eq), reads in zip(todo, rereads):
        old = cells[r][c]
        new, why = None, None
        if in_eq:
            for cand in [old] + [t for _, t in sorted(reads, reverse=True)]:
                m = match_equipment(cand)
                if m:
                    new = m if spaced.get(c) else _equip_key(m)
                    break
            if not new:
                why = "tên thiết bị không có trong danh mục"
        else:
            ok = [(cf, t) for cf, t in reads if t and not ou._SUSPECT.search(t) and cf >= REVIEW_CONF]
            if ok:
                new = max(ok)[1]
        rv = next((v for v in review if v["r"] == r and v["c"] == c), None)
        if new:
            cells[r][c] = new
            if rv:
                review.remove(rv)
            continue
        png = _png(zoom_crop(crops[(r, c)]), max_w=1400)  # ảnh ô phóng to để người dùng tự nhìn và sửa
        if rv:
            rv["png"] = png
            rv["why"] = why or rv.get("why")
        else:
            review.append({"r": r, "c": c, "conf": round(conf.get((r, c), 0)), "text": old, "png": png,
                           "why": why or "ô có ký tự lạ, đã phóng to đọc lại vẫn chưa chắc"})


def _png(gray_crop, max_w: int = 900) -> bytes:
    """PNG nhỏ của vùng ảnh xám (để hiện ở bước xem trước)."""
    h, w = gray_crop.shape[:2]
    if w > max_w:
        gray_crop = cv2.resize(gray_crop, None, fx=max_w / w, fy=max_w / w, interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode(".png", gray_crop)
    return buf.tobytes() if ok else b""


_NUMLIKE = re.compile(r"^[\d.,\-\s]+$")


_DIGIT_FIX = str.maketrans({"]": "1", "[": "1", "|": "1", "l": "1", "I": "1", "O": "0", "o": "0", "S": "5", "ổ": "8", "B": "8",
                            "ồ": "8", "ộ": "8", "ố": "8", "ỗ": "8"})
_NUM_HEAD = re.compile(r"^(s ?t ?t|t ?t|so ?tt|so ?luong|sl|bao ?hanh.*)$")  # tiêu đề cột số (đã bỏ dấu)


def _is_num_header(t: str) -> bool:
    return bool(_NUM_HEAD.match(re.sub(r"[^a-z ]", "", of._base(t.strip())).strip()))


def _fix_numeric_columns(cells, spans, crops, hdr):
    """Cột mà đa số ô là số (STT, số lượng...): ô còn lại đọc lại bằng chế độ chỉ-chữ-số."""
    nc = len(cells[0])
    for c in range(nc):
        body = [(r, c) for (r, cc, rs, cs) in spans if cc == c and cs == 1 and r >= hdr]
        if len(body) < 3:
            continue
        ok = sum(1 for r, cc in body if cells[r][cc].strip() and _NUMLIKE.match(cells[r][cc].strip()))
        # cột số khi: đa số ô là số; hoặc tiêu đề là Stt/Số lượng/Bảo hành; hoặc bảng ít dòng mà ô "không phải số" chỉ là
        # 1–2 ký tự lạ (vd. "]" thay 1, "ồ" thay 8) (R50)
        head = " ".join(cells[r][c] for r in range(hdr)) if hdr else ""
        short_bad = all(len(cells[r][cc].strip()) <= 2 for r, cc in body
                        if not (cells[r][cc].strip() and _NUMLIKE.match(cells[r][cc].strip())))
        if not (ok / len(body) >= 0.6 or (ok and _is_num_header(head)) or (ok / len(body) >= 0.4 and short_bad)):
            continue
        for r, cc in body:
            if crops.get((r, cc)) is not None and not (cells[r][cc].strip() and _NUMLIKE.match(cells[r][cc].strip())):
                d = ou.clean_text(ou.ocr_digits(crops[(r, cc)]))
                if not d and len(cells[r][cc].strip()) <= 3:  # sửa nhầm ký tự thường gặp trong cột số
                    d = cells[r][cc].strip().translate(_DIGIT_FIX)
                if not d and _is_single_stroke(crops[(r, cc)]):  # số 1 có chân, Tesseract hay bỏ sót -> ô trống (R50)
                    d = "1"
                if d and _NUMLIKE.match(d):
                    cells[r][cc] = d


_WL = {"stt": "0123456789.", "hours": "0123456789./", "count": "0123456789", "total": "0123456789"}


def _is_single_stroke(crop) -> bool:
    """Ô chỉ có đúng một nét đứng (cao, hẹp) -> chữ số 1 in kiểu có chân."""
    bw = (crop < 185).astype(np.uint8)
    n, _, st, _ = cv2.connectedComponentsWithStats(bw, connectivity=8)
    comps = [st[i] for i in range(1, n) if st[i][4] >= 12]
    if not comps or len(comps) > 3:
        return False
    big = max(comps, key=lambda a: a[3])
    return big[3] >= 16 and big[3] >= 1.8 * big[2] and sum(1 for a in comps if a[3] >= 0.6 * big[3]) <= 2


def _ocr_kind(lang: str, crop, kind: str):
    """Đọc một ô theo KIỂU cột: cột số chỉ cho phép ký tự số (không thể ra chữ rác). Trả (chữ, tin cậy, nét mực)."""
    ou.set_lang(lang)
    if crop is None:
        return "", 100.0, 0
    ink = int((crop < 185).sum())
    if kind == "name":
        t, cf = _ocr_cell_conf(crop)
        return t, cf, ink
    extra = f"-c tessedit_char_whitelist={_WL[kind]}"
    if kind == "total":
        # ô dòng Cộng/Tổng cộng (số in đậm, nền xám): đọc ở 3 cỡ ảnh rồi lấy số được nhiều lần đọc nhất (bằng nhau: tin cậy cao hơn).
        # Một lần đọc dễ sai khi ảnh lệch nửa điểm ảnh (380 -> 330, 140 -> 1410) (R57)
        votes: dict[str, list[float]] = {}
        for f in (1.5, 2.0, 1.0):
            g = cv2.resize(crop, None, fx=f, fy=f, interpolation=cv2.INTER_CUBIC) if f != 1.0 else crop
            v, vc = ou.ocr_text_conf(g, psm=7, extra=extra)
            v = v.replace("\n", " ").strip()
            if v:
                votes.setdefault(v, []).append(vc)
        if votes:
            t = max(votes, key=lambda k: (len(votes[k]), max(votes[k])))
            return t, max(votes[t]), ink
        kind = "count"
    if kind == "count":  # phóng 1,5 lần: số in đậm/ô thấp đọc đúng hơn (380 không còn ra 330) (R49)
        crop = cv2.resize(crop, None, fx=1.5, fy=1.5, interpolation=cv2.INTER_CUBIC)
    t, cf = ou.ocr_text_conf(crop, psm=7, extra=extra)
    if not t.strip():
        t, cf = ou.ocr_text_conf(crop, psm=10, extra=extra)
    t = t.replace("\n", " ").strip()
    if not t and kind == "count" and _is_single_stroke(crop):  # nét đứng đơn lẻ = số 1 (Tesseract hay bỏ sót)
        return "1", 72.0, ink
    if not t and ink >= 45:  # có nét mực mà không ra số: giữ dấu '?' để hỏi lại thay vì lặng lẽ bỏ
        t, cf = "?", 40.0
    return t, (cf if t else 100.0), ink


def _template_table(gray, lines_mask, xs, ys, spans, cells, crops, got, tpl, pool, lang, mem, review):
    """Bảng trùng biểu mẫu đã biết (R34): dựng lại ô theo mẫu, đọc từng ô theo kiểu cột, sửa + kiểm tra theo mẫu."""
    nr, nc = len(ys) - 1, len(xs) - 1
    conf = {(r, c): cf for (r, c, rs, cs), (t, cf) in zip(spans, got)}
    first_cs = {r: cs for (r, c, rs, cs) in spans if c == 0}
    n_x = sum(bool(re.fullmatch(r"\d{1,2}\.\d{1,2}", tu.norm_stt(cells[r][0]))) for r in range(2, nr))
    it = {"type": "table", "y": ys[0], "x": xs[0], "h": ys[-1] - ys[0], "x_edges": xs, "y_edges": ys, "cells": cells, "spans": spans,
          "header_rows": 2, "review": review, "conf": conf, "_png": {}}
    if tu.is_part1(n_x, nr - 2):  # phần 1 (kế hoạch bảo dưỡng): dòng phương tiện không có ô gộp, mỗi ô đọc riêng theo kiểu cột
        kinds_l, matches = tu.align_rows(tpl, cells, mem)  # gióng với trình tự dòng của mẫu: nhóm / phương tiện / Cộng / Tổng cộng
        kinds = {r: kinds_l[r] for r in range(2, nr)}
        by_row: dict[int, list] = {}
        for sp in spans:
            by_row.setdefault(sp[0], []).append(sp)
        new_cells = [row[:] if r < 2 else ["" for _ in range(nc)] for r, row in enumerate(cells)]
        new_spans, todo = [], []
        for r in range(2, nr):
            if kinds[r] == "item":
                # tên đặt giữa cột 1–2 (nhóm khung cầu, trạm điện...: không có giờ/km) là ô gộp thật: giữ nguyên;
                # ô gộp có dấu '/' là giờ/km dính vào tên do thiếu nét dọc -> tách lại
                ent = matches.get(r, (None, 0))[0]
                no_hours = bool(ent and ent.get("group") and str(ent["group"]).isdigit() and int(ent["group"]) >= 7)
                keep_name = no_hours or any(c0 == 1 and cs == 2 and "/" not in cells[r][1] and cells[r][1].strip()
                                            for _, c0, _, cs in by_row.get(r, []))
                for c in range(nc):
                    if keep_name and c == 2:
                        continue
                    if keep_name and c == 1:
                        new_spans.append((r, 1, 1, 2))
                        todo.append((r, 1, (xs[1], ys[r], xs[3], ys[r + 1]), "name"))
                        continue
                    new_spans.append((r, c, 1, 1))
                    todo.append((r, c, (xs[c], ys[r], xs[c + 1], ys[r + 1]), tu.col_kind(c)))
                continue
            if kinds[r] in ("total", "grand"):
                # dòng Cộng/Tổng cộng tô nền xám: nét dọc mờ nên lưới dò ra ô gộp giả (I:K…) và số rơi sang cột trái.
                # Dựng lại ô theo mẫu: chỉ Cấp I (cột 3+4) gộp, mỗi cột còn lại đọc riêng (R49)
                for r0, c0, rs, cs in by_row.get(r, []):
                    if c0 < 3 and cells[r][c0].strip() and not new_cells[r][1]:
                        new_cells[r][1] = cells[r][c0]
                for c in range(nc):
                    if c == 4:
                        continue
                    cs = 2 if c == 3 else 1
                    new_spans.append((r, c, 1, cs))
                    if c >= 3:
                        todo.append((r, c, (xs[c], ys[r], xs[c + cs], ys[r + 1]), "total"))
                continue
            covered = set()
            for r0, c0, rs, cs in by_row.get(r, []):
                new_spans.append((r, c0, 1, cs))
                covered.update(range(c0, c0 + cs))
                new_cells[r][c0] = cells[r][c0]
                if kinds[r] in ("total", "grand") and c0 >= 3:
                    todo.append((r, c0, (xs[c0], ys[r], xs[c0 + cs], ys[r + 1]), "count"))
            new_spans += [(r, c, 1, 1) for c in range(nc) if c not in covered]
        # nét mờ (số 1 in nhạt) có mực xám 150-185 nên dùng ngưỡng rộng hơn cho ô số
        cr_list = [_cell_crop(gray, lines_mask, b, 185, 25) if kd != "name" else _cell_crop(gray, lines_mask, b)
                   for _, _, b, kd in todo]
        outs = list(pool.map(lambda a: _ocr_kind(lang, a[0], a[1][3]), zip(cr_list, todo)))
        for (r, c, b, kd), cr, (t, cf, ink) in zip(todo, cr_list, outs):
            new_cells[r][c] = t
            conf[(r, c)] = cf
            if cr is not None and t.strip():
                it["_png"][(r, c)] = _png(cr)
        it["cells"], it["spans"], it["review"] = new_cells, new_spans, []  # ô cũ đã đọc lại: bỏ cảnh báo cũ
    else:  # phần 2 (bảng vật tư/phụ tùng): giữ nguyên ô gộp thật, chỉ lấy tiêu đề từ mẫu
        for (r, c, rs, cs), cr in zip(spans, [crops.get((s[0], s[1])) for s in spans]):
            if cr is not None and r >= 2 and cells[r][c].strip():
                it["_png"][(r, c)] = _png(cr)
    tu.refine(tpl, it, mem)
    return it


def extract_table_scan(gray, region, hmask, vmask, pool, mem=None, use_tpl: bool = True) -> dict | None:
    g = build_grid(region, hmask, vmask, gray)
    if not g:
        return None
    ys, xs, spans = g["ys"], g["xs"], g["spans"]
    lines_mask = cv2.dilate(cv2.bitwise_or(hmask, vmask), np.ones((5, 5), np.uint8))
    tpl = tu.match_grid(xs) if (use_tpl and len(ys) >= 3) else None  # biểu mẫu đã biết: tiêu đề lấy từ mẫu, khỏi OCR
    boxes = [(xs[c], ys[r], xs[c + cs], ys[r + rs]) for r, c, rs, cs in spans]
    crops_l = [None if (tpl and r < 2) else _cell_crop(gray, lines_mask, b) for (r, c, rs, cs), b in zip(spans, boxes)]
    lang = ou.cur_lang()
    if tpl:  # giai đoạn 1: chỉ cột Stt để biết đây là phần 1 (kế hoạch BD) hay phần 2 (vật tư); phần 1 không cần đọc sớm các ô số
        got = [("", 100.0)] * len(spans)
        idx0 = [i for i, (r, c, rs, cs) in enumerate(spans) if c == 0 and r >= 2]
        for i, v in zip(idx0, pool.map(lambda i: _in_lang(lang, _ocr_cell_conf, crops_l[i]), idx0)):
            got[i] = v
        n_x = sum(bool(re.fullmatch(r"\d{1,2}\.\d{1,2}", tu.norm_stt(got[i][0]))) for i in idx0)
        rest = [i for i, (r, c, rs, cs) in enumerate(spans) if i not in set(idx0) and crops_l[i] is not None
                and (not tu.is_part1(n_x, len(idx0)) or (c in (1, 2) and r >= 2))]
        for i, v in zip(rest, pool.map(lambda i: _in_lang(lang, _ocr_cell_conf, crops_l[i]), rest)):
            got[i] = v
        for i in range(len(spans)):
            if i not in set(idx0) and i not in set(rest):
                crops_l[i] = None  # ô này sẽ đọc lại theo kiểu cột
    else:
        got = list(pool.map(lambda c: _in_lang(lang, _ocr_cell_conf, c), crops_l))
    texts = [t for t, _ in got]
    nr, nc = len(ys) - 1, len(xs) - 1
    cells = [["" for _ in range(nc)] for _ in range(nr)]
    crops = {}
    for (r, c, rs, cs), t, cr in zip(spans, texts, crops_l):
        cells[r][c] = t
        crops[(r, c)] = cr
    # dòng tiêu đề: dòng đầu, cộng thêm dòng kế nếu dòng đầu có ô gộp ngang
    header_rows = 1
    if any(cs > 1 and r == 0 for r, c, rs, cs in spans) or any(rs > 1 and r == 0 for r, c, rs, cs in spans):
        header_rows = max([r + rs for r, c, rs, cs in spans if r == 0] + [1])
        # dòng 1 có ô Stt riêng chứa số/ký tự ngắn -> là dòng dữ liệu (ô gộp giả do mất nét kẻ dọc), không phải tiêu đề (R50)
        if header_rows == 2 and any(r == 1 and c == 0 and rs == 1 and 0 < len(cells[1][0].strip()) <= 2
                                    for r, c, rs, cs in spans):
            header_rows = 1
    if not tpl:
        _fix_numeric_columns(cells, spans, crops, header_rows)
    # ô chưa chắc chắn (độ tin cậy thấp): giữ ảnh ô để hỏi lại người dùng ở bước xem trước
    review = []
    for (r, c, rs, cs), (t, cf), cr in zip(spans, got, crops_l):
        if t.strip() and cf < REVIEW_CONF and cr is not None and cells[r][c] == t:
            review.append({"r": r, "c": c, "conf": round(cf), "text": t, "png": _png(cr)})
    if not tpl:  # ô nghi ngờ: phóng to, làm nét, đọc lại, đối chiếu danh mục thiết bị (R55)
        _recheck_suspects(cells, spans, crops, got, header_rows, review, pool, lang)
    if not tpl:  # sửa lỗi chữ tiếng Việt quen thuộc (R51); ô chưa chắc vẫn được hỏi lại, hiện chữ đã sửa
        for r in range(nr):
            for c in range(nc):
                if cells[r][c] and not _NUMLIKE.match(cells[r][c].strip()):
                    cells[r][c] = of.fix_text(cells[r][c], cell=True)
        for rv in review:
            rv["text"] = cells[rv["r"]][rv["c"]]
    if tpl:
        return _template_table(gray, lines_mask, xs, ys, spans, cells, crops, got, tpl, pool, ou.cur_lang(), mem, review)
    return {"type": "table", "y": ys[0], "x": xs[0], "h": ys[-1] - ys[0], "x_edges": xs, "y_edges": ys, "cells": cells,
            "spans": tu.clean_spans(spans, nr, nc), "header_rows": header_rows, "review": review,
            "align": _table_align(crops, nr, nc, header_rows),
            # ảnh ô (mảng nhỏ, chỉ mã hóa PNG khi bị kiểm chéo đánh dấu); xóa sau bước kiểm chéo (form_utils)
            "_crop": {k: v for k, v in crops.items() if v is not None and k[0] >= header_rows}}


# ---------------------------------------------------------------- xử lý trang scan
def find_text_boxes(binary: np.ndarray, regions) -> list[tuple[int, int, int, int]]:
    """Khung chữ nhật nhỏ chứa chữ (vd. ô "Mẫu: BM: 02.08" góc trên phải): trả về (x, y, w, h)."""
    inv = 255 - binary
    cnts, _ = cv2.findContours(inv, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    out = []
    for c in cnts:
        x, y, w, h = cv2.boundingRect(c)
        if not (150 <= w <= 1300 and 45 <= h <= 220) or cv2.contourArea(c) < 0.8 * w * h:
            continue
        if any(x < rx + rw and rx < x + w and y < ry + rh and ry < y + h for rx, ry, rw, rh in regions):
            continue
        def edge(a, axis):  # cạnh khung: ≥ 80% vị trí dọc theo cạnh có nét mực (nét mảnh, lệch nhẹ vẫn đạt)
            return a.max(axis=axis).mean() / 255 > 0.8
        # dải dò cạnh rộng 20 điểm ảnh: khung hơi nghiêng (bản scan) vẫn nhận (T12: ô "Mẫu: BM: 02.03" bị bỏ sót) (R54)
        b = 20
        if not (edge(inv[max(0, y - 2):y + b, x:x + w], 0) and edge(inv[y + h - b:y + h + 2, x:x + w], 0)
                and edge(inv[y:y + h, max(0, x - 2):x + b], 1) and edge(inv[y:y + h, x + w - b:x + w + 2], 1)):
            continue
        inner = inv[y + b:y + h - b, x + b:x + w - b]
        if inner.size and 0.01 < inner.mean() / 255 < 0.45:
            out.append((x, y, w, h))
    return out


def underline_spans(inv: np.ndarray, ln: dict) -> list[tuple[int, int]]:
    """Các đoạn gạch chân (x1, x2) ngay dưới dòng chữ `ln` (đường ngang liền ≥ 120 px)."""
    y0, y1 = ln["y"] + ln["h"] - 4, ln["y"] + ln["h"] + 18
    band = inv[max(0, y0):y1, max(0, ln["x"] - 10): ln["x"] + ln["w"] + 10]
    if band.size == 0:
        return []
    k = cv2.getStructuringElement(cv2.MORPH_RECT, (120, 1))
    cols = np.where(cv2.morphologyEx(band, cv2.MORPH_OPEN, k).max(axis=0) > 0)[0]
    if len(cols) == 0:
        return []
    ox = max(0, ln["x"] - 10)
    spans, a, b = [], cols[0], cols[0]
    for c in cols[1:]:
        if c - b > 20:
            spans.append((int(a) + ox, int(b) + ox)); a = c
        b = c
    spans.append((int(a) + ox, int(b) + ox))
    return spans


def process_scan_page(page, pool, dpi: int = 300, img=None, figures: bool = False, mem=None, use_tpl: bool = True) -> dict:
    """img: ảnh trang đã dựng sẵn (dùng khi xử lý song song; dựng ảnh phải làm ở luồng chính vì PyMuPDF không an toàn đa luồng)."""
    if img is None:
        img = ou.render_page(page, dpi)
    img, binary, angle = ou.preprocess(img)
    gray = ou.gray_of(img)
    hmask, vmask = _line_masks(binary)  # cấu trúc bảng dò trên ảnh nhị phân
    regions = _merge_overlapping(find_table_regions(binary, hmask, vmask))
    real_regions = list(regions)
    items = []
    text_img = gray.copy()
    for reg in regions:
        t = extract_table_scan(gray, reg, hmask, vmask, pool, mem, use_tpl)
        x, y, w, h = reg
        if t and len(t["cells"]) <= 3 and len(t["cells"][0]) >= 30 and _mostly_empty(t):  # vạch kẻ đầu trang, không phải bảng
            real_regions.remove(reg)
            continue
        if figures and t and _mostly_empty(t):  # khung bản vẽ bị nhận nhầm là bảng -> xử lý như hình
            real_regions.remove(reg)
            continue
        text_img[max(0, y - 4): y + h + 4, max(0, x - 4): x + w + 4] = 255  # che bảng, OCR phần còn lại
        if t:
            items.append(t)
    for bx, by, bw, bh in find_text_boxes(binary, regions):  # ô khung nhỏ (vd. "Mẫu: BM: 02.08")
        txt = of.fix_text(ou.clean_text(ou.ocr_text(gray[by + 8:by + bh - 8, bx + 8:bx + bw - 8], psm=7)))
        text_img[max(0, by - 4): by + bh + 4, max(0, bx - 4): bx + bw + 4] = 255
        if txt:
            items.append({"type": "text", "y": by, "x": bx, "w": bw, "h": bh, "conf": 90,
                          "segments": [(bx + 14, txt)], "boxed": True})
    boxes = cb.scan_boxes(binary, real_regions, gray)  # ô vuông tick (R33): dò bằng hình, không để OCR đọc thành chữ rác
    binary_nb = binary
    if boxes:
        binary_nb = binary.copy()
        for b in boxes:
            for im, val in ((text_img, 255), (binary_nb, 255)):
                im[max(0, b["y"] - 4): b["y"] + b["h"] + 4, max(0, b["x"] - 4): b["x"] + b["w"] + 4] = val
    lines = ou.ocr_lines(text_img, psm=6)
    _insert_boxes(lines, boxes)
    inv_t = (255 - binary).copy()  # ảnh nét mực, đã che bảng/khung để dò gạch chân và độ đậm
    for reg in list(regions):
        rx, ry, rw, rh = reg
        inv_t[ry: ry + rh, rx: rx + rw] = 0
    dens = []
    for ln in lines:
        box = inv_t[ln["y"]: ln["y"] + ln["h"], ln["x"]: ln["x"] + ln["w"]]
        # độ đậm: tỉ lệ mực còn lại sau khi co 2 lần (nét đậm dày hơn nên còn lại nhiều)
        ln["ink"] = float(cv2.erode(box, np.ones((3, 3), np.uint8), iterations=2).sum() / max(1, box.sum())) if box.size else 0.0
        if ln["h"] > 20 and ln["ink"] > 0:
            dens.append(ln["ink"])
    med_ink = float(np.median(dens)) if dens else 0.0
    # Dấu và chữ ký: giữ nguyên dạng ảnh (R22); bỏ các TỪ rác do nét ký bị đọc nhầm thành chữ
    marks = mk.detect_marks(img, binary_nb, lines, regions, hmask, vmask)
    for ln in lines:
        words = [(of.clean_word(t, c), a, b) for (t, a, b), c in zip(ln["words"], ln["wconf"])
                 if not (c < mk.CONF_DROP and mk.word_in_marks(a, b, ln, marks))]
        words = [w for w in words if w[0]]  # bỏ từ rác do con dấu/chữ ký (R52)
        # dấu câu đứng riêng mà thật ra là một phần nét ký/nét bút (T12: "Tổ sửa chữa 2 ." – nét ký sau số 2) (R55)
        # (chỉ xét dấu câu ở CUỐI dòng: dấu câu giữa dòng là chữ in thật)
        while words and re.fullmatch(r"[.,:;'`~-]+", words[-1][0]) and (
                _part_of_scribble(binary, words[-1][1], words[-1][2], ln) or _near_pen_ink(img, words[-1][1], words[-1][2], ln)):
            words.pop()
        if ln["conf"] < 30:  # cả dòng gần như không đọc được (mép giấy, ghim, vết bẩn): bỏ, không ghi chữ rác (R52)
            continue
        segs = split_segments(words) if words else []
        segs = [(x, of.fix_text(t)) for x, t in segs]  # khôi phục dấu cụm quen thuộc, mã QC/RTG (R51)
        if not segs:
            continue  # dòng chỉ toàn nhiễu -> bỏ
        x0, x1 = words[0][1], max(b for _, _, b in words)
        it = {"type": "text", "y": ln["y"], "x": x0, "w": x1 - x0, "h": ln["h"],
              "conf": round(ln["conf"]), "segments": segs}
        if ln.get("box_amb"):  # ô tick khó phân biệt có/không dấu: bắt người dùng nhìn ảnh gốc
            it["conf"] = min(it["conf"], REVIEW_CONF - 5)
        if it["conf"] < REVIEW_CONF:  # chưa chắc chắn: kèm ảnh dòng gốc để đối chiếu
            it["crop"] = _png(gray[max(0, ln["y"] - 8): ln["y"] + ln["h"] + 8, max(0, x0 - 8): x1 + 8])
        ul = underline_spans(inv_t, ln)
        if ul:
            it["underline"] = ul
        if med_ink and ln["ink"] >= 1.6 * med_ink:
            it["bold"] = True
        items.append(it)
    items += marks
    if figures:  # hình vẽ giữ nguyên (R28): chữ OCR nằm trong hình bị bỏ vì đã nằm trong ảnh
        import figure_utils as fu
        figs = fu.figures_from_scan_page(img, binary, lines, real_regions, marks, hmask, vmask)
        items = [i for i in items if not (i["type"] == "text" and any(
            fu.inside((i["x"], i["y"], i.get("w", 0) or 1, i.get("h", 40)), f) for f in figs))] + figs
    items.sort(key=lambda i: (i["y"], i["x"]))
    return {"method": "ocr", "angle": round(angle, 2), "items": items, "width": binary.shape[1], "height": binary.shape[0]}


def _part_of_scribble(binary, x0: int, x1: int, ln: dict) -> bool:
    """Dấu câu đứng riêng nằm sát (≤ nửa cỡ chữ) một nét mực CAO hơn hẳn cỡ chữ (nét ký, nét bút tay vắt qua dòng)
    -> coi là một phần nét ký. Gạch chân/đường kẻ là nét RỘNG mà thấp nên không bị tính."""
    H, W = binary.shape
    h = max(ln["h"], 20)
    y0, y1 = max(0, ln["y"] - 2 * h), min(H, ln["y"] + 3 * h)
    xa, xb = max(0, x0 - 3 * h), min(W, x1 + 3 * h)
    inv = (binary[y0:y1, xa:xb] < 128).astype(np.uint8)
    n, _, st, _ = cv2.connectedComponentsWithStats(inv, connectivity=8)
    bx0, bx1, by0, by1 = x0 - xa - h // 2, x1 - xa + h // 2, ln["y"] - y0 - h // 2, ln["y"] + ln["h"] - y0 + h // 2
    for i in range(1, n):
        cx, cy, cw, ch = st[i][:4]
        if ch > 1.6 * h and cx <= bx1 and cx + cw >= bx0 and cy <= by1 and cy + ch >= by0:
            return True
    return False


def _near_pen_ink(img, x0: int, x1: int, ln: dict) -> bool:
    """Quanh dấu câu đứng riêng có nhiều mực MÀU (bút bi xanh/đỏ: chữ ký, dấu tích) -> dấu câu đó là mẩu nét bút còn sót
    sau bước xóa mực màu, không phải chữ in."""
    H, W = img.shape[:2]
    h = max(ln["h"], 20)
    box = img[max(0, ln["y"] - h // 2): min(H, ln["y"] + ln["h"] + h // 2), max(0, x0 - h // 2): min(W, x1 + h // 2)]
    if box.size == 0:
        return False
    hsv = cv2.cvtColor(box, cv2.COLOR_BGR2HSV)
    col = (hsv[:, :, 1] > 60) & (hsv[:, :, 2] < 230)
    ink = (cv2.cvtColor(box, cv2.COLOR_BGR2GRAY) < 140) & ~col
    # chữ in đen trên bản scan JPEG cũng ám màu ở viền (≈ 0,3 lần số điểm mực đen); nét bút màu thì điểm màu nhiều hơn
    # điểm đen (T12: dấu "." cạnh chữ ký 2,8 lần; dấu ":" chữ in 0,34 lần)
    return int(col.sum()) >= 300 and col.sum() >= 1.0 * max(1, int(ink.sum()))


def _insert_boxes(lines: list[dict], boxes: list[dict]) -> None:
    """Chèn ký hiệu ☒/☐ vào dòng OCR chứa ô (theo tâm dọc); ô không thuộc dòng nào thì tạo dòng riêng. Sửa trực tiếp `lines`."""
    for b in boxes:
        cy = b["y"] + b["h"] / 2
        near = [ln for ln in lines if ln["y"] - 6 <= cy <= ln["y"] + ln["h"] + 6]
        sym = cb.symbol(b)
        if near:
            ln = min(near, key=lambda l: abs(l["y"] + l["h"] / 2 - cy))
            pairs = list(zip(ln["words"], ln["wconf"])) + [((sym, b["x"], b["x"] + b["w"]), 100.0)]
            pairs.sort(key=lambda p: p[0][1])
            ln["words"], ln["wconf"] = [p[0] for p in pairs], [p[1] for p in pairs]
            x1 = min(ln["x"], b["x"])
            x2 = max(ln["x"] + ln["w"], b["x"] + b["w"])
            ln["x"], ln["w"] = x1, x2 - x1
        else:
            ln = {"text": sym, "x": b["x"], "y": b["y"], "w": b["w"], "h": b["h"], "conf": 100.0,
                  "words": [(sym, b["x"], b["x"] + b["w"])], "wconf": [100.0]}
            lines.append(ln)
        if b["amb"]:
            ln["box_amb"] = True
    lines.sort(key=lambda r: (r["y"], r["x"]))


def _merge_overlapping(regs: list) -> list:
    """Hai khung bảng chồng nhau theo cả hai chiều (một bảng bị tách đôi do nét đứt) -> gộp thành một khung."""
    regs = list(regs)
    merged = True
    while merged:
        merged = False
        for i in range(len(regs)):
            for j in range(i + 1, len(regs)):
                (x1, y1, w1, h1), (x2, y2, w2, h2) = regs[i], regs[j]
                ox = min(x1 + w1, x2 + w2) - max(x1, x2)
                oy = min(y1 + h1, y2 + h2) - max(y1, y2)
                if ox > 0.3 * min(w1, w2) and oy > 0.7 * min(h1, h2):
                    x, y = min(x1, x2), min(y1, y2)
                    regs[i] = (x, y, max(x1 + w1, x2 + w2) - x, max(y1 + h1, y2 + h2) - y)
                    del regs[j]
                    merged = True
                    break
            if merged:
                break
    return sorted(regs, key=lambda r: r[1])


def _mostly_empty(t: dict) -> bool:
    """Bảng gần như không có chữ (≤2 ô có nội dung và <40% số ô) -> khung bản vẽ, không phải bảng thật."""
    cells = [c for row in t["cells"] for c in row]
    n = sum(bool(c.strip()) for c in cells)
    return not cells or (n <= 2 and n / len(cells) < 0.4)


def split_segments(words, gap: int = 130):
    """Tách dòng thành các đoạn khi có khoảng trống lớn (vd. 2 cột tiêu đề)."""
    segs, cur, last_end, start = [], [], None, None
    for t, x1, x2 in words:
        if last_end is not None and x1 - last_end > gap:
            segs.append((start, ou.clean_text(" ".join(cur))))
            cur, start = [], None
        if start is None:
            start = x1
        cur.append(t)
        last_end = x2
    if cur:
        segs.append((start, ou.clean_text(" ".join(cur))))
    # bỏ đoạn rác ngắn do chữ ký, dấu mộc (ví dụ "<", "//©")
    return [(x, t) for x, t in segs if len(re.sub(r"\W", "", t)) >= 2 or any(ch in cb.SYMBOLS for ch in t)]


# ---------------------------------------------------------------- xử lý trang có lớp chữ
def _fix_cid(text: str, pm_page, bbox) -> str:
    """pdfplumber không đọc được vài chữ có dấu (hiện '(cid:N)') ở PDF tạo từ LibreOffice/Word.
    Đọc lại đúng vùng đó bằng PyMuPDF."""
    if "(cid:" not in text or bbox is None:
        return text
    fixed = pm_page.get_text("text", clip=pymupdf.Rect(*bbox)).replace("\n", " ").strip()
    return fixed if fixed and "(cid:" not in fixed else text


def process_text_page(page_idx: int, pdf_bytes: bytes, scale: float = 300 / 72, figures: bool = False) -> dict:
    """Trang có lớp chữ: dùng pdfplumber; tọa độ nhân scale để cùng hệ với trang scan."""
    import pdfplumber
    items = []
    pm_page = pymupdf.open(stream=pdf_bytes, filetype="pdf")[page_idx]
    with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
        pg = pdf.pages[page_idx]
        tables = pg.find_tables()
        # khung nhỏ ≤ 45 pt (ô tick có nét dấu bên trong) pdfplumber hay nhận nhầm là bảng 1 ô → bỏ, để R33 xử lý
        tables = [t for t in tables if (t.bbox[2] - t.bbox[0]) > 45 or (t.bbox[3] - t.bbox[1]) > 45]
        if figures:  # bản vẽ kỹ thuật (có đường cong / chỉ 1 cột) hay bị nhận nhầm là bảng -> coi là hình
            import figure_utils as fu
            tables = [t for t in tables if not fu.table_is_drawing(pm_page, t.bbox, len(t.rows[0].cells) if t.rows else 0)]
        bboxes = [t.bbox for t in tables]
        for t in tables:
            rows = t.extract()
            cells = [[(c or "").replace("\n", " ").strip() for c in row] for row in rows]
            for ri, trow in enumerate(t.rows):  # sửa ô có (cid:N)
                for ci, box in enumerate(trow.cells):
                    if ri < len(cells) and ci < len(cells[ri]):
                        cells[ri][ci] = _fix_cid(cells[ri][ci], pm_page, box)
            nc = max(len(r) for r in cells)
            cells = [r + [""] * (nc - len(r)) for r in cells]
            items.append({"type": "table", "y": int(t.bbox[1] * scale), "x": int(t.bbox[0] * scale), "h": int((t.bbox[3] - t.bbox[1]) * scale),
                          "x_edges": [], "cells": cells, "spans": [], "header_rows": 1})
        rest = pg.filter(lambda o: o.get("object_type") != "char" or not any(
            b[0] - 1 <= o["x0"] and o["x1"] <= b[2] + 1 and b[1] - 1 <= o["top"] and o["bottom"] <= b[3] + 1
            for b in bboxes))
        boxes = cb.text_boxes(pm_page, avoid=bboxes)  # ô vuông tick (R33)
        for ln in rest.extract_text_lines():
            mine = [b for b in boxes if not b.get("used") and ln["top"] - 3 <= (b["y0"] + b["y1"]) / 2 <= ln["bottom"] + 3]
            if mine:
                for b in mine:
                    b["used"] = True
                segs = cb.merge_line(ln["chars"], mine)
                x_l = min([ln["x0"]] + [b["x0"] for b in mine])
                x_r = max([ln["x1"]] + [b["x1"] for b in mine])
                items.append({"type": "text", "y": int(ln["top"] * scale), "x": int(x_l * scale),
                              "xr": int(x_r * scale), "h": int((ln["bottom"] - ln["top"]) * scale),
                              "segments": [(int(x * scale), ou.clean_text(t)) for x, t in segs]})
                continue
            items.append({"type": "text", "y": int(ln["top"] * scale), "x": int(ln["x0"] * scale),
                          "xr": int(ln["x1"] * scale), "h": int((ln["bottom"] - ln["top"]) * scale),
                          "segments": [(int(ln["x0"] * scale), ou.clean_text(
                              _fix_cid(ln["text"], pm_page, (ln["x0"], ln["top"], ln["x1"], ln["bottom"]))))]})
        for b in boxes:  # ô nằm trên dòng không có chữ khác
            if not b.get("used"):
                items.append({"type": "text", "y": int(b["y0"] * scale), "x": int(b["x0"] * scale),
                              "xr": int(b["x1"] * scale), "h": int((b["y1"] - b["y0"]) * scale),
                              "segments": [(int(b["x0"] * scale), cb.SYM_ON if b["on"] else cb.SYM_OFF)]})
    if figures:
        import figure_utils as fu
        figs = fu.figures_from_text_page(pm_page, bboxes, scale)
        items = [i for i in items if not (i["type"] == "text" and any(
            fu.inside((i["x"], i["y"], 1, 40), f, 0.5) for f in figs))] + figs
    items.sort(key=lambda i: (i["y"], i["x"]))
    return {"method": "text", "angle": 0.0, "items": items, "width": int(pg.width * scale), "height": int(pg.height * scale)}


# ---------------------------------------------------------------- điều phối
def _page_workers() -> int:
    """Số trang xử lý cùng lúc: theo số nhân CPU, tối đa 4 (máy chủ miễn phí thường 2 nhân)."""
    return max(1, min(4, os.cpu_count() or 2))


def _in_lang(lang: str, fn, *a):
    """Chạy fn trong luồng con với đúng ngôn ngữ OCR của yêu cầu."""
    ou.set_lang(lang)
    return fn(*a)


def convert_pdf(pdf_bytes: bytes, pages: list[int] | None = None, progress=None, force_ocr: bool = False,
                lang: str | None = None, figures: bool = False, memory: dict | None = None, use_tpl: bool = True):
    """Trả (kind, [PageResult]). pages: chỉ số trang từ 0; None = tất cả.
    Các trang xử lý song song (kết quả vẫn đúng thứ tự trang); thuật toán từng trang không đổi."""
    if lang:
        ou.set_lang(lang)  # 'vi','en','de','ja','zh-CN','zh-TW'
    ocr_lang = ou.cur_lang()
    doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    kind = ou.detect_pdf_kind(doc)
    pages = list(range(len(doc))) if pages is None else pages
    use_text = {i: (not force_ocr) and ou.page_has_text_layer(doc[i]) for i in pages}
    results: dict[int, dict] = {}
    done = 0
    with ThreadPoolExecutor(max_workers=4) as cell_pool, ThreadPoolExecutor(max_workers=_page_workers()) as page_pool:
        futs = {}
        for i in pages:
            if use_text[i]:
                futs[i] = page_pool.submit(_in_lang, ocr_lang, process_text_page, i, pdf_bytes, 300 / 72, figures)
            else:  # dựng ảnh ở luồng chính, phần nặng (khử nghiêng, OCR) chạy song song
                futs[i] = page_pool.submit(_in_lang, ocr_lang, process_scan_page, None, cell_pool, 300, ou.render_page(doc[i], 300), figures, memory, use_tpl)
            while len([f for f in futs.values() if not f.done()]) >= _page_workers() + 1:
                time.sleep(0.05)  # giới hạn số ảnh lớn nằm chờ trong bộ nhớ
        for i in pages:
            res = futs[i].result()
            res["page"] = i + 1
            results[i] = res
            done += 1
            if progress:
                progress(done / len(pages), f"Xong trang {i + 1} ({'lớp chữ' if use_text[i] else 'OCR'}) – {done}/{len(pages)}")
    out = [results[i] for i in pages]
    if use_tpl:  # áp biểu mẫu cho bảng chưa xử lý (PDF có lớp chữ) + kiểm tra chéo Cộng = tổng các dòng
        tu.postprocess(out, memory)
        # biên bản vật tư BM 02.0x, bộ nhớ sửa tay, kiểm chéo dòng Cộng / giữa các trang (R58–R60)
        stat = fu.postprocess(out, memory)
        if out:
            out[0]["forms_stat"] = stat
    else:
        tu.drop_scratch(out)
        for r in out:
            for it in r["items"]:
                it.pop("_crop", None)
    return kind, out


# ---------------------------------------------------------------- kiểu dữ liệu: số, ngày
_NUM = re.compile(r"^-?\d{1,3}(\.\d{3})+(,\d+)?$|^-?\d+(,\d+)?$|^-?\d+\.\d+$")
_DATE = re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{4})$")
_STT_HEAD = re.compile(r"^(s\.?\s?t\.?\s?t|t\.?\s?t|số thứ tự)\.?$")  # tiêu đề cột số thứ tự

def parse_number(s: str):
    s = s.strip()
    if not _NUM.match(s):
        return None
    if re.match(r"^-?\d{1,3}(\.\d{3})+(,\d+)?$", s):  # 1.234,5 (định dạng Việt)
        s = s.replace(".", "").replace(",", ".")
    else:
        s = s.replace(",", ".")
    f = float(s)
    return int(f) if f.is_integer() else f


def parse_date(s: str):
    m = _DATE.match(s.strip())
    if not m:
        return None
    try:
        return datetime(int(m[3]), int(m[2]), int(m[1]))
    except ValueError:
        return None


# ---------------------------------------------------------------- xuất xlsx
_THIN = Side(style="thin", color="000000")
_BORDER = Border(left=_THIN, right=_THIN, top=_THIN, bottom=_THIN)
FONT = "Times New Roman"


def _write_table(ws, row0: int, item: dict, col_off: int = 0) -> int:
    cells, spans, hdr = item["cells"], item["spans"], item["header_rows"]
    nr, nc = len(cells), len(cells[0])
    # cột nào toàn số/ngày (không tính dòng tiêu đề) -> ghi dạng số/ngày
    col_kind = {}
    for c in range(nc):
        head = " ".join(cells[r][c] for r in range(hdr)).strip().lower()
        vals = [cells[r][c].strip() for r in range(hdr, nr) if cells[r][c].strip()]
        if _STT_HEAD.match(head) and any("." in v for v in vals):
            continue  # cột số thứ tự phân cấp (1.1, 3.10…) giữ dạng chữ: ghi số sẽ biến 3.10 thành 3.1
        tpl_num = (item.get("tpl") or {}).get("part") == 1 and c >= 3  # mẫu kế hoạch BD: từ cột Cấp BD trở đi luôn là số (R49)
        if tpl_num or len(vals) >= 3 and sum(parse_number(v) is not None for v in vals) / len(vals) >= 0.8:
            col_kind[c] = "num"  # ô nào không phải số (do OCR sai) vẫn giữ nguyên dạng chữ để người dùng sửa
        elif vals and all(parse_date(v) for v in vals):
            col_kind[c] = "date"
    covered = set()
    span_list = spans or [(r, c, 1, 1) for r in range(nr) for c in range(nc)]
    for r, c, rs, cs in span_list:
        for rr in range(r, r + rs):
            for cc in range(c, c + cs):
                covered.add((rr, cc))
        cell = ws.cell(row=row0 + r, column=col_off + c + 1)
        txt = cells[r][c]
        kind = col_kind.get(c) if r >= hdr else None
        val, fmt = txt, None
        if kind == "num" and txt.strip() and parse_number(txt) is not None:
            val = parse_number(txt)
            raw = txt.strip()
            if raw.isdigit() and raw.startswith("0") and len(raw) > 1:
                fmt = "0" * len(raw)  # giữ số 0 đầu: 04 -> 04
        elif kind == "date" and txt.strip():
            val, fmt = parse_date(txt), "dd/mm/yyyy"
        cell.value = val
        if isinstance(val, str):
            cell.data_type = "s"  # luôn là chữ: tránh "=..." bị Excel hiểu là công thức (#NAME?)
        if fmt:
            cell.number_format = fmt
        cell.font = Font(name=FONT, size=12, bold=(r < hdr))
        al = (item.get("align") or [[None] * nc] * nr)[r][c]  # canh lề theo bản gốc nếu đo được (R54)
        cell.alignment = Alignment(horizontal=al or ("center" if (r < hdr or kind) else "left"),
                                   vertical="center", wrap_text=True)
        if rs > 1 or cs > 1:
            ws.merge_cells(start_row=row0 + r, start_column=col_off + c + 1,
                           end_row=row0 + r + rs - 1, end_column=col_off + c + cs)
    for r in range(nr):
        for c in range(nc):
            ws.cell(row=row0 + r, column=col_off + c + 1).border = _BORDER
    return row0 + nr


def _col_grid(page_res: dict, ncols_default: int = 8) -> list[int]:
    """Lưới cột của trang: lấy theo bảng đầu tiên, nếu không có bảng thì chia đều."""
    for it in page_res["items"]:
        if it["type"] == "table" and len(it["x_edges"]) > 2:
            return it["x_edges"]
    w = page_res["width"]
    return [int(w * i / ncols_default) for i in range(ncols_default + 1)]


def _col_index(x: int, grid: list[int]) -> int:
    for i in range(len(grid) - 1):
        if x < grid[i + 1] - 5:
            return i
    return len(grid) - 2


def _add_image(ws, m: dict, grid: list[int], row_of: list[tuple[int, int]]):
    """Neo ảnh dấu/chữ ký (PNG nền trong suốt) tại ô gần vị trí gốc, giữ nguyên kích thước thật."""
    emu = lambda px: int(px / 300 * 914400)  # noqa: E731
    col = _col_index(m["x"], grid)
    above = [r for y, r in row_of if y <= m["y"]]
    row = above[-1] if above else 1
    row_y = [y for y, r in row_of if r == row]
    img = XLImage(io.BytesIO(m["png"]))
    marker = AnchorMarker(col=col, colOff=emu(max(0, m["x"] - grid[col])), row=row - 1,
                          rowOff=emu(max(0, m["y"] - (row_y[0] if row_y else m["y"]))))
    img.anchor = OneCellAnchor(_from=marker, ext=XDRPositiveSize2D(emu(m["w"]), emu(m["h"])))
    ws.add_image(img)


_ROW_PX = 62  # chiều cao một hàng Excel mặc định (15pt) tính bằng điểm ảnh ở 300 DPI


def build_workbook(results: list[dict], mode: str = "per_page", keep_marks: bool = True) -> bytes:
    """mode: 'per_page' = mỗi trang một sheet; 'merged' = gộp tất cả vào một sheet."""
    wb = Workbook()
    wb.remove(wb.active)
    ws = None
    row = 1
    for res in results:
        if mode == "per_page" or ws is None:
            ws = wb.create_sheet(f"Trang {res['page']}" if mode == "per_page" else "Tổng hợp")
            row = 1
        elif mode == "merged":
            row += 1
            ws.cell(row=row, column=1, value=f"--- Trang {res['page']} ---").font = Font(name=FONT, italic=True, size=10)
            row += 1
        grid = _col_grid(res)
        for i in range(len(grid) - 1):  # độ rộng cột theo tỉ lệ pixel trang
            letter = get_column_letter(i + 1)
            width = max(4.0, (grid[i + 1] - grid[i]) / res["width"] * 105)
            if ws.column_dimensions[letter].width is None or ws.column_dimensions[letter].width < width:
                ws.column_dimensions[letter].width = width
        row_of: list[tuple[int, int]] = []
        prev_bottom = None
        for it in res["items"]:
            if it["type"] == "image":
                continue
            # giữ khoảng trống dọc như bản gốc (chỗ ký tên, giãn dòng): mỗi ~62 điểm ảnh (= 1 hàng Excel 15pt ở 300 DPI)
            # trống thêm thì chèn 1 hàng trống; nhờ vậy chữ ký/dấu không đè lên tên người ký (R54)
            if prev_bottom is not None:
                row += min(8, max(0, round((it["y"] - prev_bottom) / _ROW_PX) - 1))
            prev_bottom = it["y"] + it.get("h", 0)
            row_of.append((it["y"], row))
            if it["type"] == "table":
                row = _write_table(ws, row, it) + 1
            else:
                for x, txt in it["segments"]:
                    if txt:
                        c = ws.cell(row=row, column=_col_index(x, grid) + 1, value=txt)
                        c.data_type = "s"
                        c.font = Font(name=FONT, size=12, bold=bool(it.get("bold")))  # chữ đậm như bản gốc (R54)
                        c.alignment = Alignment(vertical="center")
                row += 1
        if keep_marks:
            for m in [i for i in res["items"] if i["type"] == "image" and i.get("keep", True)]:
                _add_image(ws, m, grid, row_of)
    for sh in wb.worksheets:
        sh.page_setup.paperSize = sh.PAPERSIZE_A4
        sh.page_setup.fitToWidth = 1
        sh.page_setup.fitToHeight = 0
        sh.sheet_properties.pageSetUpPr = PageSetupProperties(fitToPage=True)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
