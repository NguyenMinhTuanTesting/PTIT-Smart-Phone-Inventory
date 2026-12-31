"""Các luồng người dùng thật, đi từ trình duyệt tới CSDL. Mỗi ca dùng SKU riêng để không ảnh hưởng nhau."""
import re

import pytest
from playwright.sync_api import expect

MANAGER_PAGES = [
    "Tổng quan", "Nhập / xuất kho", "Đơn hàng", "Đề xuất nhập hàng", "Hiệu năng mô hình", "Danh mục", "Tài khoản",
]


def stock(api, sku):
    return next(s for s in api("/inventory/stock") if s["sku"] == sku)


def newest_po(api):
    return api("/purchase-orders?limit=1")[0]


def imeis(prefix, count):
    return [f"{prefix}{i:0{15 - len(prefix)}d}" for i in range(count)]


def restock(user, sku, codes):
    app = user("kho")
    app.tab("Nhập kho")
    app.choose("SKU", sku)
    app.fill("Danh sách IMEI", "\n".join(codes))
    app.click("Nhập kho")
    app.sees(f"Đã nhập {len(codes)} máy {sku}")
    return app


# --- Đăng nhập, phân quyền ---

def test_login_logout_and_refresh(user):
    app = user("quanly", "sai-mat-khau")
    app.sees("Sai tên đăng nhập hoặc mật khẩu")
    app.login("", "")
    app.sees("Hãy nhập tên đăng nhập và mật khẩu")
    app.login(" QuanLy ")
    expect(app.page.get_by_role("heading", level=1)).to_contain_text("Tổng quan")
    app.page.get_by_role("button", name="Đăng xuất").click()
    expect(app.page.get_by_label("Tên đăng nhập")).to_be_visible()
    # Gõ thẳng địa chỉ trang trong khi chưa đăng nhập
    app.page.goto(app.url + "/Users")
    expect(app.page.get_by_label("Tên đăng nhập")).to_be_visible()


@pytest.mark.parametrize("name,pages", [
    ("quanly", MANAGER_PAGES), ("kho", ["Nhập / xuất kho", "Đơn hàng"]), ("banhang", ["Nhập / xuất kho", "Đơn hàng"]),
])
def test_menu_and_every_page_opens(user, name, pages):
    app = user(name)
    links = app.page.get_by_test_id("stSidebarNavLink")
    expect(links).to_have_count(len(pages))
    for page in pages:
        app.open(page)
        app.healthy()
        assert app.page.get_by_test_id("stAlert").filter(has_text="lỗi").count() == 0


def test_tabs_match_role(user):
    def tabs(app):
        return app.page.get_by_role("tab").all_inner_texts()

    warehouse, sales = user("kho"), user("banhang")
    assert tabs(warehouse) == ["Tồn kho", "Nhập kho", "Tra cứu IMEI"]
    assert tabs(sales) == ["Tồn kho", "Xuất bán", "Tra cứu IMEI"]
    assert tabs(warehouse.open("Đơn hàng")) == ["Đơn đặt nhà cung cấp"]
    assert tabs(sales.open("Đơn hàng")) == ["Lịch sử bán hàng"]


# --- Kho và bán hàng ---

def test_receive_sell_and_double_click(user, api):
    sku = "SKU-FN3-512"
    restock(user, sku, imeis("9101", 3))
    before, orders = stock(api, sku)["in_stock_quantity"], api("/sales-orders?limit=1")["total"]
    app = user("banhang")
    app.tab("Xuất bán")
    app.choose("SKU", sku)
    app.fill("Khách hàng", "Khách E2E")
    app.fill("Số lượng", 2)
    slider = app.area.get_by_role("slider")
    slider.focus()
    for _ in range(10):
        slider.press("ArrowRight")
    app.idle()
    expect(app.area).to_contain_text("71.982.000 đ")  # 2 × 39,99 triệu, giảm 10%
    app.area.get_by_role("button", name="Xuất bán", exact=True).dblclick()
    app.sees("Đã xuất bán. Mã đơn")
    app.idle()
    assert app.current_tab() == "Xuất bán"  # không nhảy về tab đầu
    sale = api("/sales-orders?limit=1")
    assert sale["total"] == orders + 1, "bấm đúp không được bán hai lần"
    assert (sale["items"][0]["total_amount"], sale["items"][0]["customer_info"]) == (71_982_000, "Khách E2E")
    assert stock(api, sku)["in_stock_quantity"] == before - 2


