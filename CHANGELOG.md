# CHANGELOG

## 2026-12-22 (chiều) – Tự học từ chỗ sửa tay, kiểm chéo số liệu, biểu mẫu BM 02.0x, nhật ký đo lường (R58–R61)
**Thêm**
- `form_utils.py` (mới):
  - R60: nhận biên bản vật tư theo mã "BM: 02.03/02.06/02.07/02.08" hoặc tiêu đề cột; chuẩn tiêu đề cột theo mẫu ("SLL/S11/SHIL" → STT, "k ong/ợng" → Số lượng, "Pon vi" → Đơn vị, "Đề: Thanh thải" → Đề xuất / Thanh thải); ô đơn vị, xuất xứ, tình trạng khớp danh mục ("ông" → "ống", "Thụy điển" → "Thụy Điển"); hạng mục bỏ ký tự rác ("Bảo dưỡng cấp I 3"); ngày kiểm dd/mm/yyyy.
  - R59: dòng Cộng/Tổng cộng của bảng thường được cộng lại từng cột; cùng STT giữa các trang của một bộ biên bản (số lượng, đơn vị, phương tiện, tên vật tư) phải khớp, trang lệch đa số được đánh dấu kèm gợi ý; 2 trang khác số lượng thì hỏi cả hai; ngày hoàn thành trước ngày bắt đầu.
  - R58: học "máy đọc → người sửa" (cả ô, cả dòng, cụm 1–3 từ kiểu lỗi OCR) vào `pdf_tool_memory` (mục `_ocr`), tự áp lần sau (chỉ trang OCR); không học ô chỉ có số.
- `app.py`: thông báo biểu mẫu nhận được, số chỗ kiểm chéo lệch, số chỗ đã tự áp từ bộ nhớ; nút "💾 Ghi nhớ" có với mọi bản scan; mục "🧠 Bộ nhớ sửa tay" xem và quên từng mục.
- R61: `log_utils.write_log` ghi thêm duration_s, method, review_count, auto_fixed, form (Supabase: migration `pdf_tool_log_them_do_luong`, 5 cột mới cho phép trống). Bảng chưa có cột thì tự ghi phần cơ bản.
**Sửa**
- `requirements.txt`: ghim `opencv-python-headless<5`. OpenCV 5.1 (bản mới) làm T12 đọc lệch ("2ˆ"); app online sẽ tự cài bản này ở lần dựng lại kế tiếp nếu không ghim.
- `checkbox_utils.scan_boxes`: ô tick cỡ lớn hơi nghiêng được xét góc 6×6 điểm ảnh. T12: dòng "PTTB/CCXD Bảo dưỡng ☒ Sửa chữa ☐" đúng (trước: "Bio dudng ☒ Stra chita"); 16-9 tr.12, 16: thêm "Sửa chữa ☒" đúng bản gốc.
- `pdf_to_excel.py`: giữ ảnh ô (mảng nhỏ) đến hết bước kiểm chéo để chỗ bị đánh dấu có ảnh gốc, rồi xóa.
**Kiểm:** hồi quy 53/53 (thêm 4 bài R58–R61; câu mẫu "Phiếu lĩnh vật tư – Đặng Thị Hương – Quyết định số 12/QĐ-TV" đúng). So từng ô bản cũ ↔ bản mới: 23-9 không đổi ô nào; 16-9 đổi 25 ô (đều là sửa theo mẫu ở trên), 3 dòng chữ tr.16 dao động nhẹ (1 dòng tốt hơn, "PHÒNG" thành "“r PHONG" kém hơn); T12 khớp bản chuẩn 100%. Giao diện chạy thử (AppTest) chuyển T12, Ghi nhớ, Tạo Excel: không lỗi. Thời gian không tăng (16-9: 124 → 95 giây trên máy kiểm).
**Ảnh hưởng:** chỉ bước sau OCR của bảng không thuộc kế hoạch BD; kế hoạch BD, PDF có lớp chữ, tách trang, Word/Excel → PDF, dịch: không đổi. Bỏ tích "Dùng biểu mẫu đã biết" thì tắt toàn bộ phần mới.

## 2026-12-22 – Kiểm tra định kỳ, tăng tốc dò góc nghiêng (R57)
- Kiểm tra: app online chạy (GitHub Actions giữ thức 5 giờ/lần đều thành công), nhật ký Supabase 20 ngày không lỗi, hồi quy 49/49.
- `ocr_utils.estimate_skew`: dò thô (Hough bước 0,5°) rồi tinh chỉnh ±0,4° bằng độ thẳng của đường kẻ ngang trên ảnh 1/4. Trước: 4–8 giây/trang (bước 0,1°), nay ~0,3 giây; đường kẻ sau xoay thẳng hơn ở 7/9 trang T10.
- `pdf_to_excel._ocr_kind`: ô dòng Cộng/Tổng cộng (kiểu mới "total") đọc ở 3 cỡ ảnh, lấy số nhiều phiếu nhất (tránh 380 → 330, 140 → 1410 khi ảnh lệch nửa điểm ảnh).
- Đo trên T10: 52–59 → 39–45 giây; ô Cộng khớp 216/220 → 238/242; chỗ hỏi lại 47 → 42; giờ/km 110/113 (không đổi).
- Đã thử và bỏ: lọc chấm màu lẻ trong bước xóa mực màu (sửa được 30 → 50 nhưng giờ/km giảm 110 → 106).

