# 📱 Hệ thống quản lý kho điện thoại

Quản lý kho tới từng IMEI, dự báo nhu cầu bằng học máy và đề xuất nhập hàng (có tối ưu bằng giải thuật di truyền).

- Yêu cầu và quy tắc nghiệp vụ: [PROJECT_SPEC.md](PROJECT_SPEC.md)

## Chạy thử nhanh (không cần Docker, không cần MySQL)

Cần Python 3.10 trở lên và Git. Trên Windows:

```powershell
git clone https://github.com/NguyenMinhTuanTesting/PTIT-Smart-Phone-Inventory.git
cd PTIT-Smart-Phone-Inventory
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
.\.venv\Scripts\python scripts\run_demo.py
```

Lần đầu mất khoảng 1 phút để tạo dữ liệu và huấn luyện. Sau đó mở <http://127.0.0.1:8501>.

| Tài khoản | Vai trò | Dùng được |
|---|---|---|
| `quanly` | Quản lý | Tất cả |
| `kho` | Nhân viên kho | Tồn kho, nhập kho, nhận hàng theo đơn, báo máy lỗi |
| `banhang` | Nhân viên bán hàng | Tồn kho, xuất bán, lịch sử bán |

Mật khẩu là giá trị `DEMO_PASSWORD` trong `.env`, mặc định `demo12345`.
Chạy `run_demo.py --reset` để xóa dữ liệu demo và làm lại từ đầu.

## Dữ liệu mẫu

`seed_data.py` tạo 2 năm hoạt động của một cửa hàng: 5 hãng, 34 SKU, khoảng 33.000 đơn bán lẻ, 140 đơn nhập và 35.000 IMEI.
Nhu cầu thay đổi theo tuổi đời máy, ngày trong tuần, Tết Âm lịch, 11/11, Black Friday, mùa tựu trường và mức giảm giá.

**Đây là dữ liệu mô phỏng.** Tên máy và thời điểm ra mắt dựa theo sản phẩm có trên thị trường, giá chỉ để tham khảo.
Khách hàng, nhà phân phối, IMEI và mọi giao dịch đều sinh ngẫu nhiên.

## Chạy với MySQL

```powershell
copy .env.example .env      # rồi mở .env, thay mật khẩu và JWT_SECRET
docker compose up -d --wait # hoặc dùng MySQL có sẵn, sửa MYSQL_* trong .env
.\.venv\Scripts\python scripts\seed_data.py
.\.venv\Scripts\python -m backend.app.ml.train
.\.venv\Scripts\python -m uvicorn backend.app.main:app
```

Mở cửa sổ khác để chạy giao diện, và cửa sổ thứ ba nếu muốn chạy tác vụ định kỳ:

```powershell
.\.venv\Scripts\python -m streamlit run frontend/main.py
.\.venv\Scripts\python -m backend.app.scheduler
```

- Tài liệu API (Swagger): <http://127.0.0.1:8000/docs>
- `seed_data.py` không ghi đè dữ liệu có sẵn. Thêm `--reset` để **xóa toàn bộ** và tạo lại.
- **Nâng cấp từ bản cũ**: cấu trúc bảng đã thay đổi, cần chạy `seed_data.py --reset` rồi huấn luyện lại. Nếu volume Docker cũ
  được tạo với mật khẩu trống thì phải tạo lại volume, vì MySQL chỉ đặt mật khẩu ở lần khởi tạo đầu tiên.
- **Dùng với dữ liệu thật** (không tạo dữ liệu mô phỏng): thay `seed_data.py` bằng `python -m alembic upgrade head` rồi
  `python scripts/create_manager.py`. Cần ít nhất 60 ngày lịch sử bán mới huấn luyện được; muốn dự báo đúng mùa vụ thì cần từ một năm.
- Khi sửa model: `python -m alembic revision --autogenerate -m "mô tả"` rồi `python -m alembic upgrade head`.

## Kiểm thử

```powershell
.\.venv\Scripts\python -m pytest              # SQLite tạm
.\.venv\Scripts\python scripts\smoke_test.py  # đầu - cuối, có tạo dữ liệu trong CSDL đang cấu hình
.\.venv\Scripts\python scripts\benchmark_ga.py
```

Test trên trình duyệt thật (Playwright, dùng Edge hoặc Chrome có sẵn, CSDL tạm riêng, khoảng 3-4 phút):

```powershell
.\.venv\Scripts\python -m pip install -r e2e\requirements.txt
.\.venv\Scripts\python -m pytest e2e
```

Để chạy pytest trên MySQL, đặt `TEST_DATABASE_URL` trỏ tới một CSDL **chỉ dùng để test** (mọi bảng trong đó sẽ bị xóa).

## Cấu trúc

```
backend/app/
  api/v1/endpoints/  auth, products (danh mục), inventory, orders, replenishment, ml
  services/          quy tắc nghiệp vụ; optimizer.py là giải thuật di truyền
  ml/                features (đặc trưng), models, train, inference
  models/ schemas/   bảng CSDL và kiểm tra dữ liệu vào/ra
  core/              cấu hình, kết nối, đăng nhập, lỗi
  scheduler.py       tác vụ định kỳ
  tests/
frontend/            giao diện Streamlit, chỉ gọi API
migrations/          phiên bản cấu trúc CSDL (Alembic)
e2e/                 test trên trình duyệt thật
scripts/             run_demo, seed_data, create_manager, smoke_test, benchmark_ga, verify_sales, check_db_connection
```
