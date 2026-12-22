"""Tiện ích OCR cho PDF scan: dựng ảnh 300 DPI, khử nghiêng, nhị phân hóa, OCR Tesseract vie+eng."""
from __future__ import annotations

import os
import re
import threading
from pathlib import Path

import cv2
import numpy as np
import pymupdf  # PyMuPDF
import pytesseract

import contextvars
from difflib import SequenceMatcher
import shutil
import tempfile

LANG = "vie+eng"  # mặc định (tiếng Việt)
DPI = 300

# Ngôn ngữ OCR theo từng luồng/yêu cầu (nhiều người dùng cùng lúc không đè nhau)
_LANG = contextvars.ContextVar("ocr_lang", default=LANG)
OCR_LANGS = {  # mã ngôn ngữ ứng dụng -> mã Tesseract
    "vi": "vie+eng", "en": "eng", "de": "deu+eng", "ja": "jpn", "zh-CN": "chi_sim", "zh-TW": "chi_tra",
}


def set_lang(code: str):
    """Đặt ngôn ngữ OCR ('vi','en','de','ja','zh-CN','zh-TW'); trả token để khôi phục."""
    return _LANG.set(OCR_LANGS.get(code, code))


def cur_lang() -> str:
    return _LANG.get()

# Dùng model Tesseract "best" đi kèm dự án (tessdata/) cho dấu tiếng Việt chính xác hơn
# model "fast" cài theo apt. Nếu thiếu thư mục thì dùng model hệ thống.
_TESS = Path(__file__).parent / "tessdata"
if (_TESS / "vie.traineddata").exists():
    os.environ["TESSDATA_PREFIX"] = str(_TESS)

_SYS_TESS = [Path(p) for p in ("/usr/share/tesseract-ocr/5/tessdata", "/usr/share/tesseract-ocr/4.00/tessdata",
                               "/usr/share/tessdata", r"C:\Program Files\Tesseract-OCR\tessdata",
                               r"C:\Program Files (x86)\Tesseract-OCR\tessdata")]
_merged: dict[str, str] = {}


def tessdata_dir(lang: str) -> str:
    """Thư mục chứa đủ mọi model của `lang` (vd. 'deu+eng'): ưu tiên model 'best' đi kèm dự án,
    thiếu thì lấy model hệ thống; ghép thành một thư mục tạm."""
    if lang in _merged:
        return _merged[lang]
    parts = lang.split("+")
    pool = [_TESS] + _SYS_TESS
    found = {}
    for p in parts:
        for d in pool:
            if (d / f"{p}.traineddata").exists():
                found[p] = d / f"{p}.traineddata"
                break
    dirs = {f.parent for f in found.values()}
    if len(found) == len(parts) and len(dirs) == 1:
        out = str(dirs.pop())
    else:
        tmp = Path(tempfile.mkdtemp(prefix="tess_"))
        for p, f in found.items():
            shutil.copy(f, tmp / f.name)
        out = str(tmp)
    _merged[lang] = out
    return out


