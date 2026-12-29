# Những chỗ tiểu luận cần cập nhật theo code mới

Tệp Word gốc chưa bị sửa. Các mục dưới đây đã được đưa vào bản sao trong thư mục `tieu_luan/` (không đưa lên Git). Số liệu đo tháng 12/2026 bằng Python 3.14, dữ liệu tạo bởi
`python scripts/seed_data.py --end-date 2026-09-28` (đúng khoảng thời gian trong tiểu luận). Chạy lại sẽ ra cùng dữ liệu;
chỉ số mô hình có thể lệch nhẹ nếu khác phiên bản thư viện.

## Số liệu mới

**Bảng 2.3**: 8.662 đơn, 69.859 IMEI, 13.889 dòng SKU × ngày (đã gồm ngày không bán).

**Bảng 2.6, 2.7**: đánh giá cuốn chiếu 30/09/2025 – 28/09/2026, chia 4 đoạn, mỗi đoạn chỉ học dữ liệu trước đó.
"7 ngày" là sai số tổng nhu cầu 7 ngày khi *không* biết trước mức giảm giá, tức là đúng điều kiện chạy thật.

| Mô hình | MAE ngày | RMSE ngày | R² ngày | MAE 7 ngày | RMSE 7 ngày | R² 7 ngày |
|---|---|---|---|---|---|---|
| Linear Regression | 2,788 | 3,882 | 0,121 | 12,275 | 19,238 | 0,508 |
| Ridge | 1,126 | 1,570 | 0,856 | 7,066 | 10,855 | 0,844 |
| Gradient Boosting | 0,533 | 1,070 | 0,933 | 3,440 | 6,516 | 0,944 |
| Random Forest | 0,574 | 1,234 | 0,911 | 3,780 | 7,841 | 0,918 |
| Random Forest + MA7 (trọng số) | 0,651 | 1,708 | 0,830 | 4,626 | 11,519 | 0,824 |
| MA7 + Random Forest hiệu chỉnh | 0,489 | 1,106 | 0,929 | 3,562 | 7,501 | 0,925 |
| **MA7 + Gradient Boosting hiệu chỉnh (được chọn)** | **0,478** | **0,953** | **0,947** | **3,233** | **6,139** | **0,950** |
| MA7 | 0,657 | 1,990 | 0,769 | 5,125 | 14,783 | 0,710 |
| MA14 | 0,969 | 2,478 | 0,642 | 6,921 | 17,620 | 0,588 |

Cần nói rõ trong báo cáo: mô hình được *chọn* và được *báo cáo* trên cùng giai đoạn này nên con số có thể hơi lạc quan, và dữ liệu là mô phỏng.
Các cột "ngày" dùng mức giảm giá thật của ngày đó nên lạc quan hơn; nên lấy cột "7 ngày" làm kết quả chính.

**Bảng 2.8** (theo ngày): cao điểm 513 dòng, RMSE 2,495 so với MA7 5,307; ngày thường 6.403 dòng, RMSE 0,694 so với 1,421.

**Bảng 2.9**: thay bằng 4 đoạn cuốn chiếu.

| Đoạn | Dòng huấn luyện | R² |
|---|---|---|
| 30/09/2025 – 29/12/2025 | 6.973 | 0,933 |
| 30/12/2025 – 30/03/2026 | 8.702 | 0,939 |
| 31/03/2026 – 29/06/2026 | 10.431 | 0,985 |
| 30/06/2026 – 28/09/2026 | 12.160 | 0,946 |

**Bảng 2.10** (đo bằng cách xáo trộn từng đặc trưng, trên dữ liệu mô hình cuối đã học): rolling_mean_7d 0,544; discount_rate 0,266; days_since_release 0,079;
expected_decay 0,038; rolling_mean_14d 0,018; is_holiday_or_campaign 0,016; variant_id 0,015; month 0,014; base_price 0,009; day_of_week 0,001.

