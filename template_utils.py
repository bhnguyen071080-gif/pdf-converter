"""Biểu mẫu cố định + suy luận + ghi nhớ (R34–R38).

Biểu mẫu hằng tháng (vd. "Kế hoạch sửa chữa, bảo dưỡng") giống nhau mọi tháng, nên:
  1. Nhận biết mẫu bằng vị trí 26 cột (và/hoặc chữ tiêu đề) -> tiêu đề, gộp ô lấy từ mẫu, không đọc lại.
  2. Mỗi cột có KIỂU (stt / tên / giờ-km / số đếm) -> đọc bằng bộ ký tự phù hợp (cột số chỉ cho phép 0-9).
  3. Tên phương tiện đối chiếu với danh sách đã biết (mẫu gốc + những gì người dùng đã sửa) theo thứ tự dòng.
  4. Suy luận kiểm tra chéo: dòng "Cộng" phải bằng tổng các dòng phương tiện; giờ hoạt động không nhỏ hơn tháng trước;
     mỗi dòng chỉ một cấp BD. Chỗ nào vô lý -> hỏi lại kèm ảnh ô gốc.
  5. Ghi nhớ: bản người dùng đã sửa được lưu (file cục bộ + bảng Supabase `pdf_tool_memory`), lần sau tự áp dụng.
Mọi thứ miễn phí; không có mạng/Supabase thì vẫn chạy với bộ nhớ cục bộ.
"""
from __future__ import annotations

import difflib
import hashlib
import json
import os
import re
import tempfile
import threading
import unicodedata
import urllib.parse
import urllib.request
from pathlib import Path

TEMPLATE_DIR = Path(__file__).parent / "templates"
MEM_TABLE = "pdf_tool_memory"
_LOCK = threading.Lock()


# ------------------------------------------------------------------ chuẩn hóa chuỗi
def _unaccent(s: str) -> str:
    s = unicodedata.normalize("NFD", s.replace("đ", "d").replace("Đ", "D"))
    return "".join(ch for ch in s if unicodedata.category(ch) != "Mn")


# ký tự OCR hay nhầm giữa chữ và số: gộp về cùng một dạng khi so sánh
_CONF = str.maketrans({"l": "1", "I": "1", "|": "1", "]": "1", "[": "1", "!": "1", "O": "0", "o": "0", "Q": "0",
                       "S": "5", "Z": "2", "B": "8", ",": "."})


def skel(s: str) -> str:
    """Dạng so sánh: bỏ dấu, chữ hoa, bỏ khoảng trắng/ký tự lạ, gộp ký tự dễ nhầm (l/I/| -> 1, O -> 0...)."""
    s = _unaccent(s or "").translate(_CONF).upper()
    return re.sub(r"[^A-Z0-9.\-]", "", s)


def sim(a: str, b: str) -> float:
    a, b = skel(a), skel(b)
    if not a and not b:
        return 1.0
    if not a or not b:
        return 0.0
    return difflib.SequenceMatcher(None, a, b).ratio()


# ------------------------------------------------------------------ nạp mẫu
_TPL_CACHE: list[dict] | None = None


def load_templates() -> list[dict]:
    global _TPL_CACHE
    if _TPL_CACHE is None:
        raw = []
        for p in sorted(TEMPLATE_DIR.glob("*.json")):
            try:
                raw.append(json.loads(p.read_text(encoding="utf-8")))
            except Exception:  # noqa: BLE001 - mẫu hỏng không được làm sập ứng dụng
                continue
        out = [t for t in raw if not t.get("base")]
        for v in (t for t in raw if t.get("base")):
            # Biến thể = bản biểu mẫu tương đương (tên cột/hãng vật tư khác, bề rộng cột khác): dùng chung
            # danh sách phương tiện và bộ nhớ (cùng id) với mẫu gốc, chỉ khác tiêu đề và lưới cột.
            base = next((b for b in out if b["id"] == v["base"]), None)
            if not base:
                continue
            t = json.loads(json.dumps(base))
            for k in ("name", "col_frac", "variant", "note"):
                if k in v:
                    t[k] = v[k]
            for r, cols in (v.get("header_over") or {}).items():
                for c, txt in cols.items():
                    t["header"][int(r)][int(c)] = txt
            out.append(t)
        _TPL_CACHE = out
    return _TPL_CACHE


def col_kind(c: int) -> str:
    """Kiểu cột của mẫu bảo dưỡng: 0 stt, 1 tên, 2 giờ/km, còn lại số đếm."""
    return "stt" if c == 0 else "name" if c == 1 else "hours" if c == 2 else "count"


def match_grid(xs: list[int], n_rows: int = 0) -> dict | None:
    """Mẫu khớp với vị trí các đường kẻ dọc (tỉ lệ theo bề rộng bảng, lệch tối đa 0,6% bề rộng)."""
    if len(xs) < 3:
        return None
    w = xs[-1] - xs[0]
    fr = [(x - xs[0]) / w for x in xs]
    for t in load_templates():
        cf = t.get("col_frac")
        if cf and len(cf) == len(fr) and max(abs(a - b) for a, b in zip(fr, cf)) < 0.006:
            return t
    return None


def _plain(s: str) -> str:
    """Bỏ dấu, viết hoa, chỉ giữ chữ-số (không đổi O→0, I→1 như skel; dùng để so từ khóa tiêu đề)."""
    s = unicodedata.normalize("NFD", (s or "").replace("đ", "d").replace("Đ", "D"))
    return re.sub(r"[^A-Z0-9]", "", "".join(ch for ch in s if unicodedata.category(ch) != "Mn").upper())


