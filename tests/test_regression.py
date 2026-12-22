"""Bộ kiểm tra hồi quy. Chạy: python -m pytest tests -q   (hoặc: python tests/test_regression.py)"""
import io
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import openpyxl
import pymupdf
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

import ocr_utils as ou
import pdf_to_excel as pe
import template_utils as tu
import validators as vd

SAMPLE = vd.SAMPLE_VN  # "Phiếu lĩnh vật tư – Đặng Thị Hương – Quyết định số 12/QĐ-TV"


def _make_text_pdf() -> bytes:
    """PDF có lớp chữ, nhúng font DejaVu (R3), có 1 bảng 3 cột và 1 dòng mẫu tiếng Việt."""
    pdfmetrics.registerFont(TTFont("DejaVu", str(ROOT / "fonts" / "DejaVuSans.ttf")))
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.setFont("DejaVu", 12)
    c.drawString(60, 780, SAMPLE)
    rows = [["STT", "Tên vật tư", "Số lượng"], ["1", "Vòng bi 22210 CA", "04"], ["2", "Phớt 50x90x10", "12"]]
    x0, y0, cw, rh = 60, 700, [50, 250, 100], 28
    for i, row in enumerate(rows):
        x = x0
        for j, v in enumerate(row):
            c.rect(x, y0 - i * rh, cw[j], rh)
            c.drawString(x + 6, y0 - i * rh + 9, v)
            x += cw[j]
    c.save()
    return buf.getvalue()


def test_page_ranges():
    assert vd.parse_page_ranges("1-3, 5", 8) == [0, 1, 2, 4]
    assert vd.parse_page_ranges("6-", 8) == [5, 6, 7]
    for bad in ("0", "9", "a-b", ""):
        try:
            vd.parse_page_ranges(bad, 8)
        except ValueError:
            continue
        raise AssertionError(bad)


def test_text_pdf_path_and_vietnamese():
    pdf = _make_text_pdf()
    kind, res = pe.convert_pdf(pdf)
    assert kind == "text" and res[0]["method"] == "text"
    texts = [t for it in res[0]["items"] if it["type"] == "text" for _, t in it["segments"]]
    assert SAMPLE in texts, texts
    tbl = [it for it in res[0]["items"] if it["type"] == "table"][0]
    assert tbl["cells"][1] == ["1", "Vòng bi 22210 CA", "04"], tbl["cells"]
    assert all(unicodedata.is_normalized("NFC", t) for t in texts)


def test_xlsx_numbers_dates_and_unicode():
    item = {"type": "table", "y": 0, "x": 0, "x_edges": [], "spans": [], "header_rows": 1,
            "cells": [["STT", "Tên", "Số lượng", "Ngày", "Đơn giá"],
                      ["1", SAMPLE, "04", "05/09/2026", "1.250.000"],
                      ["2", "Phớt", "12", "16/09/2026", "2.500,5"],
                      ["ổ", "= lỗi OCR", "12", "17/09/2026", "100"],
                      ["4", "Khuyết cáp", "12", "18/09/2026", "100"],
                      ["5", "Đầu cos", "12", "19/09/2026", "100"]]}
    data = pe.build_workbook([{"page": 1, "method": "ocr", "angle": 0, "width": 2480, "items": [item]}])
    ws = openpyxl.load_workbook(io.BytesIO(data)).active
    assert ws["A2"].value == 1 and isinstance(ws["A2"].value, int)           # số, không phải chữ
    assert ws["B2"].value == SAMPLE                                            # dấu tiếng Việt nguyên vẹn
    assert ws["C2"].value == 4 and ws["C2"].number_format == "00"             # giữ số 0 đầu
    assert ws["D2"].value.day == 5 and ws["D2"].number_format == "dd/mm/yyyy"  # ngày đúng định dạng
    assert ws["E2"].value == 1250000 and ws["E3"].value == 2500.5
    assert ws["B4"].value == "= lỗi OCR" and ws["B4"].data_type == "s"        # không bị hiểu là công thức
    assert ws["A4"].value == "ổ"                                               # ô OCR sai giữ chữ, không mất dữ liệu


def test_scan_detect_and_table_structure():
    """Mẫu scan thật (BM 02.08): nhận ra là scan, bảng 13x8, đọc đúng các giá trị chính."""
    sample = ROOT / "samples" / "mau_16-9.pdf"
    if not sample.exists():
        print("bỏ qua: thiếu file mẫu")
        return
    doc = pymupdf.open(str(sample))
    assert ou.detect_pdf_kind(doc) == "scan"
    kind, res = pe.convert_pdf(sample.read_bytes(), pages=[0])
    tbl = [it for it in res[0]["items"] if it["type"] == "table"][0]
    assert (len(tbl["cells"]), len(tbl["cells"][0])) == (13, 8), (len(tbl["cells"]), len(tbl["cells"][0]))
    body = [r[0] for r in tbl["cells"][1:]]
    assert body.count("1") + body.count("2") + body.count("3") >= 3, body
    qty = [r[3] for r in tbl["cells"][1:]]
    assert qty.count("04") >= 3 and qty.count("12") == 3, qty
    joined = " ".join(c for r in tbl["cells"] for c in r)
    assert "Phớt" in joined and "Vòng" in joined, joined


def _make_pages_pdf(n=6) -> bytes:
    """PDF n trang, mỗi trang ghi 'Trang k' để kiểm tra thứ tự sau khi tách."""
    import pymupdf
    d = pymupdf.open()
    for i in range(n):
        p = d.new_page()
        p.insert_text((72, 100), f"Trang {i + 1}", fontsize=24)
    return d.tobytes()


def test_splitter_groups_and_ranges():
    import pdf_splitter as sp
    assert sp.groups_from_breaks({1, 3}, 6) == [(0, 1), (2, 3), (4, 5)]
    assert sp.breaks_all(4) == {0, 1, 2}
    assert sp.breaks_every(3, 8) == {2, 5}
    assert sp.breaks_from_ranges("1-3, 4, 5-8", 8) == {2, 3}
    for bad in ("1-3, 5-8", "2-8", "1-3, 3-8", "1-9", "x"):
        try:
            sp.breaks_from_ranges(bad, 8)
        except ValueError:
            continue
        raise AssertionError(bad)


def test_splitter_output_rotate_delete_reorder_zip():
    import zipfile
    import pymupdf
    import pdf_splitter as sp
    pdf = _make_pages_pdf(6)
    order = [0, 2, 1, 4, 5]  # đã xóa trang 4 (gốc), đổi chỗ trang 2 và 3
    parts = sp.split_pdf(pdf, order, {0: 90}, sp.groups_from_breaks({1}, len(order)))
    assert [c for _, c in parts] == [2, 3]
    d1 = pymupdf.open(stream=parts[0][0], filetype="pdf")
    assert "Trang 1" in d1[0].get_text() and "Trang 3" in d1[1].get_text()   # đúng thứ tự mới
    assert d1[0].rotation == 90 and d1[1].rotation == 0                       # xoay đúng trang
    d2 = pymupdf.open(stream=parts[1][0], filetype="pdf")
    assert [("Trang %d" % k) in d2[i].get_text() for i, k in enumerate((2, 5, 6))] == [True] * 3
    used = set()
    names = [sp.safe_name("Phiếu lĩnh vật tư – Đặng Thị Hương", used), sp.safe_name("Phiếu lĩnh vật tư – Đặng Thị Hương", used),
             sp.safe_name('a/b:c?.pdf', used)]
    assert names == ["Phiếu lĩnh vật tư – Đặng Thị Hương.pdf", "Phiếu lĩnh vật tư – Đặng Thị Hương_2.pdf", "a_b_c_.pdf"], names
    z = zipfile.ZipFile(io.BytesIO(sp.make_zip([(names[0], parts[0][0]), (names[1], parts[1][0])])))
    assert z.namelist()[0] == names[0]                                          # tên tiếng Việt trong zip nguyên vẹn