def test_two_sellers_last_items(user, api):
    """Hai người cùng mở trang; người sau bán khi hàng vừa hết phải bị từ chối."""
    sku = "SKU-ZF5-512"
    restock(user, sku, imeis("9102", 1))
    left = stock(api, sku)["in_stock_quantity"]
    first, second = user("banhang"), user("banhang")
    for app in (first, second):
        app.tab("Xuất bán")
        app.choose("SKU", sku)
        app.fill("Số lượng", left)
    first.click("Xuất bán")
    first.sees("Đã xuất bán")
    second.click("Xuất bán")
    second.healthy()
    assert stock(api, sku)["in_stock_quantity"] == 0
    expect(second.page.get_by_test_id("stAlert").first).to_be_visible()


def test_inbound_mistakes_then_success(user, api):
    sku = "SKU-V29-256"
    before = stock(api, sku)["in_stock_quantity"]
    app = user("kho")
    app.tab("Nhập kho")
    app.choose("SKU", sku)
    a, b = imeis("9103", 2)
    for text, message in (("", "Hãy nhập ít nhất một IMEI"), ("123", "đúng 15 chữ số"), (f"{a}\n{a}", "bị lặp")):
        app.fill("Danh sách IMEI", text)
        app.click("Nhập kho")
        app.sees(message)
    app.fill("Danh sách IMEI", f"{a}, {b}")
    app.click("Nhập kho")
    app.sees(f"Đã nhập 2 máy {sku}")
    assert app.current_tab() == "Nhập kho"
    app.choose("SKU", sku)
    app.fill("Danh sách IMEI", a)
    app.click("Nhập kho")
    app.sees("IMEI đã tồn tại")
    assert stock(api, sku)["in_stock_quantity"] == before + 2


def test_defective_phone(user, api):
    sku, code = "SKU-MI13P-256", imeis("9104", 1)[0]
    app = restock(user, sku, [code])
    app.tab("Tra cứu IMEI")
    for expected in ("Đã chuyển máy sang trạng thái lỗi", "Chỉ đánh dấu lỗi được máy đang còn trong kho"):
        app.fill("IMEI máy lỗi", code)
        app.fill("Mô tả lỗi", "Vỡ màn hình")
        app.click("Chuyển sang máy lỗi")
        app.sees(expected)
    assert api(f"/inventory/items?imei={code}")[0]["status"] == "DEFECTIVE"
    app.fill("Tìm theo IMEI", "000")
    expect(app.area).to_contain_text("Không tìm thấy máy nào")


# --- Đơn đặt hàng ---

def test_purchase_order_lifecycle(user, api):
    sku = "SKU-IP15-128"
    before = stock(api, sku)["in_stock_quantity"]
    manager = user("quanly").open("Đơn hàng")
    manager.tab("Tạo đơn mới")
    manager.choose("Các SKU cần đặt", sku)
    manager.page.keyboard.press("Escape")
    manager.fill(f"Số lượng {sku}", 3)
    manager.area.get_by_role("button", name="Tạo đơn", exact=True).dblclick()
    manager.sees("đang chờ duyệt")
    manager.idle()
    order = newest_po(api)
    assert [x["quantity"] for x in order["lines"]] == [3] and order["total_amount"] == 3 * 13_993_000
    assert len([o for o in api("/purchase-orders?status=PENDING") if o["lines"][0]["sku"] == sku]) == 1

    warehouse = user("kho").open("Đơn hàng")
    warehouse.choose("Xem đơn số", str(order["id"]))
    assert warehouse.area.get_by_role("button", name="Duyệt đơn").count() == 0
    assert warehouse.area.get_by_role("button", name="Nhận hàng").count() == 0

    manager.tab("Đơn đặt nhà cung cấp")
    manager.choose("Xem đơn số", str(order["id"]))
    manager.click("Duyệt đơn")
    manager.sees(f"Đã duyệt đơn số {order['id']}")

    warehouse.open("Nhập / xuất kho").open("Đơn hàng")
    warehouse.choose("Xem đơn số", str(order["id"]))
    codes = imeis("9105", 4)
    for text, message in ((codes, "chỉ còn chờ 3 máy"), (codes[:2], "Đã nhận 2 máy"), (codes[2:3], "Đã nhận 1 máy")):
        warehouse.fill("Danh sách IMEI", "\n".join(text))
        warehouse.click("Nhận hàng")
        warehouse.sees(message)
    assert newest_po(api)["status"] == "COMPLETED"
    assert stock(api, sku)["in_stock_quantity"] == before + 3


