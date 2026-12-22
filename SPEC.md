# SPEC – Ứng dụng chuyển đổi file (Streamlit)

Nguồn chuẩn duy nhất. Trạng thái: Đạt / Chưa làm / Hỏng (cập nhật sau mỗi lần kiểm tra).

## Ràng buộc
| Mã | Yêu cầu | Trạng thái |
|---|---|---|
| R1 | Chỉ dùng công cụ miễn phí/mã nguồn mở | Đạt |
| R2 | Tiếng Việt Unicode đúng dấu ở mọi chiều chuyển đổi | Đạt (đã kiểm: trích lớp chữ, xuất xlsx); OCR còn lỗi dấu lẻ → sửa tay ở bước xem trước |
| R3 | PDF tạo ra nhúng font TTF tiếng Việt (DejaVu Sans/Noto Sans/Be Vietnam Pro) | Đạt cho Word/Excel → PDF (LibreOffice nhúng Liberation/DejaVu, app báo font đã nhúng chưa); PDF tách trang là bản sao, giữ nguyên font gốc |
| R4 | Phát hiện font cũ VnTime/VNI/TCVN3 và đổi sang Unicode | Đạt một phần (6/12): `font_utils.py` đổi VNI (hoa+thường, đối chiếu bảng MIT 130/134 chữ, 4 chữ lệch là lỗi của bảng đó) và TCVN3 chữ thường (74/74); Word (.docx) font cũ được đổi trước khi xuất PDF; PDF trang dùng font cũ chuyển sang OCR. Chưa hỗ trợ: TCVN3 chữ hoa có dấu (font .VnTimeH…), VPS/VISCII → không đoán, dùng OCR. Chưa thử trên file thật (chưa có mẫu font cũ) |
| R5 | OCR Tesseract `vie+eng`; tiền xử lý: xoay thẳng, khử nghiêng, đen trắng, 300 DPI | Đạt một phần (khử nghiêng nhỏ ±5°; chưa tự xoay trang ngược 90°/180°) |
| R6 | Luôn có bước "Xem trước kết quả" trước khi tải | Đạt (PDF→Excel/Word, Word/Excel→PDF, tách trang, dịch tài liệu) |
| R7 | Tự nhận biết PDF có lớp chữ hay PDF scan, và báo cho người dùng | Đạt |
| R8 | Nhật ký thao tác (tên file, thời gian, loại, kết quả) vào bảng Supabase `pdf_tool_log` | Đạt khi đã khai báo SUPABASE_URL và SUPABASE_KEY (khóa publishable); đã thử ghi bằng quyền ẩn danh |
| R9 | Chạy được trên Windows và triển khai Streamlit Community Cloud + GitHub | Online: Đạt (16/11, kho GitHub công khai `bhnguyen071080-gif/pdf-converter`, app Streamlit Cloud, khóa Supabase đặt trong Secrets). Kiểm lại 1/12: chạy tốt (app ngủ khi lâu không dùng, đánh thức ≈ 6 phút; lỗi "Error running app" → Manage app → ⋮ → Reboot app). Windows: có hướng dẫn README, chưa thử trên máy thật |