def test_select_groups_and_range_text():
    import pdf_splitter as sp
    import validators as vd
    groups = [(0, 1), (2, 3), (4, 5)]
    order = [0, 2, 1, 4, 5, 6]
    assert sp.selected_pages(groups, order, [True, False, True]) == [0, 2, 5, 6]   # R23/R24: chỉ nhóm được tích
    assert sp.selected_pages(groups, order, [False, False, False]) == []
    assert sp.pages_to_range_text([0, 1, 2, 4, 7, 8]) == "1-3, 5, 8-9"
    assert sp.pages_to_range_text([3]) == "4"
    assert vd.parse_page_ranges(sp.pages_to_range_text([0, 1, 2, 4]), 10) == [0, 1, 2, 4]   # khứ hồi với ô nhập trang


def test_tsv_parse_and_engine_agree():
    """Bộ máy tesserocr cho kết quả gần như pytesseract (>=95%) trên dòng chữ Việt in rõ; phân tích TSV đúng."""
    import os
    import numpy as np
    import cv2
    from PIL import Image, ImageDraw, ImageFont
    import ocr_utils as ou
    d = ou._tsv_to_dict("level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n"
                        "1\t1\t0\t0\t0\t0\t0\t0\t100\t50\t-1\t\n5\t1\t1\t1\t1\t1\t10\t5\t40\t20\t91.5\tPhiếu\n")
    assert d["text"] == ["", "Phiếu"] and d["left"][1] == 10 and d["conf"][1] == 91.5
    font = None
    for f in ("fonts/DejaVuSans.ttf", "fonts/NotoSans-Regular.ttf"):
        if os.path.exists(f):
            font = ImageFont.truetype(f, 34)
            break
    if font is None:
        print("bỏ qua: thiếu font")
        return
    im = Image.new("L", (1500, 70), 255)
    ImageDraw.Draw(im).text((10, 12), "Phiếu lĩnh vật tư – Đặng Thị Hương – Quyết định số 12/QĐ-TV", font=font, fill=0)
    g = np.array(im)
    if ou.tesserocr is None:
        print("bỏ qua: chưa cài tesserocr")
        return
    os.environ["PDF_OCR_ENGINE"] = "pytesseract"
    a = ou.ocr_text(g, psm=7)
    os.environ["PDF_OCR_ENGINE"] = "tesserocr"
    b = ou.ocr_text(g, psm=7)
    os.environ.pop("PDF_OCR_ENGINE")
    import difflib
    assert difflib.SequenceMatcher(None, a, b).ratio() >= 0.95, (a, b)
    assert "Quyết định số 12/QĐ-TV" in b and "Đặng" in b, b   # dấu lẻ có thể lệch giữa hai phiên bản Tesseract


def test_title_key_fuzzy():
    import pdf_splitter as sp
    assert sp.title_key("CỘNG HÒA\nBIÊN BẢN KIỂM TRA\nXÁC ĐỊNH") == "KIEM TRA"
    assert sp.title_key("BUEN BẢN KIEM TRA XÁC") == "KIEM TRA"
    assert sp.looks_like_first_page("CỘNG HOA XÃ HỘI CHỦ NGHĨA")
    assert not sp.looks_like_first_page("Chức vụ: Nhân viên Ban KTVTAT\nSố lượng 04")


def _tiny_png() -> bytes:
    import cv2
    import numpy as np
    a = np.zeros((40, 80, 4), np.uint8)
    cv2.line(a, (5, 35), (75, 5), (160, 0, 0, 255), 3)
    return cv2.imencode(".png", a)[1].tobytes()


def _model_with_mark():
    return [{"page": 1, "method": "ocr", "angle": 0, "width": 2480, "items": [
        {"type": "text", "y": 200, "x": 600, "w": 1200, "h": 50, "conf": 95, "segments": [(600, SAMPLE.upper())]},
        {"type": "text", "y": 300, "x": 200, "w": 900, "h": 50, "conf": 95, "segments": [(200, SAMPLE)]},
        {"type": "table", "y": 400, "x": 200, "x_edges": [200, 500, 1500, 2000], "header_rows": 1, "spans": [],
         "cells": [["STT", "Tên vật tư", "Số lượng"], ["1", "Vòng bi 22210 CA", "04"], ["2", "Phớt", "12"]]},
        {"type": "image", "kind": "chữ ký", "y": 900, "x": 1500, "w": 80, "h": 40, "png": _tiny_png()},
    ]}]


def test_word_output_vietnamese_table_and_mark():
    import pdf_to_word as pw
    from docx import Document
    data = pw.build_docx(_model_with_mark())
    d = Document(io.BytesIO(data))
    texts = [p.text for p in d.paragraphs]
    assert SAMPLE in texts and SAMPLE.upper() in texts, texts                  # dấu tiếng Việt nguyên vẹn
    assert d.tables[0].cell(1, 1).text == "Vòng bi 22210 CA" and d.tables[0].cell(2, 2).text == "12"
    assert d.styles["Normal"].font.name == "Times New Roman"
    xml = d.element.xml
    assert "<wp:anchor" in xml and "w:eastAsia=\"Times New Roman\"" in xml     # ảnh nổi + font cho tiếng Việt
    off = pw.build_docx([{**_model_with_mark()[0], "items": [dict(i, keep=False) if i["type"] == "image" else i
                                                              for i in _model_with_mark()[0]["items"]]}])
    assert "<wp:anchor" not in Document(io.BytesIO(off)).element.xml          # bỏ chọn 'Giữ' thì không có ảnh


def test_excel_output_keeps_mark_image():
    data = pe.build_workbook(_model_with_mark())
    ws = openpyxl.load_workbook(io.BytesIO(data)).active
    assert len(ws._images) == 1 and ws["A3"].value is not None


def test_mark_detection_synthetic():
    """Con dấu đỏ và nét ký đen được tách thành ảnh; chữ in rõ ràng thì không."""
    import cv2
    import numpy as np
    import mark_utils as mk
    img = np.full((3000, 2400, 3), 255, np.uint8)
    cv2.circle(img, (800, 1500), 150, (30, 30, 220), 8)                       # con dấu đỏ (BGR)
    cv2.circle(img, (800, 1500), 90, (30, 30, 220), 5)
    pts = np.array([[1500, 1700], [1560, 1500], [1620, 1750], [1700, 1480], [1800, 1720], [1880, 1560]], np.int32)
    cv2.polylines(img, [pts], False, (20, 20, 20), 6)                         # nét ký đen
    cv2.putText(img, "GIAO", (300, 600), cv2.FONT_HERSHEY_TRIPLEX, 3.5, (0, 0, 0), 6)  # chữ in
    binary = cv2.threshold(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)[1]
    z = np.zeros_like(binary)
    marks = mk.detect_marks(img, binary, [], [], z, z)
    kinds = sorted(m["kind"] for m in marks)
    assert len(marks) == 2 and any("màu" in k for k in kinds) and "chữ ký" in kinds, kinds
    assert all(m["png"][:4] == b"\x89PNG" for m in marks)


def test_office_to_pdf_vietnamese_fonts_embedded():
    """Word (Times New Roman) và Excel -> PDF: đủ dấu tiếng Việt, font được nhúng (R12, R13, R3)."""
    import office_to_pdf as op
    import pymupdf
    from docx import Document
    from docx.oxml.ns import qn
    d = Document()
    d.styles["Normal"].font.name = "Times New Roman"
    d.styles["Normal"].element.rPr.rFonts.set(qn("w:eastAsia"), "Times New Roman")
    d.add_paragraph(SAMPLE)
    d.add_paragraph("ƯƠẰẲẴẶỆỒỔỖỘỜỞỠỢỪỬỮỰ ưăâêôơ đ Đ ỳỷỹỵ")
    b = io.BytesIO()
    d.save(b)
    pdf = op.convert_to_pdf(b.getvalue(), "mau.docx")
    info = op.inspect_pdf(pdf, op.source_text(b.getvalue(), "mau.docx"))
    assert info["pages"] == 1 and info["all_embedded"] and not info["missing_chars"], info
    assert SAMPLE in pymupdf.open(stream=pdf, filetype="pdf")[0].get_text().replace("\n", " ")

    wb = openpyxl.Workbook()
    wb.active["A1"] = SAMPLE
    wb.active["A2"] = 1234.5
    x = io.BytesIO()
    wb.save(x)
    pdf2 = op.convert_to_pdf(x.getvalue(), "mau.xlsx")
    info2 = op.inspect_pdf(pdf2, op.source_text(x.getvalue(), "mau.xlsx"))
    assert info2["all_embedded"] and not info2["missing_chars"], info2
    assert SAMPLE in pymupdf.open(stream=pdf2, filetype="pdf")[0].get_text()
    assert op.check_upload("a.pdf", 10) and op.check_upload("a.docx", 10) is None


