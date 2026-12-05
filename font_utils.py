"""Phát hiện font tiếng Việt cũ (VNI, TCVN3/VnTime) và đổi sang Unicode (R4).

Phạm vi đã kiểm chứng:
  - VNI-Windows: đủ chữ hoa + thường (bảng sinh từ quy tắc "chữ gốc + dấu", đối chiếu bảng MIT của gói npm
    `vietnamese-conversion` ở các chữ có trong bảng đó).
  - TCVN3 (ABC, font .VnTime/.VnArial…): chữ thường + Ă Â Ê Ô Ơ Ư Đ hoa. Chữ hoa có dấu (font .VnTimeH…) CHƯA hỗ trợ:
    trang có font đó được đưa sang OCR thay vì đoán.
  - VnTime/VPS/VISCII khác: không đoán; chuyển sang OCR.
"""
from __future__ import annotations

import re
import unicodedata

# ---------- Bảng VNI ----------
# chữ cái gốc (đã gồm â ă ê ô ơ ư) -> dãy VNI; 5 dấu: sắc, huyền, hỏi, ngã, nặng
# Dấu thanh VNI: chữ gốc không mũ (a e o u y ơ ư) dùng ù ø û õ ï; chữ có mũ/trăng (â ê ô ă) = chữ gốc a/e/o + dấu riêng
_TONE_VNI = {"a": "ùøûõï", "â": "áàåãä", "ă": "éèúüë", "e": "ùøûõï", "ê": "áàåãä",
             "o": "ùøûõï", "ô": "áàåãä", "ơ": "ùøûõï", "u": "ùøûõï", "ư": "ùøûõï", "y": "ùøûõï"}
# VNI của chữ không thanh; chữ gốc dùng cho chữ có thanh (â→a, ê→e, ô→o, ă→a; ơ→ô, ư→ö)
_BASE_VNI = {"a": "a", "â": "aâ", "ă": "aê", "e": "e", "ê": "eâ", "o": "o", "ô": "oâ", "ơ": "ô", "u": "u", "ư": "ö", "y": "y"}
_STEM_VNI = {"a": "a", "â": "a", "ă": "a", "e": "e", "ê": "e", "o": "o", "ô": "o", "ơ": "ô", "u": "u", "ư": "ö", "y": "y"}
_TONES = "\u0301\u0300\u0309\u0303\u0323"  # sắc huyền hỏi ngã nặng (tổ hợp)


def _build_vni() -> dict[str, str]:
    """Unicode -> VNI cho mọi chữ thường; chữ hoa sinh bằng cách viết hoa chữ gốc + dấu."""
    m: dict[str, str] = {}
    for ch, base in _BASE_VNI.items():
        m[ch] = base
        for t, mark in zip(_TONES, _TONE_VNI[ch]):
            m[unicodedata.normalize("NFC", ch + t)] = _STEM_VNI[ch] + mark
    # ì í ỉ ĩ ị ; ỵ; đ
    m.update({"i": "i", "ì": "ì", "í": "í", "ỉ": "æ", "ĩ": "ó", "ị": "ò", "ỵ": "î", "đ": "ñ"})
    up: dict[str, str] = {}
    for u, v in m.items():
        U = u.upper()
        if U != u:
            up[U] = v.upper()  # chữ gốc và dấu 1 byte đều đổi hoa (aø→AØ, ö→Ö, ô→Ô)
    m.update(up)
    return m


VNI_FROM_UNI = _build_vni()
UNI_FROM_VNI = {v: k for k, v in VNI_FROM_UNI.items() if len(v) > 1 or v != k}
_VNI_RE = re.compile("|".join(sorted(map(re.escape, UNI_FROM_VNI), key=len, reverse=True)))