## 2026-12-15 – Khớp bản gốc từng ô: Nghiệm thu BD T12 (R54–R56)
**Lỗi người dùng báo (file 15-12):** ký tự rác cuối cột Hạng mục (do dấu tích bút tay), "R1G2]" thay "RTG 21". Tự rà thêm: mất ô "Mẫu: BM: 02.03", ô bảng canh trái (gốc canh giữa), chữ ký đè tên, "họat động", dấu "." do nét ký. STT 1, 3, 4… đúng như bản gốc.
**Sửa/Thêm:**
- `ocr_fix.py`: `strip_tail_marks` bỏ ký hiệu lẻ cuối ô/dòng (gạch cuối dòng chữ giữ); cụm "hoạt động"; "Miu: BM" → "Mẫu: BM".
- `ocr_utils.ocr_text_conf`: kết quả có ký tự lạ trong từ → đọc lại bằng biến thể/tỉ lệ khác.
- `pdf_to_excel.py`: `_recheck_suspects` + `match_equipment` + `zoom_crop` (R55: ô nghi ngờ phóng to 3 lần, làm nét, đọc lại, đối chiếu danh mục thiết bị; chưa chắc thì hỏi kèm ảnh phóng to); `find_text_boxes` dò cạnh khung rộng hơn (khung nghiêng); `_table_align` canh lề theo gốc (đa số trong cột); `build_workbook` thêm hàng trống theo khoảng trống dọc, chữ đậm; bỏ dấu câu cuối dòng là mẩu nét ký/bút màu (`_part_of_scribble`, `_near_pen_ink`).
- `pdf_to_word.py`: canh lề ô theo gốc.
**Kiểm:** T12 so tự động với bản chuẩn gõ từ ảnh gốc: 168/168 mục khớp. Hồi quy 49/49 (thêm 2 bài, gồm bài so từng ô T12). 3 file cũ (23-9, 16-9, T10): chỉ có thay đổi đúng hơn (bỏ dấu câu do nét ký, giữ "Cảng Hải Phòng -" xuống dòng); số liệu kế hoạch BD T10 không đổi.
**Ảnh hưởng:** chỉ PDF scan. Excel của mọi bản scan có thêm hàng trống ở chỗ bản gốc có khoảng trống lớn.

## 2026-12-14 – Kiểm tra hoàn thiện bản scan (R51–R53)
**Sửa:** `pdf_to_excel.build_grid`: nét kẻ mờ/đứt ở một ô (bộ lọc chỉ giữ 30–60%) mà mực thật chạy gần suốt ô và đường đó rõ ở ô kề trước → vẫn là đường kẻ (R53; 23-9 tr.8 "8 | Bép kim phun" không còn gộp). Dòng 0 không áp dụng để giữ tiêu đề gộp ngang.
**Thêm:** `ocr_fix.py`: cụm lập biên bản, xác định, chủng loại, nội dung, chống bão, động cơ; "Ong:" → "Ông:"; cụm chồng lên nhau được sửa cả hai; ký hiệu ~ — _ đứng riêng bị bỏ; thứ tự cụm cố định (CỘNG HOÀ không đổi qua lại). `pdf_to_excel`: bỏ dòng có độ tin cậy < 30 (vd. "EEE EEE—— nen lim —" ở mép giấy).
**Kiểm:** hồi quy 47/47 (bài cũ bổ sung kiểm R53 và cụm mới); Word/Excel xuất từ 23-9 mở được, chữ NFC đủ dấu, số lượng là số; app chạy không lỗi (AppTest). So với bản 13/12: 23-9 thêm 3 chỗ đúng, 16-9 thêm 22, T10 bỏ 1 dòng rác; số liệu kế hoạch BD T10 không đổi.
**Ảnh hưởng:** chỉ PDF scan.

## 2026-12-13 – Bản scan đọc sát bản gốc hơn (R50–R52)
**Thêm:** `ocr_fix.py`: bảng cụm từ quen thuộc của biên bản (chỉ khôi phục dấu khi chữ cái nền trùng khớp), sửa mã QC/RTG (QCI2 → QC12), vòng bi 77/C3 → ZZ/C3, ngày bị tách "1 1/09" → "11/09", bỏ từ rác do con dấu/chữ ký. `ocr_utils.count_text_lines`.
**Sửa:** `pdf_to_excel.py`:
- `_ocr_cell_conf`: ô thấp mà có 2 dòng chữ không còn bị ép đọc 1 dòng (tiêu đề "Số lượng", "Bảo hành (tháng)" hết ra chữ rác).
- `_fix_numeric_columns`: nhận cột số theo tiêu đề và cả bảng ít dòng; ô trống có nét đứng đơn = số 1; thêm ồ/ộ/ố/ỗ → 8.
- Dòng đầu có ô Stt chứa số không còn bị coi là tiêu đề.
- Chữ OCR (dòng chữ, ô bảng ngoài biểu mẫu, ô khung nhỏ) đi qua `ocr_fix`.
**Kiểm:** hồi quy 47/47 đạt (thêm 3 bài: bảng cụm từ, ô 2 dòng + cột số, bản scan VT DVSC thật). Đo 2 file VT DVSC T8 + T10: số dòng/ô sửa được 51 / 144 / 16. Số liệu kế hoạch BD T10 trang 2–6 không đổi. Thời gian xử lý không đổi (23-9: 8 trang khoảng 30 giây).
**Ảnh hưởng:** chỉ PDF scan (OCR). PDF có lớp chữ, bảng theo biểu mẫu kế hoạch BD, tách trang, Word/Excel → PDF, dịch: không đổi.