def test_roundtrip_word_pdf_word_text():
    """Word -> PDF (LibreOffice) rồi PDF -> Excel đường có lớp chữ: dấu không đổi."""
    import office_to_pdf as op
    from docx import Document
    d = Document()
    d.styles["Normal"].font.name = "Times New Roman"
    d.add_paragraph(SAMPLE)
    b = io.BytesIO()
    d.save(b)
    pdf = op.convert_to_pdf(b.getvalue(), "mau.docx")
    kind, res = pe.convert_pdf(pdf)
    assert kind == "text"
    txt = " ".join(t for it in res[0]["items"] if it["type"] == "text" for _, t in it["segments"])
    assert SAMPLE.split(" – ")[0] in txt, txt


# ------------------------------------------------------------ dịch (R25–R29), dùng dịch vụ GIẢ (không gọi Internet)
def _fake_http(calls):
    def fake(url, params):
        calls.append(url)
        if "mymemory" in url:
            return {"responseData": {"translatedText": "VI " + params["q"]}, "responseStatus": 200}
        return [[["GG " + params["q"], params["q"]]]]
    return fake


def _make_en_pdf() -> bytes:
    """PDF tiếng Anh: đoạn văn, bản vẽ vector (có đường tròn), ảnh raster, bảng 3 cột."""
    from PIL import Image, ImageDraw
    from reportlab.lib import colors
    from reportlab.platypus import Table, TableStyle
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    W, H = A4
    c.setFont("Helvetica", 11)
    for i, l in enumerate(["The rubber tyred gantry crane must be inspected every 250 hours,",
                           "Check the wire rope and the hydraulic cylinder before operation."]):
        c.drawString(50, H - 100 - 15 * i, l)
    c.rect(120, H - 330, 300, 160)
    c.circle(200, H - 210, 25)
    c.line(120, H - 330, 420, H - 170)
    im = Image.new("RGB", (300, 180), (230, 240, 255))
    ImageDraw.Draw(im).ellipse((40, 30, 260, 150), outline=(200, 0, 0), width=6)
    b = io.BytesIO()
    im.save(b, "PNG")
    c.drawImage(__import__("reportlab.lib.utils", fromlist=["ImageReader"]).ImageReader(io.BytesIO(b.getvalue())),
                150, H - 560, width=240, height=144)
    t = Table([["No.", "Part", "Qty"], ["1", "Brake pad", "4"], ["2", "Fuel filter", "2"]], colWidths=[40, 200, 60])
    t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.8, colors.black)]))
    t.wrapOn(c, W, H)
    t.drawOn(c, 50, H - 700)
    c.save()
    return buf.getvalue()


def test_translate_chunks_glossary_cache_fallback():
    import translate_utils as tu
    long = " ".join(f"Sentence number {i} is here." for i in range(60))
    ch = tu.split_chunks(long, 400)
    assert all(len(c.encode()) <= 400 for c in ch) and " ".join(ch) == long
    assert all(len(c.encode()) <= 400 for c in tu.split_chunks("漢" * 500, 400))
    g = tu.apply_glossary("Check the safe working load and SWL.", "en", "vi")
    assert g.count("(SWL)") == 2 and "tải trọng làm việc an toàn" in g  # không thay lồng nhau
    calls: list = []
    tu.HTTP = _fake_http(calls)
    cache: dict = {}
    out, st = tu.translate_strings(["Brake pad", "12/05/2026", "Brake pad"], "en", "vi", "mymemory", cache=cache)
    assert out[1] == "12/05/2026" and out[0] == out[2] and len(calls) == 1
    out2, st2 = tu.translate_strings(["Brake pad"], "en", "vi", "mymemory", cache=cache)
    assert len(calls) == 1 and st2.cached == 1  # bộ nhớ đệm
    # MyMemory hết hạn mức -> chuyển sang Google
    def quota(url, params):
        if "mymemory" in url:
            return {"responseData": {"translatedText": "MYMEMORY WARNING: YOU USED ALL"}, "responseStatus": 429}
        return [[["GG " + params["q"], params["q"]]]]
    tu.HTTP = quota
    out3, st3 = tu.translate_strings(["Spreader"], "en", "vi", "auto")
    assert out3[0].startswith("GG ") and st3.fallback
    try:
        tu.translate_strings(["Spreader"], "en", "vi", "mymemory")
        raise AssertionError("phải báo hết hạn mức")
    except tu.QuotaExceeded:
        pass


def test_translate_figures_text_pdf_and_docx_vietnamese():
    import translate_doc as td
    import translate_utils as tu
    kind, res = pe.convert_pdf(_make_en_pdf(), lang="en", figures=True)
    kinds = [i["type"] + ("-fig" if i.get("figure") else "") for i in res[0]["items"]]
    assert kinds.count("image-fig") == 2, kinds       # bản vẽ vector (không bị nhầm là bảng) + ảnh raster
    assert kinds.count("table") == 1                    # bảng thật vẫn là bảng
    pages, strings = td.extract(res)
    assert any("hydraulic cylinder" in s["src"] and "250 hours" in s["src"] for s in strings)  # gộp dòng thành đoạn
    tu.HTTP = _fake_http([])
    out, _ = tu.translate_strings([s["src"] for s in strings], "en", "vi", "mymemory")
    assert any("cẩu khung bánh lốp (RTG)" in o for o in out)  # thuật ngữ
    for s, o in zip(strings, out):
        s["dst"] = o + " – Đặng Thị Hương"
    from docx import Document
    d = Document(io.BytesIO(td.build_docx(pages, strings, "vi")))
    text = "\n".join(p.text for p in d.paragraphs)
    assert "Đặng Thị Hương" in text and len(d.inline_shapes) == 2 and len(d.tables) == 1


def test_translate_cjk_docx_font_and_ocr_languages():
    import translate_doc as td
    import translate_utils as tu
    assert ou.OCR_LANGS["de"].startswith("deu") and ou.OCR_LANGS["ja"] == "jpn" and ou.OCR_LANGS["zh-CN"] == "chi_sim"
    kind, res = pe.convert_pdf(_make_en_pdf(), lang="en", figures=False)
    pages, strings = td.extract(res)
    for s in strings:
        s["dst"] = "检查钢丝绳"
    xml = __import__("zipfile").ZipFile(io.BytesIO(td.build_docx(pages, strings, "zh-CN"))).read("word/document.xml").decode()
    assert 'w:eastAsia="SimSun"' in xml and "检查钢丝绳" in xml


def test_ocr_german_scan_umlauts():
    """OCR tiếng Đức nhận được ü, ä (model deu đi kèm dự án)."""
    from PIL import Image, ImageDraw, ImageFont
    im = Image.new("RGB", (1654, 400), "white")
    ImageDraw.Draw(im).text((100, 150), "Das Drahtseil für die Prüfung der Tragfähigkeit", font=ImageFont.truetype(
        str(ROOT / "fonts" / "DejaVuSans.ttf"), 44), fill="black")
    b = io.BytesIO()
    im.save(b, "PNG")
    doc = pymupdf.open()
    pg = doc.new_page(width=595, height=842)
    pg.insert_image(pymupdf.Rect(0, 0, 595, 143), stream=b.getvalue())
    kind, res = pe.convert_pdf(doc.tobytes(), lang="de")
    txt = " ".join(t for it in res[0]["items"] if it["type"] == "text" for _, t in it["segments"])
    assert "für" in txt and "Prüfung" in txt, txt
    assert ou.cur_lang() in ("deu+eng", "vie+eng")


# ---------- R33: ô vuông tick ----------
_TICK_ROWS = [("Có nêu gương", True), ("Tham gia đầy đủ", False), ("Đồng ý", True), ("Biểu dương", False)]


