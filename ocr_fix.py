"""Sửa lỗi OCR tiếng Việt sau khi đọc (R51): khôi phục dấu theo cụm từ quen thuộc của biên bản, sửa mã phương tiện,
bỏ ký tự rác. Chỉ áp cho chữ đọc từ bản scan (OCR), không đụng PDF có lớp chữ.

Nguyên tắc an toàn: một cụm chỉ được thay khi CHỮ CÁI NỀN (bỏ dấu, đ = d) trùng khớp hoàn toàn với cụm chuẩn, tức là chỉ
sửa dấu, không đổi chữ. Ngoại lệ có chủ đích nằm trong `_WORD_FIX` (sửa cả chữ, mỗi mục đã đối chiếu ảnh gốc).
Bổ sung cụm mới: thêm một dòng vào `PHRASES` (viết thường, đủ dấu)."""
from __future__ import annotations

import re
import unicodedata

# Cụm từ hay gặp trong biên bản, phiếu vật tư Cảng Tân Vũ (viết thường, đủ dấu). Cụm dài đặt trước cụm ngắn.
PHRASES = [
    "cộng hoà xã hội chủ nghĩa việt nam", "cộng hòa xã hội chủ nghĩa việt nam", "độc lập - tự do - hạnh phúc",
    "công ty cổ phần dịch vụ kỹ thuật và đào tạo cảng hải phòng", "dịch vụ kỹ thuật và đào tạo",
    "công ty cổ phần cảng hải phòng", "cảng hải phòng", "cảng tân vũ", "chi nhánh",
    "biên bản nghiệm thu", "biên bản kiểm tra", "biên bản bàn giao", "biên bản", "nghiệm thu", "bàn giao",
    "kiểm tra", "vật tư lắp lên phương tiện", "vật tư", "lắp lên", "phương tiện", "thiết bị vào sử dụng",
    "thiết bị vào sửa chữa", "thiết bị", "vào sử dụng", "sửa chữa", "phụ tùng vật tư cũ", "phụ tùng",
    "đại diện bên a", "đại diện bên b", "đại diện", "bên giao", "bên nhận", "tiến hành", "kể từ", "gồm có",
    "chúng tôi gồm", "như sau", "cụ thể", "đầy đủ", "kết luận", "nguyên nhân", "đề xuất", "ghi chú",
    "công ty cổ phần", "cổ phần", "phó giám đốc", "giám đốc", "trưởng ban", "thủ kho", "nhân viên",
    "đội cơ giới", "đội phó", "kỹ thuật", "tổ trưởng", "tổ sửa chữa", "chức vụ", "tình trạng kỹ thuật",
    "tình trạng", "xuất xứ", "số lượng", "đơn vị", "tên vật tư", "bảo hành", "định mức", "thực hiện",
    "ống thủy lực", "vòng bi", "di chuyển", "cần trục", "xe con", "hộp số", "ấn độ", "thụy điển",
    "kế hoạch", "bảo dưỡng", "hoạt động", "lập biên bản", "xác định", "chủng loại", "nội dung", "chống bão", "động cơ", "nhật bản", "hàn quốc", "trung quốc", "việt nam", "cấp mới", "thu hồi",
    # không đưa từ đơn ngắn (mới, hỏng...) vào đây: trùng chữ nền với từ khác (mỗi, hồng) sẽ sửa sai
]

# Sửa cả chữ (không chỉ dấu): lỗi đọc nhầm lặp lại, đã đối chiếu ảnh gốc 2 file VT DVSC T8.
_WORD_FIX = [
    (re.compile(r"\bCo phan\b"), "Cổ phần"), (re.compile(r"\bco phan\b"), "cổ phần"),
    (re.compile(r"\bOng(?=\s?:)"), "Ông"),
    (re.compile(r"\bM\w{0,2}u?\s?:\s?(?=BM\s?:)"), "Mẫu: "),  # ô mẫu biểu "Miu: BM: 02.03" (T12)  # "Ong: Lâm Hữu Hải" (danh sách thành phần)
]

_JUNK_CH = re.compile(r"[*#{}<>~=@$%^\\]")
_NOISE_CH = re.compile(r"[~ˆ—_={}<>@$%^\\]")  # không có "*": dấu đầu dòng "* Giẻ lau"
_EDGE = re.compile(r"^[^\w]+|[^\w]+$")
_CODE_I = re.compile(r"\b(RTG|QC|HPP|RS|EH|RMG)\s?I\s?(\d)")
_BEARING_77 = re.compile(r"\b(\d{4,5}) ?77(?=/C\d|\b)")
_SPLIT_DATE = re.compile(r"\b(\d) (\d/\d{1,2}/\d{4})\b")


def _base_char(c: str) -> str:
    if c in "đĐ":
        return "d"
    d = unicodedata.normalize("NFD", c)
    return "".join(x for x in d if not unicodedata.combining(x)).lower()[:1] or c.lower()


def _base(s: str) -> str:
    """Bỏ dấu từng ký tự, giữ nguyên độ dài (để vị trí ký tự hai chuỗi khớp nhau)."""
    return "".join(_base_char(c) for c in s)


_P = sorted(dict.fromkeys(unicodedata.normalize("NFC", p) for p in PHRASES), key=len, reverse=True)  # giữ thứ tự danh sách khi dài bằng nhau
_PSET = set(_P)  # bản OCR đã trùng một cụm chuẩn (vd. "hòa" hay "hoà" đều đúng) -> giữ nguyên
_P_RE = [(p, re.compile(r"(?<![0-9a-z])" + re.escape(_base(p)) + r"(?![0-9a-z])")) for p in _P]