def match_cells(cells: list[list[str]]) -> dict | None:
    """Mẫu khớp theo chữ tiêu đề (dùng cho PDF có lớp chữ, không có tọa độ đường kẻ)."""
    best, best_sc = None, -1
    for t in load_templates():
        if not cells or len(cells[0]) != t["ncols"]:
            continue
        head = " ".join(" ".join(r) for r in cells[:3])
        keys = ["PHUONGTIEN", "GIOHOATDONG", "CAPBD", "DAUMAY", "XANG", "DIESEL", "THUYLUC", "PHANH", "NHIENLIEU", "GIELAU"]
        h = _plain(head)
        if sum(1 for k in keys if k in h) >= 5:
            # nhiều biến thể cùng khớp: chọn bản có nhiều ô tiêu đề trùng chữ nhất (EPL0 hay V220 0, Giờ máy hay Số km…)
            sc = sum(1 for row in t["header"] for c in row if c and _plain(c) in h)
            if sc > best_sc:
                best, best_sc = t, sc
    return best


# ------------------------------------------------------------------ chuẩn hóa từng loại ô
HOURS_RE = re.compile(r"^\d{1,3}(\.\d{3})*\s*/\s*\d{1,4}$")


def norm_count(s: str) -> str:
    """Ô số đếm: chỉ giữ chữ số (l/I/]/| -> 1, O -> 0)."""
    s = (s or "").strip().translate(_CONF)
    return re.sub(r"\D", "", s)


def norm_stt(s: str) -> str:
    s = (s or "").strip().translate(_CONF)
    s = re.sub(r"[^0-9.]", "", s).strip(".")
    return re.sub(r"\.{2,}", ".", s)


def norm_hours(s: str) -> tuple[str, bool]:
    """'35.3:0/ 324' -> chuẩn 'g.ggg / n'. Trả (chuỗi, chắc chắn?). Không chắc: trả nguyên văn đã dọn ký tự lạ."""
    raw = (s or "").strip()
    t = raw.translate(_CONF)
    t = re.sub(r"[^0-9./]", "", t)
    t = re.sub(r"/{2,}", "/", t).strip("/.")
    if "/" not in t:
        return (t if t else ""), False
    left, right = t.split("/", 1)
    right = re.sub(r"\D", "", right)
    ok_dots = all(len(p) == 3 for p in left.split(".")[1:]) and not left.startswith(".")
    ld = re.sub(r"\D", "", left)
    if not ld or not right:
        return t, False
    if "." not in left and len(ld) > 3:  # '17054' -> '17.054' (máy hay làm rơi dấu chấm)
        grp = []
        while ld:
            grp.insert(0, ld[-3:])
            ld = ld[:-3]
        left, ok_dots = ".".join(grp), True
    out = f"{left} / {right}"
    return out, bool(HOURS_RE.match(out)) and ok_dots


def first_num(h: str) -> int | None:
    m = re.match(r"^\s*(\d{1,3}(?:\.\d{3})*)", h or "")
    return int(m.group(1).replace(".", "")) if m else None


# ------------------------------------------------------------------ bộ nhớ (cục bộ + Supabase)
def _mem_path() -> Path:
    d = os.environ.get("PDF_TOOL_MEMORY_DIR")
    base = Path(d) if d else Path.home() / ".pdf_tool"
    try:
        base.mkdir(parents=True, exist_ok=True)
        (base / ".w").write_text("1")
    except Exception:  # noqa: BLE001 - thư mục chỉ-đọc: dùng thư mục tạm
        base = Path(tempfile.gettempdir()) / "pdf_tool"
        base.mkdir(parents=True, exist_ok=True)
    return base / "memory.json"


def _empty_mem() -> dict:
    return {"version": "0", "tpl": {}}


def _tpl_mem(mem: dict, tid: str) -> dict:
    return mem.setdefault("tpl", {}).setdefault(tid, {"fix": {}, "rows": {}, "hours": {}})


