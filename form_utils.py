"""Biểu mẫu biên bản vật tư (R60), kiểm chéo số liệu (R59) và tự học từ chỗ người dùng sửa (R58).

Áp cho các bảng KHÔNG thuộc biểu mẫu kế hoạch BD (biểu mẫu đó có cách nhớ/kiểm riêng trong template_utils).

Thứ tự trong `postprocess` (gọi sau khi đọc xong mọi trang, trước khi xóa dữ liệu tạm):
  1. nhận biểu mẫu + chuẩn tiêu đề cột + chuẩn ô theo danh mục (đơn vị, xuất xứ, tình trạng, hạng mục, ngày);
  2. áp bộ nhớ "máy đọc -> người sửa" (chỉ trang OCR);
  3. chụp lại bản máy làm ra (`_mach`) để lúc "Ghi nhớ" biết người dùng sửa chỗ nào;
  4. kiểm chéo: dòng Cộng = tổng các dòng; cùng STT giữa các trang của một bộ biên bản phải cùng số lượng/đơn vị/tên.
Mọi phát hiện chỉ GỢI Ý trong phần xem trước (danh sách "chỗ cần xem"), không tự đổi số liệu.
"""
from __future__ import annotations

import difflib
import re
from collections import Counter

import template_utils as tu

MEM_ID = "_ocr"  # mục chung trong bảng pdf_tool_memory cho bộ nhớ sửa tay của mọi bản scan

# ------------------------------------------------------------------ danh mục
# Tiêu đề cột chuẩn của các biểu mẫu BM 02.03 / 02.06 / 02.07 / 02.08 và biên bản kiểm tra, bàn giao vật tư (VT DVSC).
# Giữ chỗ xuống dòng như bản in (Excel tự xuống dòng trong ô).
HEADERS = [
    "STT", "Phương tiện", "Tên vật tư", "Tên quy cách\nvật tư, danh điểm", "Tên phương tiện,\nthiết bị, vật tư",
    "Tên vật tư, nguyên nhiên vật\nliệu quy cách", "Tên PTTB/CCXD", "Đơn\nvị", "ĐVT", "Số\nlượng", "Số lượng",
    "Định mức sử dụng", "Định mức", "Thực hiện", "Tình trạng\nkỹ thuật", "Tình trạng\nvật tư", "Xuất xứ",
    "Bảo hành\n(tháng)", "Ghi chú", "Thời gian", "Bắt đầu", "Hoàn thành", "Hạng mục BD/SC", "Hạng mục\nSửa chữa",
    "Đề xuất", "Thanh\nthải", "Tái sử\ndụng", "Đề xuất\nThanh\nthải",
]
UNITS = ["cái", "chiếc", "bộ", "vòng", "ống", "mét", "kg", "lít", "cuộn", "tấm", "hộp", "can", "thùng", "đôi", "sợi",
         "quả", "viên", "gói", "bình", "phuy", "cây", "thanh", "tờ", "cặp", "lọ", "tuýp", "máy", "chai", "hệ thống"]
ORIGINS = ["Việt Nam", "Trung Quốc", "Nhật Bản", "Hàn Quốc", "Đức", "Thụy Điển", "Ấn Độ", "EU", "Mỹ", "Ý", "Pháp",
           "Anh", "Đài Loan", "Thái Lan", "Malaysia", "Singapore", "Indonesia", "Nga", "Séc", "Ba Lan", "Hà Lan",
           "Thụy Sĩ", "Áo", "Phần Lan", "Đan Mạch", "Na Uy", "Tây Ban Nha", "Châu Âu", "G7"]
STATUS = ["Mới 100%", "Hỏng", "Cấp mới", "Không", "Cũ"]
TASKS = ["Bảo dưỡng cấp III", "Bảo dưỡng cấp II", "Bảo dưỡng cấp I", "Bảo dưỡng", "Sửa chữa", "Cấp mới"]