## 2026-12-06 (sáng) – Nâng cấp nhận diện dòng Cộng, số in đậm (R49)
- `pdf_to_excel._template_table`: dòng Cộng/Tổng cộng dựng ô theo mẫu (chỉ Cấp I gộp), không theo lưới dò được (nền xám mất nét dọc → ô gộp giả I:K, số 60 rơi sang cột diesel).
- `ocr_utils.remove_color_marks`: điểm tối (V ≤ 90) ám xanh không còn bị coi là mực màu mạnh → số in đậm không thủng (140 → 110, 30 → 32 hết).
- `pdf_to_excel._ocr_kind`: ô số phóng 1,5 lần trước khi đọc (380 → 330 hết).
- `pdf_to_excel._write_table`: bảng mẫu kế hoạch BD, cột từ Cấp BD trở đi luôn ghi dạng số (trước đây 380, 340 bị lưu dạng chữ).
- Đo trên T10: ô Cộng khớp 193/220 → 216/220; chỗ hỏi lại 84 → 50; giờ/km 108 → 110/113; thời gian ~30 giây (không đổi). Hồi quy 44/44 (thêm 2 bài).

## 2026-12-06 (sáng) – Sửa Stt bị mất số 0 trong Excel (R48)
- `pdf_to_excel._write_table`: cột tiêu đề Stt/TT có giá trị phân cấp (có dấu chấm) giữ dạng chữ; trước đây 3.10 bị ghi thành số 3.1, 4.40 thành 4.4 (trùng Stt, ứng dụng nhập liệu có thể từ chối).
- Ảnh hưởng: chỉ PDF → Excel; cột số khác và Stt đơn (1, 2, 3) không đổi. Thêm bài hồi quy; 42/42 đạt.

## 2026-12-06 (sáng) – Xuất rà soát dự thảo (R47)
- Tạo `Ra_soat_du_thao_CHP_DVKT.docx` (không thuộc mã ứng dụng, giao riêng cho người dùng): rà soát lại từ đầu hai dự thảo, có mức ưu tiên.

## 2026-12-06 (sáng) – Font tiếng Việt cũ (R4)
- Thêm `font_utils.py`: nhận diện font VNI/TCVN3/VnTime theo tên; đổi VNI và TCVN3 (chữ thường) sang Unicode; `fix_docx` đổi chữ trong Word dùng font cũ và đặt Times New Roman.
- `ocr_utils.page_has_text_layer`: trang PDF dùng font cũ không dùng lớp chữ (sẽ sai dấu) mà chuyển sang OCR vie+eng.
- `office_to_pdf.convert_to_pdf`: .docx font cũ được đổi Unicode trước khi LibreOffice xuất PDF.
- Hồi quy 41/41 đạt (thêm 2 bài). Chưa thử trên file font cũ thật.

## 2026-12-06 (sáng) – Phần 2 của T10 (R46)
- Sửa `template_utils.is_part1`: phân biệt phần 1 / phần 2 theo tỉ lệ dòng, trang 8 hết bị nhận nhầm là phần 1 (do Stt đọc sai).
- Thêm `part2_names` vào `templates/kh_bao_duong_thang.json` và `_fix_part2_names`: Stt + tên phương tiện phần 2 gióng theo danh sách đã biết (chỉ áp khi giống ≥ 0,5), bỏ cờ hỏi ở 2 cột đó. Đối chiếu ảnh gốc 20/20 đúng.
- Kết quả: chỗ cần hỏi trang 8: 57 → 19; trang 9: 1. Hồi quy 39/39 đạt (thêm bài kiểm tên phần 2).

## 2026-12-06 (đêm) – Sửa gốc lỗi đọc giờ/km (R45)
- Sửa `ocr_utils.remove_color_marks`: mực ám màu nhẹ (bão hòa 55–85) chỉ bị xóa khi tạo thành mảng lớn (chữ ký); dấu đỏ/mực đậm vẫn xóa như cũ. Trước đây chữ in đen ám màu nhẹ bị xóa lẻ tẻ làm chữ số thủng lỗ.
- Kết quả T10 (bộ chuẩn 113 ô giờ/km đối chiếu ảnh gốc): 74% → 95,6% đúng; số chỗ cần hỏi 159 → 119; hết 2 vùng "chữ ký" nhận nhầm từ chữ in; chữ ký + con dấu thật ở trang 1, 4, 9 vẫn nhận như cũ. Hồi quy 38/38 đạt (thêm bài kiểm mặt nạ màu). Tốc độ 9 trang: 54 giây.

## 2026-12-06 (đêm) – Dọn dẹp
- Bỏ 3 hàm không còn ai gọi: `pdf_to_excel._ocr_cell`, `template_utils.classify_row`, `template_utils.match_rows`. Không đổi chức năng; hồi quy 37/37 đạt.
- README: thêm mục giữ app luôn thức (R43).
- Kiểm: khởi động giao diện 2,4 giây (không cần tối ưu thêm); kho sạch (không còn tệp rác, `__pycache__` đã loại khỏi git).