def _make_tick_pdf(style: str, side: float = 16, lw: float = 1) -> bytes:
    """4 dòng, mỗi dòng 1 ô vuông: style 'x' = chữ X, 'check' = dấu ✓ vẽ bằng nét, 'fill' = tô đặc."""
    pdfmetrics.registerFont(TTFont("DejaVu", str(ROOT / "fonts" / "DejaVuSans.ttf")))
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.setFont("DejaVu", 12)
    y = 760
    for label, on in _TICK_ROWS:
        c.drawString(60, y, label)
        bx = 60 + c.stringWidth(label, "DejaVu", 12) + 8
        c.setLineWidth(lw)
        c.rect(bx, y - 4, side, side, fill=1 if (on and style == "fill") else 0)
        if on and style == "x":
            c.drawString(bx + 4, y, "X")
        elif on and style == "check":
            c.setLineWidth(1.5)
            c.line(bx + 3, y + 3, bx + 7, y - 1)
            c.line(bx + 7, y - 1, bx + 14, y + 9)
            c.setLineWidth(1)
        y -= 40
    c.save()
    return buf.getvalue()


def _tick_to_scan(pdf: bytes, angle: float = 0.0, jpeg: int = 0, dpi: int = 200) -> bytes:
    import cv2
    import numpy as np
    pm = pymupdf.open(stream=pdf, filetype="pdf")[0].get_pixmap(dpi=dpi)
    img = np.frombuffer(pm.samples, np.uint8).reshape(pm.h, pm.w, pm.n)[:, :, :3].copy()
    if angle:
        m = cv2.getRotationMatrix2D((img.shape[1] / 2, img.shape[0] / 2), angle, 1)
        img = cv2.warpAffine(img, m, (img.shape[1], img.shape[0]), borderValue=(255, 255, 255))
    if jpeg:
        img = cv2.imdecode(cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, jpeg])[1], 1)
    out = pymupdf.open()
    out.new_page(width=595, height=842).insert_image(pymupdf.Rect(0, 0, 595, 842), stream=cv2.imencode(".png", img)[1].tobytes())
    return out.tobytes()


def _tick_symbols(res) -> list[str]:
    return [ch for it in res[0]["items"] if it["type"] == "text" for _, t in it["segments"] for ch in t if ch in "☒☐"]


def test_checkbox_text_layer():
    want = ["☒" if on else "☐" for _, on in _TICK_ROWS]
    for style in ("x", "check", "fill"):
        _, res = pe.convert_pdf(_make_tick_pdf(style))
        assert _tick_symbols(res) == want, (style, _tick_symbols(res))
    txt = [t for it in res[0]["items"] if it["type"] == "text" for _, t in it["segments"]]
    assert any(t.startswith("Có nêu gương ☒") for t in txt), txt  # ô nằm đúng sau nhãn


def test_checkbox_scan():
    want = ["☒" if on else "☐" for _, on in _TICK_ROWS]
    cases = (("x", {}, {"angle": 1.2}), ("check", {}, {"jpeg": 40}), ("fill", {}, {}),
             ("x", {"side": 20, "lw": 0.5}, {"dpi": 300}))  # ô lớn nét mảnh như phiếu thật (bài học: phải thử cả cỡ này)
    for style, mk_kw, kw in cases:
        _, res = pe.convert_pdf(_tick_to_scan(_make_tick_pdf(style, **mk_kw), **kw), force_ocr=True)
        assert res[0]["method"] == "ocr"
        assert _tick_symbols(res) == want, (style, _tick_symbols(res))


def test_checkbox_no_false_positive_on_text():
    """Chữ in đậm tròn (o, ô) và bảng không bị nhận nhầm là ô tick."""
    _, res = pe.convert_pdf(_make_text_pdf())
    assert _tick_symbols(res) == []
    assert any(it["type"] == "table" for it in res[0]["items"])


def test_checkbox_in_word_uses_symbol_font():
    import zipfile
    import pdf_to_word as pw
    _, res = pe.convert_pdf(_make_tick_pdf("x"))
    xml = zipfile.ZipFile(io.BytesIO(pw.build_docx(res))).read("word/document.xml").decode()
    assert "☒" in xml and "☐" in xml and "Segoe UI Symbol" in xml


def test_checkbox_faint_mark_asks_review():
    """Dấu mờ/nhỏ trong ô: vẫn xuất ký hiệu nhưng đưa vào danh sách hỏi lại kèm ảnh gốc (R31)."""
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.setFont("Helvetica", 12)
    c.drawString(60, 760, "Co neu guong")
    c.rect(170, 756, 16, 16)
    c.circle(178, 764, 1.7, stroke=0, fill=1)
    c.save()
    _, res = pe.convert_pdf(_tick_to_scan(buf.getvalue()), force_ocr=True)
    flagged = [it for it in res[0]["items"] if it["type"] == "text" and it.get("conf", 100) < pe.REVIEW_CONF and it.get("crop")]
    assert flagged and any("☒" in t for _, t in flagged[0]["segments"])


# ---------------------------------------------------------------- biểu mẫu + suy luận + ghi nhớ (R34–R38)
def _tpl_table(rows, tpl):
    """Bảng 26 cột giả lập: 2 dòng tiêu đề rỗng + các dòng (stt, tên, giờ, {cột: giá trị})."""
    nc = tpl["ncols"]
    cells = [[""] * nc for _ in range(2)]
    for kind, stt, name, hrs, vals in rows:
        r = [""] * nc
        r[0], r[1], r[2] = stt, name, hrs
        for c, v in vals.items():
            r[c] = v
        cells.append(r)
    return {"type": "table", "cells": cells, "spans": [], "header_rows": 2, "review": [], "conf": {}}


def test_template_repairs_names_hours_counts(tmp_path, monkeypatch):
    import template_utils as tu
    monkeypatch.setenv("PDF_TOOL_MEMORY_DIR", str(tmp_path))
    t = tu.load_templates()[0]
    assert tu.norm_hours("17054/117") == ("17.054 / 117", True)
    assert tu.norm_hours("24.790 / +36")[0] == "24.790 / 36"
    assert not tu.norm_hours("35.3:0/324")[1]  # thiếu chữ số: phải hỏi lại, không đoán
    it = _tpl_table([("", "313", "RTG2I", "14.290 /88", {4: "l", 14: "I0", 25: "3"}),
                     ("", "3.14", "KTG 22", "14750/69", {4: "]"}),
                     ("", "3.15", ". RTG23", "15.520/65", {4: "1"})], t)
    tu.refine(t, it)
    got = [(r[0], r[1], r[2], r[4], r[14]) for r in it["cells"][2:]]
    assert got == [("3.13", "RTG 21", "14.290 / 88", "1", "10"), ("3.14", "RTG 22", "14.750 / 69", "1", ""),
                   ("3.15", "RTG 23", "15.520 / 65", "1", "")]
    assert it["cells"][0][1] == "Phương tiện thiết bị, công cụ xếp dỡ" and it["cells"][1][5] == "Cấp II"
    assert it["tpl"]["part"] == 1 and it["tpl"]["fixed"] > 0


def _sum_table(rows, conf=None):
    """Bảng giả lập đã gán loại dòng: rows = [(loại, {cột: giá trị})]; dùng cho kiểm thử suy luận cộng."""
    cells, kinds = [[""] * 26, [""] * 26], ["header", "header"]
    for k, vals in rows:
        r = [""] * 26
        for c, v in vals.items():
            r[c] = v
        cells.append(r)
        kinds.append(k)
    return {"type": "table", "cells": cells, "kinds": kinds, "spans": [], "header_rows": 2, "review": [],
            "conf": conf or {}, "tpl": {"part": 1, "ngroups": sum(1 for k in kinds if k == "total")}}


def test_reason_confirmed_by_sum_drops_low_conf_flag():
    """Số đã được dòng Cộng và Tổng cộng xác nhận thì không hỏi lại dù máy đọc độ tin cậy thấp (R41)."""
    import template_utils as tu
    it = _sum_table([("item", {11: "20"}), ("item", {11: "29"}), ("total", {11: "49"}), ("grand", {11: "49"})])
    it["review"] = [{"r": 2, "c": 11, "conf": 55, "text": "20", "why": "máy đọc chưa chắc (55%)"}]
    st = tu.crosscheck([{"items": [it]}])
    assert it["review"] == [] and st["confirmed"] == 1 and st["asked"] == 0