_FORM_RE = re.compile(r"\bBM\s*:?\s*(0?2)\s*[.,]\s*0?(\d)\b")
FORM_NAMES = {"02.03": "BM 02.03 (nghiệm thu, bàn giao vào sử dụng)", "02.06": "BM 02.06 (vật tư thu hồi, đề xuất)",
              "02.07": "BM 02.07 (phiếu vật tư cấp)", "02.08": "BM 02.08 (biên bản kiểm tra)",
              "vt": "Biên bản kiểm tra / bàn giao vật tư"}


def _u(s: str) -> str:
    """Bỏ dấu, chữ thường, gộp khoảng trắng."""
    return re.sub(r"\s+", " ", tu._unaccent(s or "").lower()).strip()


def _k(s: str) -> str:
    """Khóa so sánh: bỏ dấu, chữ thường, chỉ giữ chữ và số."""
    return re.sub(r"[^a-z0-9]", "", _u(s))


def _ratio(a: str, b: str) -> float:
    a, b = _k(a), _k(b)
    if not a or not b:
        return 0.0
    return difflib.SequenceMatcher(None, a, b).ratio()


# ------------------------------------------------------------------ nhận biểu mẫu, vai trò cột
def page_form(res: dict) -> str | None:
    """Mã biểu mẫu ghi trên trang ("Mẫu: BM: 02.07" -> "02.07")."""
    for it in res["items"]:
        if it["type"] == "text":
            m = _FORM_RE.search(" ".join(t for _, t in it["segments"]))
            if m:
                return f"02.0{m[2]}"
    return None


def _role(h: str) -> str | None:
    """Vai trò cột theo tiêu đề (đã bỏ dấu)."""
    u = _u(h).replace("\n", " ")
    k = _k(h)
    if k in ("stt", "tt", "sott"):
        return "stt"
    if "xuat xu" in u:
        return "origin"
    if "bao hanh" in u:
        return "warranty"
    if "tinh trang" in u:
        return "status"
    if "hang muc" in u:
        return "task"
    if "bat dau" in u or "hoan thanh" in u:
        return "date"
    if k in ("donvi", "dvt"):
        return "unit"
    if k == "soluong":
        return "qty"
    if "pttb" in k or k == "phuongtien":
        return "equip"
    if k.startswith("ten"):
        return "name"
    if "ghi chu" in u:
        return "note"
    return None


def _header_text(it: dict, c: int) -> str:
    """Tiêu đề của cột c: dòng tiêu đề dưới cùng có chữ (ô con "Bắt đầu" thắng ô gộp "Thời gian")."""
    for r in range(it["header_rows"] - 1, -1, -1):
        if it["cells"][r][c].strip():
            return it["cells"][r][c]
    return ""


def _snap_header(t: str, c: int, r: int, strict: bool) -> str | None:
    """Tiêu đề chuẩn cho ô tiêu đề đọc lệch, hoặc None nếu không chắc.
    strict=False (trang có mã BM hoặc bảng đã nhận ra là biên bản vật tư) cho phép ngưỡng thấp hơn với tiêu đề ngắn."""
    s = t.strip()
    if not s:
        return None
    k = _k(s)
    if any(_k(h) == k for h in HEADERS):
        return None  # đã đúng chữ (có thể khác dấu/xuống dòng: giữ nguyên bản gốc)
    if c == 0 and r == 0 and len(k) <= 4 and re.match(r"^[s5$]", k):
        return "STT"  # "SLL", "S11", "SHIL", "STI", "SLI"
    if len(k) <= 9 and re.search(r"(ong|ng|on)$", k) and not k.startswith(("d", "p", "t")) and not strict:
        return "Số\nlượng"  # "lu ong", "k ong", "= ong", "So won ng", "ợn"
    if re.fullmatch(r"[a-z]{0,3}thanhthai", k) and k != "thanhthai":
        return "Đề xuất\nThanh\nthải"  # ô tiêu đề gộp "Đề xuất" phía trên "Thanh thải" (BM 02.06)
    best, sc = None, 0.0
    for h in HEADERS:
        v = _ratio(s, h)
        if v > sc:
            best, sc = h, v
    need = 0.8 if (strict or len(k) > 8) else 0.7
    if best and len(_k(best)) < len(k) - 2:
        return None  # ô gộp nhiều tiêu đề ("Đề xuất / Thanh thải", "STT / Tên…"): thay sẽ mất chữ, giữ nguyên
    return best if sc >= need else None