# Windows: tìm tesseract.exe ở nơi cài mặc định nếu chưa có trong PATH
for _p in (r"C:\Program Files\Tesseract-OCR\tesseract.exe", r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe"):
    if os.name == "nt" and Path(_p).exists():
        pytesseract.pytesseract.tesseract_cmd = _p
        break


# ---------- Nhận biết loại PDF (R7) ----------
def page_has_text_layer(page: "pymupdf.Page", min_chars: int = 30) -> bool:
    """True nếu trang có lớp chữ thật (trích trực tiếp được).
    Trang dùng font tiếng Việt cũ (VNI/TCVN3/VnTime) có lớp chữ là mã cũ, trích ra sẽ sai dấu → coi như không có, dùng OCR (R4)."""
    import font_utils
    if font_utils.legacy_fonts(page):
        return False
    return len(page.get_text("text").strip()) >= min_chars


def detect_pdf_kind(doc: "pymupdf.Document", sample: int = 5) -> str:
    """Trả về 'text' (có lớp chữ), 'scan' (ảnh quét) hoặc 'mixed'."""
    n = min(len(doc), sample)
    flags = [page_has_text_layer(doc[i]) for i in range(n)]
    if all(flags):
        return "text"
    if not any(flags):
        return "scan"
    return "mixed"


# ---------- Dựng ảnh và tiền xử lý (R5) ----------
def render_page(page: "pymupdf.Page", dpi: int = DPI) -> np.ndarray:
    """Dựng trang PDF thành ảnh BGR ở 300 DPI."""
    pix = page.get_pixmap(dpi=dpi, colorspace=pymupdf.csRGB, alpha=False)
    img = np.frombuffer(pix.samples, np.uint8).reshape(pix.h, pix.w, 3)
    return cv2.cvtColor(img, cv2.COLOR_RGB2BGR)


def remove_color_marks(img: np.ndarray) -> np.ndarray:
    """Xóa mực màu (con dấu đỏ, chữ ký bút bi xanh) khỏi ảnh dùng cho OCR để không sinh chữ rác.
    Con dấu/chữ ký được giữ riêng dưới dạng ảnh (mark_utils)."""
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    # Mực màu thật: (1) dấu đỏ/bút bi xanh đậm có độ bão hòa cao -> xóa hết; (2) chữ ký bút bi xanh-đen chỉ ám màu nhẹ
    # (bão hòa 55–85) -> chỉ xóa khi tạo thành MẢNG LỚN (rộng, cao ≥ 25 điểm). Chữ in đen/đường kẻ trên bản scan JPEG cũng ám màu
    # nhẹ ở vô số điểm nhỏ lẻ: nếu xóa hết thì chữ số bị thủng lỗ (T10 trang 2, 4: ~11.700 điểm chữ bị xóa nhầm, giờ/km đọc sai)
    s_, v_ = hsv[:, :, 1], hsv[:, :, 2]
    # điểm tối (V ≤ 90) ám xanh là chữ in đậm đen trên nền xám (dòng Cộng) bị JPEG làm lệch màu: không coi là mực màu mạnh,
    # nếu không số in đậm bị thủng (140 -> 110, 30 -> 32). Chữ ký tối màu vẫn bị xóa nhờ luật mảng lớn bên dưới (R49)
    strong = (((s_ > 85) & (v_ > 90)) | ((s_ > 55) & (v_ > 110))).astype(np.uint8) * 255
    weak = cv2.dilate(((s_ > 55) & (v_ > 40)).astype(np.uint8) * 255, np.ones((5, 5), np.uint8))
    n, lab, st, _ = cv2.connectedComponentsWithStats(weak, connectivity=8)
    big = np.zeros(n, np.uint8)
    big[1:] = ((np.minimum(st[1:, 2], st[1:, 3]) >= 25) & (np.maximum(st[1:, 2], st[1:, 3]) >= 45)).astype(np.uint8)
    mask = np.maximum(cv2.dilate(strong, np.ones((5, 5), np.uint8)), big[lab] * 255)
    out = img.copy()
    out[mask > 0] = 255
    return out


def to_binary(img: np.ndarray) -> np.ndarray:
    """Ảnh xám -> nhị phân (chữ đen = 0, nền trắng = 255), có khử nhiễu nhẹ."""
    gray = cv2.cvtColor(remove_color_marks(img), cv2.COLOR_BGR2GRAY)
    gray = cv2.fastNlMeansDenoising(gray, None, 10, 7, 7)  # cửa sổ tìm 7 (trước 21): nhanh gấp ~5 lần, nhị phân khác bản cũ 0,11% điểm ảnh
    return cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                                 cv2.THRESH_BINARY, 41, 15)