def _version(mem: dict) -> str:
    return hashlib.md5(json.dumps(mem.get("tpl", {}), sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:10]


def _http(url, key, path, method="GET", body=None, extra=None):
    req = urllib.request.Request(
        f"{url.rstrip('/')}/rest/v1/{path}", method=method,
        data=json.dumps(body).encode("utf-8") if body is not None else None,
        headers={"apikey": key, "Authorization": f"Bearer {key}", "Content-Type": "application/json", **(extra or {})})
    with urllib.request.urlopen(req, timeout=10) as r:
        raw = r.read()
        return json.loads(raw) if raw else None


def _apply_rows(mem: dict, rows: list[dict]) -> None:
    for r in rows:
        tm = _tpl_mem(mem, r["template_id"])
        k, w, v = r["kind"], r["wrong"], r["right"]
        if k == "row":
            tm["rows"][w] = v
        elif k == "hours":
            tm["hours"][w] = v
        else:
            tm["fix"].setdefault(k, {})[w] = v


def load_memory(url: str | None = None, key: str | None = None) -> dict:
    """Bộ nhớ hiện có: file cục bộ + (nếu cấu hình) bảng Supabase. Lỗi mạng -> chỉ dùng cục bộ."""
    with _LOCK:
        try:
            mem = json.loads(_mem_path().read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            mem = _empty_mem()
        if url and key:
            try:
                rows = _http(url, key, f"{MEM_TABLE}?select=template_id,kind,wrong,right&limit=5000")
                _apply_rows(mem, rows or [])
                _save_local(mem)
            except Exception:  # noqa: BLE001
                pass
        mem["version"] = _version(mem)
        return mem


def _save_local(mem: dict) -> None:
    try:
        _mem_path().write_text(json.dumps(mem, ensure_ascii=False), encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass


def save_learned(items: list[dict], url: str | None = None, key: str | None = None) -> tuple[int, str]:
    """items: [{template_id, kind, wrong, right}]. Lưu cục bộ rồi đẩy lên Supabase. Trả (số mục, thông báo)."""
    if not items:
        return 0, "Không có gì mới để ghi nhớ"
    with _LOCK:
        try:
            mem = json.loads(_mem_path().read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            mem = _empty_mem()
        _apply_rows(mem, items)
        _save_local(mem)
    msg = "đã lưu trên máy này"
    if url and key:
        try:
            _http(url, key, f"{MEM_TABLE}?on_conflict=template_id,kind,wrong", "POST", items,
                  {"Prefer": "resolution=merge-duplicates,return=minimal"})
            msg = "đã lưu trên Supabase (dùng được ở mọi máy)"
        except Exception as e:  # noqa: BLE001
            msg = f"đã lưu trên máy này; chưa lưu được lên Supabase ({str(e)[:60]})"
    return len(items), msg


# ------------------------------------------------------------------ dòng đã biết (mẫu gốc + bộ nhớ)
def known_rows(tpl: dict, mem: dict | None) -> list[dict]:
    rows = {r["name"]: dict(r) for r in tpl["rows"]}
    if mem:
        for name, v in _tpl_mem(mem, tpl["id"])["rows"].items():
            stt, _, grp = v.partition("|")
            rows[name] = {"stt": stt, "name": name, "group": grp or (stt.split(".")[0] if stt else "")}

    def key(r):
        g = int(r["group"]) if str(r["group"]).isdigit() else 99
        try:
            i = float(r["stt"].split(".")[1]) if "." in r["stt"] else 0.0
        except (ValueError, IndexError):
            i = 0.0
        return (g, i)

    return sorted(rows.values(), key=key)


# ------------------------------------------------------------------ phân loại dòng + sửa theo mẫu
def classify_row(cells: list[str], groups: list[dict], first_cs: int = 1, names: list[str] | None = None,
                 prev: str = "") -> str:
    """blank | group | total | grand | item.
    Dựa vào chữ (gần 'Cộng' / 'Tổng cộng' / tên nhóm hơn hay gần tên phương tiện đã biết hơn) và thứ tự dòng
    (sau dòng Cộng là dòng nhóm); chữ máy đọc sai vài ký tự vẫn nhận ra."""
    if not any(c.strip() for c in cells):
        return "blank"
    name = (cells[1] or "").strip() or (cells[0] or "").strip()
    sk = skel(" ".join(cells[:3]))
    s0 = norm_stt(cells[0])
    s_total = sim(name, "Cộng")
    if re.search(r"T[O0]NG.?C[O0]NG", sk) or (sim(name, "Tổng cộng") >= 0.62 and sim(name, "Tổng cộng") > s_total + 0.15):
        return "grand"
    best_item = max((sim(name, n) for n in (names or [])), default=0.0)
    best_group = max(sim(name, g["name"]) for g in groups)
    if "." not in s0 and s_total >= 0.4 and s_total >= best_item - 0.05:
        return "total"
    if re.fullmatch(r"\d{1,2}", s0) and first_cs == 1:
        if not name or (best_group >= 0.4 and best_group >= best_item) or (prev == "total" and best_item < 0.75):
            return "group"
    if not s0 and prev == "total" and best_group >= 0.4 and best_group > best_item:
        return "group"
    return "item"


def _score(stt: str, name: str, k: dict) -> float:
    s_stt = 1.0 if (not stt and not k["stt"]) else (0.25 if (not stt or not k["stt"]) else sim(stt, k["stt"]))
    if not name.strip():
        return 0.5 * s_stt
    s_name = sim(name, k["name"])
    return 0.35 * s_stt + 0.65 * s_name


def match_rows(rows: list[tuple[int, str, str]], known: list[dict]) -> dict[int, tuple[dict, float]]:
    """rows: [(chỉ số dòng, stt máy đọc, tên máy đọc)] theo thứ tự trang -> {chỉ số dòng: (dòng mẫu, điểm)}.
    Theo thứ tự: tìm trong cửa sổ 6 dòng tiếp theo trước; không có mới tìm toàn danh sách với ngưỡng cao hơn."""
    out: dict[int, tuple[dict, float]] = {}
    ptr = -1
    used: set[int] = set()
    for ri, stt, name in rows:
        best, bi = 0.0, -1
        for i in range(max(0, ptr + 1), min(len(known), ptr + 7)):
            s = _score(stt, name, known[i])
            if s > best:
                best, bi = s, i
        if best < 0.78:  # trong cửa sổ chưa khớp tốt: xem cả danh sách, chỉ nhận khi khớp rất rõ và tốt hơn hẳn
            for i, k in enumerate(known):
                if i in used:
                    continue
                s = _score(stt, name, k)
                if s > best + 0.08 and s >= 0.85:
                    best, bi = s, i
        if bi >= 0 and best >= 0.6 and bi not in used:
            out[ri] = (known[bi], best)
            used.add(bi)
            ptr = bi
    return out


def known_seq(tpl: dict, mem: dict | None) -> list[dict]:
    """Trình tự dòng đầy đủ của biểu mẫu: dòng nhóm, các phương tiện, dòng Cộng của từng nhóm, rồi Tổng cộng."""
    items = known_rows(tpl, mem)
    seq: list[dict] = []
    for g in tpl["groups"]:
        seq.append({"kind": "group", "stt": g["stt"], "name": g["name"]})
        seq += [{"kind": "item", "stt": k["stt"], "name": k["name"], "group": k["group"]} for k in items if str(k["group"]) == g["stt"]]
        seq.append({"kind": "total", "stt": "", "name": "Cộng"})
    seq.append({"kind": "grand", "stt": "", "name": "Tổng cộng"})
    return seq


def _pair_score(stt: str, name: str, extra: str, e: dict) -> float:
    nm = max(sim(name, e["name"]), sim((name + " " + extra).strip(), e["name"]) if extra and "/" not in extra else 0.0)
    if e["kind"] == "item":
        s_stt = 1.0 if (not stt and not e["stt"]) else (0.25 if (not stt or not e["stt"]) else sim(stt, e["stt"]))
        return 0.35 * s_stt + 0.65 * nm if name.strip() else 0.5 * s_stt
    if e["kind"] == "group":
        s_stt = 1.0 if stt == e["stt"] else (0.5 if re.fullmatch(r"\d{1,2}", stt or "") else 0.0)
        return 0.4 * s_stt + 0.6 * nm if name.strip() else 0.4 * s_stt
    # total / grand: dòng không có Stt dạng x.y
    if "." in (stt or ""):
        return 0.0
    return nm if name.strip() else 0.3


def align_rows(tpl: dict, cells: list[list[str]], mem: dict | None = None, first: int = 2):
    """Gióng các dòng đã đọc với trình tự dòng của mẫu (quy hoạch động, bắt đầu/kết thúc tự do trong mẫu vì mỗi trang chỉ
    chứa một đoạn). Trả (kinds, matches): kinds[r] ∈ blank|group|total|grand|item; matches[r] = (dòng mẫu, điểm) hoặc thiếu."""
    seq = known_seq(tpl, mem)
    rows = list(range(first, len(cells)))
    kinds = [""] * len(cells)
    live = [r for r in rows if any(c.strip() for c in cells[r])]
    for r in rows:
        kinds[r] = "item" if r in live else "blank"
    n, m = len(live), len(seq)
    TH, SKIP_S, SKIP_R = 0.45, -0.2, -0.35
    sc = [[_pair_score(norm_stt(cells[r][0]), cells[r][1].strip(), cells[r][2].strip(), e) for e in seq] for r in live]
    NEG = -1e9
    dp = [[NEG] * (m + 1) for _ in range(n + 1)]
    bk = [[None] * (m + 1) for _ in range(n + 1)]
    for j in range(m + 1):
        dp[0][j] = 0.0  # được bỏ qua phần đầu của mẫu
    for i in range(1, n + 1):
        for j in range(0, m + 1):
            best, how = dp[i - 1][j] + SKIP_R, "r"  # dòng đọc thừa (không có trong mẫu)
            if j > 0:
                v = dp[i][j - 1] + SKIP_S  # dòng mẫu không thấy trên trang
                if v > best:
                    best, how = v, "s"
                if sc[i - 1][j - 1] >= TH:
                    v = dp[i - 1][j - 1] + (sc[i - 1][j - 1] - TH) * 2 + 0.2
                    if v > best:
                        best, how = v, "m"
            dp[i][j], bk[i][j] = best, how
    j = max(range(m + 1), key=lambda jj: dp[n][jj])  # kết thúc tự do
    i, matches = n, {}
    while i > 0:
        how = bk[i][j]
        if how == "m":
            matches[live[i - 1]] = (seq[j - 1], sc[i - 1][j - 1])
            kinds[live[i - 1]] = seq[j - 1]["kind"]
            i, j = i - 1, j - 1
        elif how == "s":
            j -= 1
        else:
            i -= 1
    # suy luận theo vị trí: dòng không khớp chữ nhưng nằm giữa hai dòng đã định vị, mà số dòng giữa hai điểm đúng bằng
    # số dòng mẫu còn thiếu -> dòng đó chính là dòng mẫu ở vị trí ấy (vd. dòng Cộng bị OCR thành chữ rác)
    idx = {id(e): k for k, e in enumerate(seq)}
    ms = sorted(matches)
    for a, b in zip(ms, ms[1:]):
        i1, i2 = idx[id(matches[a][0])], idx[id(matches[b][0])]
        if b - a > 1 and i2 - i1 == b - a:
            for r in range(a + 1, b):
                if r in live and r not in matches:
                    e = seq[i1 + (r - a)]
                    matches[r] = (e, 0.5)
                    kinds[r] = e["kind"]
    # đầu/cuối trang: dòng chữ rác đứng ngay trước dòng đầu tiên/sau dòng cuối cùng đã khớp, mà mẫu ở vị trí đó là dòng
    # không phải phương tiện (nhãn nhóm, Cộng) -> gán theo vị trí
    if ms:
        for step, edge in ((-1, ms[0]), (1, ms[-1])):
            k0 = idx[id(matches[edge][0])]
            r = edge + step
            while first <= r < len(cells):
                k = k0 + (r - edge)
                if not (0 <= k < len(seq)):
                    break
                if r in live and r not in matches and seq[k]["kind"] != "item":
                    matches[r] = (seq[k], 0.5)
                    kinds[r] = seq[k]["kind"]
                r += step
    return kinds, matches


def clean_spans(spans: list, nr: int, nc: int) -> list:
    """Ô gộp không được chồng nhau (lưới scan lệch có thể sinh vùng hình chữ L): giữ ô gộp trước, ô sau thành ô đơn."""
    covered, out = set(), []
    for r, c, rs, cs in sorted(tuple(x) for x in spans):
        cells = {(rr, cc) for rr in range(r, min(nr, r + rs)) for cc in range(c, min(nc, c + cs))}
        if cells & covered:
            if (r, c) not in covered:
                out.append((r, c, 1, 1))
                covered.add((r, c))
            continue
        out.append((r, c, rs, cs))
        covered |= cells
    return out


def refine(tpl: dict, it: dict, mem: dict | None = None) -> dict:
    """Sửa bảng `it` (đã OCR/trích) theo mẫu. Ghi: it['tpl'], it['kinds'], it['review'] (thêm ô nghi ngờ).
    Trả báo cáo {'fixed': n, 'flagged': n}."""
    cells = it["cells"]
    nr = len(cells)
    tm = _tpl_mem(mem, tpl["id"]) if mem else {"fix": {}, "rows": {}, "hours": {}}
    fixed, flags = 0, []
    pngs = it.get("_png", {})
    conf = it.get("conf", {})
    spans = it.get("spans", [])
    first_cs = {}
    for r0, c0, rs, cs in spans:
        if c0 == 0:
            first_cs[r0] = cs

    def flag(r, c, why, txt=None):
        flags.append({"r": r, "c": c, "why": why, "text": cells[r][c] if txt is None else txt, "png": pngs.get((r, c)),
                      "conf": int(conf.get((r, c), 70))})

    def setc(r, c, v):
        nonlocal fixed
        if cells[r][c] != v:
            cells[r][c] = v
            fixed += 1

    # 1) tiêu đề chuẩn
    hdr = tpl["header"]
    for hr in range(min(2, nr)):
        for c in range(tpl["ncols"]):
            cells[hr][c] = hdr[hr][c]
    it["header_rows"] = 2
    it["spans"] = clean_spans([tuple(s) for s in tpl["header_spans"]] + [s for s in spans if s[0] >= 2], nr, tpl["ncols"])
    spans = it["spans"]
    it["raw"] = [row[:] for row in cells]  # chữ máy đọc gốc (để học lại từ chỗ người dùng sửa)

    # 2) gióng với trình tự dòng của mẫu: biết dòng nào là nhóm / phương tiện / Cộng / Tổng cộng
    groups = tpl["groups"]
    kinds, matches = align_rows(tpl, cells, mem)
    kinds[0:2] = ["header", "header"][:nr]
    n_x = sum(bool(re.fullmatch(r"\d{1,2}\.\d{1,2}", norm_stt(cells[r][0]))) for r in range(2, nr))
    part = 1 if (n_x >= 2 or sum(1 for r in matches if kinds[r] == "item") >= 3) else 2  # phần 1: kế hoạch BD; phần 2: bảng vật tư (Stt nguyên)
    if part == 2:
        it["tpl"] = {"id": tpl["id"], "name": tpl["name"], "fixed": 0, "matched": 0, "items": 0, "part": 2}
        it["kinds"] = ["header"] * min(2, nr) + [""] * max(0, nr - 2)
        it["orig"] = [row[:] for row in cells]
        return {"fixed": 0, "flagged": 0}
    # 3) ghi đè theo bộ nhớ (chữ máy đọc -> chữ đúng đã được người dùng xác nhận)
    for r in range(2, nr):
        for c in range(min(3, tpl["ncols"])):
            fix = tm["fix"].get(col_kind(c), {}).get(cells[r][c])
            if fix is not None and cells[r][c]:
                setc(r, c, fix)
    if any(tm["fix"].get(k) for k in ("stt", "name")):
        kinds, matches = align_rows(tpl, cells, mem)
        kinds[0:2] = ["header", "header"][:nr]
    # 4+5) thay chữ theo dòng mẫu đã gióng; điểm thấp thì hỏi lại
    item_rows = [r for r in range(2, nr) if kinds[r] == "item"]
    seq_idx = {(e["kind"], e["stt"], e["name"]): i for i, e in enumerate(known_seq(tpl, mem))}

    anch_skip = {r for r, m0 in matches.items() if m0[1] == 0.5}  # dòng suy ra theo vị trí không dùng làm mốc

    def sidx(r):
        m0 = matches.get(r)
        return seq_idx.get((m0[0]["kind"], m0[0]["stt"], m0[0]["name"])) if m0 else None

    def anchored(r):
        """Dòng đã được định vị bởi dòng đã khớp gần nhất (đúng thứ tự và đúng khoảng cách trong danh sách mẫu,
        kể cả khi giữa hai dòng có dòng trống) thì danh tính chắc chắn, không cần hỏi lại."""
        i = sidx(r)
        if i is None:
            return False
        for d in (-1, 1):
            q = r + d
            while 2 <= q < nr and q not in matches:
                q += d
            j = sidx(q) if 2 <= q < nr else None
            if j is not None and (i - j) == (r - q) and q not in anch_skip:
                return True
        return False

    for r in range(2, nr):
        if r not in matches:
            if kinds[r] == "item" and (cells[r][0].strip() or cells[r][1].strip()):
                flag(r, 1, "không có trong danh sách mẫu (phương tiện mới hoặc đọc sai)")
            continue
        e, sc = matches[r]
        if e["kind"] == "item":
            if cells[r][0] != e["stt"] or cells[r][1] != e["name"]:
                if sc < 0.78 and not anchored(r):
                    flag(r, 1, f"khớp '{e['name']}' (điểm {sc:.0%}), máy đọc '{cells[r][1]}'")
                setc(r, 0, e["stt"])
                setc(r, 1, e["name"])
                if cells[r][2].strip() and "/" not in cells[r][2] and e["group"] and int(e["group"]) >= 7:
                    setc(r, 2, "")  # phần tên bị cắt sang ô giờ/km (nhóm không có giờ/km)
        elif e["kind"] == "group":
            setc(r, 0, e["stt"])
            setc(r, 1, e["name"])
            for c in range(2, 6):
                setc(r, c, "")
        else:
            setc(r, 0, "")
            setc(r, 1, e["name"])
    m = {r: matches[r] for r in item_rows if r in matches}
    # 6) giờ/km: chuẩn định dạng, so với tháng trước
    for r in range(2, nr):
        if kinds[r] != "item":
            continue
        h = cells[r][2]
        if h.strip():
            fix = tm["fix"].get("hours", {}).get(h)
            if fix is not None:
                setc(r, 2, fix)
                h = fix
            v, ok = norm_hours(h)
            setc(r, 2, v)
            if not ok:
                flag(r, 2, "giờ/số km sai định dạng (cần 'xx.xxx / n')")
            else:
                prev = tm["hours"].get(cells[r][1])
                a, b = first_num(v), first_num(prev or "")
                if a is not None and b is not None and a < b:
                    flag(r, 2, f"giờ hoạt động nhỏ hơn tháng trước ({prev})")
        for c in range(2, tpl["ncols"]):  # đọc chưa chắc (độ tin cậy thấp) -> hỏi lại
            if cells[r][c].strip() and conf.get((r, c), 100) < 70:
                flag(r, c, "máy đọc chưa chắc chắn")
        # 7) số đếm: chỉ chữ số
        for c in range(3, tpl["ncols"]):
            v = cells[r][c]
            if v.strip():
                nv = norm_count(v)
                setc(r, c, nv)
                if not nv:
                    flag(r, c, "ô có nét nhưng không đọc ra số", v)
        # 8) mỗi dòng chỉ có tối đa một cấp BD (theo giờ / theo tháng / II)
        lv = [c for c in (3, 4, 5) if cells[r][c].strip()]
        if len(lv) > 1:
            for c in lv:
                flag(r, c, "một dòng chỉ có một cấp BD (theo giờ / theo tháng / II)")
    # 9) hợp nhất cờ: mỗi ô một lý do
    seen, out = set(), []
    for f in flags:
        if (f["r"], f["c"]) not in seen:
            seen.add((f["r"], f["c"]))
            out.append(f)
    it["tpl"] = {"id": tpl["id"], "name": tpl["name"], "fixed": fixed, "matched": len(m), "items": len(item_rows), "part": 1, "ngroups": len(tpl["groups"])}
    it["kinds"] = kinds
    it["review"] = [v for v in it.get("review", []) if (v["r"], v["c"]) not in seen and v["r"] >= 2] + out
    it["orig"] = [row[:] for row in cells]
    return {"fixed": fixed, "flagged": len(out)}


# ------------------------------------------------------------------ suy luận: Cộng = tổng các dòng, Tổng cộng = tổng các Cộng
_NHAM = {frozenset(p) for p in ("17", "38", "56", "59", "68", "08", "06", "09", "27", "49", "89", "35", "14", "23", "58", "13", "47")}  # cặp chữ số hay đọc nhầm


def _plaus(old: str, new: str) -> float:
    """Độ hợp lý (0..1) của việc máy đọc nhầm `new` thành `old` (chữ số hay nhầm, thiếu/dư nét)."""
    if old == new:
        return 0.0
    if not old or not new:
        return 0.6  # thiếu hoặc dư một nét/chữ số
    if len(old) == len(new):
        d = [(x, y) for x, y in zip(old, new) if x != y]
        return (0.9 if all(frozenset(t) in _NHAM for t in d) else 0.3) / len(d)  # càng nhiều chữ số lệch càng ít khả dĩ
    return 0.5 if abs(len(old) - len(new)) == 1 and (old in new or new in old) else 0.15


def crosscheck(results: list[dict]) -> dict:
    """Suy luận bằng ràng buộc cộng, hai chiều (Cộng = Σ dòng nhóm; Tổng cộng = Σ Cộng; cột 3+4 gộp chung):
    - tổng khớp: các số liên quan được xác nhận (bỏ cờ 'máy đọc chưa chắc');
    - lệch: dùng Tổng cộng làm chứng độc lập để xác định nên nghi ô Cộng hay ô một dòng, và đưa gợi ý số cụ thể;
    - không đủ căn cứ: hỏi lại, nêu các khả năng. Không tự sửa số nào. Trả {'confirmed': số ô, 'suggested': n, 'asked': n}."""
    groups: list[dict] = []
    acc: list[tuple[dict, int]] = []
    grand = None
    for res in results:
        for it in res["items"]:
            if it.get("type") != "table" or not it.get("tpl") or it["tpl"].get("part") != 1:
                continue
            for r, k in enumerate(it["kinds"]):
                if k == "item":
                    acc.append((it, r))
                elif k == "group":
                    acc = []
                elif k == "total":
                    groups.append({"items": acc, "tot": (it, r)})
                    acc = []
                elif k == "grand":
                    grand = (it, r)

    def val(it, r, cg):
        s = 0
        for c in cg:
            v = it["cells"][r][c].strip()
            if v and not v.isdigit():
                return None
            s += int(v) if v else 0
        return s

    def vsum(rows, cg):
        xs = [val(it, r, cg) for it, r in rows]
        return None if any(x is None for x in xs) else sum(xs)

    stat = {"confirmed": 0, "suggested": 0, "asked": 0, "inferred": 0}
    ok_cells: set = set()
    # Tổng cộng chỉ làm chứng được khi đã thấy đủ mọi nhóm của biểu mẫu (thiếu nhóm thì tổng các Cộng không đầy đủ)
    full = False
    if grand:
        ng = grand[0]["tpl"].get("ngroups")
        full = ng is not None and ng == len(groups)

    def add(it, r, c, why, suggest=None):
        it.setdefault("review", [])
        rv = {"r": r, "c": c, "conf": int(it.get("conf", {}).get((r, c), 60)), "text": it["cells"][r][c], "why": why,
              "png": it.get("_png", {}).get((r, c))}
        if suggest is not None:
            rv["suggest"] = suggest
        it["review"] = [v for v in it["review"] if not (v["r"] == r and v["c"] == c)] + [rv]
        stat["suggested" if suggest is not None else "asked"] += 1

    def infer_fill(it, r, c, v, why):
        """Ô tổng đọc ra TRỐNG mà các dòng có số: ô tổng bản in chắc chắn bằng tổng -> điền và ghi chú 'máy suy ra' (không hỏi)."""
        it["cells"][r][c] = v
        it.setdefault("inferred", []).append({"r": r, "c": c, "value": v, "why": why})
        stat["inferred"] += 1

    def item_candidates(g, cg, delta):
        """Ô dòng nào đọc sai thì sửa thành đúng để cột khớp (đổi giá trị đúng một ô). Trả [(điểm, it, r, c, giá trị mới)]."""
        out = []
        for it, r in g["items"]:
            for c in cg:
                old = it["cells"][r][c].strip()
                if not old.isdigit():
                    continue
                nv = int(old) + delta
                if nv < 0 or (c in (3, 4, 5) and nv > 1):
                    continue
                nt = str(nv) if nv else ""
                cf = it.get("conf", {}).get((r, c), 80)
                out.append((_plaus(old, nt) * (1.3 - min(cf, 100) / 100), it, r, c, nt))
        return sorted(out, key=lambda t: -t[0])

    COLS = [(3, 4)] + [(c,) for c in range(5, 26)]
    for cg in COLS:
        info = []
        for g in groups:
            it_t, r_t = g["tot"]
            info.append((vsum(g["items"], cg), val(it_t, r_t, cg), g))
        for s_, t_, g in info:
            tx = g["tot"][0]["cells"][g["tot"][1]][cg[0]].strip()
            if t_ is None and s_ is not None and cg == (cg[0],) and tx and not tx.isdigit():
                add(g["tot"][0], g["tot"][1], cg[0], f"ô Cộng đọc ra '{tx}' (không phải số), các dòng của nhóm cộng ra {s_}", str(s_) if s_ else "")
        tots = [t for _, t, _ in info]
        sum_t = None if (not full or any(t is None for t in tots)) else sum(tots)
        gv = val(grand[0], grand[1], cg) if grand and full and any(grand[0]["cells"][grand[1]][c].strip() for c in cg) else None  # ô Tổng cộng trống thì không làm chứng
        grand_ok = gv is not None and sum_t is not None and gv == sum_t
        bad = [i for i, (s_, t_, _) in enumerate(info) if s_ is not None and t_ is not None and s_ != t_]

        def mark_ok(it, r):
            for c in cg:
                ok_cells.add((id(it), r, c))

        for s_, t_, g in info:
            if s_ is not None and s_ == t_:
                for it, r in g["items"]:
                    mark_ok(it, r)
                mark_ok(*g["tot"])
        if grand_ok:
            for _, _, g in info:
                mark_ok(*g["tot"])
            mark_ok(*grand)
        if grand and not bad and gv is not None and sum_t is not None and gv != sum_t:
            if not grand[0]["cells"][grand[1]][cg[0]].strip() and sum_t > 0:
                infer_fill(grand[0], grand[1], cg[0], str(sum_t), f"ô Tổng cộng đọc ra trống; các dòng Cộng cộng ra {sum_t}")
            else:
                add(grand[0], grand[1], cg[0], f"Tổng cộng ghi {gv}, nhưng các dòng Cộng (đều khớp với các dòng nhóm) cộng lại ra {sum_t}: "
                    "nhiều khả năng ô Tổng cộng đọc sai", str(sum_t))
        if not bad:
            continue
        # giả thiết cho từng nhóm lệch: Cộng đọc sai (số đúng = tổng dòng) hay một ô dòng đọc sai (Cộng đúng); Tổng cộng làm chứng
        chosen = None
        if gv is not None and len(bad) <= 6 and all(t is not None for t in tots):
            from itertools import combinations
            hits = []
            for k in range(len(bad) + 1):
                for sub in combinations(bad, k):
                    exp = sum((info[i][0] if i in sub else info[i][1]) for i in range(len(info)))
                    if exp == gv:
                        hits.append(set(sub))
            hits = [h for h in hits if len(h) == min(len(x) for x in hits)] if hits else []  # ít ô sai nhất
            chosen = hits[0] if len(hits) == 1 else None
        for i in bad:
            s_, t_, g = info[i]
            it_t, r_t = g["tot"]
            c0 = cg[0]
            delta = t_ - s_
            if chosen is not None and i in chosen:
                add(it_t, r_t, c0, f"Cộng nhóm ghi {t_} nhưng các dòng cộng ra {s_}, và Tổng cộng ({gv}) chỉ khớp nếu ô Cộng này là {s_}",
                    str(s_) if s_ else "")
                continue
            if chosen is None and not it_t["cells"][r_t][cg[0]].strip() and s_ > 0:
                # ô Cộng đọc ra trống mà các dòng có số: nhiều khả năng ô Cộng bị bỏ sót -> gợi ý tổng các dòng
                infer_fill(it_t, r_t, c0, str(s_), f"ô Cộng đọc ra trống; các dòng của nhóm cộng ra {s_}")
                continue
            if chosen is None:  # không có Tổng cộng làm chứng: chỉ hỏi đúng ô Cộng, nêu cả hai khả năng, không gợi ý bừa
                add(it_t, r_t, c0, f"Cộng nhóm ghi {t_} nhưng các dòng cộng ra {s_}: ô Cộng này hoặc một ô dòng đọc sai "
                    f"(nếu ô Cộng là {s_ or 'trống'} thì khớp)")
                continue
            # Tổng cộng xác nhận ô Cộng đúng -> một ô dòng đọc sai {delta:+d}: nêu tối đa 2 ô khả dĩ nhất
            top = [c for c in item_candidates(g, cg, delta) if c[0] >= 0.45][:2]
            why0 = f"Cộng nhóm ghi {t_} (được Tổng cộng {gv} xác nhận) nhưng các dòng cộng ra {s_}: một ô dòng đọc sai {delta:+d}"
            if not top:
                add(it_t, r_t, c0, why0 + " (không rõ ô nào, xem lại các dòng của nhóm)")
                continue
            clear = len(top) == 1 or top[0][0] >= 1.5 * top[1][0]
            for k, (sc, it2, r2, c2, nt) in enumerate(top):
                add(it2, r2, c2, f"{why0}; nếu ô này là '{nt or 'trống'}' thì khớp", nt if (clear and k == 0) else None)
    # lượt 2: ô Tổng cộng trống, mọi nhóm đã có Cộng khớp các dòng -> tổng các Cộng là số cần điền
    if grand and full:
        for cg in COLS:
            if any(grand[0]["cells"][grand[1]][c].strip() for c in cg):
                continue
            pairs = [(vsum(g["items"], cg), val(*g["tot"], cg)) for g in groups]
            if all(a_ is not None and a_ == b_ for a_, b_ in pairs) and sum(a_ for a_, _ in pairs) > 0:
                tot = sum(a_ for a_, _ in pairs)
                infer_fill(grand[0], grand[1], cg[0], str(tot), f"ô Tổng cộng đọc ra trống; các dòng Cộng cộng ra {tot}")
    # bỏ cờ 'máy đọc chưa chắc' ở ô đã được tổng xác nhận
    for res in results:
        for it in res["items"]:
            if it.get("type") == "table" and it.get("review"):
                keep = []
                for v in it["review"]:
                    if (id(it), v["r"], v["c"]) in ok_cells and v.get("why", "").startswith("máy đọc chưa chắc"):
                        stat["confirmed"] += 1
                        continue
                    keep.append(v)
                it["review"] = keep
    return stat


def drop_scratch(results: list[dict]) -> None:
    """Xóa dữ liệu tạm (ảnh ô, độ tin cậy) sau khi kiểm tra chéo để kết quả nhẹ."""
    for res in results:
        for it in res["items"]:
            if it.get("type") == "table":
                it.pop("_png", None)
                it.pop("conf", None)


def postprocess(results: list[dict], mem: dict | None = None) -> list[str]:
    """Áp mẫu cho các bảng chưa được xử lý ở bước OCR (PDF có lớp chữ), rồi kiểm tra chéo. Trả danh sách mẫu đã dùng."""
    used = []
    for res in results:
        for it in res["items"]:
            if it.get("type") != "table" or it.get("tpl"):
                continue
            t = match_cells(it["cells"])
            if t:
                refine(t, it, mem)
                used.append(t["id"])
    stat = crosscheck(results)
    if results:
        results[0]["reason"] = stat
    drop_scratch(results)
    return used


# ------------------------------------------------------------------ học từ chỗ người dùng sửa
def learn_items(results: list[dict]) -> list[dict]:
    """So bản người dùng đã duyệt (it['cells']) với chữ máy đọc gốc (it['raw']) và bản máy tự sửa (it['orig']):
    - ô stt/tên/giờ-km người dùng sửa: ghi (chữ máy đọc gốc -> chữ đúng); số đếm đổi theo tháng nên không học;
    - danh sách phương tiện + giờ hoạt động của bản đã duyệt: ghi để tháng sau đối chiếu."""
    out: dict[tuple, dict] = {}
    for res in results:
        for it in res["items"]:
            tp = it.get("tpl") if it.get("type") == "table" else None
            if not tp or "raw" not in it:
                continue
            tid, cells, raw, orig, kinds = tp["id"], it["cells"], it["raw"], it["orig"], it["kinds"]
            grp = ""
            for r in range(2, len(cells)):
                k = kinds[r]
                if k == "group":
                    grp = norm_stt(cells[r][0])
                    continue
                if k != "item":
                    continue
                stt, name = cells[r][0].strip(), cells[r][1].strip()
                if name:
                    g = stt.split(".")[0] if "." in stt else grp
                    out[(tid, "row", name)] = {"template_id": tid, "kind": "row", "wrong": name, "right": f"{stt}|{g}"}
                    n = first_num(cells[r][2])
                    if n is not None and HOURS_RE.match(cells[r][2].strip()):
                        out[(tid, "hours", name)] = {"template_id": tid, "kind": "hours", "wrong": name,
                                                      "right": cells[r][2].strip()}
                for c in range(min(3, len(cells[r]), len(orig[r]))):  # chỉ học stt/tên/giờ-km; số đếm đổi theo tháng nên không học
                    new = cells[r][c].strip()
                    if new != orig[r][c].strip() and new and raw[r][c].strip() and raw[r][c].strip() != new:
                        out[(tid, col_kind(c), raw[r][c].strip())] = {"template_id": tid, "kind": col_kind(c),
                                                                       "wrong": raw[r][c].strip(), "right": new}
    return list(out.values())
