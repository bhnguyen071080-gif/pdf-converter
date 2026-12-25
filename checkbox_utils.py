"""Nhận diện ô vuông tick (R33): ô đã chọn → ☒, ô trống → ☐.

Nguyên tắc: ô vuông là HÌNH, không giao cho OCR đọc. Dò bằng hình học rồi chèn ký hiệu vào đúng vị trí của dòng chữ.
- PDF có lớp chữ: ô được vẽ bằng 4 nét thẳng hoặc 1 hình chữ nhật; chữ X nằm trong ô là dấu tick.
- PDF scan/ảnh: dò khung vuông kín trên ảnh nhị phân, đo lượng mực bên trong để biết có tick hay không.
"""
from __future__ import annotations

import cv2
import numpy as np

SYM_ON = "☒"   # U+2612
SYM_OFF = "☐"  # U+2610
SYMBOLS = (SYM_ON, SYM_OFF)

TICK_CHARS = set("xX×✕✗✘✓✔☑☒vV√")  # ký tự nằm trong ô coi là dấu tick

# ---------- PDF scan ----------
MIN_SIDE, MAX_SIDE = 36, 140      # cạnh ô (điểm ảnh ở 300 DPI): ~3–12 mm (nhỏ hơn dễ nhầm với chữ in đậm như 'o', 'ô')
ASPECT = (0.6, 1.7)               # tỉ lệ rộng/cao chấp nhận (ô tay vẽ hay hơi chữ nhật)
SIDE_COVER = 0.85                 # mỗi cạnh phải có mực liên tục ≥ 85% chiều dài
INK_ON = 0.045                    # tỉ lệ mực bên trong ≥ mức này: đã tick
INK_OFF = 0.015                   # dưới mức này: ô trống
INK_SURE = 0.09                   # từ mức này trở lên: dấu tick rõ; từ INK_OFF đến INK_SURE: chưa chắc (hỏi lại kèm ảnh)
INK_FILLED = 0.5                  # tô đặc
INK_GRAY = 140                    # điểm ảnh xám tối hơn mức này coi là mực khi đo bên trong ô


def scan_boxes(binary: np.ndarray, avoid: list[tuple[int, int, int, int]] | None = None,
               gray: np.ndarray | None = None) -> list[dict]:
    """binary: ảnh nhị phân (mực = 0). avoid: các vùng bảng (x, y, w, h) bỏ qua.
    gray: ảnh xám cùng kích thước; có thì đo mực bên trong ô trên ảnh xám (ảnh nhị phân làm rỗng ô tô đặc).
    Trả danh sách {x, y, w, h, on, amb, ratio}."""
    ink = (binary == 0).astype(np.uint8)
    n, _, st, _ = cv2.connectedComponentsWithStats(ink * 255, connectivity=8)
    out = []
    for k in range(1, n):
        x, y, w, h, _a = (int(v) for v in st[k])
        if not (MIN_SIDE <= w <= MAX_SIDE and MIN_SIDE <= h <= MAX_SIDE):
            continue
        if not (ASPECT[0] <= w / h <= ASPECT[1]):
            continue
        cx, cy = x + w // 2, y + h // 2
        if avoid and any(rx <= cx <= rx + rw and ry <= cy <= ry + rh for rx, ry, rw, rh in avoid):
            continue
        box = ink[y:y + h, x:x + w]
        t = max(3, int(0.12 * min(w, h)))
        cover = (
            box[:t, :].max(axis=0).mean(), box[h - t:, :].max(axis=0).mean(),
            box[:, :t].max(axis=1).mean(), box[:, w - t:].max(axis=1).mean(),
        )
        if min(cover) < SIDE_COVER:
            continue  # không phải khung kín (chữ cái, hình khác)
        q = 4  # khối góc cố định 4×4: nét khung mảnh 1–2 điểm ảnh vẫn đạt, chữ tròn (o, ô, 0) thì góc trống
        corners = (box[:q, :q].mean(), box[:q, w - q:].mean(), box[h - q:, :q].mean(), box[h - q:, w - q:].mean())
        if sum(c >= 0.35 for c in corners) < 3 and min(w, h) >= 60:
            # ô lớn hơi nghiêng: góc lệch 1–2 điểm ảnh khỏi khối 4×4 -> xét khối 6×6
            q6 = 6
            corners = (box[:q6, :q6].mean(), box[:q6, w - q6:].mean(), box[h - q6:, :q6].mean(),
                       box[h - q6:, w - q6:].mean())
        if sum(c >= 0.35 for c in corners) < 3:
            continue  # chữ tròn (o, ô, 0) không có góc vuông
        ins = t + 2
        inner = box[ins:h - ins, ins:w - ins]
        if inner.size == 0:
            continue
        if gray is not None:
            g = gray[y + ins:y + h - ins, x + ins:x + w - ins]
            r = float((g < INK_GRAY).mean()) if g.size else 0.0
        else:
            r = float(inner.mean())
        on = r >= INK_ON or r >= INK_FILLED
        amb = INK_OFF <= r < INK_SURE
        out.append({"x": x, "y": y, "w": w, "h": h, "on": on, "amb": amb, "ratio": round(r, 3)})
    out.sort(key=lambda b: (b["y"], b["x"]))
    return out