def test_reason_total_is_witnessed_by_grand_total():
    """Cộng nhóm 1 lệch, nhưng Tổng cộng khớp tổng các dòng nhóm -> chính ô Cộng đọc sai: gợi ý số đúng (R41)."""
    import template_utils as tu
    it = _sum_table([("item", {11: "20"}), ("item", {11: "29"}), ("total", {11: "42"}),
                     ("item", {11: "10"}), ("total", {11: "10"}), ("grand", {11: "59"})])
    st = tu.crosscheck([{"items": [it]}])
    rv = [v for v in it["review"] if v["c"] == 11]
    assert len(rv) == 1 and rv[0]["r"] == 4 and rv[0]["suggest"] == "49" and "Tổng cộng" in rv[0]["why"]
    assert it["cells"][4][11] == "42"  # không tự sửa
    assert st["suggested"] == 1


def test_reason_item_cell_misread_suggested():
    """Cộng được Tổng cộng xác nhận mà các dòng cộng lệch -> một ô dòng đọc sai; gợi ý ô hợp lý nhất (R41)."""
    import template_utils as tu
    it = _sum_table([("item", {11: "35"}), ("item", {11: "10"}), ("total", {11: "48"}),
                     ("item", {11: "10"}), ("total", {11: "10"}), ("grand", {11: "58"})],
                    conf={(3, 11): 90, (2, 11): 40})
    tu.crosscheck([{"items": [it]}])
    sug = [v for v in it["review"] if v.get("suggest") is not None]
    assert len(sug) == 1 and sug[0]["r"] == 2 and sug[0]["suggest"] == "38"


def test_reason_asks_with_candidates_when_no_evidence():
    """Không có Tổng cộng làm chứng: không tự quyết, hỏi lại và nêu khả năng (R42)."""
    import template_utils as tu
    it = _sum_table([("item", {25: "3"}), ("item", {25: "3"}), ("total", {25: "12"})])
    st = tu.crosscheck([{"items": [it]}])
    assert st["asked"] >= 1 and st["suggested"] == 0
    assert any(v["c"] == 25 and "cộng" in v["why"].lower() for v in it["review"])


def test_reason_cols_3_4_joined():
    import template_utils as tu
    it = _sum_table([("item", {4: "1"}), ("item", {3: "1"}), ("total", {3: "2"})])
    tu.crosscheck([{"items": [it]}])
    assert not any(v["c"] in (3, 4) for v in it["review"])


def test_anchored_name_not_flagged():
    """Dòng có tên máy đọc kém nhưng nằm giữa hai dòng đúng trình tự danh sách mẫu thì không hỏi lại tên (R40)."""
    import template_utils as tu
    t = tu.load_templates()[0]
    it = _tpl_table([("", "3.11", "RTG 19", "21.399 / 169", {4: "1"}), ("", "3.12", "R7G ZO", "20.041 / 171", {4: "1"}),
                     ("", "3.13", "RTG 21", "14.290 / 88", {4: "1"})], t)
    tu.refine(t, it)
    assert it["cells"][3][1] == "RTG 20"
    assert not any(v["r"] == 3 and v["c"] == 1 for v in it["review"])


def test_template_hours_not_below_last_month_and_memory(tmp_path, monkeypatch):
    import template_utils as tu
    monkeypatch.setenv("PDF_TOOL_MEMORY_DIR", str(tmp_path))
    t = tu.load_templates()[0]
    tu.save_learned([{"template_id": t["id"], "kind": "hours", "wrong": "RTG 33", "right": "2.046 / 35"},
                     {"template_id": t["id"], "kind": "row", "wrong": "RTG 99", "right": "3.27|3"}])
    mem = tu.load_memory()
    it = _tpl_table([("", "3.25", "RTG 33", "2.000 / 35", {4: "1"}),
                     ("", "3.26", "RTG 34", "22.209 / 194", {4: "1"}),
                     ("", "3.27", "RTG 99", "100 / 5", {4: "1"})], t)
    tu.refine(t, it, mem)
    assert any(v["r"] == 2 and v["c"] == 2 and "tháng trước" in v["why"] for v in it["review"])
    assert it["cells"][4][1] == "RTG 99"  # phương tiện mới người dùng đã ghi nhớ: nhận ra
    assert not any(v["r"] == 4 and v["c"] == 1 for v in it["review"])


def test_template_learn_from_user_correction(tmp_path, monkeypatch):
    import template_utils as tu
    monkeypatch.setenv("PDF_TOOL_MEMORY_DIR", str(tmp_path))
    t = tu.load_templates()[0]
    rows = [("", "3.11", "RTG 19", "21.399 / 169", {4: "1"}), ("", "3.12", "RTG 20", "20.041 / 171", {5: "1"}),
            ("", "313", "RTG2I", "14.290 / 88", {4: "1"})]
    it = _tpl_table(rows, t)
    tu.refine(t, it)
    assert (it["cells"][4][0], it["cells"][4][1]) == ("3.13", "RTG 21")  # đã sửa theo danh sách mẫu
    it["cells"][3][2] = "20.047 / 171"  # người dùng sửa giờ/km
    items = tu.learn_items([{"items": [it]}])
    assert any(i["kind"] == "row" and i["wrong"] == "RTG 19" for i in items)
    assert any(i["kind"] == "hours" and i["wrong"] == "RTG 20" and i["right"] == "20.047 / 171" for i in items)
    assert not any(i["kind"] == "count" for i in items)  # số đếm đổi theo tháng, không học
    tu.save_learned(items)
    it2 = _tpl_table([("", "3.11", "RTG 19", "21.000 / 169", {4: "1"}), ("", "3.12", "RTG 20", "20.000 / 171", {5: "1"})], t)
    tu.refine(t, it2, tu.load_memory())
    assert any(v["r"] == 3 and v["c"] == 2 and "tháng trước" in v["why"] for v in it2["review"])  # 20.000 < 20.047


def test_template_grid_match_and_overlap_merge():
    import template_utils as tu
    t = tu.load_templates()[0]
    xs = [int(3128 * f) + 200 for f in t["col_frac"]]
    assert tu.match_grid(xs)["id"] == t["id"]
    assert tu.match_grid([0, 100, 200, 300]) is None
    assert tu.clean_spans([(9, 0, 1, 2), (9, 1, 1, 3), (0, 0, 1, 1)], 12, 5) == [(0, 0, 1, 1), (9, 0, 1, 2)]  # ô gộp không chồng nhau
    assert pe._merge_overlapping([(207, 306, 2440, 273), (1100, 304, 2245, 272), (200, 900, 500, 300)]) == \
        [(207, 304, 3138, 275), (200, 900, 500, 300)]


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("Đạt:", name)


def test_word_landscape_for_wide_scan():
    """Trang scan nằm ngang -> Word cũng nằm ngang, bảng có chiều cao hàng theo bản gốc."""
    import io, docx
    import pdf_to_word as pw
    cells = [["Stt", "Tên"], ["1", "RTG 05"]]
    it = {"type": "table", "y": 100, "x": 100, "h": 100, "x_edges": [100, 300, 900], "y_edges": [100, 150, 200],
          "cells": cells, "spans": [(r, c, 1, 1) for r in range(2) for c in range(2)], "header_rows": 1, "review": []}
    res = [{"page": 1, "method": "ocr", "angle": 0, "width": 3508, "height": 2480, "items": [it]}]
    d = docx.Document(io.BytesIO(pw.build_docx(res)))
    s = d.sections[0]
    assert s.page_width > s.page_height
    assert d.tables[0].cell(1, 1).text == "RTG 05"


def test_template_variants_v220_epl_equivalent():
    """Bản biểu mẫu BM 01.01 (11/2026: EPL0/EPL3, Giờ máy) và bản T10 (V220 0/V220 3) là cùng một mẫu, nhận đúng từng bản."""
    import template_utils as tu
    old, new = tu.load_templates()[:2]
    assert old["id"] == new["id"] and new.get("variant") == "bm_2026"          # dùng chung danh sách phương tiện + ghi nhớ
    assert new["header"][1][13] == "Mỡ EPL0 (Kg)" and old["header"][1][13] == "Mỡ V220 0 (Kg)"
    assert len(new["rows"]) == len(old["rows"]) == 139
    hd = lambda t: [list(t["header"][0]), list(t["header"][1])]
    assert tu.match_cells(hd(new)) is new and tu.match_cells(hd(old)) is old   # PDF có lớp chữ
    grid = lambda t: [int(x * 10000) for x in t["col_frac"]]
    assert tu.match_grid(grid(new)) is new and tu.match_grid(grid(old)) is old  # PDF scan (lưới cột)
    assert tu.match_cells([["a"] * 26]) is None