## 2026-12-06 – Tăng tốc scan (R44)
- Sửa `ocr_utils.estimate_skew`: dò góc nghiêng trên ảnh thu nhỏ một nửa (9 → 1,7 giây/trang), góc lệch ≤ 0,1° so với dò ảnh gốc.
- Sửa `ocr_utils.to_binary`: cửa sổ tìm khử nhiễu 21 → 7 (3,1 → 0,5 giây/trang), nhị phân khác bản cũ 0,11% điểm ảnh.
- Kết quả đo T10 (9 trang, 2 nhân): 108,8 → 59,1 giây; hồi quy 37/37 đạt (98 → 35 giây). Đối chiếu ảnh gốc: chất lượng đọc ngang bản cũ.
- Ảnh hưởng: chữ đọc ra khác bản cũ ở 5,6% ô (chủ yếu giờ/km, vốn đọc sai nhiều ở cả hai bản).

## 2026-12-05 – Vào app nhanh (R43)
- Thêm: `.github/workflows/keepalive.yml` + `.github/scripts/keepalive.py`: GitHub Actions (miễn phí) mở app mỗi 5 giờ như người dùng thật, bấm nút đánh thức nếu app đang ngủ (Streamlit cho ngủ sau 12 giờ không có người dùng).
- Thử: chạy tay trên GitHub thành công, app lên sau 11 giây. Không ảnh hưởng mã app.

## 2026-12-04 (tối) – Suy luận và hỏi lại đúng chỗ (R40–R42)
- Thêm: gióng dòng theo vị trí (dòng Cộng/nhãn nhóm bị OCR thành chữ rác vẫn nhận đúng); tên phương tiện đã định vị theo trình tự thì không hỏi lại.
- Thêm: suy luận cộng hai chiều (Cộng = Σ dòng nhóm; Tổng cộng = Σ Cộng; cột 3+4 gộp): ô tổng trống thì tự điền kèm ghi chú "máy suy ra"; ô lệch thì dùng Tổng cộng làm chứng (chỉ khi thấy đủ nhóm), gợi ý số cụ thể, không tự sửa.
- Sửa: giao diện đếm số chỗ cần xem theo ô (trước đây đếm theo bảng/dòng), có nút "Dùng gợi ý", danh sách ô máy suy ra.
- T10 (9 trang): số chỗ cần hỏi 269 → 157 (phần 1: 195 → 83; phần 2 chưa có mẫu, giữ nguyên 74). 37/37 kiểm tra hồi quy đạt.
- Ảnh hưởng: `crosscheck` trả dict thay vì số; cờ "ô Cộng lệch" nay có nhiều ô hơn nhưng kèm gợi ý.

## 2026-12-04 (chiều) – Nhận mẫu tương đương khác hãng phân phối (R39)
**Nguồn:** dự thảo biểu mẫu BM 01.01 mới (11/2026) đổi tên cột: Mỡ V220 0/V220 3 → EPL0/EPL3 (cùng loại mỡ, khác hãng phân phối), "Số km" → "Giờ máy", "PTTB, CCXD"; bề rộng cột lệch tới 7,5% so với bản T10 nên mẫu T10 không nhận ra.
**Thêm:** `templates/kh_bao_duong_thang_bm2026.json` (biến thể: `base` + `header_over` + `col_frac` riêng); `template_utils.load_templates` gộp biến thể từ mẫu gốc, dùng chung id → chung danh sách 139 phương tiện và bộ nhớ ghi nhớ. `match_cells` chọn biến thể có nhiều ô tiêu đề trùng nhất.
**Lỗi cũ tìm ra và sửa:** `match_cells` (nhận mẫu theo chữ tiêu đề cho PDF có lớp chữ) so từ khóa đã đổi O→0, I→1 với chữ chưa đổi nên hầu như không bao giờ khớp → PDF có lớp chữ chưa từng được nhận mẫu. Đã so bằng chuỗi bỏ dấu/viết hoa (`_plain`).
**Đo:** biểu mẫu mới dựng từ file docx người dùng gửi, thử cả PDF có lớp chữ và PDF scan 300 DPI: nhận đúng biến thể, tiêu đề ra EPL0/EPL3/Giờ máy/"PTTB, CCXD". T10 trang 3 giống 100% bản trước. Hồi quy 30/30 (thêm 1 bài).
**Hạn chế:** chưa thử trên bản in/quét thật của biểu mẫu mới (lưới cột lấy từ bản dựng docx; lệch > 0,6% bề rộng bảng thì không nhận, rơi về cách đọc chung như trước); mới nhận bảng "II. Kế hoạch bảo dưỡng", các biểu mẫu khác trong bộ BM (kế hoạch tuần/ngày, biên bản…) chưa có mẫu.

