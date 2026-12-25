"""Ứng dụng chuyển đổi PDF (Streamlit): tách trang, PDF -> Excel/Word, Word/Excel -> PDF."""
from __future__ import annotations

import copy
import hashlib
import time

import pandas as pd
import pymupdf
import streamlit as st

import log_utils
import ocr_utils as ou
import ui_split
import style
import ui_office
import ui_translate
import pdf_to_excel as pe
import pdf_to_word as pw
import template_utils as tu
import form_utils as fu
import validators as vd

st.set_page_config(page_title="Chuyển đổi PDF", page_icon="📄", layout="wide")
style.inject()
style.banner()

KIND_TEXT = {"text": "PDF có lớp chữ (trích trực tiếp, không cần OCR)",
             "scan": "PDF scan/ảnh chụp (dùng OCR Tesseract vie+eng)",
             "mixed": "PDF hỗn hợp (trang nào có chữ thì trích, trang scan thì OCR)"}


@st.cache_resource
def result_cache() -> dict:
    """Bộ nhớ kết quả PDF→Excel/Word dùng chung giữa các lần chạy (mất khi app khởi động lại)."""
    return {}


def secret(name: str):
    try:
        return st.secrets.get(name)
    except Exception:  # chưa có secrets.toml
        return None


def _n_review(results) -> int:
    """Số chỗ app hỏi lại (đếm theo ô / dòng)."""
    return sum(len(it.get("review") or []) if it["type"] == "table" else (1 if it["type"] == "text" and it.get("crop") else 0)
               for r in results for it in r["items"])


def _measure(results, secs, kind, force_ocr) -> dict:
    """Số đo ghi nhật ký (R61)."""
    fs = (results[0].get("forms_stat") if results else None) or {}
    tpls = [it["tpl"] for r in results for it in r["items"] if it["type"] == "table" and it.get("tpl")]
    forms = ([tpls[0]["name"]] if tpls else []) + fs.get("forms", [])
    return {"pages": len(results), "duration_s": round(secs, 1), "method": "ocr" if force_ocr else kind,
            "review_count": _n_review(results),
            "auto_fixed": sum(t.get("fixed", 0) for t in tpls) + fs.get("form_fixed", 0) + fs.get("learned", 0),
            "form": "; ".join(forms)[:200] or None}


def memory_panel():
    """Xem và quên các chỗ sửa tay app đã học (R58)."""
    with st.expander("🧠 Bộ nhớ sửa tay app đã học (xem / quên)"):
        if st.button("Tải danh sách", key="mem_load"):
            st.session_state["mem_view"] = tu.load_memory(secret("SUPABASE_URL"), secret("SUPABASE_KEY"))
        mem = st.session_state.get("mem_view")
        if mem is None:
            st.caption("Bấm 'Tải danh sách' để xem các chỗ sửa đã ghi nhớ.")
            return
        ent = fu.memory_entries(mem)
        if not ent:
            st.caption("Chưa có chỗ sửa nào được ghi nhớ.")
            return
        kind_txt = {"word": "cụm từ", "cell": "ô bảng", "line": "dòng"}
        st.dataframe(pd.DataFrame([{"Loại": kind_txt[k], "Máy đọc": w, "Sửa thành": r} for k, w, r in ent]),
                     hide_index=True, width="stretch")
        labels = [f"{kind_txt[k]}: {w} → {r}" for k, w, r in ent]
        pick = st.multiselect("Chọn mục ghi nhớ sai để quên", labels, key="mem_forget")
        if pick and st.button(f"Quên {len(pick)} mục đã chọn", key="mem_forget_btn"):
            n, msg = tu.save_learned(fu.forget_items([ent[labels.index(x)] for x in pick]),
                                     secret("SUPABASE_URL"), secret("SUPABASE_KEY"))
            st.session_state.pop("mem_view", None)
            st.success(f"Đã quên {n} mục ({msg}).")