def test_reason_positional_total_row():
    """Dòng Cộng bị OCR thành chữ rác nhưng đứng đúng vị trí giữa 2 dòng đã định vị -> vẫn nhận là dòng Cộng (R40)."""
    import template_utils as tu
    t = tu.load_templates()[0]
    seq = tu.known_seq(t, None)
    i = next(k for k, e in enumerate(seq) if e["kind"] == "total")
    rows = [("", e["stt"], e["name"], "1.000 / 1", {4: "1"}) for e in seq[i - 3:i]]
    rows += [("", "", "Ir;", "", {4: "1", 14: "12"}), ("", seq[i + 1]["stt"], seq[i + 1]["name"], "", {})]
    it = _tpl_table(rows, t)
    tu.refine(t, it)
    assert it["kinds"][5] == "total" and it["cells"][5][1] == "Cộng"


def test_reason_empty_total_filled_not_asked():
    """Ô Cộng/Tổng cộng đọc ra trống mà các dòng có số -> máy tự điền kèm ghi chú 'suy ra', không hỏi (R41)."""
    import template_utils as tu
    it = _sum_table([("item", {11: "20"}), ("item", {11: "29"}), ("total", {}), ("grand", {})])
    st = tu.crosscheck([{"items": [it]}])
    assert it["cells"][4][11] == "49" and it["cells"][5][11] == "49"
    assert st["inferred"] == 2 and not it["review"] and len(it["inferred"]) == 2


def test_color_mask_keeps_tinted_text_erases_signature():
    """Chữ in ám màu nhẹ (JPEG) không bị xóa thủng; mảng bút bi lớn và dấu đỏ vẫn bị xóa (R45)."""
    import numpy as np
    import ocr_utils as ou
    img = np.full((200, 400, 3), 255, np.uint8)
    img[20:50, 10:20] = (70, 62, 55)                 # nét chữ đen ám màu nhẹ (bão hòa ≈ 55–65), nhỏ lẻ
    img[30:33, 12:15] = (80, 68, 58)                 # vài điểm ám màu hơi đậm hơn nhưng nhỏ lẻ
    img[100:160, 100:180] = (110, 98, 85)            # mảng chữ ký bút bi xanh-đen (lớn, ám màu nhẹ)
    img[20:80, 300:380] = (60, 60, 230)              # dấu đỏ
    out = ou.remove_color_marks(img)
    assert (out[20:50, 10:20] < 200).all()           # chữ còn nguyên
    assert (out[100:160, 100:180] == 255).all()      # chữ ký bị xóa khỏi ảnh OCR
    assert (out[20:80, 300:380] == 255).all()        # dấu đỏ bị xóa


def test_part2_names_from_known_list():
    """Phần 2 (bảng vật tư): Stt + tên loại phương tiện lấy theo danh sách đã biết dù OCR đọc rác (R46)."""
    import template_utils as tu
    t = tu.load_templates()[0]
    cells = [["" for _ in range(3)] for _ in range(2)] + [["J", "Forklft 3.5-5 T", "P550880"], ["4", "Hiếu 10T,", ""],
                                                           ["ở", "Forklift 3OT", ""], ["0", "RIG", ""]]
    spans = [(r, c, 1, 1) for r in range(2, 6) for c in range(3)]
    it = {"cells": cells, "spans": spans, "review": [{"r": 2, "c": 1, "conf": 40, "text": "x", "why": "x"}]}
    n = tu._fix_part2_names(it, t["part2_names"])
    assert [row[:2] for row in cells[2:]] == [["3", "Forklift 3.5-5 T"], ["4", "Forklift 10T, E78"], ["5", "Forklift 30T"], ["6", "RTG"]]
    assert n == 4 and not it["review"] and cells[2][2] == "P550880"


def test_font_cu_doi_unicode():
    """R4: VNI/TCVN3 → Unicode đúng dấu; nhận diện tên font cũ; trang font cũ không dùng lớp chữ."""
    import font_utils as fu
    assert fu.convert("Phieáu lónh vaät tö – Ñaëng Thò Höông – Quyeát ñònh soá 12/QÑ-TV", "vni") == \
        "Phiếu lĩnh vật tư – Đặng Thị Hương – Quyết định số 12/QĐ-TV"
    assert fu.convert("hép møt tÕt", "tcvn3") == "hộp mứt tết"
    assert fu.convert("Xin chaøo theá giôùi", "vni") == "Xin chào thế giới"
    # mọi chữ Việt có bảng VNI duy nhất, đổi qua lại không mất
    for u, v in fu.VNI_FROM_UNI.items():
        assert fu.convert(v, "vni") == u
    assert fu.classify_font("ABCDEF+VNI-Times") == "vni"
    assert fu.classify_font(".VnTime") == "tcvn3"
    assert fu.classify_font(".VnTimeH") == "tcvn3_upper"
    assert fu.classify_font("TimesNewRoman") is None and fu.classify_font("Arial-BoldMT") is None


def test_fix_docx_font_cu():
    import io
    import font_utils as fu
    from docx import Document
    d = Document()
    r = d.add_paragraph().add_run("Phieáu lónh vaät tö")
    r.font.name = "VNI-Times"
    r2 = d.add_paragraph().add_run("Quyết định")
    r2.font.name = "Times New Roman"
    b = io.BytesIO(); d.save(b)
    out, n = fu.fix_docx(b.getvalue())
    t = [p.text for p in Document(io.BytesIO(out)).paragraphs]
    assert n == 1 and t == ["Phiếu lĩnh vật tư", "Quyết định"]


def test_xlsx_stt_phan_cap_giu_chu():
    """Stt 3.10, 4.40 không bị Excel đổi thành 3.1, 4.4 (lỗi file T10 6/12/2026)."""
    rows = [["1.1", "Tukan 05", "5"], ["3.10", "RTG 18", "10"], ["3.20", "RTG 28", "10"], ["4.40", "15H-02839", "33"]]
    item = {"type": "table", "y": 0, "x": 0, "x_edges": [], "spans": [], "header_rows": 1,
            "cells": [["Stt", "Phương tiện", "Dầu máy (lít)"]] + rows}
    data = pe.build_workbook([{"page": 1, "method": "ocr", "angle": 0, "width": 2480, "items": [item]}])
    ws = openpyxl.load_workbook(io.BytesIO(data)).active
    assert [ws.cell(r, 1).value for r in range(2, 6)] == ["1.1", "3.10", "3.20", "4.40"]
    assert ws["C3"].value == 10 and isinstance(ws["C3"].value, int)  # cột số vẫn là số


def test_color_mask_keeps_dark_bold_digits_on_grey_row():
    """Số in đậm trên dòng Cộng nền xám: điểm tối ám xanh (V ≤ 90) không bị coi là mực màu (R49: 140 -> 110)."""
    import numpy as np
    import ocr_utils as ou
    img = np.full((100, 200, 3), 215, np.uint8)      # nền xám dòng Cộng
    img[30:60, 40:46] = (62, 40, 30)                 # nét số đậm, tối, ám xanh (bão hòa > 85, V ≈ 62)
    img[30:33, 50:60] = (230, 120, 40)               # vệt bút bi xanh sáng nhỏ: vẫn xóa
    out = ou.remove_color_marks(img)
    assert (out[30:60, 40:46] < 120).all()           # nét số còn nguyên
    assert (out[30:33, 50:60] == 255).all()


def test_xlsx_template_numbers_are_numbers():
    """Bảng kế hoạch BD theo mẫu: ô số lẻ loi (380, 340) ghi dạng số, '?' giữ dạng chữ (R49)."""
    hdr = [["Stt", "Phương tiện", "Giờ", "Theo giờ", "Theo tháng", "II", "Dầu hộp số"]] * 2
    item = {"type": "table", "y": 0, "x": 0, "x_edges": [], "spans": [], "header_rows": 2, "tpl": {"part": 1},
            "cells": hdr + [["1.4", "Tukan 10", "1.756 / 175", "", "", "1", "380"], ["", "Cộng", "", "", "", "?", "380"]]}
    data = pe.build_workbook([{"page": 1, "method": "ocr", "angle": 0, "width": 2480, "items": [item]}])
    ws = openpyxl.load_workbook(io.BytesIO(data)).active
    assert ws["G3"].value == 380 and ws["F3"].value == 1 and ws["G4"].value == 380
    assert ws["F4"].value == "?" and ws["C3"].value == "1.756 / 175"