# ---------- Bảng TCVN3 (chữ thường + vài chữ hoa không dấu thanh) ----------
_TCVN3_ROWS = {
    0xA1: "Ă", 0xA2: "Â", 0xA3: "Ê", 0xA4: "Ô", 0xA5: "Ơ", 0xA6: "Ư", 0xA7: "Đ",
    0xA8: "ă", 0xA9: "â", 0xAA: "ê", 0xAB: "ô", 0xAC: "ơ", 0xAD: "ư", 0xAE: "đ",
}
for _codes, _chars in (
    ((0xB5, 0xB6, 0xB7, 0xB8, 0xB9), "àảãáạ"), ((0xBB, 0xBC, 0xBD, 0xBE, 0xC6), "ằẳẵắặ"),
    ((0xC7, 0xC8, 0xC9, 0xCA, 0xCB), "ầẩẫấậ"), ((0xCC, 0xCE, 0xCF, 0xD0, 0xD1), "èẻẽéẹ"),
    ((0xD2, 0xD3, 0xD4, 0xD5, 0xD6), "ềểễếệ"), ((0xD7, 0xD8, 0xDC, 0xDD, 0xDE), "ìỉĩíị"),
    ((0xDF, 0xE1, 0xE2, 0xE3, 0xE4), "òỏõóọ"), ((0xE5, 0xE6, 0xE7, 0xE8, 0xE9), "ồổỗốộ"),
    ((0xEA, 0xEB, 0xEC, 0xED, 0xEE), "ờởỡớợ"), ((0xEF, 0xF1, 0xF2, 0xF3, 0xF4), "ùủũúụ"),
    ((0xF5, 0xF6, 0xF7, 0xF8, 0xF9), "ừửữứự"), ((0xFA, 0xFB, 0xFC, 0xFD, 0xFE), "ỳỷỹýỵ"),
):
    _TCVN3_ROWS.update(dict(zip(_codes, _chars)))
UNI_FROM_TCVN3 = {chr(c): u for c, u in _TCVN3_ROWS.items()}  # ký tự = mã byte đọc theo Latin-1/cp1252
# cp1252 hiển thị các byte 0x80–0x9F khác Latin-1; bảng trên chỉ dùng 0xA1–0xFE nên không bị ảnh hưởng

# ---------- Nhận diện font ----------
_SUBSET = re.compile(r"^[A-Z]{6}\+")


def classify_font(name: str) -> str | None:
    """Trả 'vni', 'tcvn3', 'tcvn3_upper' (chưa hỗ trợ), 'other' (VPS… chưa hỗ trợ) hoặc None (font Unicode thường)."""
    n = _SUBSET.sub("", name or "").strip()
    low = n.lower().replace(" ", "").replace("-", "").replace("_", "")
    if low.startswith("vni"):
        return "vni"
    if low.startswith("tcvn3") or low.startswith(".vn") or re.match(r"^vn(time|arial|book|helve|avant|centur|palat|univers|bodoni|blackad|courier|sans)", low):
        # font chữ hoa có dấu thường kết thúc bằng 'h' (.VnTimeH, .VnArialH) — chưa kiểm chứng bảng
        if re.search(r"\.?vn[a-z]+h(bold|italic)?$", low) and not low.endswith("th"):
            return "tcvn3_upper"
        return "tcvn3"
    if low.startswith("vps") or low.startswith("vntime"):
        return "other"
    return None


def legacy_fonts(page) -> dict[str, str]:
    """Các font cũ dùng trên trang PDF (pymupdf.Page): {tên font: loại}."""
    out: dict[str, str] = {}
    try:
        for f in page.get_fonts():
            k = classify_font(f[3])
            if k:
                out[f[3]] = k
    except Exception:
        pass
    return out


# ---------- Đổi mã ----------
def convert(text: str, charset: str) -> str:
    """Đổi chuỗi mã cũ ('vni' hoặc 'tcvn3') sang Unicode dựng sẵn (NFC)."""
    if charset == "vni":
        text = _VNI_RE.sub(lambda m: UNI_FROM_VNI[m.group(0)], text)
    elif charset == "tcvn3":
        text = "".join(UNI_FROM_TCVN3.get(ch, ch) for ch in text)
    else:
        raise ValueError(f"Chưa hỗ trợ bảng mã {charset}")
    return unicodedata.normalize("NFC", text)


def fix_docx(data: bytes) -> tuple[bytes, int]:
    """Word nguồn dùng font cũ (VNI/TCVN3): đổi chữ sang Unicode và đặt font Times New Roman.
    Trả (docx mới, số đoạn chữ đã đổi). Font chưa hỗ trợ giữ nguyên (không đoán)."""
    import io
    from docx import Document

    doc = Document(io.BytesIO(data))
    n = 0

    def runs(parent):
        for p in parent.paragraphs:
            yield from p.runs
        for t in getattr(parent, "tables", []):
            for row in t.rows:
                for cell in row.cells:
                    yield from runs(cell)

    seen = set()
    for r in runs(doc):
        if id(r._r) in seen:
            continue
        seen.add(id(r._r))
        fname = r.font.name or (r.style.font.name if r.style is not None else None)
        kind = classify_font(fname or "")
        if kind in ("vni", "tcvn3") and r.text:
            r.text = convert(r.text, kind)
            r.font.name = "Times New Roman"
            n += 1
    if not n:
        return data, 0
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue(), n