**Mục 4.6.5** (kết quả thật thay cho ước lượng). Bài toán giả định kho trống, chi phí F càng thấp càng tốt; mốc tối ưu giải bằng SciPy/HiGHS thay cho OR-Tools:

| Ngân sách | Nhập theo ưu tiên | GA | Tối ưu |
|---|---|---|---|
| 50% | 560,9 triệu | 551,9 triệu | 551,9 triệu |
| 75% | 248,8 triệu | 235,4 triệu | 235,4 triệu |
| 100% | 0,73 triệu | 0,73 triệu | 0,73 triệu |

GA chạy dưới 0,1 giây. Bảng này tính với ngày hiện tại là 29/09/2026; chạy vào ngày khác sẽ ra số khác vì nhu cầu dự báo thay đổi.

## Nội dung cần sửa

| Mục | Hiện viết | Sửa thành |
|---|---|---|
| Lời mở đầu, 1.3, Bảng 4.1, Kết luận | GA chưa cài đặt | Đã cài đặt, kèm kết quả ở trên |
| 2.3 | 3 ca pytest | 97 ca, chạy trên SQLite và MySQL 8.4 |
| Bảng 2.4 | Thông báo tiếng Anh; TC07 trả lỗi CSDL | Thông báo tiếng Việt, mã HTTP giữ nguyên |
| Bảng 2.4 TC11 | PO tạo xong là xong | Thêm bước duyệt và nhận hàng |
| 2.4 | Đề xuất mất 0,56 giây | 0,17 giây (trung vị 30 lần, máy đang bận); lần đầu 0,41 giây. Nên đo lại trên máy của nhóm |
| 2.6, Bảng 2.11, Bảng 4.4 | Ví dụ số liệu cũ | Chạy lại kịch bản và chụp lại hình |
| Bảng 2.12 | 6 hạn chế | Mục 2 đến 6 đã khắc phục; còn mục 1 (dữ liệu mô phỏng) và các giới hạn trong PROJECT_SPEC |
| 3.1, 3.2 | 3 tác nhân, chưa có đăng nhập | Thêm đăng nhập và phân quyền 3 vai trò |
| 3.4 | Giao diện gọi API | Code cũ thực ra đọc thẳng CSDL; nay đã đúng như mô tả |
| 3.5 | Kiểu FLOAT, 8 bảng | Kiểu DOUBLE (FLOAT của MySQL làm sai số tiền hàng tỷ); 12 bảng, thêm users, forecast_logs, model_runs, optimization_runs |
| Bảng 3.6 | `price` trong API xuất bán | Bỏ, giá lấy từ CSDL |
| 4.3.2 | Trung bình 7 và 14 *phiên bán* | 7 và 14 *ngày theo lịch*, ngày không bán tính 0; cả cửa hàng không bán từ 3 ngày liền thì coi là nghỉ và bỏ qua |
| 4.3.3 | Chọn Random Forest | Chọn "MA7 + Gradient Boosting hiệu chỉnh" |
| 4.3.4 | Chiết khấu bằng 0 khi dự báo nền | Mức chiết khấu thông thường của thời điểm đó; dự báo cuốn chiếu từng ngày |
| 4.4 | SOQ = D + SS − I | max(D + SS, ROP) − I − hàng đang về, làm tròn theo lô |
| 4.6.3 | Sửa cá thể theo tỉ số trên chi phí nhập | Tính theo nguồn lực đang thiếu (tiền hoặc chỗ), thêm bước dùng nốt ngân sách dư, đột biến 1–3 lô |
| 4.6.3 | "Không bao giờ kém hơn cách làm hiện tại" nhờ gieo M2 có nhiễu | Chỉ đúng khi giữ nguyên nghiệm gốc không cộng nhiễu; code đã làm như vậy |
| 4.7 | Lập lịch chạy thủ công | Đã có `backend/app/scheduler.py` |