def detect_forms(results: list[dict]) -> list[dict]:
    """Bảng biên bản vật tư: gắn it['form'] = {code, name, roles, fixed}. Trả danh sách bảng đã nhận."""
    out = []
    for res in results:
        code = page_form(res)
        for it in res["items"]:
            if it["type"] != "table" or it.get("tpl") or not it["cells"] or it["header_rows"] >= len(it["cells"]):
                continue
            nc = len(it["cells"][0])
            roles0 = [_role(_header_text(it, c)) for c in range(nc)]
            known = sum(1 for x in roles0 if x)
            if not code and known < 3:
                continue  # không phải biên bản vật tư: không đụng
            it["form"] = {"code": code or "vt", "name": FORM_NAMES.get(code or "vt", f"BM {code}"), "fixed": 0}
            out.append(it)
    return out


def _restore(src: str, ref: str) -> str:
    """Lấy chữ chuẩn `ref`, giữ kiểu chữ hoa đầu của bản gốc ("Cái" / "cái")."""
    if src[:1].isupper() and ref[:1].islower():
        return ref[:1].upper() + ref[1:]
    if src[:1].islower() and ref[:1].isupper() and ref not in ORIGINS:
        return ref[:1].lower() + ref[1:]
    return ref


def _snap_vocab(v: str, vocab: list[str], fuzzy: float | None) -> str | None:
    s = v.strip()
    if not s or "\n" in s:
        return None
    k = _k(s)
    for w in vocab:
        if _k(w) == k:
            return None if s == _restore(s, w) else _restore(s, w)
    if fuzzy and len(k) >= 4:
        sc = sorted(((_ratio(s, w), w) for w in vocab), reverse=True)
        if sc and sc[0][0] >= fuzzy and (len(sc) < 2 or sc[1][0] < sc[0][0] - 0.1):
            return _restore(s, sc[0][1])
    return None


_DATE_FIX = str.maketrans({"O": "0", "o": "0", "l": "1", "I": "1", "|": "1", "]": "1", "S": "5", "B": "8", "-": "/",
                           ".": "/"})
DATE_RE = re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{4})$")


def _fix_date(v: str) -> tuple[str | None, bool]:
    """(ngày đã sửa hoặc None, hợp lệ?). "0l/12/ 2026" -> "01/12/2026"."""
    s = v.strip()
    if not s or _k(s) in ("nt", "nt.", "") or not re.search(r"\d", s):
        return None, True
    t = re.sub(r"\s+", "", s.translate(_DATE_FIX))
    m = DATE_RE.match(t)
    if not m:
        return None, False
    d, mo, y = int(m[1]), int(m[2]), int(m[3])
    ok = 1 <= d <= 31 and 1 <= mo <= 12 and 2000 <= y <= 2100
    return (t if t != s else None), ok


def _task_fix(v: str) -> str | None:
    """Hạng mục: bỏ ký tự rác đứng sau cụm chuẩn ("Bảo dưỡng cấp I 3" -> "Bảo dưỡng cấp I")."""
    s = v.strip()
    for w in TASKS:
        if _u(s).startswith(_u(w)):
            tail = s[len(w):]
            if tail and re.fullmatch(r"\s+[\d\W_]{1,2}", tail):
                return s[:len(w)]
            return None
    return None