def test_cancel_order(user, api):
    sku = "SKU-IP15-256"
    app = user("quanly").open("Đơn hàng")
    app.tab("Tạo đơn mới")
    app.choose("Các SKU cần đặt", sku)
    app.page.keyboard.press("Escape")
    app.click("Tạo đơn")
    order = newest_po(api)
    assert stock(api, sku)["on_order_quantity"] == 10
    app.tab("Đơn đặt nhà cung cấp")
    app.choose("Xem đơn số", str(order["id"]))
    app.click("Hủy đơn")
    app.page.get_by_role("button", name="Xác nhận hủy").click()
    app.sees(f"Đã hủy đơn số {order['id']}")
    assert newest_po(api)["status"] == "CANCELLED" and stock(api, sku)["on_order_quantity"] == 0


# --- Đề xuất, tối ưu, mô phỏng, huấn luyện ---

def test_optimize_what_if_and_order(user, api):
    app = user("quanly").open("Đề xuất nhập hàng")
    app.tab("Tối ưu theo ngân sách")
    app.fill("Ngân sách", 300)
    app.click("Tối ưu đơn nhập")
    expect(app.area).to_contain_text("Tiền nhập hàng")
    plan = api("/replenishment/optimization-runs?limit=1")[0]
    assert 0 < plan["total_cost"] <= 300_000_000
    app.click("Tạo đơn đặt hàng")
    app.sees("Đã tạo đơn đặt hàng số")
    assert newest_po(api)["total_amount"] == plan["total_cost"]
    app.fill("Sức chứa kho", 1)
    app.click("Tối ưu đơn nhập")
    app.sees("đã vượt sức chứa")

    app.tab("Thử khuyến mãi")
    slider = app.area.get_by_role("slider")
    slider.focus()
    slider.press("End")
    app.click("Chạy mô phỏng")
    expect(app.area).to_contain_text("Khi giảm giá 50%")
    app.sees("chỉ để tham khảo")


def test_order_from_suggestions(user, api):
    app = user("quanly").open("Đề xuất nhập hàng")
    wanted = {s["sku"]: s["suggested_order_qty"] for s in api("/replenishment/suggestions") if s["suggested_order_qty"]}
    assert wanted, "dữ liệu mẫu tồn thấp phải có đề xuất"
    app.click("Tạo đơn đặt hàng")
    app.sees("Đã tạo đơn đặt hàng số")
    assert {x["sku"]: x["quantity"] for x in newest_po(api)["lines"]} == wanted
    assert not any(s["suggested_order_qty"] for s in api("/replenishment/suggestions")), "không được đề xuất trùng"
    expect(app.area).to_contain_text("Kho đang đủ hàng")


def test_retrain(user, api):
    before = api("/ml/metrics")["id"]
    app = user("quanly").open("Hiệu năng mô hình")
    app.click("Huấn luyện lại")
    app.sees("Đã bắt đầu huấn luyện")
    app.click("Huấn luyện lại")
    app.sees("đang được huấn luyện")
    for _ in range(60):
        app.page.wait_for_timeout(3000)
        app.page.get_by_role("button", name="Kiểm tra lại").click()
        app.idle()
        if app.page.get_by_role("button", name="Kiểm tra lại").count() == 0:
            break
    after = api("/ml/metrics")
    assert after["id"] == before + 1 and not after["training"] and after["last_error"] is None