## 2026-12-04 – Sửa lỗi tạo file Word quá chậm (bảng nhiều cột)
**Nguyên nhân:** thử bản online với T10: chuyển + xem trước 47 giây, nhận đúng biểu mẫu (234 ô tự sửa, 22 chỗ ⚠), tạo Excel được, nhưng "Tạo file Word" chạy hơn 3 phút không ra nút tải. Đo cục bộ: `build_docx` 66 giây, vì `tbl.cell(r, c)` của python-docx tính lại cả lưới mỗi lần gọi (26 cột × ~40 hàng × nhiều lần).
**Sửa:** `pdf_to_word._add_table` lấy lưới ô một lần (`_live`, tra lại chỉ khi ô đã bị gộp). Còn 2 giây; nội dung 10/10 bảng giống hệt bản cũ. Hồi quy 29/29.
**Chưa kiểm online sau sửa:** cần đẩy lên và khởi động lại app rồi thử lại.

## 2026-12-03 – Biểu mẫu cố định: nhận mẫu, suy luận, ghi nhớ (R34–R38)
**Nguyên nhân:** bản "Kế hoạch sửa chữa, bảo dưỡng T10" (9 trang scan, mẫu giống nhau mọi tháng) chuyển sai: tiêu đề cột vỡ, tên phương tiện/giờ-km đọc sai, ô số ra chữ rác, mất dấu "1", gộp ô bừa. Máy không biết mẫu quen, không kiểm tra hợp lý, không nhớ chỗ người dùng đã sửa.
**Thêm:** `templates/kh_bao_duong_thang.json` (26 cột, 11 nhóm, 139 dòng phương tiện), `template_utils.py` (nhận mẫu theo lưới cột/chữ tiêu đề; căn dòng với danh sách mẫu bằng quy hoạch động; chuẩn hoá giờ/km "xx.xxx / n"; kiểm chéo Cộng/Tổng cộng, giờ không nhỏ hơn tháng trước, mỗi dòng một cấp BD; bộ nhớ file cục bộ + bảng Supabase `pdf_tool_memory`). `pdf_to_excel.py`: đọc từng ô theo kiểu cột (chỉ ký tự số, nét đứng đơn = "1", "?" khi có mực mà không ra số), `clean_spans` chống ô gộp chồng lấn (lỗi `MergedCell read-only`), gộp vùng bảng chồng nhau, lưu `y_edges`/`height`. `pdf_to_word.py`: trang scan ngang → Word ngang; chiều cao hàng theo bản gốc, co lại cho vừa trang; đoạn đệm 1 pt sau bảng. `app.py`: ô tích "Dùng biểu mẫu đã biết", thông báo mẫu đã nhận, hiện lý do ⚠, nút "💾 Ghi nhớ bản đã sửa cho các tháng sau". Thêm 6 bài kiểm.
**Đo (T10, 9 trang):** cấu trúc dòng/Stt/tên trang 3, 5, 6 ≈100%; tiêu đề cột đúng 100% (lấy từ mẫu); Word 11 trang (bản gốc 9).
**Sai sót trong lúc làm (đã sửa):** học số đếm làm "5" thành "35" → bỏ học số đếm; tự sửa ô Tổng bằng khoảng cách chỉnh sửa cho kết quả sai → chỉ gợi ý, không tự sửa; phân loại dòng theo chữ nhiễu nhầm "Cộng"/nhóm → thay bằng căn dòng theo thứ tự; "Cộng" nhầm "Tổng cộng" → thêm điều kiện.
**Hạn chế:** số giờ/km và số in đậm ở dòng tổng vẫn đọc sai một số ô (được đánh ⚠ để sửa, kèm nhiều ô đúng nhưng độ tin cậy < 70); dấu "1" thưa đôi khi sai/thiếu (RTG 23 cột 9, dòng 9.1); 9 trang mất ~7 phút khi chạy bằng pytesseract (nhanh hơn khi có tesserocr trên bản online); Word 11 trang so với 9; bộ nhớ Supabase từ xa chưa kiểm được (máy làm việc chặn) – chỉ kiểm nhánh file cục bộ; hồi quy 29/29.

## 2026-12-02 (tối) – Nhận diện ô vuông tick (R33)
**Nguyên nhân:** phiếu "Phiếu nhận xét đảng viên" chuyển sang Word mất cả 9 ô tick (ô trống thành "II", "=", "[L]"; ô có X mất khung; PDF có lớp chữ thì ô trống biến mất).
**Thêm:** `checkbox_utils.py`: dò ô vuông bằng hình học – PDF có lớp chữ (nét vẽ/hình chữ nhật, đo mực bên trong), PDF scan (khung kín trên ảnh nhị phân, đo mực trên ảnh xám); ô đã chọn → ☒, ô trống → ☐, chèn đúng vị trí dòng, dòng có ô tách đoạn theo khoảng trống. Ô che khỏi OCR và khỏi dò con dấu. Dấu mờ (mực 1,5–9%) → hỏi lại kèm ảnh (R31). `pdf_to_word.py`: ☒/☐ dùng font Segoe UI Symbol, to hơn 2 pt. `pdf_to_excel.py`: bỏ bảng 1 ô ≤ 45 pt (pdfplumber nhận nhầm ô có dấu tick là bảng); giữ đoạn chỉ có ô tick.
**Kiểm:** phiếu thật 9/9 đúng ở cả hai nhánh (có lớp chữ, OCR); giả lập 20/20; 8 trang scan VT DVSC giống bản trước 100% (75 giây, không đổi); hồi quy 23/23 (thêm 5 bài ô tick).
**Sai sót trong lúc làm:** sửa điều kiện góc ô lần đầu làm mất 4/9 ô trên phiếu thật (bài giả lập vẫn đạt) → đã sửa và thêm ca thử ô lớn nét mảnh. Bài học ghi ở SPEC.md.
**Hạn chế:** ô nằm trong bảng chưa xử lý; ô dính liền chữ/đường kẻ có thể không tách; ô < 3 mm không nhận.