def symbol(box: dict) -> str:
    return SYM_ON if box["on"] else SYM_OFF


# ---------- PDF có lớp chữ ----------
def _segments(page) -> tuple[list, list, list]:
    """Nét ngang, nét dọc, hình chữ nhật (x0, y0, x1, y1, fill) từ các hình vẽ của trang."""
    hs, vs, rects = [], [], []
    for dr in page.get_drawings():
        fill = dr.get("fill")
        dark = bool(fill) and sum(fill[:3]) / 3 < 0.35
        for it in dr["items"]:
            if it[0] == "l":
                a, b = it[1], it[2]
                if abs(a.y - b.y) < 0.7 and abs(a.x - b.x) >= 6:
                    hs.append((min(a.x, b.x), a.y, max(a.x, b.x)))
                elif abs(a.x - b.x) < 0.7 and abs(a.y - b.y) >= 6:
                    vs.append((a.x, min(a.y, b.y), max(a.y, b.y)))
            elif it[0] == "re":
                r = it[1]
                rects.append((r.x0, r.y0, r.x1, r.y1, dark))
            elif it[0] == "qu":
                r = it[1].rect
                rects.append((r.x0, r.y0, r.x1, r.y1, dark))
    return hs, vs, rects


def text_boxes(page, avoid: list[tuple[float, float, float, float]] | None = None) -> list[dict]:
    """Ô vuông trên trang có lớp chữ. Tọa độ điểm (pt), gốc trên-trái. avoid: khung bảng (x0, y0, x1, y1)."""
    hs, vs, rects = _segments(page)
    cand = []  # (x0, y0, x1, y1, filled)
    for x0, y0, x1, y1, dark in rects:
        cand.append((x0, y0, x1, y1, dark))
    tol = 1.6
    used = set()
    for i, (xa, ya, yb) in enumerate(vs):  # ghép 2 nét dọc + 2 nét ngang thành ô
        for j in range(i + 1, len(vs)):
            xb, yc, yd = vs[j]
            w = xb - xa
            if not (6 <= w <= 45) or abs(ya - yc) > tol or abs(yb - yd) > tol or (i in used) or (j in used):
                continue
            top = [h for h in hs if abs(h[1] - ya) <= tol and h[0] <= xa + tol and h[2] >= xb - tol]
            bot = [h for h in hs if abs(h[1] - yb) <= tol and h[0] <= xa + tol and h[2] >= xb - tol]
            if top and bot and 6 <= (yb - ya) <= 45:
                cand.append((xa, ya, xb, yb, False))
                used.update((i, j))
                break
    out = []
    seen = []
    for x0, y0, x1, y1, filled in cand:
        w, h = x1 - x0, y1 - y0
        if not (6 <= w <= 45 and 6 <= h <= 45 and 0.6 <= w / h <= 1.7):
            continue
        if any(abs(x0 - a) < 2 and abs(y0 - b) < 2 for a, b in seen):
            continue
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        if avoid and any(a <= cx <= c and b <= cy <= d for a, b, c, d in avoid):
            continue
        words = page.get_text("words", clip=(x0 + 0.5, y0 + 0.5, x1 - 0.5, y1 - 0.5))
        inside = [wd[4].strip() for wd in words if wd[4].strip()]
        joined = "".join(inside)
        if joined and not (len(joined) <= 2 and all(ch in TICK_CHARS for ch in joined)):
            continue  # có chữ khác trong khung: khung văn bản, không phải ô tick
        ratio = _ink_inside(page, x0, y0, x1, y1)  # dấu tick vẽ bằng nét, ảnh hoặc tô đặc cũng được tính
        seen.append((x0, y0))
        out.append({"x0": x0, "y0": y0, "x1": x1, "y1": y1, "on": bool(joined) or filled or ratio >= INK_ON,
                    "amb": (not joined) and (INK_OFF <= ratio < INK_SURE), "ratio": round(ratio, 3)})
    out.sort(key=lambda b: (b["y0"], b["x0"]))
    return out


