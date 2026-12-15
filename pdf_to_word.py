"""PDF -> Word (.docx) từ mô hình trung gian của pdf_to_excel (đoạn chữ, bảng có ô gộp, ảnh dấu/chữ ký).

- Font mặc định Times New Roman (gán cả vùng ascii/hAnsi/eastAsia để không lỗi dấu tiếng Việt).
- Dòng nhiều đoạn (vd. hai cột tiêu đề) dùng tab theo đúng vị trí gốc; dòng ở giữa trang được canh giữa.
- Dấu và chữ ký (R22) là ảnh PNG nền trong suốt, đặt nổi tại vị trí gốc, bám theo đoạn văn gần nhất.
"""
from __future__ import annotations

import io
import re
import statistics

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Emu, Inches, Pt

DPI = 300
FONT = "Times New Roman"
SIZE = 12
MARGIN_L = 0.6  # inch
MARGIN_R = 0.6
PAGE_W = 8.27
TEXT_W = PAGE_W - MARGIN_L - MARGIN_R
EMU_IN = 914400


import contextvars

EAST = contextvars.ContextVar("east_font", default=None)  # font Đông Á (Nhật/Trung) khi dựng bản dịch


def _set_font(run_or_style, name=FONT, size=None, bold=None):
    f = run_or_style.font
    f.name = name
    rpr = run_or_style.element.get_or_add_rPr() if hasattr(run_or_style, "element") and hasattr(
        run_or_style.element, "get_or_add_rPr") else run_or_style.element.rPr
    rfonts = rpr.rFonts if rpr.rFonts is not None else rpr._add_rFonts()
    for a in ("w:ascii", "w:hAnsi", "w:eastAsia", "w:cs"):
        rfonts.set(qn(a), (EAST.get() or name) if a == "w:eastAsia" else name)
    if size:
        f.size = Pt(size)
    if bold is not None:
        f.bold = bold


def _is_upper(text: str) -> bool:
    letters = [c for c in text if c.isalpha()]
    return len(letters) >= 3 and sum(c.isupper() for c in letters) / len(letters) > 0.7


def _line_pitch_pt(items: list[dict]) -> float:
    ys = [it["y"] for it in items if it["type"] == "text"]
    gaps = [b - a for a, b in zip(ys, ys[1:]) if 30 < b - a < 120]
    return (statistics.median(gaps) / DPI * 72) if gaps else 15.0


def _base_size(items: list[dict]) -> float:
    """Cỡ chữ thân văn bản (pt) suy từ chiều cao dòng trung vị của trang (300 DPI), làm tròn 0,5."""
    hs = [it["h"] for it in items if it["type"] == "text" and not it.get("boxed") and it.get("h", 0) > 20]
    if not hs:
        return SIZE
    return max(10.0, min(14.0, round(statistics.median(hs) * 72 / DPI / 1.18 * 2) / 2))


def _box_paragraph(p, left_in: float, right_in: float):
    """Viền khung 4 cạnh quanh đoạn (khung chữ nhật như bản gốc)."""
    pf = p.paragraph_format
    pf.left_indent, pf.right_indent = Inches(left_in), Inches(right_in)
    ppr = p._p.get_or_add_pPr()
    ppr.append(parse_xml(
        f'<w:pBdr {nsdecls("w")}>' + "".join(
            f'<w:{e} w:val="single" w:sz="8" w:space="2" w:color="000000"/>' for e in ("top", "left", "bottom", "right"))
        + "</w:pBdr>"))


def _underlined(spans, x_start: int, seg_w: int | None = None) -> bool:
    return any(x1 - 40 <= x_start <= x2 for x1, x2 in (spans or []))


_SYM_RE = re.compile("([\u2610\u2612])")  # ☐ ☒ (R33)


def _add_runs(p, txt: str, size: float, bold):
    """Thêm chữ vào đoạn; ô tick ☐/☒ dùng font Segoe UI Symbol (Times New Roman không có ký hiệu này), to hơn 2 pt."""
    runs = []
    for part in _SYM_RE.split(txt):
        if not part:
            continue
        r = p.add_run(part)
        if _SYM_RE.fullmatch(part):
            _set_font(r, name="Segoe UI Symbol", size=size + 2, bold=None)
        else:
            _set_font(r, size=size, bold=bold)
        runs.append(r)
    return runs