def test_ocr_fix_vietnamese_phrases():
    """R51: khôi phục dấu cụm quen thuộc (chỉ khi chữ cái nền trùng), sửa mã QC/RTG, không sửa từ khác nghĩa."""
    import ocr_fix as of
    cases = {
        "BIEN BẢN NGHIEM THU, BAN GIAO": "BIÊN BẢN NGHIỆM THU, BÀN GIAO",
        "VAT TU LAP LEN PHUONG TIEN": "VẬT TƯ LẮP LÊN PHƯƠNG TIỆN",
        "RTG12 - Chỉ nhánh Cảng Tân Vũ": "RTG12 - Chi nhánh Cảng Tân Vũ",
        "Cảng Hải Phòng tiền hành": "Cảng Hải Phòng tiến hành",
        "KE từ ngày 1 1/09/2026": "Kể từ ngày 11/09/2026",
        "Ông thủy lực 3/8 inch": "Ống thủy lực 3/8 inch",
        "QCI2 QCI10 RTGI0 RTGI 3": "QC12 QC10 RTG10 RTG13",
        "Vòng bị 6309 77/C3": "Vòng bi 6309 ZZ/C3",
        "Án Độ": "Ấn Độ",
        "ĐẠI ĐIỆN BÊN B": "ĐẠI DIỆN BÊN B",
        SAMPLE: SAMPLE,                                                        # câu mẫu không bị đổi
        "Cộng hòa xã hội chủ nghĩa Việt Nam": "Cộng hòa xã hội chủ nghĩa Việt Nam",  # hòa/hoà đều đúng: giữ nguyên
        "mỗi ngày, màu hồng": "mỗi ngày, màu hồng",                             # từ đơn khác nghĩa không bị sửa
        "1. Ông Nguyễn Văn Thôn": "1. Ông Nguyễn Văn Thôn",
        "Cùng nhau lâp biên bản kiểm tra. xác đinh": "Cùng nhau lập biên bản kiểm tra. xác định",  # cụm chồng lên nhau
        "3 . Ong: Lâm Hữu Hải": "3 . Ông: Lâm Hữu Hải",
        "CONG HOA XA HOI CHU NGHIA VIET NAM": "CỘNG HOÀ XÃ HỘI CHỦ NGHĨA VIỆT NAM",
    }
    for src, want in cases.items():
        assert of.fix_text(src) == want, (src, of.fix_text(src), want)
    assert of.clean_word("CÔ*XGTYCOPHẨN", 55) is None and of.clean_word("{", 15) is None
    assert of.clean_word("KTVTAT...~.", 40) == "KTVTAT...." and of.clean_word("VŨ", 0) == "VŨ"
    assert of.clean_word("~~", 95) is None and of.clean_word("*", 95) == "*" and of.clean_word("-", 95) == "-"


def test_cell_two_lines_and_numeric_header():
    """R50: ô thấp có 2 dòng chữ đọc nhiều dòng; cột 'Số lượng' ít dòng vẫn sửa ']'→1, 'ồ'→8."""
    import numpy as np
    one = np.full((100, 300), 255, np.uint8); one[40:70, 20:200] = 0
    two = np.full((110, 300), 255, np.uint8); two[15:45, 20:200] = 0; two[60:90, 20:200] = 0
    assert ou.count_text_lines(one) == 1 and ou.count_text_lines(two) == 2
    assert pe._is_num_header("Số lượng") and pe._is_num_header("STT") and pe._is_num_header("Bảo hành (tháng)")
    assert not pe._is_num_header("Tên vật tư")
    cells = [["Stt", "Số lượng"], ["1", "]"], ["2", "4"], ["3", "4"], ["4", "ồ"]]
    spans = [(r, c, 1, 1) for r in range(5) for c in range(2)]
    blank = np.full((60, 60), 255, np.uint8)
    pe._fix_numeric_columns(cells, spans, {(r, c): blank for r in range(5) for c in range(2)}, 1)
    assert [r[1] for r in cells[1:]] == ["1", "4", "4", "8"], cells


def test_scan_vt_dvsc_quantities_and_headers():
    """R50–R51 trên bản scan thật: tiêu đề bảng 2 dòng (16-9 tr.2), số lượng bảng 4 dòng (23-9 tr.4), tiêu đề có dấu."""
    s16, s23 = ROOT / "samples" / "mau_16-9.pdf", ROOT / "samples" / "mau_23-9.pdf"
    if not (s16.exists() and s23.exists()):
        print("bỏ qua: thiếu file mẫu")
        return
    _, res = pe.convert_pdf(s16.read_bytes(), pages=[1], lang="vi")
    t = [it for it in res[0]["items"] if it["type"] == "table"][0]
    hd = [c.replace("\n", " ") for c in t["cells"][0]]
    assert hd[4] == "Số lượng" and hd[7] == "Bảo hành (tháng)", hd
    assert t["cells"][2][1] == "QC12" and t["cells"][2][2].startswith("Ống thủy lực"), t["cells"][2]
    _, res = pe.convert_pdf(s23.read_bytes(), pages=[2, 3], lang="vi")
    t3 = [it for it in res[0]["items"] if it["type"] == "table"][0]
    t4 = [it for it in res[1]["items"] if it["type"] == "table"][0]
    assert [r[3] for r in t3["cells"][1:]] == ["1", "1", "2", "2", "2", "2", "6", "6"], [r[3] for r in t3["cells"]]
    assert [r[3] for r in t4["cells"][1:]] == ["1", "4", "4", "8"], [r[3] for r in t4["cells"]]
    _, res8 = pe.convert_pdf(s23.read_bytes(), pages=[7], lang="vi")  # R53: nét kẻ dọc mờ ở dòng cuối không gộp ô
    t8 = [it for it in res8[0]["items"] if it["type"] == "table"][0]
    assert t8["cells"][-1][:4] == ["8", "Bép kim phun", "Cái", "6"], t8["cells"][-1]
    texts = [s for it in res[0]["items"] if it["type"] == "text" for _, s in it["segments"]]
    assert "BIÊN BẢN KIỂM TRA" in texts and "VẬT TƯ LẮP LÊN PHƯƠNG TIỆN" in texts, texts[:6]


def test_equipment_match_and_tail_marks():
    """R54–R55: danh mục thiết bị sửa ô đọc nhầm; ký hiệu dấu tích cuối ô bị bỏ, gạch cuối dòng chữ giữ."""
    import ocr_fix as of
    assert pe.match_equipment("R1G2]") == "RTG 21" and pe.match_equipment("QCI2") == "QC 12"
    assert pe.match_equipment("RTG 99") is None and pe.match_equipment("RTG17-RTG18") is None
    for t in ("Bảo dưỡng cấp I ~", "Bảo dưỡng cấp I ©", "Bảo dưỡng cấp I Ỗ", "Bảo dưỡng cấp I -", "Bảo dưỡng cấp I «"):
        assert of.fix_text(t, cell=True) == "Bảo dưỡng cấp I", t
    assert of.fix_text("tại Công ty cổ phần Cảng Hải Phòng -") == "tại Công ty cổ phần Cảng Hải Phòng -"
    assert of.fix_text("theo kế hoạch .") == "theo kế hoạch ." and of.fix_text("Bên A") == "Bên A"
    assert of.fix_text("Miu: BM: 02.03") == "Mẫu: BM: 02.03" and of.fix_text("thiết bị họat động") == "thiết bị hoạt động"