def normalize_forms(tables: list[dict]) -> int:
    """Chuẩn tiêu đề cột + ô theo danh mục. Trả số ô đã sửa."""
    total = 0
    for it in tables:
        f = it["form"]
        cells, hdr = it["cells"], it["header_rows"]
        nc = len(cells[0])
        strict = False
        n = 0
        for r in range(hdr):
            for c in range(nc):
                new = _snap_header(cells[r][c], c, r, strict)
                if new and new != cells[r][c]:
                    cells[r][c] = new
                    n += 1
        roles = [_role(_header_text(it, c)) for c in range(nc)]
        f["roles"] = roles
        bad_dates = []
        for r in range(hdr, len(cells)):
            for c, role in enumerate(roles):
                v = cells[r][c]
                new = None
                if role == "unit":
                    new = _snap_vocab(v, UNITS, None)
                elif role == "origin":
                    new = _snap_vocab(v, ORIGINS, 0.8)
                elif role == "status":
                    new = _snap_vocab(v, STATUS, None)
                elif role == "task":
                    new = _task_fix(v)
                elif role == "date":
                    new, ok = _fix_date(v)
                    if not ok:
                        bad_dates.append((r, c))
                if new is not None and new != v:
                    cells[r][c] = new
                    n += 1
        f["fixed"] = n
        f["bad_dates"] = bad_dates
        total += n
    return total


# ------------------------------------------------------------------ đánh dấu ô cần xem
def _png_of(it: dict, r: int, c: int):
    cr = (it.get("_crop") or {}).get((r, c))
    if cr is None:
        return (it.get("_png") or {}).get((r, c))
    import cv2  # chỉ cần khi có ô bị đánh dấu
    ok, buf = cv2.imencode(".png", cr)
    return buf.tobytes() if ok else None


def flag(it: dict, r: int, c: int, why: str, suggest: str | None = None) -> None:
    """Thêm (hoặc thay) một ô vào danh sách "chỗ cần xem" của bảng, kèm ảnh ô và gợi ý nếu có."""
    rv = {"r": r, "c": c, "conf": 60, "text": it["cells"][r][c], "why": why, "png": _png_of(it, r, c)}
    if suggest is not None:
        rv["suggest"] = suggest
    it["review"] = [v for v in (it.get("review") or []) if not (v["r"] == r and v["c"] == c)] + [rv]


# ------------------------------------------------------------------ kiểm chéo (R59)
def _num(s: str):
    s = (s or "").strip()
    if not re.fullmatch(r"\d{1,3}(\.\d{3})+|\d+([.,]\d+)?", s):
        return None
    if re.fullmatch(r"\d{1,3}(\.\d{3})+", s):
        return int(s.replace(".", ""))
    f = float(s.replace(",", "."))
    return int(f) if f.is_integer() else f


_TOTAL = re.compile(r"^(tong cong|cong|tong so|tong)\b")


def check_totals(results: list[dict]) -> int:
    """Dòng Cộng/Tổng cộng của bảng thường (không phải kế hoạch BD): cộng lại từng cột số của các dòng phía trên.
    Lệch: nếu đúng một ô phía trên đang bị nghi ngờ thì gợi ý số cho ô đó, nếu không thì gợi ý cho ô Cộng."""
    n = 0
    for res in results:
        for it in res["items"]:
            if it["type"] != "table" or it.get("tpl"):
                continue
            cells, start = it["cells"], it["header_rows"]
            for r in range(it["header_rows"], len(cells)):
                head = " ".join(cells[r][:3])
                if not _TOTAL.match(_u(head)):
                    continue
                body = range(start, r)
                start = r + 1
                for c in range(len(cells[r])):
                    tot = _num(cells[r][c])
                    if tot is None or _TOTAL.match(_u(cells[r][c])):
                        continue
                    vals = [(rr, _num(cells[rr][c])) for rr in body if cells[rr][c].strip()]
                    if len(vals) < 2 or any(v is None for _, v in vals):
                        continue  # cột không phải cột số (hoặc có ô chữ): không kiểm
                    s = sum(v for _, v in vals)
                    if abs(s - tot) < 1e-9:
                        continue
                    sus = {(v["r"], v["c"]) for v in it.get("review") or []}
                    cand = [(rr, v) for rr, v in vals if (rr, c) in sus]
                    if len(cand) == 1:
                        rr, v = cand[0]
                        fix = tot - (s - v)
                        if fix >= 0:
                            flag(it, rr, c, f"Cộng lại cột = {s:g} nhưng dòng Cộng ghi {tot:g}: ô này nhiều khả năng đọc sai",
                                 f"{fix:g}")
                            n += 1
                            continue
                    flag(it, r, c, f"Cộng lại các dòng phía trên = {s:g}, dòng Cộng đọc ra {tot:g}", f"{s:g}")
                    n += 1
    return n