def _add_text_item(doc, it: dict, page_w_px: int, prev_bottom_px: int | None, pitch_pt: float, size: float = SIZE):
    p = doc.add_paragraph()
    pf = p.paragraph_format
    pf.space_after = Pt(0)
    pf.line_spacing = Pt(max(pitch_pt, size + 1))  # giữ nhịp dòng như bản gốc để trang không bị tràn
    if prev_bottom_px is not None:
        gap_pt = (it["y"] - prev_bottom_px) / DPI * 72
        pf.space_before = Pt(max(0, min(40, gap_pt - (pitch_pt - size))))
    segs = [(x, t) for x, t in it["segments"] if t]
    w = it.get("w", 0)
    ul = it.get("underline")
    whole_bold = bool(it.get("bold")) or _is_upper(" ".join(t for _, t in segs))
    if it.get("boxed"):  # khung chữ nhật: đặt đúng vị trí ngang và độ rộng như bản gốc
        left = max(0.0, it["x"] / DPI - MARGIN_L)
        right = max(0.0, PAGE_W - MARGIN_R - (it["x"] + w) / DPI)
        _box_paragraph(p, left, right)
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        _set_font(p.add_run(segs[0][1]), size=size, bold=None)
        return p
    if len(segs) == 1:
        x, t = segs[0]
        center_px = x + w / 2
        if w and abs(center_px - page_w_px / 2) < 0.035 * page_w_px and x > 0.12 * page_w_px:
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        else:
            pf.left_indent = Inches(max(0.0, x / DPI - MARGIN_L))
        fit1 = size
        if pf.left_indent is not None or p.alignment != WD_ALIGN_PARAGRAPH.CENTER:
            avail = TEXT_W - (pf.left_indent.inches if pf.left_indent is not None else 0.0)
            need = len(t) * size * (0.62 if whole_bold else 0.58 if _is_upper(t) else 0.46) / 72
            if need > avail > 0.5:
                fit1 = max(10.0, size * avail / need)  # dòng dài vừa một hàng như bản gốc
        for r in _add_runs(p, t, round(fit1 * 2) / 2, whole_bold or None):
            if ul and _underlined(ul, x) and r.font.name != "Segoe UI Symbol":
                r.font.underline = True
    else:
        poss = [min(TEXT_W - 0.1, max(0.0, x / DPI - MARGIN_L)) for x, _ in segs]
        fit = size  # thu nhỏ chữ nếu đoạn cuối dài hơn chỗ còn lại (tránh rớt dòng quốc hiệu)
        for i, (x, t) in enumerate(segs):
            avail = (poss[i + 1] if i + 1 < len(segs) else TEXT_W) - poss[i]
            k = 0.66 if (whole_bold or _is_upper(t)) else 0.48
            need = len(t) * size * k / 72
            if need > avail > 0.5:
                fit = min(fit, max(9.0, size * avail / need))
        first = True
        for (x, t), pos in zip(segs, poss):
            if first and pos < 0.05:
                txt = t
            else:
                pf.tab_stops.add_tab_stop(Inches(pos))
                txt = "\t" + t
            first = False
            for r in _add_runs(p, txt, round(fit * 2) / 2, whole_bold or None):
                if ul and _underlined(ul, x) and r.font.name != "Segoe UI Symbol":
                    r.font.underline = True
    return p


_NUMLIKE = re.compile(r"^[\d.,\-/\s]+$")


def _live(tbl, grid, nc, r, c):
    """Ô (r, c) từ lưới đã lấy sẵn; nếu ô đã bị gộp mất khỏi cây XML thì tra lại bằng tbl.cell (chậm nhưng hiếm)."""
    cell = grid[r * nc + c]
    if cell._tc.getparent() is None:
        cell = tbl.cell(r, c)
    return cell