## 2026-12-02 (chiều) – Nâng cấp tốc độ và cơ chế hỏi lại (R30, R31, R32)
**Thêm:** `ocr_utils.py`: đọc chữ bằng tesserocr (gọi Tesseract trong tiến trình, nạp model một lần), tự dùng lại pytesseract nếu thiếu hoặc lỗi; `ocr_text_conf`; dòng chữ lớn chỉ đọc lại ở 2 tỉ lệ (0,7 và 1,0) thay vì 5. `pdf_to_excel.py`: dòng/ô độ tin cậy < 85% kèm ảnh gốc (`crop`, `review`). `app.py`: cảnh báo số chỗ chưa chắc, ô tích "Chỉ hiện chỗ chưa chắc chắn", ảnh gốc + ô sửa nhanh, nhớ kết quả đã chuyển. `requirements.txt`: tesserocr (Python 3.11–3.13; có sẵn bản dựng cho Linux và Windows). Thêm bài kiểm `test_tsv_parse_and_engine_agree`.
**Đo (8 trang mẫu VT DVSC 23-09, máy 2 nhân):** 210 → 76 giây; giống bản trước 98,8% (thấp nhất 98,2%); ô bảng khớp tuyệt đối 88–100%. Có chữ chuẩn: 30 dòng Việt in 28/30 đúng hoàn toàn ở cả hai bộ máy; PDF mẫu 3 trang Việt 96,8% như nhau.
**Đã thử và KHÔNG áp dụng:** khử nhiễu medianBlur (-11 giây nhưng ô bảng khớp tụt còn 73–87%).
**Ảnh hưởng:** kết quả gần như không đổi; các chức năng khác không đổi; hồi quy 18/18 (1 bài bỏ qua do thiếu file mẫu).

## 2026-12-02 (sau) – Sửa lỗi sập khi đọc dòng chữ lớn
**Sửa:** `ocr_utils._refine_line`: khi không bản đọc lại nào hợp lệ thì giữ bản gốc (trước đó báo `ValueError: max() iterable argument is empty` và dừng cả quá trình chuyển, gặp ở file mẫu VT DVSC 23-09).
**Đo:** bản 12/02 chậm gần gấp đôi bản 18/11 (file mẫu 8 trang: 108 giây → 224 giây, máy 2 nhân). Mỗi trang gọi Tesseract khoảng 160–180 lần ở vùng nhỏ (ô bảng, dòng), mỗi lần mất ~0,28 giây vì phải nạp lại model.
**Ảnh hưởng:** chỉ sửa lỗi; hồi quy 17/17 đạt.

## 2026-12-02 – Bố cục PDF scan → Word giống bản gốc hơn
**Sửa:** `ocr_utils.py`: tiêu đề/chữ lớn đọc lại ở nhiều tỉ lệ, chọn bản đủ dấu (BIÊN BẢN KIỂM TRA không còn mất dấu); ô bảng chữ lớn đọc ở tỉ lệ 1.0.
**Thêm:** `pdf_to_excel.py`: dò khung chữ nhật nhỏ ("Mẫu: BM…"), gạch chân, chữ đậm, chiều cao bảng. `pdf_to_word.py`: khung viền, gạch chân, đậm đúng chỗ, cỡ chữ theo trang, dòng nhiều cột/dòng dài tự thu cỡ để vừa 1 hàng, lề trên dưới 0,35".
**Kiểm:** 2 trang biên bản VT DVSC → đúng 2 trang Word; hồi quy 17/17.
**Còn lại:** OCR vẫn có lỗi dấu lẻ ở chữ thường (vd. "tháng", "Chi nhánh"), tiêu đề cột bảng nhỏ; sửa tay ở bước xem trước.

## 2026-12-01 – Kiểm tra hoàn thiện
**Sửa:** `ui_split.py`: tab tách trang lỗi khi PDF chỉ 1 trang (giá trị mặc định "Số trang mỗi nhóm" vượt tối đa) → `min(2, max(1, n))` (ed230e8).
**Thêm:** `tests/data/` file mẫu (PDF Việt 3 trang, PDF Anh kỹ thuật, Word, Excel).
**Kiểm online:** 30/11 app báo "Error running app" → Reboot app, chạy lại bình thường; dịch thật bằng MyMemory đạt. 1/12: tách trang, PDF→Excel/Word, Word→PDF, tab Dịch đều chạy; số liệu và dấu tiếng Việt đúng. Lưu ý: app ngủ khi lâu không dùng, đánh thức ≈ 6 phút.
**Ảnh hưởng:** không đổi chức năng; hồi quy 17/17 đạt.