def test_scan_t12_matches_original_cell_by_cell():
    """R56: biên bản nghiệm thu BD T12 (15-12, mẫu BM 02.03): mọi dòng chữ, ô khung và ô bảng khớp bản chuẩn gõ từ ảnh
    gốc (samples/t12_truth.py); canh giữa ô như bản gốc; không còn ký tự dấu tích."""
    import re, unicodedata
    sample = ROOT / "samples" / "mau_t12_15-12.pdf"
    if not (sample.exists() and (ROOT / "samples" / "t12_truth.py").exists()):
        print("bỏ qua: thiếu file mẫu")
        return
    sys.path.insert(0, str(ROOT / "samples"))  # bản chuẩn có họ tên người ký: để cùng file mẫu, không đưa lên kho công khai
    from t12_truth import TRUTH

    def norm(s):  # gộp khoảng trắng; khoảng trắng trước dấu câu không tính
        s = re.sub(r"\s+", " ", unicodedata.normalize("NFC", s.replace("\n", " "))).strip()
        return re.sub(r"\s+([.,:;])", r"\1", s)
    _, res = pe.convert_pdf(sample.read_bytes(), lang="vi")
    bad = []
    for r in res:
        t = TRUTH[r["page"]]
        texts = [norm(" ".join(s for _, s in it["segments"])) for it in r["items"] if it["type"] == "text" and not it.get("boxed")]
        boxes = [norm(" ".join(s for _, s in it["segments"])) for it in r["items"] if it["type"] == "text" and it.get("boxed")]
        if t["box"] and norm(t["box"]) not in boxes:
            bad.append((r["page"], "ô khung", t["box"], boxes))
        bad += [(r["page"], "dòng", w) for w in t["lines"] if norm(w) not in texts]
        bad += [(r["page"], "dòng thừa", x) for x in texts if x not in {norm(w) for w in t["lines"]}]
        tbl = [it for it in r["items"] if it["type"] == "table"][0]
        got = [[norm(c) for c in row] for row in tbl["cells"]]
        if got != [[norm(c) for c in row] for row in t["table"]]:
            bad.append((r["page"], "bảng", got))
        body_align = {a for row in tbl["align"][2:] for a in row if a}
        if body_align != {"center"}:
            bad.append((r["page"], "canh lề", body_align))
    assert not bad, bad


def test_forms_crosscheck_and_memory():
    """R58–R60 trên dữ liệu dựng sẵn: dòng Cộng lệch -> gợi ý cho ô nghi ngờ; học chỗ sửa tay rồi tự áp lần sau;
    quên một mục; tiêu đề cột đọc lệch được chuẩn theo mẫu; hạng mục bỏ ký tự rác; ngày sai bị hỏi lại."""
    import form_utils as fu

    def page():
        return [{"page": 1, "method": "ocr", "items": [
            {"type": "text", "segments": [(0, "PTTB/CCXD Bio dudng ☒ Stra chita ☐")]},
            {"type": "text", "segments": [(0, "Mẫu: BM: 02.07")]},
            {"type": "table", "header_rows": 1, "spans": [], "review": [{"r": 2, "c": 3, "conf": 50, "text": "4"}],
             "cells": [["SLL", "Tên vật tư", "Đơn\nVv", "k\nong", "Xuất xứ", "Bắt đầu"],
                       ["1", "Vòng bi 6320/C3", "ông", "2", "Thụy điển", "01/12/2026"],
                       ["2", "Bạc đồng", "cái", "4", "Việt Nam", "3l/13/2026"],
                       ["", "Cộng", "", "7", "", ""]]}]}]
    res = page()
    st = fu.postprocess(res, None)
    t = res[0]["items"][2]
    assert t["cells"][0][:4] == ["STT", "Tên vật tư", "Đơn\nvị", "Số\nlượng"]
    assert t["cells"][1][2] == "ống" and t["cells"][1][4] == "Thụy Điển"
    rv = {(v["r"], v["c"]): v for v in t["review"]}
    assert rv[(2, 3)]["suggest"] == "5" and "Cộng" in rv[(2, 3)]["why"]  # 2 + x = 7 -> x = 5
    assert "dd/mm/yyyy" in rv[(2, 5)]["why"]
    assert st["form_fixed"] >= 6 and st["total_flags"] == 1 and st["date_flags"] == 1
    assert fu._task_fix("Bảo dưỡng cấp I 3") == "Bảo dưỡng cấp I" and fu._task_fix("Bảo dưỡng cấp II") is None
    # người dùng sửa tay rồi bấm Ghi nhớ
    res[0]["items"][0]["segments"] = [(0, "PTTB/CCXD Bảo dưỡng ☒ Sửa chữa ☐")]
    t["cells"][2][1] = "Bạc đồng đỡ trục"
    t["cells"][2][3] = "5"  # số: không học
    items = fu.learn_items(res)
    kinds = {(i["kind"], i["wrong"]): i["right"] for i in items}
    assert kinds[("word", "Bio dudng")] == "Bảo dưỡng" and kinds[("cell", "Bạc đồng")] == "Bạc đồng đỡ trục"
    assert not any(i["wrong"] == "4" for i in items)
    mem = {"tpl": {}}
    tu._apply_rows(mem, items)
    res2 = page()
    res2[0]["items"][0]["segments"] = [(0, "Hạng mục: Bio dudng cấp I")]
    st2 = fu.postprocess(res2, mem)
    assert res2[0]["items"][0]["segments"][0][1] == "Hạng mục: Bảo dưỡng cấp I"
    assert res2[0]["items"][2]["cells"][2][1] == "Bạc đồng đỡ trục" and st2["learned"] >= 2
    # trang có lớp chữ: không áp bộ nhớ
    res3 = page(); res3[0]["method"] = "text"
    assert fu.postprocess(res3, mem)["learned"] == 0
    # quên mục "Bio dudng"
    tu._apply_rows(mem, fu.forget_items([("word", "Bio dudng", "Bảo dưỡng")]))
    assert ("word", "Bio dudng", "Bảo dưỡng") not in fu.memory_entries(mem)


def test_forms_set_crosscheck_two_pages():
    """R59: bộ biên bản 2 trang cùng dãy STT, số lượng khác nhau -> hỏi cả hai ô, không đoán."""
    import form_utils as fu

    def tb(q):
        return {"type": "table", "header_rows": 1, "spans": [], "review": [],
                "cells": [["Stt", "Tên vật tư", "ĐVT", "Số lượng"], ["1", "Vòng bi 6320/C3", "Vòng", "1"],
                          ["2", "Bạc đồng đỡ trục", "Cái", q]]}
    res = [{"page": 3, "method": "ocr", "items": [tb("4")]}, {"page": 8, "method": "ocr", "items": [tb("9")]}]
    st = fu.postprocess(res, None)
    assert st["set_flags"] == 2
    assert all(any(v["r"] == 2 and v["c"] == 3 and "4 và 9" in v["why"] for v in r["items"][0]["review"]) for r in res)


def test_scan_vt_dvsc_forms_r60():
    """R60 trên bản scan thật 16-9 (BM 02.08/02.07/02.03/02.06): tiêu đề cột chuẩn theo mẫu, kiểm chéo bắt được
    tên vật tư thiếu dòng 2 ở BM 02.07 trang 2 ("Ống thủy lực 3/8 inch dài" thiếu "3,7m")."""
    sample = ROOT / "samples" / "mau_16-9.pdf"
    if not sample.exists():
        print("bỏ qua: thiếu file mẫu")
        return
    _, res = pe.convert_pdf(sample.read_bytes(), pages=[0, 1, 2, 3], lang="vi")
    st = res[0]["forms_stat"]
    assert len(st["forms"]) == 4 and st["form_fixed"] >= 5
    heads = {r["page"]: [it for it in r["items"] if it["type"] == "table"][0]["cells"][0] for r in res}
    assert heads[3][0] == "STT" and heads[4][0] == "STT" and heads[1][3] == "Số\nlượng" and heads[4][3] == "Đơn\nvị"
    p2 = [it for it in res[1]["items"] if it["type"] == "table"][0]
    assert any(v["r"] == 2 and v.get("suggest") == "Ống thủy lực 3/8 inch dài 3,7m" for v in p2["review"])
    assert not any("_crop" in it for r in res for it in r["items"])  # ảnh tạm đã xóa


def test_log_measure_columns():
    """R61: nhật ký có cột đo lường; chưa cấu hình Supabase thì không lỗi."""
    import log_utils
    assert log_utils.EXTRA_COLS == ("duration_s", "method", "review_count", "auto_fixed", "form")
    ok, msg = log_utils.write_log(None, None, "a.pdf", "pdf_to_excel", "ok", {"pages": 1, "duration_s": 3.2})
    assert not ok and "Chưa cấu hình" in msg