def _ink_inside(page, x0, y0, x1, y1, dpi: int = 200) -> float:
    """Tỉ lệ điểm ảnh tối bên trong ô (bỏ viền) khi dựng trang ở 200 DPI."""
    import pymupdf
    m = max(1.6, 0.14 * min(x1 - x0, y1 - y0))
    clip = pymupdf.Rect(x0 + m, y0 + m, x1 - m, y1 - m)
    if clip.is_empty:
        return 0.0
    pm = page.get_pixmap(dpi=dpi, clip=clip, colorspace=pymupdf.csGRAY, alpha=False)
    g = np.frombuffer(pm.samples, np.uint8)
    return float((g < INK_GRAY).mean()) if g.size else 0.0


def inside_box(c: dict, b: dict, pad: float = 0.8) -> bool:
    """Ký tự pdfplumber c nằm trong ô b (theo tâm ký tự)."""
    cx, cy = (c["x0"] + c["x1"]) / 2, (c["top"] + c["bottom"]) / 2
    return b["x0"] - pad <= cx <= b["x1"] + pad and b["y0"] - pad <= cy <= b["y1"] + pad


def merge_line(chars: list[dict], boxes: list[dict], gap_pt: float = 31.0) -> list[tuple[float, str]]:
    """Gộp ký tự của một dòng với các ô vuông của dòng đó, tách thành các đoạn (x_pt, chữ) khi có khoảng trống lớn."""
    import pdfplumber.utils as pu
    base = [c for c in chars if not any(inside_box(c, b) for b in boxes)]
    items = list(base)
    pool = base or list(chars)  # dòng chỉ có ô: lấy ký tự bên trong ô làm mẫu (cỡ chữ, tọa độ dòng)
    for b in boxes:
        ref = min(pool, key=lambda c: abs((c["x0"] + c["x1"]) / 2 - (b["x0"] + b["x1"]) / 2))
        fake = dict(ref)
        fake.update({"text": SYM_ON if b["on"] else SYM_OFF, "x0": b["x0"], "x1": b["x1"]})
        items.append(fake)
    items.sort(key=lambda c: c["x0"])
    groups, cur, last = [], [], None
    for c in items:
        if c["text"].strip():
            if last is not None and c["x0"] - last > gap_pt and cur:
                groups.append(cur)
                cur = []
            last = c["x1"]
        cur.append(c)
    if cur:
        groups.append(cur)
    res = []
    for g in groups:
        first = next((c for c in g if c["text"].strip()), g[0])
        txt = " ".join(pu.extract_text(g).split())
        if txt:
            res.append((first["x0"], txt))
    return res