def _apply_case(src: str, ref: str) -> str:
    """Giữ kiểu chữ hoa/thường của bản OCR, lấy dấu của cụm chuẩn. Cụm lẫn chữ thường (câu thường, vd. "KE từ") thì
    mỗi từ chỉ giữ hoa ở chữ đầu → "Kể từ"."""
    mixed = any(c.islower() for c in src) and any(c.isupper() for c in src)
    out, first = [], True
    for s, r in zip(src, ref):
        up = s.isupper() and (first or not mixed)
        out.append(r.upper() if up else r)
        first = not r.isalnum()
    return "".join(out)


def restore_marks(s: str) -> str:
    """Khôi phục dấu cho các cụm quen thuộc mà chữ cái nền trùng khớp (vd. BIEN BAN KIEM TRA → BIÊN BẢN KIỂM TRA)."""
    s = unicodedata.normalize("NFC", s)
    if not s:
        return s
    b = _base(s)
    if len(b) != len(s):  # ký tự lạ làm lệch vị trí -> không sửa
        return s
    done = [False] * len(s)
    out = list(s)
    for p, rx in _P_RE:
        for m in rx.finditer(b):
            a, z = m.span()
            # đoạn đã sửa bởi cụm dài hơn: chỉ cho phép nếu khớp đúng phần đã sửa (vd. "lập biên bản" + "biên bản kiểm tra")
            if any(done[i] and out[i].lower() != p[i - a] for i in range(a, z)):
                continue
            seg = "".join(out[a:z]) if any(done[a:z]) else s[a:z]
            if seg.lower() in _PSET:
                for i in range(a, z):
                    done[i] = True
                continue
            fixed = _apply_case(seg, p)
            out[a:z] = list(fixed)
            for i in range(a, z):
                done[i] = True
    return "".join(out)


def fix_codes(s: str) -> str:
    """Mã phương tiện: QCI2 → QC12, RTGI0 → RTG10; chữ I đứng trước số 1 là thừa (QCI10 → QC10, QCI12 → QC12)."""
    def rep(m):
        return m.group(1) + ("" if m.group(2) == "1" else "1") + m.group(2)
    s = _CODE_I.sub(rep, s)
    if "vong bi" in _base(s):  # vòng bi 6309 77/C3 → 6309 ZZ/C3 (ZZ hay bị đọc thành 77)
        s = _BEARING_77.sub(r"\1 ZZ", s)
    return _SPLIT_DATE.sub(r"\1\2", s)  # ngày 1 1/09/2026 → 11/09/2026


def clean_word(t: str, conf: float) -> str | None:
    """Từ rác do con dấu/chữ ký/mép giấy (độ tin cậy < 60): bỏ hẳn nếu không có chữ-số hoặc lẫn ký tự lạ ở giữa
    (CÔ*XGTY, #ITONC); ký tự lạ chỉ dính ở đầu/cuối thì cắt bỏ phần đó (KTVTAT...~. → KTVTAT...). Trả None = bỏ từ."""
    if not re.sub(r"[^\w]", "", t) and _NOISE_CH.search(t):  # "~~", "ˆ", "—", "_" đứng riêng: luôn là nhiễu
        return None
    if conf >= 60:
        return t
    if not re.sub(r"[^\w]", "", t):
        return None
    # trong dải dấu câu ở đầu/cuối từ: xóa ký tự lạ, giữ dấu câu thường
    core = _EDGE.sub(lambda m: _JUNK_CH.sub("", m.group(0)), t)
    if not core or _JUNK_CH.search(core):
        return None
    return core


_TAIL_SYM = re.compile(r"(?:\s+(?:[~©®?°=«»‹›<>\-—_'\"`^*•·✓√¬]+|[^\W\d_]))+\s*$")


def strip_tail_marks(s: str, cell: bool = False) -> str:
    """Bỏ ký hiệu đứng lẻ ở CUỐI dòng/ô do dấu tích, nét bút tay bên cạnh chữ in bị đọc thành ký tự
    ("Bảo dưỡng cấp I ~", "… I ©", "… I Ỗ"). Dấu câu . , : ; giữ lại vì bản gốc có thể có thật ("kế hoạch .").
    Chỉ bỏ ký hiệu, hoặc MỘT chữ cái có dấu tiếng Việt / chữ thường, đứng riêng sau khoảng trắng; không bỏ nếu cả ô chỉ có
    ký hiệu đó. Gạch "-" cuối DÒNG chữ giữ lại ("Cảng Hải Phòng -" rồi xuống dòng), chỉ bỏ trong ô bảng (R54)."""
    m = _TAIL_SYM.search(s)
    if not m or not s[:m.start()].strip():
        return s
    toks = m.group(0).split()
    # đi từ cuối về: bỏ dần từng ký hiệu nhiễu, dừng ở token cần giữ
    n_drop = 0
    for t in reversed(toks):
        if len(t) == 1 and t.isalpha() and not (_MARKS_ANY.search(t) or t.islower()):
            break  # chữ hoa không dấu (I, V, A, B) có thể là cấp/loại thật ("cấp I", "Bên A")
        if not cell and t == "-":
            break
        n_drop += 1
    if not n_drop:
        return s
    keep = toks[:len(toks) - n_drop]
    return (s[:m.start()] + (" " + " ".join(keep) if keep else "")).rstrip()


_MARKS_ANY = re.compile("[À-ỹĐđ]")


def fix_text(s: str, cell: bool = False) -> str:
    """Áp toàn bộ bước sửa cho một đoạn chữ OCR (cell=True: chữ trong ô bảng)."""
    if not s or not s.strip():
        return s
    s = strip_tail_marks(s, cell)
    for rx, rep in _WORD_FIX:
        s = rx.sub(rep, s)
    return fix_codes(restore_marks(s))