def _stt_list(it: dict) -> list[int] | None:
    roles = it["form"]["roles"]
    if "stt" not in roles:
        return None
    c = roles.index("stt")
    out = []
    for r in range(it["header_rows"], len(it["cells"])):
        v = re.sub(r"\D", "", it["cells"][r][c])
        if not v:
            return None
        out.append(int(v))
    return out if len(out) >= 2 else None


def _values(it: dict, role: str) -> dict[int, tuple[int, int, str]]:
    """{dòng thứ i của phần thân: (hàng, cột, giá trị)} cho vai trò `role`. Tên vật tư ở BM 02.03 nằm sau "Sửa chữa:"."""
    roles = it["form"]["roles"]
    hdr = it["header_rows"]
    out = {}
    if role in roles:
        c = roles.index(role)
        for i, r in enumerate(range(hdr, len(it["cells"]))):
            out[i] = (r, c, it["cells"][r][c])
    elif role == "name" and "task" in roles:
        c = roles.index("task")
        for i, r in enumerate(range(hdr, len(it["cells"]))):
            v = it["cells"][r][c]
            if ":" in v:
                out[i] = (r, c, v.split(":", 1)[1].strip())
    return out


def _same(role: str, a: str, b: str) -> bool:
    if role == "qty":
        return _num(a) is not None and _num(a) == _num(b)
    if role == "equip":
        return re.sub(r"[\s\-/.]", "", a.upper()) == re.sub(r"[\s\-/.]", "", b.upper())
    return _k(a) == _k(b)


def check_sets(results: list[dict]) -> int:
    """Bộ biên bản nhiều trang cùng danh sách (cùng dãy STT, trang liền nhau): số lượng, đơn vị, tên, phương tiện của
    cùng STT phải giống nhau. Giá trị lệch với đa số (ít nhất 2 trang giống nhau) bị đánh dấu, gợi ý theo đa số."""
    tables = [it for res in results for it in res["items"] if it.get("form") and _stt_list(it)]
    # nhóm: cùng dãy STT và tên vật tư gần giống (trang không cần liền nhau: 23-9 có tr.3 ↔ tr.8, tr.4 ↔ tr.6)
    groups: list[list[dict]] = []
    for it in tables:
        for g in groups:
            if _stt_list(g[0]) != _stt_list(it):
                continue
            a, b = _values(g[0], "name"), _values(it, "name")
            common = [i for i in a if i in b]
            if common and sum(_ratio(a[i][2], b[i][2]) for i in common) / len(common) < 0.7:
                continue
            g.append(it)
            break
        else:
            groups.append([it])
    groups = [g for g in groups if len(g) >= 2]
    n = 0
    for g in groups:
        for it in g:
            it["form"]["set"] = len(g)
        nrow = len(_stt_list(g[0]))
        for role in ("qty", "unit", "equip", "name"):
            vals = [_values(it, role) for it in g]
            for i in range(nrow):
                got = [(it, v[i]) for it, v in zip(g, vals) if i in v and v[i][2].strip()]
                if len(got) < 3 and role != "qty":
                    continue  # chữ: cần ít nhất 3 trang để biết trang nào lệch
                if len(got) < 2:
                    continue
                # nhóm theo giá trị giống nhau
                clusters: list[list] = []
                for it, (r, c, v) in got:
                    for cl in clusters:
                        if _same(role, cl[0][1][2], v):
                            cl.append((it, (r, c, v)))
                            break
                    else:
                        clusters.append([(it, (r, c, v))])
                if len(clusters) < 2:
                    continue
                clusters.sort(key=len, reverse=True)
                label = {"qty": "số lượng", "unit": "đơn vị", "equip": "phương tiện", "name": "tên vật tư"}[role]
                if len(got) == 2 and role == "qty":  # chỉ 2 trang mà khác số: hỏi cả hai, không đoán bên nào đúng
                    a, b = got[0][1][2], got[1][1][2]
                    for it, (r, c, v) in got:
                        flag(it, r, c, f"STT {_stt_list(it)[i]}: số lượng giữa 2 trang của cùng bộ biên bản khác nhau "
                                       f"({a} và {b})")
                        n += 1
                    continue
                if len(clusters[0]) < 2 or len(clusters[0]) == len(clusters[1]):
                    continue  # không có đa số rõ ràng
                major = Counter(v for _, (_, _, v) in clusters[0]).most_common(1)[0][0]
                for cl in clusters[1:]:
                    for it, (r, c, v) in cl:
                        if role == "name" and _ratio(v, major) < 0.6:
                            continue  # khác hẳn: có thể bản gốc ghi khác thật, không gợi ý
                        sug = major
                        if role == "name" and it["form"]["roles"][c] == "task":
                            sug = it["cells"][r][c].split(":", 1)[0] + ": " + major
                        flag(it, r, c, f"STT {_stt_list(it)[i]}: {label} khác {len(clusters[0])} trang còn lại "
                                       f"của cùng bộ biên bản ({major})", sug)
                        n += 1
    return n