# --- Danh mục, tài khoản ---

def test_catalog(user, api):
    app = user("quanly").open("Danh mục")
    app.tab("Hãng")
    app.fill("Tên hãng", "Hãng E2E")
    app.click("Lưu")
    app.sees("Đã thêm hãng")
    assert app.current_tab() == "Hãng"
    app.tab("Sản phẩm")
    app.fill("Tên sản phẩm", "Máy E2E")
    app.choose("Hãng", "Hãng E2E")
    app.click("Lưu")
    app.sees("Đã thêm sản phẩm")
    app.tab("SKU")
    app.choose("Sản phẩm", "Máy E2E")
    app.click("Lưu")
    app.sees("Mã SKU: cần ít nhất 1 ký tự")
    for label, value in (("Mã SKU", "SKU-E2E"), ("RAM", "8GB"), ("ROM", "256GB"), ("Màu", "Đỏ"), ("Lô giao", 5)):
        app.fill(label, value)
    app.click("Lưu")
    app.sees("Đã thêm SKU")
    app.choose("Chọn SKU để sửa", "SKU-E2E")
    app.fill("Giá niêm yết", 12_500_000)
    app.click("Lưu")
    app.sees("Đã cập nhật SKU")
    product = next(p for p in api("/products/?limit=1000") if p["name"] == "Máy E2E")
    assert (product["variants"][0]["base_price"], product["variants"][0]["lot_size"]) == (12_500_000, 5)
    app.choose("Chọn SKU để sửa", "SKU-IP13-128")
    app.click("Xóa")
    app.sees("Không thể xóa SKU")
    # Phải xóa theo thứ tự SKU, sản phẩm, hãng
    app.tab("Hãng")
    app.choose("Chọn hãng để sửa", "Hãng E2E")
    app.click("Xóa")
    app.sees("Không thể xóa hãng đang có sản phẩm")
    for tab, label, name in (("SKU", "Chọn SKU để sửa", "SKU-E2E"), ("Sản phẩm", "Chọn sản phẩm để sửa", "Máy E2E"), ("Hãng", "Chọn hãng để sửa", "Hãng E2E")):
        app.tab(tab)
        app.choose(label, name)
        app.click("Xóa")
        app.sees("Đã xóa")
    assert "Hãng E2E" not in [b["name"] for b in api("/catalog/brands")]


def test_account_lifecycle(user):
    manager = user("quanly").open("Tài khoản")
    manager.fill("Tên đăng nhập", "nv_e2e")
    manager.fill("Họ tên", "Nhân viên E2E")
    manager.choose("Vai trò", "Nhân viên bán hàng")
    manager.fill("Mật khẩu", "matkhau-1")
    manager.click("Thêm")
    manager.sees("Đã thêm tài khoản nv_e2e")

    staff = user("nv_e2e", "matkhau-1")
    expect(staff.page.get_by_test_id("stSidebar")).to_contain_text("Nhân viên E2E")
    manager.tab("Sửa tài khoản")
    manager.choose("Tài khoản", "nv_e2e")
    manager.fill("Mật khẩu mới", "matkhau-2")
    manager.click("Lưu")
    manager.sees("Đã cập nhật tài khoản nv_e2e")
    staff.page.get_by_test_id("stSidebarNav").get_by_text("Đơn hàng", exact=True).click()
    staff.sees("mật khẩu vừa đổi")  # phiên cũ bị đăng xuất

    manager.area.get_by_text("Cho phép đăng nhập").click()
    manager.click("Lưu")
    manager.sees("Đã cập nhật tài khoản nv_e2e")
    user("nv_e2e", "matkhau-2").sees("Sai tên đăng nhập hoặc mật khẩu")


# --- Bố cục ---

@pytest.mark.parametrize("width", [390, 1024])
def test_no_sideways_scroll(user, width):
    app = user("banhang", viewport={"width": width, "height": 800})
    for tab in ("Tồn kho", "Xuất bán", "Tra cứu IMEI"):
        app.tab(tab)
        overflow = app.page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
        assert overflow <= 1, tab
    assert re.search("Xuất bán", app.page.content())