## 2026-11-19 – Dịch tài liệu kỹ thuật (R25–R29)
**Thêm:** tab "🌐 Dịch tài liệu" (`ui_translate.py`); `translate_utils.py` (MyMemory → Google dự phòng, cắt đoạn ≤400 byte, bộ nhớ đệm, thuật ngữ, bắt lỗi hết hạn mức); `glossary.py` (khoảng 100 thuật ngữ thiết bị cảng Anh/Đức → Việt); `translate_doc.py` (gộp dòng thành đoạn, dựng Word có hình giữ nguyên, font Đông Á cho Nhật/Trung); `figure_utils.py` (nhận hình vẽ/ảnh trên trang có lớp chữ và trang scan); `ocr_utils.py` nhận ngôn ngữ OCR theo từng yêu cầu (vie/eng/deu/jpn/chi_sim/chi_tra), `tessdata/` thêm 4 model "best" (+49 MB); `packages.txt` thêm fonts-noto-cjk.
**Sửa nhỏ:** `pdf_to_excel.convert_pdf` thêm tham số `lang`, `figures` (mặc định như cũ); `pdf_to_word._set_font` đặt được font Đông Á; trang có lớp chữ ghi thêm `xr`, `h` cho dòng chữ.
**Kiểm:** 17 bài hồi quy đạt (thêm 4 bài dịch: cắt đoạn/thuật ngữ/đệm/chuyển dịch vụ; hình + bảng + Word tiếng Việt; font CJK; OCR tiếng Đức); AppTest tab dịch với dịch vụ giả. Dịch vụ thật chưa gọi được từ môi trường phát triển (mạng bị chặn) → kiểm trên bản online.
**Ảnh hưởng:** các chức năng cũ không đổi.

## 2026-11-18 – Tăng tốc PDF → Excel/Word (không đổi kết quả)
**Sửa:** `pdf_to_excel.py`: `convert_pdf` xử lý nhiều trang song song (tối đa 4 trang cùng lúc, theo số nhân CPU), dựng ảnh trang ở luồng chính vì PyMuPDF không an toàn đa luồng; thanh tiến trình ghi "Xong trang n – x/y". `process_scan_page` nhận thêm ảnh dựng sẵn.
**Đo thử:** file mẫu 8 trang scan, máy 2 nhân: 146 giây → 108 giây (-26%); nội dung 8/8 trang giống hệt bản trước. Máy nhiều nhân hơn sẽ nhanh hơn nữa.
**Đã thử và KHÔNG áp dụng:** thay khử nhiễu fastNlMeans bằng medianBlur (-3 giây/trang) và dò độ nghiêng trên ảnh thu nhỏ (-4 giây/trang): nhanh hơn nhưng làm đổi nội dung đọc được ở 6–7/8 trang, chưa có căn cứ là tốt hơn hay kém hơn.
**Sửa lỗi:** bản đẩy lên lúc đầu làm mất định nghĩa `_NUM`, `_DATE` (lỗi NameError khi tạo file Excel); đã khôi phục ngay trong lần đẩy kế tiếp.
**Ảnh hưởng:** chỉ tốc độ; hồi quy đạt toàn bộ.

## 2026-11-18 – Chọn file cần tải, chuyển Word/Excel theo nhóm (R23, R24)
**Thêm:** `ui_split.py`: cột tích "Tải" trong bảng "Danh sách file sẽ tạo" (bỏ tích thì file không được tạo và không có trong .zip; nút ghi "Tách (x/y PDF đã tích)"); mục "Chuyển các file đã tích sang Word / Excel" điền sẵn ô "Trang cần chuyển". `pdf_splitter.py`: `selected_pages`, `pages_to_range_text`. `app.py`: ô "Trang cần chuyển" có khóa riêng theo tên file để được điền sẵn. `tests`: thêm `test_select_groups_and_range_text`.
**Ảnh hưởng:** logic tách và các chức năng cũ không đổi; hồi quy đạt toàn bộ bài hiện có (bài dùng file mẫu thiếu thì bỏ qua như trước).

## 2026-11-16 (đêm) – Lưới tách trang mô phỏng như công cụ mẫu (R15)
**Thêm/sửa:** `ui_split.py` + `style.py`: mỗi file là một dải nền màu liền nhau (cùng màu với thanh "File n"); giữa hai trang là đường dọc – nét liền đậm kèm nút tròn ✂ đặc = đang cắt, nét đứt nhạt kèm nút tròn rỗng = chưa cắt; dòng tóm tắt "N trang → M file · K điểm cắt"; khối "Mô phỏng kết quả sau khi cắt" liệt kê từng file với ảnh thu nhỏ các trang; nút cuối ghi "Tách (M PDF) → tạo file để tải".
**Ảnh hưởng:** logic tách không đổi; chỉ đổi cách hiển thị.

## 2026-11-16 (đêm) – Giao diện nổi bật hơn
**Thêm:** `style.py` (biểu ngữ xanh đậm có đường cam, thẻ tab lớn đổi màu khi chọn, khung tải file nét đứt xanh, nút chính màu cam, nút tải màu xanh lá, hộp thông báo có màu theo loại); `.streamlit/config.toml` đặt bảng màu (chữ xanh đen, nền xanh nhạt, nút cam).
**Ảnh hưởng:** chỉ đổi giao diện, không đổi chức năng.