def check_dates(tables: list[dict]) -> int:
    n = 0
    for it in tables:
        for r, c in it["form"].get("bad_dates", []):
            flag(it, r, c, "ngày không đúng dạng dd/mm/yyyy")
            n += 1
        roles = it["form"]["roles"]
        dc = [c for c, x in enumerate(roles) if x == "date"]
        if len(dc) == 2:  # Bắt đầu – Hoàn thành
            for r in range(it["header_rows"], len(it["cells"])):
                a, b = (DATE_RE.match(it["cells"][r][c].strip()) for c in dc)
                if a and b and (int(b[3]), int(b[2]), int(b[1])) < (int(a[3]), int(a[2]), int(a[1])):
                    flag(it, r, dc[1], "ngày hoàn thành trước ngày bắt đầu")
                    n += 1
    return n


# ------------------------------------------------------------------ bộ nhớ sửa tay (R58)
def _ocr_mem(mem: dict | None) -> dict:
    return ((mem or {}).get("tpl", {}).get(MEM_ID) or {}).get("fix", {})


def _line_text(it: dict) -> str:
    return " | ".join(t for _, t in it["segments"])


def _apply_words(s: str, words: dict) -> str:
    for w, r in words.items():
        if w == r:
            continue  # mục đã bị "quên"
        s = re.sub(r"(?<!\w)" + re.escape(w) + r"(?!\w)", r.replace("\\", "\\\\"), s)
    return s


def apply_memory(results: list[dict], mem: dict | None) -> int:
    """Áp các chỗ người dùng đã sửa ở lần trước (chỉ trang OCR). Trả số chỗ đã áp."""
    m = _ocr_mem(mem)
    cell, line, words = m.get("cell", {}), m.get("line", {}), m.get("word", {})
    if not (cell or line or words):
        return 0
    n = 0
    for res in results:
        if res.get("method") != "ocr":
            continue
        for it in res["items"]:
            if it["type"] == "text":
                cur = _line_text(it)
                new = line.get(cur, cur)
                new = _apply_words(new, words)
                if new != cur:
                    parts = new.split(" | ")
                    if len(parts) == len(it["segments"]):
                        it["segments"] = [(x, p) for (x, _), p in zip(it["segments"], parts)]
                    else:
                        it["segments"] = [(it["segments"][0][0], new)]
                    n += 1
            elif it["type"] == "table" and not it.get("tpl"):
                for r, row in enumerate(it["cells"]):
                    for c, v in enumerate(row):
                        if not v.strip():
                            continue
                        new = cell.get(v.strip(), v)
                        new = _apply_words(new, words)
                        if new != v:
                            row[c] = new
                            n += 1
    return n


def snapshot(results: list[dict]) -> None:
    """Ghi lại bản máy làm ra để so khi người dùng bấm Ghi nhớ."""
    for res in results:
        if res.get("method") != "ocr":
            continue
        for it in res["items"]:
            if it["type"] == "text":
                it["_mach"] = _line_text(it)
            elif it["type"] == "table" and not it.get("tpl"):
                it["_mach"] = [list(r) for r in it["cells"]]