def estimate_skew(binary: np.ndarray) -> float:
    """Ước lượng góc nghiêng (độ); giới hạn ±5°. Hai bước (R57):
    1) dò thô bằng các đoạn thẳng dài (Hough, bước góc 0,5°) trên ảnh nửa kích thước — trước đây bước 0,1° mất 4–8 giây/trang;
    2) tinh chỉnh ±0,4° (bước 0,025°): xoay ảnh đường kẻ ngang thu nhỏ 1/4, chọn góc làm đường kẻ thẳng nhất (chiếu theo hàng sắc nhất).
    Trên 9 trang T10: nhanh gấp ~15 lần, đường kẻ sau khi xoay thẳng hơn bản cũ ở 7/9 trang."""
    inv = cv2.resize(255 - binary, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA)
    inv = (inv > 64).astype(np.uint8) * 255  # giữ nét mảnh sau khi thu nhỏ
    lines = cv2.HoughLinesP(inv, 1, np.pi / 360, threshold=200,
                            minLineLength=inv.shape[1] // 4, maxLineGap=10)
    if lines is None:
        return 0.0
    angles = []
    for x1, y1, x2, y2 in lines.reshape(-1, 4):
        a = np.degrees(np.arctan2(y2 - y1, x2 - x1))
        if abs(a) < 5:  # chỉ lấy đường gần ngang
            angles.append(a)
    if not angles:
        return 0.0
    coarse = float(np.median(angles))
    k = cv2.getStructuringElement(cv2.MORPH_RECT, (max(60, binary.shape[1] // 40), 1))
    hm = cv2.morphologyEx(255 - binary, cv2.MORPH_OPEN, k)  # chỉ giữ đường kẻ ngang
    sm = cv2.resize(hm, None, fx=0.25, fy=0.25, interpolation=cv2.INTER_AREA)
    h, w = sm.shape
    best, best_a = -1.0, coarse
    for d in np.arange(-0.4, 0.4001, 0.025):
        m = cv2.getRotationMatrix2D((w / 2, h / 2), coarse + d, 1.0)
        p = cv2.warpAffine(sm, m, (w, h), flags=cv2.INTER_LINEAR).sum(axis=1, dtype=np.float64)
        sc = float((p * p).sum())
        if sc > best:
            best, best_a = sc, coarse + d
    return float(np.clip(best_a, -5, 5))


def rotate(img: np.ndarray, angle: float, border=255) -> np.ndarray:
    if abs(angle) < 0.05:
        return img
    h, w = img.shape[:2]
    m = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1.0)
    return cv2.warpAffine(img, m, (w, h), flags=cv2.INTER_CUBIC,
                          borderMode=cv2.BORDER_CONSTANT, borderValue=border)


def preprocess(img: np.ndarray) -> tuple[np.ndarray, np.ndarray, float]:
    """Trả về (ảnh màu đã xoay thẳng, ảnh nhị phân đã xoay thẳng, góc đã sửa)."""
    binary = to_binary(img)
    angle = estimate_skew(binary)
    if abs(angle) >= 0.05:
        img = rotate(img, angle, border=(255, 255, 255))
        binary = rotate(binary, angle, border=255)
    return img, binary, angle


# ---------- OCR ----------
SCALE = 1.5  # phóng ảnh trước khi OCR giúp Tesseract đọc dấu chồng (ê, ệ, ả...) tốt hơn


def gray_of(img: np.ndarray) -> np.ndarray:
    """Ảnh xám đã loại dấu màu; dùng cho OCR (Tesseract tự nhị phân hóa tốt hơn ảnh đã cắt cứng)."""
    return cv2.cvtColor(remove_color_marks(img), cv2.COLOR_BGR2GRAY)


def make_variants(gray: np.ndarray, scale: float = SCALE) -> list[np.ndarray]:
    """Hai biến thể: xám phóng to và Otsu phóng to. Chọn kết quả tin cậy nhất ở bước sau."""
    g = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    otsu = cv2.threshold(g, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)[1]
    return [g, otsu]


def _group_lines(d: dict, scale: float) -> list[dict]:
    rows: dict[tuple, list] = {}
    for i, t in enumerate(d["text"]):
        if not t.strip() or float(d["conf"][i]) < 0:
            continue
        key = (d["block_num"][i], d["par_num"][i], d["line_num"][i])
        rows.setdefault(key, []).append(i)
    lines = []
    for idxs in rows.values():
        idxs.sort(key=lambda i: d["left"][i])
        x1 = min(d["left"][i] for i in idxs)
        y1 = min(d["top"][i] for i in idxs)
        x2 = max(d["left"][i] + d["width"][i] for i in idxs)
        y2 = max(d["top"][i] + d["height"][i] for i in idxs)
        wts = [max(1, len(d["text"][i].strip())) for i in idxs]
        conf = sum(float(d["conf"][i]) * w for i, w in zip(idxs, wts)) / sum(wts)
        words = [(d["text"][i].strip(), int(d["left"][i] / scale), int((d["left"][i] + d["width"][i]) / scale))
                 for i in idxs]
        lines.append({"text": " ".join(w[0] for w in words), "x": int(x1 / scale), "y": int(y1 / scale),
                      "w": int((x2 - x1) / scale), "h": int((y2 - y1) / scale), "words": words, "conf": conf,
                      "wconf": [float(d["conf"][i]) for i in idxs]})
    lines.sort(key=lambda r: (r["y"], r["x"]))
    return lines


# ---------- Bộ máy OCR ----------
# Mặc định dùng tesserocr (gọi Tesseract ngay trong tiến trình, nạp model một lần): nhanh gấp ~3 lần so với
# pytesseract (mỗi lần gọi phải mở tiến trình mới và nạp lại model). Không có tesserocr thì tự dùng pytesseract.
try:
    import tesserocr
    from PIL import Image as _PILImage
except Exception:  # noqa: BLE001
    tesserocr = None
_TR = threading.local()
_TSV_COLS = ("level", "page_num", "block_num", "par_num", "line_num", "word_num", "left", "top", "width", "height",
             "conf", "text")


def engine_name() -> str:
    return "tesserocr" if (tesserocr is not None and os.environ.get("PDF_OCR_ENGINE", "auto") != "pytesseract") \
        else "pytesseract"


def _tr_api(lang: str, tdir: str, extra: str):
    apis = getattr(_TR, "apis", None)
    if apis is None:
        apis = _TR.apis = {}
    key = (lang, tdir, extra)
    if key not in apis:
        api = tesserocr.PyTessBaseAPI(path=tdir, lang=lang, oem=tesserocr.OEM.LSTM_ONLY)
        api.SetVariable("preserve_interword_spaces", "1")
        toks = extra.split()
        for i, t in enumerate(toks):  # vd. "-c tessedit_char_whitelist=0123456789"
            if t == "-c" and i + 1 < len(toks) and "=" in toks[i + 1]:
                k, v = toks[i + 1].split("=", 1)
                api.SetVariable(k, v)
        apis[key] = api
    return apis[key]


def _tsv_to_dict(tsv: str) -> dict:
    d = {c: [] for c in _TSV_COLS}
    for row in tsv.split("\n"):
        f = row.split("\t")
        if not f or not f[0].isdigit() or len(f) < 11:
            continue
        for c, v in zip(_TSV_COLS[:10], f[:10]):
            d[c].append(int(v))
        d["conf"].append(float(f[10]))
        d["text"].append(f[11] if len(f) > 11 else "")
    return d


def _image_to_data(img: np.ndarray, psm: int, extra: str) -> dict:
    lang = cur_lang()
    tdir = tessdata_dir(lang)
    if engine_name() == "tesserocr":
        try:
            api = _tr_api(lang, tdir, extra)
            api.SetPageSegMode(int(psm))
            api.SetImage(_PILImage.fromarray(img))
            api.Recognize()
            return _tsv_to_dict(api.GetTSVText(0))
        except Exception:  # noqa: BLE001  (thiếu model/lỗi lạ -> dùng cách cũ, không để sập)
            pass
    cfg = f"--oem 1 --psm {psm} -c preserve_interword_spaces=1 {extra} --tessdata-dir \"{tdir}\""
    return pytesseract.image_to_data(img, lang=lang, config=cfg, output_type=pytesseract.Output.DICT)


def _ocr_variant(img: np.ndarray, psm: int, scale: float, extra: str = "") -> list[dict]:
    return _group_lines(_image_to_data(img, psm, extra), scale)


GOOD_CONF = 88  # dòng/ô đạt ngưỡng này thì không cần OCR lại bằng biến thể khác


def _merge_lines(lines: list[dict], ox: int = 0, oy: int = 0) -> dict | None:
    """Gộp các dòng nhận được từ một vùng cắt thành một dòng, cộng lại tọa độ gốc."""
    if not lines:
        return None
    words = [(t, a + ox, b + ox) for l in lines for (t, a, b) in l["words"]]
    wconf = [c for l in lines for c in l["wconf"]]
    n = sum(len(l["text"]) for l in lines) or 1
    return {"text": " ".join(l["text"] for l in lines), "words": words, "wconf": wconf,
            "x": min(l["x"] for l in lines) + ox, "y": min(l["y"] for l in lines) + oy,
            "w": max(l["x"] + l["w"] for l in lines) - min(l["x"] for l in lines),
            "h": max(l["y"] + l["h"] for l in lines) - min(l["y"] for l in lines),
            "conf": sum(l["conf"] * len(l["text"]) for l in lines) / n}


_MARKS = re.compile("[ăâêôơưđĂÂÊÔƠƯĐàáảãạằắẳẵặầấẩẫậèéẻẽẹềếểễệìíỉĩịòóỏõọồốổỗộờớởỡợùúủũụừứửữựỳýỷỹỵÀÁẢÃẠẰẮẲẴẶẦẤẨẪẬÈÉẺẼẸỀẾỂỄỆÌÍỈĨỊÒÓỎÕỌỒỐỔỖỘỜỚỞỠỢÙÚỦŨỤỪỨỬỮỰỲÝỶỸỴ]")


def _base(t: str) -> str:
    """Bỏ dấu tiếng Việt, chữ thường, chỉ giữ chữ-số: để so hai bản OCR của cùng một dòng."""
    import unicodedata
    t = unicodedata.normalize("NFD", t.replace("đ", "d").replace("Đ", "D"))
    return re.sub(r"[^a-z0-9]", "", "".join(c for c in t if not unicodedata.combining(c)).lower())


def _n_marks(t: str) -> int:
    """Số ký tự có dấu tiếng Việt trong chuỗi."""
    return len(_MARKS.findall(t))


BIG_SCALES = tuple(float(x) for x in os.environ.get("PDF_BIG_SCALES", "0.7,1.0").split(","))
BIG_LINE_H = 44  # dòng cao từ mức này (ảnh 300 DPI): phóng 1.5 lần làm Tesseract mất dấu tiếng Việt → đọc lại ở 1.0


def text_height(gray: np.ndarray) -> float:
    """Chiều cao trung vị của các nét chữ (thành phần liên thông) – ước lượng cỡ chữ trong vùng."""
    b = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)[1]
    _, _, st, _ = cv2.connectedComponentsWithStats(b, 8)
    h, w = st[1:, cv2.CC_STAT_HEIGHT], st[1:, cv2.CC_STAT_WIDTH]
    m = (h > 12) & (h < 150) & (w > 4) & (w < h * 2.5)
    return float(np.median(h[m])) if m.sum() >= 8 else 0.0


def count_text_lines(gray: np.ndarray, min_h: int = 12) -> int:
    """Số dòng chữ trong một vùng nhỏ (ô bảng): đếm các dải ngang có mực, cao từ min_h điểm ảnh (300 DPI) (R50)."""
    rows = (gray < 160).sum(axis=1) > 2
    n, run = 0, 0
    for v in list(rows) + [False]:
        if v:
            run += 1
        else:
            if run >= min_h:
                n += 1
            run = 0
    return n


def _refine_line(gray: np.ndarray, ln: dict) -> dict:
    """Dòng có độ tin cậy thấp hoặc chữ lớn: cắt riêng dòng đó, OCR lại, giữ bản tốt nhất.
    Chữ lớn (tiêu đề, chữ đậm) đọc ở tỉ lệ 1.0 vì phóng 1.5 lần làm rơi dấu (BIÊN BẢN → BIEN BAN)."""
    pad = 10
    H, W = gray.shape
    y0 = max(0, ln["y"] - pad)
    x0 = max(0, ln["x"] - pad)
    crop = gray[y0: min(H, ln["y"] + ln["h"] + pad), x0: min(W, ln["x"] + ln["w"] + pad)]
    best = ln
    if ln["h"] >= BIG_LINE_H:
        # chữ lớn: thử nhiều tỉ lệ nhỏ; chọn bản có nhiều dấu tiếng Việt nhất trong số bản đủ tin cậy
        # (lỗi thường gặp là RƠI dấu, hiếm khi thêm dấu sai)
        cands = [ln]
        for sc in BIG_SCALES:
            v = cv2.resize(crop, None, fx=sc, fy=sc, interpolation=cv2.INTER_AREA) if sc != 1.0 else crop
            m = _merge_lines(_ocr_variant(v, 7, sc), x0, y0)
            if m:
                cands.append(m)
        top = max(c["conf"] for c in cands)
        b0 = _base(ln["text"])
        # chỉ xét bản có cùng chữ cái nền (khác nhau chủ yếu ở dấu) và độ tin cậy không quá thấp
        ok = [c for c in cands if c["conf"] >= top - 15 and SequenceMatcher(None, b0, _base(c["text"])).ratio() >= 0.85]
        if not ok:  # không bản nào hợp lệ (vd. bản gốc tin cậy thấp, bản khác lệch chữ nền) -> giữ bản gốc, không báo lỗi
            return ln
        return max(ok, key=lambda c: (_n_marks(c["text"]), c["conf"]))
    for v in make_variants(crop):
        m = _merge_lines(_ocr_variant(v, 7, SCALE), x0, y0)
        if m and m["conf"] > best["conf"] + 2:
            best = m
    return best


def ocr_lines(gray: np.ndarray, psm: int = 6) -> list[dict]:
    """OCR cả vùng; dòng tin cậy thấp hoặc chữ lớn được OCR lại riêng từng dòng."""
    lines = _ocr_variant(make_variants(gray)[0], psm, SCALE)
    out = [l if (l["conf"] >= GOOD_CONF and l["h"] < BIG_LINE_H) else _refine_line(gray, l) for l in lines]
    out.sort(key=lambda r: (r["y"], r["x"]))
    return out


def ocr_text_conf(gray: np.ndarray, psm: int = 6, extra: str = "") -> tuple[str, float]:
    """OCR một vùng nhỏ (ô bảng): thử biến thể xám trước; chỉ thử Otsu khi độ tin cậy thấp.
    Trả (chữ, độ tin cậy 0-100; -1 nếu không đọc được gì)."""
    best_txt, best_conf = "", -1.0
    big = text_height(gray) >= 28  # chữ lớn: đọc ở tỉ lệ 1.0 trước, tránh rơi dấu
    sc = 1.0 if big else SCALE
    for v in make_variants(gray, sc):
        lines = _ocr_variant(v, psm, sc, extra)
        if not lines:
            continue
        conf = sum(l["conf"] * len(l["text"]) for l in lines) / max(1, sum(len(l["text"]) for l in lines))
        if conf > best_conf:
            best_conf, best_txt = conf, "\n".join(l["text"] for l in lines)
        if best_conf >= GOOD_CONF:
            break
    # ra ký tự lạ trong từ ("R1G2]" thay cho "RTG 21"): đọc lại bằng biến thể/tỉ lệ khác, lấy bản không còn ký tự lạ,
    # tin cậy cao nhất và không rơi dấu tiếng Việt (R54)
    if best_txt and _SUSPECT.search(best_txt):
        cands = []
        for sc2 in (1.0, SCALE, 2.0):
            for v in make_variants(gray, sc2):
                lines = _ocr_variant(v, psm, sc2, extra)
                if not lines:
                    continue
                txt = "\n".join(l["text"] for l in lines)
                conf = sum(l["conf"] * len(l["text"]) for l in lines) / max(1, sum(len(l["text"]) for l in lines))
                if not _SUSPECT.search(txt) and _n_marks(txt) >= _n_marks(best_txt):
                    cands.append((conf, txt))
        if cands:
            best_conf, best_txt = max(cands)
    return best_txt, best_conf


_SUSPECT = re.compile(r"[\[\]{}|]|[A-Za-z]\d[A-Za-z]")


def ocr_text(gray: np.ndarray, psm: int = 6, extra: str = "") -> str:
    return ocr_text_conf(gray, psm, extra)[0]


def quick_text(gray: np.ndarray, psm: int = 6) -> str:
    """OCR nhanh một lần (không chọn biến thể) cho việc cần tốc độ, ví dụ đọc đầu trang."""
    g = make_variants(gray)[0]
    lang = cur_lang()
    tdir = tessdata_dir(lang)
    if engine_name() == "tesserocr":
        try:
            api = _tr_api(lang, tdir, "")
            api.SetPageSegMode(int(psm))
            api.SetImage(_PILImage.fromarray(g))
            return api.GetUTF8Text()
        except Exception:  # noqa: BLE001
            pass
    return pytesseract.image_to_string(g, lang=lang, config=f'--oem 1 --psm {psm} --tessdata-dir "{tdir}"')


def ocr_digits(gray: np.ndarray) -> str:
    """Ô chỉ chứa số (STT, số lượng...): chỉ cho phép ký tự 0-9 . , -"""
    extra = "-c tessedit_char_whitelist=0123456789.,-"
    return ocr_text(gray, psm=7, extra=extra) or ocr_text(gray, psm=10, extra=extra)  # psm 10 = một ký tự


_CJK = "\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uff00-\uffef\u3000-\u303f"
_CJK_GAP = re.compile(f"([{_CJK}]) +(?=[{_CJK}])")


def clean_text(s: str) -> str:
    """Chuẩn hóa Unicode NFC, bỏ ký tự rác do OCR."""
    import unicodedata
    s = unicodedata.normalize("NFC", s)
    s = re.sub(r"[|¦]+", "", s)
    s = re.sub(r"[ \t]+", " ", s)
    s = _CJK_GAP.sub(r"\1", s)  # Tesseract chèn khoảng trắng giữa các chữ Hán/Nhật
    return "\n".join(l.strip() for l in s.splitlines() if l.strip()).strip()