## Chức năng
| Mã | Yêu cầu | Trạng thái |
|---|---|---|
| R10 | PDF → Excel: nhận diện bảng; chọn mỗi bảng/trang một sheet hoặc gộp | Đạt (mỗi trang một sheet hoặc gộp; chưa có "mỗi bảng một sheet") |
| R11 | PDF → Word (.docx): giữ bảng, ô gộp, canh lề, font Times New Roman | Đạt (thử nghiệm 4 trang mẫu: 4 trang Word) |
| R12 | Word → PDF (LibreOffice headless) | Đạt (.docx/.doc/.odt/.rtf; có xem trước; kiểm đủ dấu Việt) |
| R13 | Excel → PDF (LibreOffice headless) | Đạt (.xlsx/.xls/.ods/.csv; cột hẹp có thể hiện ### như Excel; chưa có tùy chọn vừa khổ giấy) |
| R14 | Giữ bố cục bảng, canh lề; số liệu là số; ngày dd/mm/yyyy | Đạt |
| R15 | Tách trang: ảnh thu nhỏ theo hàng, "đường ngắt" bật/tắt giữa hai trang, tô màu nhóm | Đạt (ảnh thu nhỏ theo hàng; dải nền màu từng file; đường cắt nét liền/nét đứt + nút tròn ✂; mô phỏng kết quả sau khi cắt) |
| R16 | Nút nhanh: tách từng trang / theo nhóm N trang / nhập dải trang (1-3, 4, 5-8) | Đạt (3 nút nhanh + gộp 1 file) |
| R17 | Xem trước danh sách file sẽ tạo (tên, số trang); nhiều file nén .zip; tên sửa được | Đạt (xem trước danh sách, sửa tên, tự thêm .pdf/chống trùng, nhiều file nén .zip) |
| R18 | Xoay trang, xóa trang, sắp xếp lại thứ tự trang | Đạt (xoay, xóa, khôi phục, dời trang; dời bằng nút, chưa kéo-thả) |
| R19 | Chuyển một phần: chọn trang/vùng sang Word hoặc Excel | Chọn trang sang Excel: Đạt; chọn trang sang Word: Đạt; chọn vùng: Chưa làm |

## Quy trình
Giai đoạn: 1 tách trang → 2 PDF→xlsx → 3 PDF→docx → 4 chiều ngược lại → 5 OCR và font.
Thứ tự thực tế: 2 (PDF scan → xlsx) → 1 (tách trang) → 3 (PDF → docx) → 4 (Word/Excel → PDF), xong 16/11; còn giai đoạn 5 (font cũ VnTime/VNI/TCVN3, tự xoay trang) và triển khai.

## Bổ sung từ ảnh người dùng gửi 16/11/2026 (giao diện tách trang – R15 đến R18, R20)
Giao diện mẫu: ảnh thu nhỏ các trang xếp theo hàng; giữa hai trang là biểu tượng kéo; đường liền xanh = có ngắt, đường nét đứt = không ngắt; mỗi nhóm giữa hai đường ngắt tô nền riêng; nút "Tách (5 PDF)" ghi số file sẽ tạo; có ô "Tách sau mỗi N trang"; có chế độ Trích trang; xoay, xóa trang; sắp xếp.
Cách làm trong Streamlit (miễn phí, không cần thành phần trả phí): cột ảnh thu nhỏ + nút bật/tắt ngắt giữa các cột; tô nền theo nhóm.
Nhu cầu thực tế từ ảnh: một file scan 16 trang gồm nhiều biên bản liền nhau, cần tách thành từng biên bản (ví dụ 5 file).
| Mã | Yêu cầu bổ sung | Trạng thái |
|---|---|---|
| R20 | Gợi ý điểm ngắt tự động: OCR phần đầu mỗi trang, nơi có tiêu đề "BIÊN BẢN…" hoặc mã mẫu "BM:…" thì đề xuất ngắt trước trang đó; người dùng bấm sửa lại | Đạt (thử nghiệm): 2 chế độ gợi ý – A mỗi biên bản một file, B theo bộ hồ sơ lặp lại |
| R21 | (chưa được đồng ý) Tên file khi tách gợi ý theo tiêu đề biên bản + ngày đọc được; người dùng sửa được | Đề xuất |
| R22 | Con dấu, chữ ký giữ nguyên dạng ảnh (không OCR) trong Word và Excel; xem trước, bỏ chọn được | Đạt thử nghiệm. Hạn chế: chữ ký dính sát chữ in (vd. "KTVTAT") có thể không tách được |
| R23 | Chọn file cần tải: cột tích "Tải" trong bảng "Danh sách file sẽ tạo"; file không tích thì không tạo, không có trong .zip | Đạt (18/11, thử bằng AppTest: tích file 1, 3, 6 → zip đúng 3 file) |
| R24 | Chuyển Word/Excel theo nhóm đã tích: nút điền sẵn ô "Trang cần chuyển" bằng các trang của nhóm đã tích | Đạt (18/11). Hạn chế: chuyển gộp thành một file Word/Excel, chưa tách mỗi nhóm một file; chuyển theo trang gốc, không áp dụng xoay trang |

## Bổ sung 19/11/2026 – Dịch tài liệu kỹ thuật thiết bị cảng biển (R25–R29)
Yêu cầu của người dùng: có tài liệu chuyên ngành kỹ thuật thiết bị cảng biển bằng tiếng nước ngoài; cần chọn ngôn ngữ dịch, xuất PDF hoặc Word, và tái hiện hình ảnh như nguyên bản nếu làm được. Chỉ dùng dịch vụ MIỄN PHÍ.
Xung đột với phần đã làm: không (OCR thêm tham số ngôn ngữ, mặc định vẫn `vie+eng`; luồng PDF→Excel/Word không đổi).
| Mã | Yêu cầu | Trạng thái |
|---|---|---|
| R25 | Chọn ngôn ngữ gốc và ngôn ngữ đích: Việt, Anh, Đức, Nhật, Trung giản thể, Trung phồn thể; chọn trang cần dịch | Đạt (dịch vụ giả + dịch thật trên bản online 30/11) |
| R26 | OCR đúng ngôn ngữ gốc (Tesseract eng/deu/jpn/chi_sim/chi_tra + vie, model "best" đi kèm dự án); trang có lớp chữ thì trích trực tiếp | Đạt. Hạn chế: tiếng Trung/Nhật đọc sai chữ lẻ ở chữ nhỏ → sửa ở cột "Gốc" rồi tích "Dịch lại" |
| R27 | Dịch bằng dịch vụ miễn phí: MyMemory, hết hạn mức tự chuyển Google (web, không chính thức); từ điển thuật ngữ cảng biển Anh/Đức → Việt, người dùng bổ sung; bộ nhớ đệm; bắt buộc tích đồng ý gửi văn bản ra ngoài; nút "Dịch thử" | Đạt (logic + dịch thật bằng MyMemory trên bản online 30/11). Hạn chế: chất lượng do dịch vụ quyết định, ô "Part" có thể dịch thành "Từng Phần (Part)" → thêm thuật ngữ "Part = Phụ tùng"; MyMemory ~5.000 ký tự/ngày (50.000 nếu nhập email) |
| R28 | Giữ nguyên hình vẽ/ảnh: ảnh nhúng + bản vẽ vector (trang có lớp chữ), vùng hình (trang scan); chữ trong hình giữ nguyên, không dịch | Đạt (thử với PDF mẫu). Hạn chế: hình chèn thành ảnh nối theo dòng văn bản (không đặt đúng tọa độ tuyệt đối); con dấu/chữ ký không đưa vào bản dịch |
| R29 | Xem trước và sửa bảng Gốc/Bản dịch trước khi xuất; xuất Word (.docx) hoặc PDF (qua LibreOffice) có xem trước trang; chữ Nhật/Trung dùng font Noto CJK | Đạt. Hạn chế: bố cục dựng lại theo dòng chảy văn bản (đoạn, bảng, hình), không giống từng điểm ảnh bản gốc |
| R30 | Tăng tốc PDF scan → Excel/Word mà kết quả giống bản trước ≥ 98% | Đạt (2/12): 8 trang mẫu 210 → 76 giây (máy 2 nhân); giống chữ trung bình 98,8%, thấp nhất 98,2%; so với chữ chuẩn (PDF có lớp chữ chuyển thành ảnh) hai bộ máy đọc ngang nhau |
| R31 | Hỏi lại kèm ảnh: dòng/ô đọc độ tin cậy dưới 85% hiện kèm ảnh gốc, vị trí hàng/cột, ô sửa nhanh; tích "Chỉ hiện chỗ chưa chắc chắn"; thẻ trang ghi số chỗ ⚠ | Đạt (2/12, thử giả lập trang 3–4: 9 chỗ). Hạn chế: lỗi dấu lẻ ở dòng độ tin cậy cao vẫn không được đánh dấu |
| R32 | Nhớ kết quả PDF → Excel/Word theo (file, trang, ép OCR): chuyển lại ra ngay | Đạt (2/12); giữ tối đa 4 kết quả, mất khi app khởi động lại |

## Bổ sung 2/12/2026 – Ô vuông tick trên phiếu/biểu mẫu (R33) và bài học kinh nghiệm
Nguồn: một phiếu nhận xét có 9 ô tick (người dùng gửi 2/12, không lưu trong kho) chuyển sang Word bị mất/biến dạng cả 9 ô tick: ô trống đọc thành "II", "=", "[L]", "[]"; ô có chữ X mất ô, chỉ còn chữ "X" trơ; PDF có lớp chữ thì ô trống biến mất hoàn toàn nên không biết ô nào đã chọn.
Xung đột với phần đã làm: không (chỉ thêm bước dò ô vuông; dòng không có ô vuông giữ nguyên).
| Mã | Yêu cầu | Trạng thái |
|---|---|---|
| R33 | Nhận diện ô vuông tick ở cả PDF có lớp chữ và PDF scan/ảnh: ô đã chọn (có X, ✓ hoặc tô đặc) xuất ☒, ô trống xuất ☐, đúng vị trí trong dòng; không để OCR đọc ô thành chữ rác; ô khó phân biệt thì đưa vào danh sách ⚠ kèm ảnh gốc (R31) | Đạt (2/12): phiếu mẫu 9/9 ô đúng ở cả 2 nhánh; thử giả lập 20/20 (X, ✓ vẽ nét, tô đặc, nghiêng 1,2°, JPEG 40, nhiễu 0,5%); 8 trang scan mẫu không đổi (giống 100%, không ô nhầm). Hạn chế: ô nằm TRONG bảng chưa xử lý; ô dính liền chữ/đường kẻ khác có thể không tách được; ô nhỏ hơn ~3 mm không nhận (tránh nhầm chữ in đậm); dấu mờ (mực 1,5–9%) được hỏi lại kèm ảnh |

**Bài học kinh nghiệm (áp dụng cho mọi lần nâng cấp sau):**
1. Kiểm chứng bằng chính file người dùng gửi, đối chiếu từng điểm với bản gốc (ở đây là 9 ô tick); chỉ có câu mẫu tiếng Việt là chưa đủ.
2. Ký hiệu không phải chữ (ô tick, khung, gạch chân, con dấu) phải được dò riêng bằng hình học, không giao cho OCR. OCR chỉ đọc chữ.
3. Chỗ có thể sai mà hậu quả lớn (đã chọn hay chưa chọn) phải cho người dùng xác nhận bằng ảnh gốc, không tự quyết im lặng.
4. Mỗi chiều chuyển đổi (có lớp chữ / scan) phải thử riêng; một lỗi thường có mặt ở cả hai nhánh.
5. Chạy kiểm tra hồi quy phải xem mã thoát, không đưa qua `tail`/`grep` làm mất kết quả; chỉ đẩy lên GitHub khi mã thoát = 0.
6. Sửa hàm lớn bằng cách thay đoạn văn bản dễ xóa nhầm phần lân cận: sau mỗi sửa phải chạy lại toàn bộ bài kiểm.
7. Bài kiểm giả lập chưa đủ: mỗi lần sửa thuật toán nhận dạng phải chạy lại trên file thật của người dùng (sửa điều kiện góc ô làm mất 4/9 ô trên phiếu thật dù bài giả lập vẫn đạt; đã thêm ca thử ô lớn nét mảnh 300 DPI).
8. Đo tỉ lệ "mực" phải đo trên ảnh xám, không đo trên ảnh nhị phân: nhị phân (ngưỡng thích nghi) làm rỗng ô tô đặc.

## Bổ sung 3/12/2026 – Biểu mẫu cố định: nhận mẫu, suy luận, học và ghi nhớ (R34–R38)
Nguồn: bản "Kế hoạch sửa chữa, bảo dưỡng T10" (9 trang scan, biểu mẫu giống nhau mọi tháng) chuyển sai nhiều: tiêu đề cột vỡ, tên phương tiện/giờ-km đọc sai ("RTG2I", "313", "35.3:0/324"), ô số ra chữ rác, dấu "1" bị mất, hàng/ô gộp nhầm. Máy không biết đây là mẫu quen, không kiểm tra hợp lý, không nhớ chỗ người dùng đã sửa.
Xung đột với phần đã làm: không; chỉ áp cho bảng khớp mẫu (có ô tích tắt "Dùng biểu mẫu đã biết"); bảng khác giữ nguyên cách cũ.
| Mã | Yêu cầu | Trạng thái |
|---|---|---|
| R34 | Tự nhận biết biểu mẫu đã biết (theo vị trí 26 cột, hoặc chữ tiêu đề ở PDF có lớp chữ): tiêu đề và ô gộp lấy từ mẫu, không đọc lại; hiện thông báo mẫu đã nhận và số ô tự sửa | Đạt (3/12) |
| R35 | Đọc theo KIỂU cột: Stt/giờ-km/số chỉ cho phép ký tự số; nét đứng đơn lẻ = số 1; ô có mực mà không ra số thì hỏi lại, không lặng lẽ bỏ; dòng phương tiện không có ô gộp bừa | Đạt (3/12) |
| R36 | Đối chiếu tên + Stt phương tiện với danh sách mẫu theo thứ tự dòng (mẫu gốc T10 + phương tiện người dùng đã ghi nhớ); giờ/km chuẩn "xx.xxx / n"; không khớp thì hỏi lại, không tự đoán | Đạt (3/12) |
| R37 | Suy luận kiểm tra chéo: dòng Cộng = tổng các dòng của nhóm (xuyên trang), Tổng cộng = tổng các Cộng, giờ hoạt động không nhỏ hơn tháng trước, mỗi dòng chỉ một cấp BD; lệch thì hỏi lại kèm ảnh ô gốc và lý do | Đạt (3/12) |
| R38 | Ghi nhớ: nút "💾 Ghi nhớ bản đã sửa" lưu danh sách phương tiện, giờ hoạt động và chỗ sửa Stt/tên/giờ-km (file trên máy + bảng Supabase `pdf_tool_memory`); lần sau tự áp dụng. Số đếm không học (đổi theo tháng) | Đạt (3/12) |

## Bổ sung 4/12/2026 – Mẫu tương đương khác hãng phân phối (R39)
Nguồn: dự thảo biểu mẫu BM 01.01 mới (11/2026) đổi tên cột: Mỡ V220 0/V220 3 → EPL0/EPL3 (cùng loại mỡ, khác hãng phân phối), "Số km" → "Giờ máy", "Phương tiện thiết bị, công cụ xếp dỡ" → "PTTB, CCXD"; bề rộng cột khác bản T10. Hiểu yêu cầu của người dùng: app phải nhận ra các mẫu tương đương này là cùng một biểu mẫu.
Xung đột với phần đã làm: không (thêm biến thể mẫu, mẫu T10 giữ nguyên; danh sách phương tiện và bộ nhớ ghi nhớ dùng chung).
| Mã | Yêu cầu | Trạng thái |
|---|---|---|
| R39 | Nhận ra cả hai bản biểu mẫu kế hoạch sửa chữa, bảo dưỡng tháng (bản T10 và BM 01.01 11/2026): PDF scan nhận theo lưới cột, PDF có lớp chữ nhận theo chữ tiêu đề (V220 ≡ EPL); tiêu đề xuất ra đúng tên của bản nguồn; danh sách phương tiện và ghi nhớ dùng chung | Đạt (4/12) thử trên bản biểu mẫu mới dựng từ file docx của người dùng, cả PDF có lớp chữ lẫn PDF scan 300 DPI: nhận đúng biến thể, tiêu đề ra EPL0/EPL3/Giờ máy; bản T10 không đổi (trang 3: 100% ô giống bản trước). Chưa thử trên bản in/quét thật của biểu mẫu mới: lưới cột lấy từ bản dựng docx, nếu bản in lệch hơn 0,6% bề rộng bảng thì không nhận mẫu (rơi về đọc chung như trước) |

## Bổ sung 4/12/2026 (chiều) – Suy luận và hỏi lại đúng chỗ (R40–R42)
Nguồn: người dùng nhận xét về kết quả T10: (1) danh sách phương tiện đã biết, không nên hỏi lại tên; (2) hỏi quá nhiều là do cách suy nghĩ sai; (3) cần suy luận để hiểu, không chỉ đánh dấu; (4) chỉ hỏi lại số còn nghi vấn.
Xung đột với phần đã làm: có – thay quy tắc đánh dấu của R31/R35–R37 (đánh dấu mọi ô độ tin cậy < 70% và vài ô quanh chỗ cộng lệch) bằng đánh dấu sau suy luận; các phần còn lại giữ nguyên.
| Mã | Yêu cầu | Trạng thái |
|---|---|---|
| R40 | Tên và Stt phương tiện lấy theo vị trí trong danh sách mẫu: dòng đã được các dòng kề định vị đúng trình tự (kể cả dòng Cộng/nhãn nhóm bị OCR thành chữ rác) thì không hỏi lại; chỉ hỏi dòng nằm ngoài trình tự hoặc không có trong danh sách | Đạt (phần 1 T10); phần 2 chưa có mẫu |
| R41 | Suy luận bằng ràng buộc cộng hai chiều: số đã được Cộng/Tổng cộng xác nhận thì không hỏi lại; ô Cộng/Tổng cộng đọc TRỐNG mà các dòng có số thì máy tự điền (ghi chú 'máy suy ra', xem được trong danh sách); ô đã có số mà lệch thì dùng Tổng cộng làm chứng (chỉ khi đủ mọi nhóm) để xác định ô Cộng hay ô dòng sai và đưa gợi ý số kèm lý do, không tự sửa | Đạt (kiểm thử tổng hợp + T10); độ đúng của gợi ý trên bản scan thật chưa đo |
| R42 | Chỉ hỏi lại số còn nghi vấn sau suy luận, kèm ảnh gốc và gợi ý (nút dùng gợi ý); đếm theo ô cần xem, không đếm theo bảng | Đạt (giao diện chưa thử online) |

## Bổ sung 5/12/2026 – Vào app nhanh (R43)
Nguồn: người dùng phản ánh "chỉ vào hệ thống mà lâu quá". Nguyên nhân: Streamlit Community Cloud cho app ngủ sau 12 giờ không có người dùng; vào lại phải đánh thức (≈ 6 phút).
Xung đột với phần đã làm: không (chỉ thêm tác vụ nền ngoài app).
| Mã | Yêu cầu | Trạng thái |
|---|---|---|
| R43 | Vào app không phải chờ đánh thức: tác vụ GitHub Actions (miễn phí, `.github/workflows/keepalive.yml`) mở app mỗi 5 giờ, tự bấm nút đánh thức nếu đang ngủ | Đạt một phần (5/12): chạy tay trên GitHub thành công, app lên sau 11 giây; chạy tự động theo giờ và việc app không còn ngủ cần theo dõi vài ngày. Hạn chế: GitHub tự tắt lịch nếu kho 60 ngày không có thay đổi; giờ chạy có thể trễ |

## Bổ sung 5/12/2026 (tối) – Tăng tốc chuyển đổi scan, giữ nguyên độ chính xác (R44)
Nguồn: người dùng yêu cầu "tăng tốc nhanh nhất có thể, nhưng vẫn theo định hướng cũ, rõ ràng chính xác". Đo thực tế (T10, 1 trang scan): tiền xử lý ảnh chiếm hơn một nửa thời gian (dò góc nghiêng 9 giây, khử nhiễu 3 giây), OCR chỉ vài giây.
Xung đột với phần đã làm: không; ràng buộc: kết quả không kém đi so với bản trước (đối chiếu với ảnh gốc) và toàn bộ hồi quy đạt. Ghi chú: đặt mục tiêu 'giống ≥ 99% ô' là không thực tế vì OCR chữ nhỏ nhạy với thay đổi rất nhỏ của ảnh; tiêu chí đúng là so với ảnh gốc.
| Mã | Yêu cầu | Trạng thái |
|---|---|---|
| R44 | Rút ngắn thời gian PDF scan → Excel/Word mà kết quả không kém đi (so với ảnh gốc), mọi bài hồi quy đạt | Đạt (6/12): T10 9 trang 108,8 → 59,1 giây (máy 2 nhân, nhanh gấp 1,84); tổng kiểm tra hồi quy 98 → 35 giây. 23 ô giờ/km khác nhau đối chiếu ảnh: bản mới đúng hơn 6, kém hơn 4, còn lại cả hai cùng sai; số chỗ cần hỏi 155 → 159, giờ/km đúng định dạng 96/136 không đổi. Còn lại: đọc giờ/km vẫn sai nhiều (cả hai bản), chưa tăng tốc phần OCR từng ô |

## Bổ sung 6/12/2026 – Việc dở dang (R45–R47)
Nguồn: người dùng giao "chủ động làm hết công việc đang dang dở" (6/12). Gồm: cải thiện đọc cột giờ/km (sai nhiều nhất ở T10), mẫu cho phần 2 của T10 (bảng vật tư, trang 7–9), font cũ (R4), xuất bản rà soát dự thảo.
Xung đột với phần đã làm: không dự kiến; mọi thay đổi phải qua hồi quy và đối chiếu ảnh gốc.
| Mã | Yêu cầu | Trạng thái |
|---|---|---|
| R45 | Cột giờ/km (dạng "xx.xxx / n") đọc đúng hơn bản 5/12, đo trên bộ ô đã đối chiếu ảnh gốc; ô chưa chắc thì hỏi lại kèm ảnh | Đạt (6/12): bộ chuẩn 113 ô giờ/km của T10 trang 2–5 (đối chiếu ảnh): đúng 74% → 95,6% (trang 2: 40% → 85%). Nguyên nhân gốc: bước xóa mực màu xóa nhầm ~11.700 điểm chữ đen ám màu ở trang 2, 4 → chữ số thủng lỗ. Còn 5/113 ô sai. Số chỗ cần hỏi 159 → 119; giờ/km đúng định dạng 103/113 → 115/136; 2 vùng 'chữ ký' ở trang 2, 6 trước đây thật ra là chữ in (nhận nhầm), nay hết |
| R46 | Nhận mẫu phần 2 của T10 (trang 7–9: bảng vật tư/phụ tùng): tiêu đề, cột, dòng theo mẫu; giảm số chỗ phải hỏi lại | Đạt một phần (6/12): trang 8 không còn bị nhận nhầm là phần 1; Stt + tên 20 loại phương tiện (3–22) lấy theo danh sách mẫu, đối chiếu ảnh gốc đúng 20/20; chỗ cần hỏi trang 8: 57 → 19, trang 9: còn 1. Còn lại: mã vật tư/số lượng đọc OCR, vẫn hỏi nếu chưa chắc |
| R47 | Xuất bản rà soát dự thảo Quy định phối hợp CHP–DVKT và Biểu mẫu 11/2026 ra tài liệu Word | Đạt (6/12): file `Ra_soat_du_thao_CHP_DVKT.docx` – 26 điểm Quy định + 11 điểm biểu mẫu, có mức Cao/TB/Thấp. Viết lại từ đầu (bản 26 điểm cũ không lưu được); chưa kiểm hình vẽ sơ đồ |

## Bổ sung 6/12/2026 (sáng) – Sửa lỗi Stt trong Excel (R48)
Nguồn: người dùng báo file Excel T10 tải vào ứng dụng quản lý kỹ thuật phương tiện "không nhận" (6/12). Lỗi tìm thấy: cột Stt phân cấp bị ghi dạng số nên 3.10 → 3.1, 3.20 → 3.2, 4.40 → 4.4 (trùng Stt).
Xung đột với phần đã làm: không; R10 (số liệu dạng số) vẫn giữ cho các cột số khác, Stt đơn (1, 2, 3) vẫn là số.
| Mã | Yêu cầu | Trạng thái |
|---|---|---|
| R48 | Cột Stt phân cấp (1.1, 3.10…) giữ đúng dạng chữ khi xuất Excel | Đạt (6/12): T10 xuất lại đủ 3.10, 3.20, 4.10…4.50, 5.10; hồi quy 42/42 |

## Bổ sung 6/12/2026 (sáng) – Nâng cấp nhận diện bảng scan kế hoạch BD (R49)
Nguồn: người dùng yêu cầu "nâng cấp khả năng nhận diện" trước khi thử file tháng 11 (6/12). Đo trên T10 (9 trang scan).
Xung đột với phần đã làm: không; R45 (giờ/km) giữ nguyên, hồi quy 44/44.
| Mã | Yêu cầu | Trạng thái |
|---|---|---|
| R49 | Dòng Cộng/Tổng cộng đọc đúng cột và đúng số; ô số của mẫu kế hoạch BD ghi dạng số | Đạt (6/12): ô Cộng khớp tổng các dòng 193/220 → 216/220; chỗ app hỏi lại 84 → 50; giờ/km 108 → 110/113. Nguyên nhân: (1) dòng nền xám mất nét dọc → ô gộp giả, số rơi sang cột trái; (2) bước xóa mực màu xóa nhầm nét số in đậm ám xanh (140 → 110). 4 ô Cộng còn lệch do đọc sai ô dòng phương tiện, app đã gợi ý/hỏi lại. 139 phương tiện đủ (K33, 15C-059.54 bản gốc không có Stt) |

## Bổ sung 13–14/12/2026 – Bản scan đọc sát bản gốc hơn (R50–R53)
Nguồn: người dùng báo "bản scan chưa chuẩn gốc" (13/12), chọn phương án A đầy đủ. Đo trên 2 file VT DVSC T8 (ký 16-9 và 23-9, 24 trang scan JPEG ~190 DPI). Ảnh không bị giảm chất lượng: tách trang giữ nguyên ảnh gốc, OCR dựng 300 DPI.
Xung đột với phần đã làm: không. Bảng theo biểu mẫu kế hoạch BD (R34, R45, R49) không đổi: số liệu T10 trang 2–6 giống hệt bản trước.
| Mã | Yêu cầu | Trạng thái |
|---|---|---|
| R50 | Ô bảng scan: ô thấp có 2 dòng chữ đọc đủ 2 dòng; cột số (Stt, Số lượng, Bảo hành, hoặc bảng ít dòng chỉ lẫn 1–2 ký tự lạ) luôn đọc bằng chế độ số, số 1 có chân không bị bỏ trống; dòng đầu có Stt là dòng dữ liệu, không phải tiêu đề | Đạt (13/12): 16-9 tr.2, tr.6 tiêu đề bảng đúng hết (trước: "> ong", "Rib", "hing)"); 23-9 số lượng tr.3 (trống → 1), tr.4 ("]" → 1, "ồ" → 8), Stt tr.6 ("]" → 1); 16-9 tr.5, 6 tên vật tư 2 dòng "Cụm bánh răng dẫn động băng đai khung Stinis 2611-0083-0208" (trước: "Rs chs") |
| R51 | Sửa lỗi OCR tiếng Việt bằng bảng cụm từ quen thuộc (`ocr_fix.py`, chỉ sửa dấu khi chữ cái nền trùng khớp; không dùng cho dịch): tiêu đề chữ hoa đậm, Chi nhánh, tiến hành, kể từ, cổ phần, Ống thủy lực, Vòng bi, Ấn Độ, Thụy Điển, lập biên bản, xác định, chủng loại, nội dung, chống bão, động cơ, "Ong:" → "Ông:"; mã phương tiện QCI2 → QC12, RTGI0 → RTG10; vòng bi 77/C3 → ZZ/C3; ngày "1 1/09" → "11/09" | Đạt (13/12): dòng/ô sửa được 23-9: 51, 16-9: 144, T10: 16; không có chỗ sửa sai khi đối chiếu ảnh. Bổ sung cụm mới: thêm vào `PHRASES` |
| R52 | Từ rác do con dấu/chữ ký (độ tin cậy < 60, lẫn ký tự lạ *, #, {, ~; ký hiệu ~ — _ đứng riêng) và dòng gần như không đọc được (độ tin cậy < 30) bị bỏ; dòng chưa chắc vẫn hỏi lại kèm ảnh gốc | Đạt một phần (13/12): bỏ "CÔ*XGTYCOPHẨN", "{", "#"…; chữ nằm dưới con dấu đỏ vẫn có thể sai (vd. "DICH Xx TRL AT"), app vẫn đưa vào danh sách cần xem lại |
| R53 | Bảng scan: nét kẻ dọc/ngang mờ, đứt quãng ở một ô (nhưng rõ ở ô kề trước) vẫn là đường kẻ, không gộp nhầm hai ô; tiêu đề gộp ngang (dòng 0) giữ nguyên | Đạt (14/12): 23-9 tr.8 "8 \| Bép kim phun" tách đúng 2 ô (trước: gộp, lệch cột); tiêu đề "Thời gian / Bắt đầu – Hoàn thành" (16-9) không bị tách |

## Bổ sung 15/12/2026 – Khớp bản gốc từng ô, ô nghi ngờ phóng to (R54–R56)
Nguồn: người dùng gửi "Nghiệm thu BD T12 DVSC ký 15-12-26.pdf" + ảnh Excel app tạo, yêu cầu "kiểm tra, khớp khít trước khi ra sản phẩm" (15/12); đồng ý đề xuất R55 (15/12). STT 1, 3, 4… (thiếu 2) là đúng như bản gốc.
Xung đột với phần đã làm: không. Bảng biểu mẫu kế hoạch BD (T10) không đổi; Excel thêm hàng trống theo khoảng trống dọc của bản gốc (bố cục thay đổi, nội dung không đổi).
| Mã | Yêu cầu | Trạng thái |
|---|---|---|
| R54 | Bản scan → Excel/Word giống bản gốc: bỏ ký tự do dấu tích bút tay cạnh chữ in (~ © ? ° = « < Ỗ -); nhận ô khung "Mẫu: BM" hơi nghiêng; canh lề ô bảng (giữa/trái/phải) theo bản gốc; chữ đậm; giữ khoảng trống dọc để chữ ký không đè tên | Đạt (15/12): T12 2 trang hết ký tự dấu tích; ô "Mẫu: BM: 02.03" có; 100% ô thân bảng canh giữa như gốc; chữ ký nằm trên tên người ký |
| R55 | Ô nghi ngờ (tin cậy < 85%, có ký tự lạ trong từ, hoặc ở cột tên thiết bị mà không có trong danh mục): cắt riêng ô, phóng to 3 lần, làm nét, đọc lại; cột tên thiết bị đối chiếu danh mục (139 tên từ mẫu kế hoạch BD, chấp nhận nhầm 1/T/I/], 0/O…, chỉ khi ra đúng 1 tên); vẫn chưa chắc thì phần xem trước hiện ẢNH PHÓNG TO ô đó để người dùng sửa tay. Dấu câu cuối dòng là mẩu nét ký/bút màu thì bỏ | Đạt (15/12): "R1G2]" → "RTG 21" (người dùng xác nhận RTG21); "Tổ sửa chữa 2 ." → "2" |
| R56 | Bộ hồi quy so TỪNG dòng/ô với bản chuẩn gõ từ ảnh gốc (`samples/t12_truth.py`; có họ tên người ký nên không đưa lên kho công khai, bản lưu ở thư mục dự án doi-chieu-t12/) | Đạt (15/12): T12 168/168 mục khớp (khoảng trắng trước dấu câu không tính); hồi quy 49/49 |

## Bổ sung 22/12/2026 – Kiểm tra định kỳ và tối ưu tốc độ (R57)
Nguồn: người dùng "khởi động kiểm tra và tối ưu ứng dụng" (22/12). App online chạy bình thường, nhật ký 20 ngày không lỗi, hồi quy 49/49.
Xung đột với phần đã làm: không; không đổi giao diện, chức năng.
| Mã | Yêu cầu | Trạng thái |
|---|---|---|
| R57 | Chuyển bản scan nhanh hơn mà không giảm độ chính xác | Đạt (22/12): T10 9 trang 52–59 → 39–45 giây (máy 4 nhân; Streamlit Cloud ít nhân hơn nên lợi nhiều hơn). Dò góc nghiêng 4–8 → 0,3 giây/trang. Ô Cộng khớp 216/220 → 238/242; chỗ hỏi lại 47 → 42; giờ/km giữ 110/113 |

## Bổ sung 22/12/2026 – Tự học, kiểm chéo, biểu mẫu BM 02.0x, nhật ký đo lường (R58–R61)
Nguồn: người dùng đồng ý đề xuất 1, 2, 3, 5 (22/12). Đề xuất 4 (xuất bảng phẳng cho ứng dụng quản lý kỹ thuật) vẫn chờ file mẫu nhập liệu.
Xung đột với phần đã làm: không. Biểu mẫu kế hoạch BD (R39–R49) giữ nguyên cách nhớ/kiểm Cộng cũ; phần mới áp cho mọi bản scan khác.
| Mã | Yêu cầu | Trạng thái |
|---|---|---|
| R58 | Tự học từ chỗ sửa tay: nút "Ghi nhớ" có với MỌI bản scan; app lưu cặp "máy đọc → người sửa" (cả ô, cả dòng, cụm từ ngắn) vào bảng Supabase `pdf_tool_memory` (mục chung `_ocr`); lần sau tự áp, báo số chỗ đã áp. Không học số đếm (đổi theo phiếu) | Đạt (22/12): `form_utils.learn_items/apply_memory`; chỉ áp trang OCR; mục "🧠 Bộ nhớ sửa tay" xem và quên từng mục. Kiểm bằng dữ liệu dựng sẵn (học "Bio dudng → Bảo dưỡng", áp lại ở dòng khác). Chưa thử ghi Supabase từ máy kiểm (mạng chặn), cần anh thử trên app online |
| R59 | Kiểm chéo số liệu: (a) bảng có dòng Cộng/Tổng cộng: cộng lại từng cột số, lệch thì đánh dấu ô kèm gợi ý; (b) bộ biên bản nhiều trang cùng danh sách (BM 02.08/02.07/02.03/02.06; biên bản kiểm tra/bàn giao VT DVSC): cùng STT thì số lượng, đơn vị, tên vật tư, phương tiện phải khớp giữa các trang; trang lệch đa số bị đánh dấu kèm gợi ý | Đạt (22/12): 16-9 bắt được tr.2 "Ống thủy lực 3/8 inch dài" thiếu "3,7m" (3 trang kia có); 23-9 (tr.3↔8, tr.4↔6) số lượng khớp, không báo nhầm; ngày sai dạng / hoàn thành trước bắt đầu cũng được hỏi. Dòng Cộng: kiểm bằng dữ liệu dựng sẵn (mẫu thật chưa có dòng Cộng ngoài kế hoạch BD) |
| R60 | Biểu mẫu cố định BM 02.03, 02.06, 02.07, 02.08 và biên bản kiểm tra/bàn giao vật tư (VT DVSC): nhận mẫu theo mã "BM: 02.0x" hoặc tiêu đề cột; tiêu đề cột lấy theo mẫu (hết "SLL", "S11", "k ong"); cột đơn vị, xuất xứ, tình trạng, hạng mục khớp danh mục; cột phương tiện dùng để kiểm chéo; cột ngày kiểm dd/mm/yyyy | Đạt (22/12): 16-9 tự sửa 25 ô (STT, Số lượng, Đơn vị, Đề xuất/Thanh thải, "ông"→"ống", "Thụy điển"→"Thụy Điển"); T12 "STI"→"STT", "Bảo dưỡng cấp I 3"→"Bảo dưỡng cấp I"; 23-9 không đổi ô nào. Chưa sửa: tiêu đề gộp nhiều cột do mất nét kẻ ("K (uat Tái sử dung" ở BM 02.06) giữ nguyên để không mất chữ. Tên phương tiện giữ đúng cách viết bản gốc (RTG29), không ép theo danh mục |
| R61 | Nhật ký ghi thêm: thời gian xử lý (giây), cách xử lý (lớp chữ/OCR), số chỗ hỏi lại, số ô tự sửa theo mẫu/bộ nhớ, biểu mẫu nhận được | Đạt (22/12): bảng `pdf_tool_log` thêm 5 cột duration_s, method, review_count, auto_fixed, form (migration `pdf_tool_log_them_do_luong`); bảng chưa có cột thì vẫn ghi phần cơ bản như cũ |

Ghi thêm khi kiểm (22/12): OpenCV 5.x (bản mới nhất, Streamlit Cloud sẽ tự cài khi dựng lại app) làm đổi kết quả nhị phân hóa → T12 lệch 1 dòng; `requirements.txt` ghim `opencv-python-headless<5`. Ô tick cỡ lớn hơi nghiêng (ô "Sửa chữa" T12, BM 02.06 16-9 tr.12, 16) trước không nhận ra, nay nhận đúng (`checkbox_utils`).

## Kiểm tra hoàn thiện 1/12/2026
Bản online kiểm bằng file mẫu `tests/data/` (mau_vn_3trang.pdf, mau_vn.docx, mau_vn.xlsx, mau_en_kythuat.pdf): tách trang 3 trang, PDF→Excel/Word (đúng "Phiếu lĩnh vật tư – Đặng Thị Hương – Quyết định số 12/QĐ-TV", "22210 CA", "04"), Word→PDF (font nhúng, đủ dấu), Dịch tài liệu. Hồi quy cục bộ 17/17 đạt.
Chưa làm / chưa kiểm: R4 chưa thử file font cũ thật (TCVN3 chữ hoa có dấu chưa hỗ trợ); tự xoay trang 90°/180° (R5); R19 chọn vùng; R21 (chưa được đồng ý); cài trên Windows chưa thử máy thật; dịch tài liệu scan Đức/Nhật/Trung thật chưa thử online.