_NUMONLY = re.compile(r"^[\d\s.,/\-]*$")


def _word_pairs(a: str, b: str) -> list[tuple[str, str]]:
    """Cụm ngắn (1–3 từ) bị sửa trong một dòng/ô. Chỉ lấy lỗi kiểu OCR: chữ nền gần giống (đổi dấu, nhầm ký tự)."""
    ta, tb = a.split(), b.split()
    out = []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, ta, tb).get_opcodes():
        if op != "replace" or not (1 <= i2 - i1 <= 3 and 1 <= j2 - j1 <= 3):
            continue
        w, r = " ".join(ta[i1:i2]), " ".join(tb[j1:j2])
        if len(w) < 3 or _NUMONLY.match(w) or _NUMONLY.match(r) or not re.search(r"[^\W\d_]", w):
            continue
        if _ratio(w, r) >= 0.5:
            out.append((w, r))
    return out


def learn_items(results: list[dict]) -> list[dict]:
    """So bản người dùng đã duyệt với bản máy làm ra (`_mach`): trả các mục ghi vào pdf_tool_memory (template _ocr).
    Không học ô chỉ có số (số lượng, ngày thay đổi theo từng phiếu)."""
    out: dict[tuple, dict] = {}

    def add(kind, w, r):
        if len(w) < 199 and len(r) < 199:  # bảng pdf_tool_memory giới hạn 200 ký tự mỗi ô (quá dài thì cả lô bị từ chối)
            out[(kind, w)] = {"template_id": MEM_ID, "kind": kind, "wrong": w, "right": r}

    for res in results:
        for it in res["items"]:
            if "_mach" not in it:
                continue
            if it["type"] == "text":
                old, new = it["_mach"], _line_text(it)
                pairs = [(old, new)] if old != new and old.strip() and new.strip() else []
                for o, nw in pairs:
                    add("line", o, nw)
            else:
                pairs = []
                for r, row in enumerate(it["cells"]):
                    for c, nw in enumerate(row):
                        if r >= len(it["_mach"]) or c >= len(it["_mach"][r]):
                            continue
                        o = it["_mach"][r][c]
                        if o.strip() != nw.strip() and o.strip() and nw.strip() and not (_NUMONLY.match(o) and _NUMONLY.match(nw)):
                            add("cell", o.strip(), nw.strip())
                            pairs.append((o, nw))
            for o, nw in pairs:
                for w, r in _word_pairs(o, nw):
                    add("word", w, r)
    return list(out.values())


def memory_entries(mem: dict | None) -> list[tuple[str, str, str]]:
    """Danh sách (loại, máy đọc, người sửa) đang có hiệu lực, để hiện cho người dùng xem/quên."""
    m = _ocr_mem(mem)
    return [(k, w, r) for k in ("word", "cell", "line") for w, r in m.get(k, {}).items() if w != r]


def forget_items(entries: list[tuple[str, str, str]]) -> list[dict]:
    """Quên một mục = ghi đè 'người sửa' bằng chính chữ máy đọc (bảng không cho xóa từ app)."""
    return [{"template_id": MEM_ID, "kind": k, "wrong": w, "right": w} for k, w, _ in entries]


# ------------------------------------------------------------------ gọi chung
def postprocess(results: list[dict], mem: dict | None = None) -> dict:
    """Chạy các bước 1–4 (xem đầu tệp). Trả thống kê để báo người dùng và ghi nhật ký."""
    tables = detect_forms(results)
    fixed = normalize_forms(tables)
    learned = apply_memory(results, mem)
    snapshot(results)
    n_tot = check_totals(results)
    n_set = check_sets(results)
    n_date = check_dates(tables)
    for res in results:
        for it in res["items"]:
            it.pop("_crop", None)
    forms = sorted({it["form"]["name"] for it in tables})
    return {"forms": forms, "form_tables": len(tables), "form_fixed": fixed, "learned": learned,
            "total_flags": n_tot, "set_flags": n_set, "date_flags": n_date}