## 2026-11-16 (đêm) – Giai đoạn 4: Word/Excel → PDF (R12, R13, R3)
**Thêm:** `office_to_pdf.py` (LibreOffice headless, hồ sơ riêng mỗi lần chạy nên nhiều người dùng cùng lúc không tranh khóa; kiểm tra font nhúng và đối chiếu chữ có dấu với file gốc), `ui_office.py` (xem trước ảnh trang, báo font, tải PDF); `app.py` chia hai tab lớn: "PDF → Word / Excel, tách trang" và "Word / Excel → PDF"; `packages.txt` thêm fonts-liberation, fonts-dejavu, fonts-crosextra-carlito/caladea; README thêm bước cài LibreOffice.
**Sửa:** PDF tạo từ Word có font thiếu dấu Việt (Cambria) làm pdfplumber đọc ra `(cid:N)` → đọc lại vùng đó bằng PyMuPDF.
**Hạn chế:** font gốc thiếu glyph tiếng Việt (Cambria) bị thay bằng DejaVu, app cảnh báo; chữ thay thế làm lớp chữ bị tách rời khi đọc lại.
**Ảnh hưởng:** hồi quy 12/12 đạt (thêm 2 bài); các chức năng cũ không đổi.
**Sửa khi đưa lên Streamlit Cloud:** `requirements.txt` thiếu `python-docx` và `pillow` → thêm (lỗi ModuleNotFoundError khi chạy online).

## 2026-11-16 (tối) – Giai đoạn 3: PDF → Word + R22 (dấu, chữ ký là ảnh)
**Thêm:** `pdf_to_word.py` (đoạn, tab nhiều cột, căn giữa, bảng có ô gộp và độ rộng cột, ảnh dấu/chữ ký nổi đúng vị trí); `mark_utils.py` (tách dấu đỏ, chữ ký xanh/đen thành PNG nền trong suốt); `app.py`: tab "PDF → Excel / Word", xem trước ảnh dấu/chữ ký có ô "Giữ", nút "Tạo file Word".
**Sửa:** xóa mực màu mạnh hơn trước OCR; lọc từ rác do nét ký bị đọc nhầm; Excel cũng chèn ảnh dấu/chữ ký; 3 bài kiểm tra mới (Word, Excel có ảnh, tách dấu).
**Cơ sở dữ liệu:** migration `pdf_tool_log_cho_phep_ghi_an_danh` (cho phép ghi nhật ký không cần đăng nhập; bảng chỉ cho người đăng nhập đọc).
**Ảnh hưởng:** hồi quy 10/10 đạt; PDF → Excel chỉ thêm ảnh, số liệu không đổi.

## 2026-11-16 (chiều) – Giai đoạn 1: tách / sắp xếp trang trực quan
**Thêm:** `pdf_splitter.py` (nhóm trang, tách, xoay, xóa, dời, zip, tên file an toàn), `ui_split.py`, `preview_utils.py`; `app.py` thành hai tab (Tách/sắp xếp trang; PDF → Excel). R20: gợi ý điểm ngắt theo tiêu đề đầu trang (A: mỗi biên bản một file; B: theo bộ hồ sơ lặp lại).
**Sửa trong lúc làm:** dòng chữ thường "Nhân viên Ban KTVTAT" bị nhận nhầm là tiêu đề "BIÊN BẢN" → chỉ xét từ viết hoa. Đổi `use_container_width` sang `width="stretch"`; yêu cầu `streamlit>=1.52`.
**Phát hiện:** file 16 trang mẫu gồm 4 bộ hồ sơ × 4 loại biên bản (1-4, 5-8, 9-12, 13-16); chế độ B tách đúng như vậy.
**Ảnh hưởng:** PDF → Excel không đổi, hồi quy 7/7 đạt.

## 2026-11-16 – Giai đoạn 2 (PDF → Excel) + lõi OCR của giai đoạn 5
**Thêm**
- `ocr_utils.py`: nhận biết PDF có lớp chữ / scan / hỗn hợp; dựng ảnh 300 DPI; khử nghiêng; loại dấu mộc màu; OCR Tesseract `vie+eng` (2 biến thể ảnh, chọn theo độ tin cậy).
- `pdf_to_excel.py`: dò bảng bằng đường kẻ, nhận ô gộp, OCR từng ô, cột số đọc bằng chế độ chỉ-chữ-số; PDF có lớp chữ dùng pdfplumber; xuất xlsx (số là số, ngày dd/mm/yyyy, giữ số 0 đầu, mỗi trang một sheet hoặc gộp, khổ in A4 vừa ngang).
- `app.py`: tải PDF, báo cách xử lý, chọn trang, xem trước và sửa tay trước khi tải.
- `validators.py`, `log_utils.py`, `tests/test_regression.py`, `SPEC.md`.
- `tessdata/` (model Tesseract "best" vie + eng, tải từ kho chính thức tesseract-ocr/tessdata_best), `fonts/` (DejaVu Sans).
**Sửa trong lúc làm:** ô bắt đầu bằng "=" bị Excel hiểu là công thức; cột STT không thành số khi có 1 ô OCR sai; khổ in tràn trang.
**Chưa hoạt động:** nhật ký Supabase – bảng `pdf_tool_log` hiện chỉ cho người đã đăng nhập ghi (RLS), chờ quyết định.
**Ảnh hưởng:** chưa có phần cũ nào bị ảnh hưởng (đây là phiên bản đầu).