def _add_table(doc, it: dict, size: float = SIZE, page_h: int = 0):
    cells = it["cells"]
    nr, nc = len(cells), len(cells[0])
    tbl = doc.add_table(rows=nr, cols=nc)
    tbl.style = "Table Grid"
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    tbl.autofit = False
    tbl._tbl.tblPr.append(parse_xml(  # lề ô gọn như bản scan (đơn vị twip)
        f'<w:tblCellMar {nsdecls("w")}><w:top w:w="0" w:type="dxa"/><w:left w:w="30" w:type="dxa"/>'
        '<w:bottom w:w="0" w:type="dxa"/><w:right w:w="30" w:type="dxa"/></w:tblCellMar>'))
    edges = it.get("x_edges") or []
    if len(edges) == nc + 1:
        widths = [(edges[i + 1] - edges[i]) / DPI for i in range(nc)]
        k = min(1.0, TEXT_W / sum(widths))
        widths = [w * k for w in widths]
    else:
        widths = [TEXT_W / nc] * nc
    grid = list(tbl._cells)  # lấy lưới ô MỘT lần (tbl.cell() tính lại cả lưới mỗi lần gọi: bảng 26 cột mất cả phút)
    for c in range(nc):
        tbl.columns[c].width = Inches(widths[c])  # lưới cột (LibreOffice/Word đọc từ đây)
        for r in range(nr):
            grid[r * nc + c].width = Inches(widths[c])
    spans = it.get("spans") or [(r, c, 1, 1) for r in range(nr) for c in range(nc)]
    hdr = it.get("header_rows", 1)
    fsize = max(9.0, size - 3.0)
    ye = it.get("y_edges") or []
    if len(ye) == nr + 1:  # bảng scan: chiều cao hàng và cỡ chữ theo bản gốc, để bảng 26 cột vẫn vừa một trang
        hs = [(ye[i + 1] - ye[i]) / DPI * 72 for i in range(nr)]
        if page_h:  # chữ phía trên bảng trong Word cao hơn bản gốc chút: co hàng để bảng không tràn sang trang sau
            avail = (page_h - 0.4 * DPI - ye[0]) / DPI * 72 * 0.90
            if sum(hs) > avail > 0:
                hs = [h * avail / sum(hs) for h in hs]
        body = sorted(hs[hdr:]) or hs
        fsize = max(5.5, min(fsize, body[len(body) // 2] * 0.6))
        for r in range(nr):
            trPr = tbl.rows[r]._tr.get_or_add_trPr()
            trPr.append(parse_xml(f'<w:trHeight {nsdecls("w")} w:val="{int(hs[r] * 20)}" w:hRule="exact"/>'))
    for r, c, rs, cs in spans:
        cell = _live(tbl, grid, nc, r, c)
        if rs > 1 or cs > 1:
            cell = cell.merge(_live(tbl, grid, nc, r + rs - 1, c + cs - 1))
        txt = cells[r][c]
        cell.text = ""
        parts = txt.split("\n") if txt else [""]
        for k, part in enumerate(parts):
            p = cell.paragraphs[0] if k == 0 else cell.add_paragraph()
            p.paragraph_format.space_after = Pt(0)
            run = p.add_run(part)
            _set_font(run, size=fsize, bold=(r < hdr))
            p.paragraph_format.line_spacing = Pt(fsize + 1.5)  # dòng ô gọn, hàng bảng không phình
            short_num = bool(part.strip()) and bool(_NUMLIKE.match(part.strip())) and len(part.strip()) <= 12
            al = (it.get("align") or [[None] * nc] * nr)[r][c]  # canh lề theo bản gốc nếu đo được (R54)
            p.alignment = {"center": WD_ALIGN_PARAGRAPH.CENTER, "right": WD_ALIGN_PARAGRAPH.RIGHT,
                           "left": WD_ALIGN_PARAGRAPH.LEFT}.get(al) or (
                WD_ALIGN_PARAGRAPH.CENTER if (r < hdr or short_num) else WD_ALIGN_PARAGRAPH.LEFT)
        cell.vertical_alignment = 1  # giữa
    return tbl


_ids = [1000]


def _add_floating_picture(paragraph, png: bytes, x_px: int, y_off_px: int, w_px: int, h_px: int):
    """Chèn ảnh PNG nổi (không đẩy chữ): gốc ngang theo trang, gốc dọc theo đoạn văn neo."""
    run = paragraph.add_run()
    cx, cy = int(w_px / DPI * EMU_IN), int(h_px / DPI * EMU_IN)
    pic = run.add_picture(io.BytesIO(png), width=Emu(cx), height=Emu(cy))
    inline = pic._inline
    _ids[0] += 1
    anchor = parse_xml(
        f'<wp:anchor {nsdecls("wp", "a", "pic")} distT="0" distB="0" distL="0" distR="0" simplePos="0" '
        f'relativeHeight="{251658240 + _ids[0]}" behindDoc="0" locked="0" layoutInCell="1" allowOverlap="1">'
        '<wp:simplePos x="0" y="0"/>'
        f'<wp:positionH relativeFrom="page"><wp:posOffset>{int(x_px / DPI * EMU_IN)}</wp:posOffset></wp:positionH>'
        f'<wp:positionV relativeFrom="paragraph"><wp:posOffset>{int(y_off_px / DPI * EMU_IN)}</wp:posOffset></wp:positionV>'
        f'<wp:extent cx="{cx}" cy="{cy}"/><wp:effectExtent l="0" t="0" r="0" b="0"/><wp:wrapNone/>'
        f'<wp:docPr id="{_ids[0]}" name="Dau-chu-ky {_ids[0]}"/><wp:cNvGraphicFramePr/></wp:anchor>')
    anchor.append(inline.graphic)
    drawing = inline.getparent()
    drawing.remove(inline)
    drawing.append(anchor)


def build_docx(results: list[dict], keep_marks: bool = True) -> bytes:
    """results: kết quả convert_pdf. Mỗi trang nguồn bắt đầu một trang Word mới."""
    global PAGE_W, TEXT_W
    # khổ giấy theo bản gốc: đa số trang ngang (rộng > cao) thì dùng A4 ngang
    land = sum(1 for r in results if r.get("height") and r["width"] > r["height"]) * 2 > len(results)
    old_w = PAGE_W
    PAGE_W = 11.69 if land else 8.27
    TEXT_W = PAGE_W - MARGIN_L - MARGIN_R
    try:
        return _build_docx(results, keep_marks, land)
    finally:
        PAGE_W, TEXT_W = old_w, old_w - MARGIN_L - MARGIN_R


def _build_docx(results: list[dict], keep_marks: bool, land: bool) -> bytes:
    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = (Inches(PAGE_W), Inches(8.27 if land else 11.69))
    if land:
        from docx.enum.section import WD_ORIENT
        sec.orientation = WD_ORIENT.LANDSCAPE
    sec.left_margin, sec.right_margin = Inches(MARGIN_L), Inches(MARGIN_R)
    sec.top_margin = sec.bottom_margin = Inches(0.35)
    st = doc.styles["Normal"]
    _set_font(st, size=SIZE)
    st.paragraph_format.space_after = Pt(0)

    for n, res in enumerate(results):
        items = sorted(res["items"], key=lambda i: (i["y"], i["x"]))
        pitch = _line_pitch_pt(items)
        size = _base_size(items)
        anchors: list[tuple[int, object]] = []  # (y, đoạn văn) để neo ảnh
        prev_bottom = None
        first_par = None
        for it in items:
            if it["type"] == "image":
                continue
            if it["type"] == "table":
                tbl = _add_table(doc, it, size, res.get("height", 0) if land else 0)
                last_y = it["y"]
                sp = doc.add_paragraph()  # đoạn trống nhỏ sau bảng
                sp.paragraph_format.line_spacing = Pt(1)  # đoạn đệm 1pt: không đẩy sang trang trống
                _set_font(sp.add_run(""), size=1)
                anchors.append((it["y"], sp))
                prev_bottom = it["y"] + (it["h"] if it.get("h") else sum(len(r[0].split("\n")) for r in it["cells"]) * 55)
                continue
            p = _add_text_item(doc, it, res["width"], prev_bottom, pitch, size)
            anchors.append((it["y"], p))
            prev_bottom = it["y"] + it.get("h", 50)
            if first_par is None:
                first_par = p
        if not anchors:
            first_par = doc.add_paragraph()
            anchors.append((0, first_par))
        if first_par is None:
            first_par = anchors[0][1]
        if n > 0:
            first_par.paragraph_format.page_break_before = True
        if keep_marks:
            for m in [i for i in items if i["type"] == "image" and i.get("keep", True)]:
                above = [a for a in anchors if a[0] <= m["y"]]
                ay, ap = above[-1] if above else anchors[0]
                _add_floating_picture(ap, m["png"], m["x"], m["y"] - ay, m["w"], m["h"])
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()