def pdf_side():
    up = st.file_uploader("Chọn file PDF", type=["pdf"])
    if not up:
        st.info("Chọn một file PDF để bắt đầu.")
        return

    err = vd.check_pdf_upload(up.name, up.size)
    if err:
        st.error(err)
        return

    pdf_bytes = up.getvalue()
    doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    total = len(doc)
    kind = ou.detect_pdf_kind(doc)
    st.success(f"{up.name} – {total} trang – **{KIND_TEXT[kind]}**")



    def page_excel():
        # ---- Tùy chọn (R10, R19)
        c1, c2, c3 = st.columns([2, 2, 2])
        with c1:
            page_text = st.text_input("Trang cần chuyển (để trống = tất cả)", placeholder="Ví dụ: 1-3, 5, 8-",
                                      key=f"pages_text:{up.name}")
        with c2:
            mode = st.radio("Cách xuất Excel", ["Mỗi trang một sheet", "Gộp tất cả vào một sheet"], horizontal=False)
        with c3:
            force_ocr = st.checkbox("Ép dùng OCR cho mọi trang", value=False,
                                    help="Dùng khi PDF có lớp chữ nhưng bị lỗi font/lỗi dấu.")

        use_tpl = st.checkbox("Dùng biểu mẫu đã biết (tự nhận mẫu, sửa theo mẫu, kiểm tra Cộng = tổng, nhớ chỗ đã sửa)",
                              value=True, key="use_tpl")
        pages = None
        if page_text.strip():
            try:
                pages = vd.parse_page_ranges(page_text, total)
            except ValueError as e:
                st.error(str(e))
                return

        n_do = len(pages) if pages else total
        if kind != "text" or force_ocr:
            st.caption(f"Ước tính: OCR khoảng 10–15 giây mỗi trang → {n_do} trang ≈ {n_do * 12 // 60 + 1} phút. "
                       "Chuyển lại đúng file và trang đã chuyển thì ra ngay (đã nhớ kết quả).")

        if st.button("Chuyển đổi và xem trước", type="primary"):
            bar = st.progress(0.0, text="Đang xử lý…")
            t0 = time.time()
            try:
                mem = tu.load_memory(secret("SUPABASE_URL"), secret("SUPABASE_KEY")) if use_tpl else None
                ckey = (hashlib.md5(pdf_bytes).hexdigest(), tuple(pages) if pages else None, bool(force_ocr),
                        bool(use_tpl), mem["version"] if mem else "")
                cache = result_cache()
                if ckey in cache:  # đã chuyển đúng file + trang này rồi: dùng lại, không đọc lại
                    k, results = copy.deepcopy(cache[ckey])
                else:
                    k, results = pe.convert_pdf(pdf_bytes, pages, progress=lambda p, m: bar.progress(p, text=m),
                                                force_ocr=force_ocr, memory=mem, use_tpl=use_tpl)
                    cache[ckey] = copy.deepcopy((k, results))
                    while len(cache) > 4:  # giữ tối đa 4 kết quả gần nhất để không tốn bộ nhớ
                        cache.pop(next(iter(cache)))
                secs = time.time() - t0
                st.session_state["res"] = {"name": up.name, "results": results, "secs": secs}
                log_ok, log_msg = log_utils.write_log(secret("SUPABASE_URL"), secret("SUPABASE_KEY"), up.name,
                                                      "pdf_to_excel", "ok", _measure(results, secs, kind, force_ocr))
                st.session_state["log_msg"] = log_msg if not log_ok else None
            except Exception as e:  # noqa: BLE001
                log_utils.write_log(secret("SUPABASE_URL"), secret("SUPABASE_KEY"), up.name, "pdf_to_excel",
                                    f"loi: {e}"[:200])
                st.error(f"Lỗi khi chuyển đổi: {e}")
                return
            bar.empty()

        store = st.session_state.get("res")
        if not store or store["name"] != up.name:
            return

        # ---- Xem trước và sửa tay (R6)
        st.subheader("Xem trước kết quả – có thể sửa trực tiếp trước khi tải")
        st.caption(f"Xử lý trong {store['secs']:.0f} giây. Bảng bên dưới sửa được; sửa xong bấm 'Tạo file Excel' hoặc 'Tạo file Word'.")
        if st.session_state.get("log_msg"):
            st.caption(f"Nhật ký: {st.session_state['log_msg']}")

        results = store["results"]
        tpls = [it["tpl"] for r in results for it in r["items"] if it["type"] == "table" and it.get("tpl")]
        if tpls:
            nfix = sum(t["fixed"] for t in tpls)
            st.info(f"📋 Đã nhận ra biểu mẫu **{tpls[0]['name']}** ({len(tpls)} bảng): tiêu đề lấy từ mẫu, "
                    f"tự sửa **{nfix} ô** theo mẫu (tên phương tiện, giờ/km, số). Máy suy luận bằng các dòng Cộng/Tổng cộng và thứ tự danh sách phương tiện; "
                    "chỉ hỏi lại số còn nghi vấn bên dưới. Sửa xong bấm **💾 Ghi nhớ** để tháng sau máy làm đúng hơn.")
        fs = (results[0].get("forms_stat") if results else None) or {}
        if fs.get("forms"):
            st.info(f"📋 Đã nhận ra **{', '.join(fs['forms'])}** ({fs['form_tables']} bảng): tự sửa **{fs['form_fixed']} ô** "
                    "theo mẫu (tiêu đề cột, đơn vị, xuất xứ, tình trạng, hạng mục, ngày).")
        chk = fs.get("total_flags", 0) + fs.get("set_flags", 0) + fs.get("date_flags", 0)
        if chk:
            st.warning(f"🔎 Kiểm chéo số liệu phát hiện **{chk} chỗ lệch**: dòng Cộng khác tổng các dòng "
                       f"({fs.get('total_flags', 0)}), khác giữa các trang cùng bộ biên bản ({fs.get('set_flags', 0)}), "
                       f"ngày sai ({fs.get('date_flags', 0)}). Các chỗ này nằm trong danh sách cần xem bên dưới, kèm gợi ý.")
        if fs.get("learned"):
            st.success(f"🧠 Đã tự áp **{fs['learned']} chỗ sửa** học được từ những lần bạn sửa tay trước đây.")
        inf = [(r["page"], v) for r in results for it in r["items"] if it["type"] == "table" for v in it.get("inferred", [])]
        if inf:
            with st.expander(f"🧮 Máy tự suy ra {len(inf)} ô tổng đọc trống (từ tổng các dòng) – bấm để xem"):
                for pg, v in inf:
                    st.caption(f"Trang {pg}, hàng {v['r'] + 1}, cột {v['c'] + 1}: điền **{v['value']}** – {v['why']}. "
                               "Sai thì sửa trực tiếp trong bảng.")
        # ---- Hỏi lại: các chỗ máy đọc chưa chắc chắn, kèm ảnh gốc để đối chiếu nhanh
        def _cnt(it):  # số ô/dòng cần xem trong một mục (đếm theo ô, không đếm theo bảng)
            return len(it.get("review") or []) if it["type"] == "table" else (1 if it["type"] == "text" and it.get("crop") else 0)
        n_rev = sum(_cnt(it) for r in results for it in r["items"])
        only = False
        if n_rev:
            rs = results[0].get("reason") or {}
            st.warning(f"⚠ Còn **{n_rev} chỗ** cần bạn xem sau khi máy đã suy luận"
                       + (f" (máy tự xác nhận {rs['confirmed']} ô nhờ các dòng Cộng/Tổng cộng khớp)" if rs.get("confirmed") else "")
                       + ". Ảnh gốc hiện ngay trên từng chỗ, kèm lý do và gợi ý số nếu có; phần còn lại máy đã hiểu đúng.")
            only = st.checkbox("Chỉ hiện chỗ chưa chắc chắn (bỏ tích để xem toàn bộ nội dung)", value=True, key="only_rev")
        else:
            st.success("Không có chỗ nào đáng ngờ: mọi dòng/ô đều đọc với độ tin cậy cao.")
        tabs = st.tabs([f"Trang {r['page']}" + (f" ⚠{sum(_cnt(it) for it in r['items'])}"
                                                 if sum(_cnt(it) for it in r['items']) else "")
                        for r in results])
        for tab, r in zip(tabs, results):
            with tab:
                st.caption(f"Cách xử lý: **{'trích lớp chữ' if r['method'] == 'text' else 'OCR'}**"
                           + (f" · đã khử nghiêng {r['angle']}°" if r["method"] == "ocr" and abs(r["angle"]) >= 0.05 else ""))
                shown = 0
                for k, it in enumerate(r["items"]):
                    if it["type"] == "text":
                        if only and not it.get("crop"):
                            continue
                        shown += 1
                        txt = " | ".join(t for _, t in it["segments"])
                        if it.get("crop"):
                            st.image(it["crop"], caption=f"⚠ Ảnh gốc – độ tin cậy {it['conf']}%")
                        new = st.text_input("dòng", txt, key=f"t{r['page']}_{k}", label_visibility="collapsed")
                        if new != txt:  # người dùng sửa -> gộp thành một đoạn
                            it["segments"] = [(it["segments"][0][0], new)]
                    elif it["type"] == "image":
                        if only:
                            continue
                        ci, cj = st.columns([1, 5])
                        ci.image(it["png"], width="stretch")
                        it["keep"] = cj.checkbox(f"Giữ {it['kind']} (ảnh nguyên trạng) – vị trí gần dòng y={it['y']}",
                                                 value=it.get("keep", True), key=f"i{r['page']}_{k}")
                    else:
                        if only and not it.get("review"):
                            continue
                        shown += 1
                        st.markdown("**Bảng**" + (f" – {len(it['review'])} ô chưa chắc chắn" if it.get("review") else ""))
                        if only:  # chỉ các ô đáng ngờ: ảnh gốc + ô sửa nhanh
                            for rv in it["review"]:
                                ca, cb = st.columns([3, 2])
                                why = rv.get("why") or f"độ tin cậy {rv['conf']}%"
                                if rv.get("png"):
                                    ca.image(rv["png"], caption=f"⚠ Hàng {rv['r'] + 1}, cột {rv['c'] + 1} – {why}")
                                else:
                                    ca.caption(f"⚠ Hàng {rv['r'] + 1}, cột {rv['c'] + 1} – {why}")
                                cur = it["cells"][rv["r"]][rv["c"]]
                                kk = f"rc{r['page']}_{k}_{rv['r']}_{rv['c']}"
                                if rv.get("suggest") is not None:  # máy suy luận ra số cụ thể: một nút dùng gợi ý
                                    cb.caption(f"💡 Gợi ý: **{rv['suggest'] or 'để trống'}** (hiện: {cur or 'trống'})")
                                    if cb.button(f"Dùng gợi ý {rv['suggest'] or 'trống'}", key="b" + kk):
                                        st.session_state[kk] = rv["suggest"]
                                new = cb.text_input("ô", cur, key=kk, label_visibility="collapsed")
                                if new != cur:
                                    it["cells"][rv["r"]][rv["c"]] = new
                            continue
                        df = pd.DataFrame(it["cells"])
                        hdr = it["header_rows"]
                        edited = st.data_editor(df, key=f"d{r['page']}_{k}", width="stretch",
                                                hide_index=True, num_rows="fixed")
                        it["cells"] = edited.fillna("").astype(str).values.tolist()
                        if it.get("review"):
                            st.caption("Ô chưa chắc chắn: " + ", ".join(f"({v['r'] + 1},{v['c'] + 1})" for v in it["review"])
                                       + " (hàng, cột). Tích 'Chỉ hiện chỗ chưa chắc chắn' để xem ảnh gốc từng ô.")
                        if it["spans"] and any(rs > 1 or cs > 1 for _, _, rs, cs in it["spans"]):
                            st.caption("Các ô gộp trong bản gốc sẽ được gộp lại khi xuất Excel.")
                if only and not shown:
                    st.info("Trang này không có chỗ nào chưa chắc chắn.")

        st.divider()
        any_ocr = any(r.get("method") == "ocr" for r in results)
        if (tpls or any_ocr) and st.button("💾 Ghi nhớ chỗ đã sửa để lần sau app tự sửa",
                                           help="Ô/dòng bạn đã sửa ở phần xem trước được lưu lại (dùng chung mọi máy). "
                                                "Lần sau gặp đúng chữ đó, app tự sửa. Số lượng/ngày không được học."):
            items = tu.learn_items(results) + fu.learn_items(results)
            n, msg = tu.save_learned(items, secret("SUPABASE_URL"), secret("SUPABASE_KEY"))
            st.success(f"Đã ghi nhớ {n} mục: {msg}. Lần chuyển sau, máy tự áp dụng." if n else
                       "Chưa có chỗ nào bạn sửa so với bản máy đọc, không có gì để ghi nhớ.")
        memory_panel()
        base = up.name.rsplit(".", 1)[0]
        cx, cw = st.columns(2)
        with cx:
            if st.button("Tạo file Excel"):
                st.session_state["xlsx"] = pe.build_workbook(results, "per_page" if mode.startswith("Mỗi") else "merged")
            if st.session_state.get("xlsx"):
                st.download_button("⬇️ Tải file Excel", st.session_state["xlsx"], file_name=base + ".xlsx",
                                   mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        with cw:
            if st.button("Tạo file Word"):
                st.session_state["docx"] = pw.build_docx(results)
            if st.session_state.get("docx"):
                st.download_button("⬇️ Tải file Word", st.session_state["docx"], file_name=base + ".docx",
                                   mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document")
        st.caption("Sửa lại ở bảng xem trước thì bấm 'Tạo file' lần nữa để file mới có nội dung đã sửa. "
                   "Con dấu, chữ ký giữ nguyên dạng ảnh; bỏ chọn 'Giữ' nếu không muốn đưa ảnh đó vào file.")


    tab_split, tab_excel, tab_tr = st.tabs(["✂ Tách / sắp xếp trang", "📊 PDF → Excel / Word", "🌐 Dịch tài liệu"])
    with tab_split:
        ui_split.render(pdf_bytes, up.name,
                        on_log=lambda action, pages, files: log_utils.write_log(
                            secret("SUPABASE_URL"), secret("SUPABASE_KEY"), up.name, action, f"ok:{files} file",
                            {"pages": pages}))
    with tab_excel:
        page_excel()
    with tab_tr:
        ui_translate.render(pdf_bytes, up.name, total, secret)


tab_from, tab_to = st.tabs(["📄 PDF → Word / Excel, tách trang", "🖨 Word / Excel → PDF"])
with tab_to:
    ui_office.render(secret)
with tab_from:
    pdf_side()
