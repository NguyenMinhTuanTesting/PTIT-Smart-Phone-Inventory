# Đặc tả hệ thống

Nguồn yêu cầu: tiểu luận giữa kỳ của nhóm 5. Mục có dấu (*) là quyết định khi hoàn thiện code, nhóm cần xác nhận.

## Yêu cầu và nơi thực hiện

| Mã | Yêu cầu | API | Trang |
|---|---|---|---|
| FR01 | Quản lý hãng, sản phẩm, SKU | `/catalog/*`, `/products` | Danh mục |
| FR02 | Tra cứu tồn kho | `/inventory/stock`, `/inventory/items` | Nhập / xuất kho |
| FR03 | Nhập kho theo lô IMEI | `/inventory/inbound` | Nhập / xuất kho |
| FR04 | Xuất bán, chiết khấu | `/inventory/outbound` | Nhập / xuất kho |
| FR05 | Đơn đặt hàng nhà cung cấp | `/replenishment/create-po`, `/purchase-orders/*` | Đơn hàng |
| FR06 | Tổng quan | `/reports/overview` | Tổng quan |
| FR07 | Lịch sử giao dịch | `/sales-orders`, `/purchase-orders` | Đơn hàng |
| M1 | Dự báo nhu cầu | `/ml/metrics`, `/ml/accuracy`, `/ml/train` | Hiệu năng mô hình |
| M2 | Đề xuất nhập hàng | `/replenishment/suggestions` | Đề xuất nhập hàng |
| M3 | Mô phỏng khuyến mãi | `/replenishment/what-if` | Đề xuất nhập hàng |
| M4 | Tối ưu bằng giải thuật di truyền | `/replenishment/optimize` | Đề xuất nhập hàng |
| | Đăng nhập, phân quyền | `/auth/*` | Tài khoản |

## Quy tắc nghiệp vụ

**Kho**
- IMEI gồm đúng 15 chữ số, duy nhất toàn hệ thống. Một IMEI lỗi thì cả lô bị từ chối.
- Máy đi từ `IN_STOCK` sang `SOLD` hoặc `DEFECTIVE`, không quay lại.
- Giá từ 1 đồng đến 10 tỷ đồng một máy (*).
- Tên hãng, mã SKU, tên đăng nhập và tên sản phẩm trong cùng hãng không được trùng, không phân biệt hoa thường (*).
- Giá bán luôn lấy từ giá niêm yết trong CSDL. Máy nhập trước được bán trước (*).

**Đơn đặt hàng** (*)
- `PENDING` → `APPROVED` → `PARTIAL` → `COMPLETED`. Đơn chưa hoàn tất có thể chuyển sang `CANCELLED`.
- Quản lý tạo, duyệt, hủy. Nhân viên kho nhận hàng, không được nhận quá số đã đặt.
- Hàng đang về (mọi đơn còn mở, kể cả chờ duyệt) được trừ khi tính đề xuất, để không đặt trùng.

**Đề xuất nhập (M2)**: μ, σ là trung bình và độ lệch chuẩn doanh số 14 ngày **theo lịch**, ngày không bán tính 0 (trừ đợt nghỉ từ 3 ngày).
- SS = Z × σ × √L, ROP = μ × L + SS. Mặc định L = 3 ngày, Z = 1,65; có thể đặt riêng cho từng SKU.
- Nên nhập = max(0, max(dự báo + SS, ROP) − tồn kho − đang về), làm tròn lên theo lô. Lấy tối thiểu bằng ROP (*) để không có
  SKU vừa báo "cần nhập ngay" vừa đề xuất 0 máy khi thời gian chờ hàng dài.
- Ưu tiên xét trên (tồn kho + đang về): ≤ ROP là `CRITICAL`, ≤ 1,2 × ROP là `WARNING`.
- SKU không còn nhu cầu luôn là `NORMAL`, kể cả khi hết hàng (*).

**Dự báo (M1)**
- Mức chiết khấu nền là mức thông thường của thời điểm đó trong năm, không phải 0 (*).
- Mô hình được chọn theo sai số tổng 7 ngày, đánh giá cuốn chiếu trên tối đa 12 tháng cuối.
- Chuỗi doanh số kết thúc ở ngày gần nhất cửa hàng có bán. Cả cửa hàng
  không bán máy nào từ 3 ngày liền thì coi là nghỉ (hoặc chưa nhập số liệu) và bỏ qua, không tính là bán 0 (*).

## Giới hạn đã biết
- Mô hình chỉ được kiểm chứng trên dữ liệu mô phỏng.
- Một kho duy nhất. Giao diện mất phiên đăng nhập khi tải lại trang (F5).
- Nhân viên không tự đổi được mật khẩu, quản lý đặt lại giúp. Đặt lại mật khẩu thì mọi phiên cũ bị đăng xuất.
- Chưa giới hạn số lần đăng nhập sai và chưa có HTTPS, nên chưa phù hợp để đưa lên Internet.
- Tồn kho an toàn vẫn tính từ độ lệch chuẩn lịch sử, chưa dùng dự báo khoảng (quantile) như gợi ý ở mục 4.8.
