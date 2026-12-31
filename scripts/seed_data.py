"""Tạo danh mục, 3 tài khoản mẫu và 2 năm lịch sử nhập, bán hàng MÔ PHỎNG của một cửa hàng.

Tên máy và thời điểm ra mắt dựa theo sản phẩm có trên thị trường, giá là giá tham khảo. Khách hàng,
nhà cung cấp, IMEI và mọi giao dịch đều được sinh ngẫu nhiên.

python scripts/seed_data.py                        # lịch sử kết thúc vào hôm qua
python scripts/seed_data.py --end-date 2026-09-28  # đúng khoảng thời gian trong tiểu luận
python scripts/seed_data.py --low-stock             # tồn kho thấp để thấy ngay đề xuất nhập
python scripts/seed_data.py --reset                 # XÓA dữ liệu cũ rồi tạo lại
"""
import argparse
import datetime
import math
import os
import random
import sys

from alembic import command
from alembic.config import Config
import numpy as np
from sqlalchemy import insert, inspect, text
from sqlalchemy.orm import sessionmaker

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend.app.core.config import PROJECT_ROOT, settings
from backend.app.core.database import engine
from backend.app.core.security import hash_password
from backend.app.ml.features import TET, is_holiday_or_campaign
from backend.app.models import (
    Base, Brand, InventoryItem, Product, ProductVariant, PurchaseDetail, PurchaseOrder, Role, SalesDetail, SalesOrder, User,
)

DEMO_USERS = [
    ("quanly", "Quản lý cửa hàng", Role.MANAGER),
    ("kho", "Nhân viên kho", Role.WAREHOUSE),
    ("banhang", "Nhân viên bán hàng", Role.SALES),
]


CATALOG = [  # (sản phẩm, hãng, ngày ra mắt, [(SKU, bộ nhớ, RAM, màu, giá niêm yết, số máy bán mỗi ngày lúc mới ra mắt)])
    ("iPhone 13", "Apple", "2021-09-14", [("SKU-IP13-128", "128GB", "4GB", "Midnight", 13_990_000, 5)]),
    ("iPhone 14 Pro Max", "Apple", "2022-09-07", [
        ("SKU-IP14PM-256", "256GB", "6GB", "Deep Purple", 25_990_000, 4),
        ("SKU-IP14PM-512", "512GB", "6GB", "Silver", 29_990_000, 1.5)]),
    ("iPhone 15", "Apple", "2023-09-12", [
        ("SKU-IP15-128", "128GB", "6GB", "Pink", 19_990_000, 6), ("SKU-IP15-256", "256GB", "6GB", "Black", 22_990_000, 3)]),
    ("iPhone 15 Pro Max", "Apple", "2023-09-12", [("SKU-IP15PM-256", "256GB", "8GB", "Natural Titanium", 29_990_000, 6)]),
    ("iPhone 16 Pro Max", "Apple", "2024-09-10", [("SKU-IP16PM-256", "256GB", "8GB", "Desert Titanium", 34_990_000, 9)]),
    ("Galaxy S23 Ultra", "Samsung", "2023-02-01", [("SKU-S23U-256", "256GB", "8GB", "Green", 21_990_000, 3)]),
    ("Galaxy S24 Ultra", "Samsung", "2024-01-17", [
        ("SKU-S24U-256", "256GB", "12GB", "Titanium Gray", 27_990_000, 4),
        ("SKU-S24U-512", "512GB", "12GB", "Titanium Black", 30_990_000, 1.5)]),
    ("Galaxy Z Fold 5", "Samsung", "2023-07-26", [("SKU-ZF5-512", "512GB", "12GB", "Phantom Black", 35_990_000, 1)]),
    ("Galaxy Z Flip 5", "Samsung", "2023-07-26", [("SKU-ZFLIP5-256", "256GB", "8GB", "Mint", 17_990_000, 2)]),
    ("Xiaomi 13 Pro", "Xiaomi", "2022-12-11", [("SKU-MI13P-256", "256GB", "12GB", "Ceramic Black", 17_990_000, 1.5)]),
    ("Xiaomi 14 Ultra", "Xiaomi", "2024-02-22", [("SKU-MI14U-512", "512GB", "16GB", "White", 27_990_000, 1.5)]),
    ("Redmi Note 13 Pro", "Xiaomi", "2023-09-21", [("SKU-RN13P-256", "256GB", "8GB", "Midnight Dark", 6_990_000, 7)]),
    ("Reno 10 Pro", "OPPO", "2023-05-24", [("SKU-RENO10P-256", "256GB", "12GB", "Silvery Grey", 11_990_000, 3)]),
    ("Find N3", "OPPO", "2023-10-19", [("SKU-FN3-512", "512GB", "16GB", "Classic Black", 39_990_000, 0.8)]),
    ("Vivo V29", "Vivo", "2023-08-01", [("SKU-V29-256", "256GB", "8GB", "Starry Purple", 9_990_000, 2.5)]),
    ("Vivo X100 Pro", "Vivo", "2023-11-13", [("SKU-X100P-512", "512GB", "16GB", "Asteroid Black", 21_990_000, 1)]),
    ("Galaxy S25 Ultra", "Samsung", "2025-01-22", [("SKU-S25U-256", "256GB", "12GB", "Titanium Silverblue", 31_990_000, 5.5)]),
    ("Redmi Note 14 Pro", "Xiaomi", "2025-01-10", [("SKU-RN14P-256", "256GB", "8GB", "Aurora Purple", 7_490_000, 8)]),
    ("Galaxy A56", "Samsung", "2025-03-02", [("SKU-A56-256", "256GB", "8GB", "Graphite", 9_990_000, 7)]),
    ("Reno14", "OPPO", "2025-07-01", [("SKU-RENO14-256", "256GB", "12GB", "Opal White", 14_990_000, 4.5)]),
    ("Galaxy Z Flip7", "Samsung", "2025-07-09", [("SKU-ZFLIP7-256", "256GB", "12GB", "Coral Red", 26_990_000, 3)]),
    ("Vivo V60", "Vivo", "2025-08-12", [("SKU-V60-256", "256GB", "12GB", "Mist Gray", 14_490_000, 3.5)]),
    ("iPhone 17", "Apple", "2025-09-09", [("SKU-IP17-256", "256GB", "8GB", "Lavender", 24_990_000, 8)]),
    ("iPhone 17 Pro Max", "Apple", "2025-09-09", [
        ("SKU-IP17PM-256", "256GB", "12GB", "Cosmic Orange", 37_990_000, 10),
        ("SKU-IP17PM-512", "512GB", "12GB", "Deep Blue", 44_490_000, 3)]),
    ("Xiaomi 15T Pro", "Xiaomi", "2025-09-24", [("SKU-MI15TP-512", "512GB", "12GB", "Black", 18_990_000, 3)]),
    ("Reno15", "OPPO", "2026-01-10", [("SKU-RENO15-256", "256GB", "8GB", "White", 11_990_000, 5)]),
    ("Redmi Note 15 Pro", "Xiaomi", "2026-01-15", [("SKU-RN15P-256", "256GB", "8GB", "Black", 7_490_000, 8.5)]),
    ("Galaxy S26 Ultra", "Samsung", "2026-03-06", [("SKU-S26U-256", "256GB", "12GB", "White", 36_990_000, 6)]),
    ("Galaxy A57", "Samsung", "2026-03-20", [("SKU-A57-256", "256GB", "8GB", "Navy", 13_490_000, 7)]),
    ("iPhone 18 Pro Max", "Apple", "2026-09-18", [("SKU-IP18PM-256", "256GB", "12GB", "Burgundy", 41_990_000, 11)]),
]
SUPPLIERS = {brand: f"Nhà phân phối {brand} khu vực phía Nam" for brand in ("Apple", "Samsung", "Xiaomi", "OPPO", "Vivo")}
SURNAMES = ["Nguyễn"] * 8 + ["Trần"] * 3 + ["Lê"] * 3 + ["Phạm"] * 2 + ["Huỳnh", "Võ", "Phan", "Bùi", "Đặng", "Đỗ", "Hồ", "Ngô", "Dương", "Lý"]
MIDDLES = ["Văn", "Thị", "Minh", "Thanh", "Quốc", "Hoàng", "Ngọc", "Gia", "Đức", "Kim", "Thu", "Anh", "Hữu", "Bảo"]
NAMES = ["Hùng", "Lan", "Phúc", "Trang", "Khoa", "Vy", "Long", "Thảo", "Nam", "Hương", "Đạt", "Linh", "Tâm", "Quân", "My", "Sơn",
         "Yến", "Tú", "Nhung", "Khang", "Hà", "Duy", "Châu", "Thịnh", "Ngân", "Bình"]
DEFECTS = ["Loa ngoài bị rè", "Màn hình có điểm chết", "Pin sụt nhanh", "Camera sau không lấy nét", "Hộp móp, máy trầy cạnh viền"]
WEEKDAY = [0.85, 0.85, 0.9, 0.95, 1.1, 1.3, 1.2]  # thứ Hai tới Chủ nhật
END_OF_LIFE = 1095  # ngừng kinh doanh sau 3 năm
LONG_LIFE = {"iPhone 13": 1825, "iPhone 15": 1825}  # bản tiêu chuẩn của iPhone còn bán tới 5 năm


def generate_imei(variant_id: int, serial: int) -> str:
    """IMEI 15 chữ số: 8 số đầu theo loại máy, 6 số thứ tự, cuối cùng là số kiểm tra Luhn như IMEI thật."""
    body = f"35{variant_id:06d}{serial:06d}"
    total = sum(sum(divmod(int(c) * (2 if i % 2 else 1), 10)) for i, c in enumerate(body))
    return body + str(-total % 10)


def is_closed(day: datetime.date) -> bool:
    """Cửa hàng nghỉ mùng 1 tới mùng 3 Tết."""
    return any(0 <= (day - tet).days <= 2 for tet in TET)


def demand(day: datetime.date, age: int, peak: float, discount: float, life: int = END_OF_LIFE) -> float:
    """Số máy kỳ vọng bán được: giảm dần theo tuổi đời, tăng vào cuối tuần, mùa cao điểm và khi giảm giá."""
    if age < 0 or age > life:
        return 0.0
    level = peak * (0.75 * math.exp(-age / 260) + 0.25 * (1 - age / life))
    if any(0 < (tet - day).days <= 21 for tet in TET):
        level *= 1.5
    elif day.month == 11 and (day.day == 11 or day.day >= 20):
        level *= 1.6
    elif day.month in (8, 9):
        level *= 1.15
    return level * WEEKDAY[day.weekday()] * (1 + 3 * discount)


def daily_discounts(rng, days: list, count: int) -> np.ndarray:
    """Chiết khấu theo (ngày, SKU): mùa cao điểm giảm sâu, ngày thường thỉnh thoảng có tuần khuyến mãi riêng."""
    table = rng.choice([0, 0, 0.02, 0.03, 0.05], size=(len(days), count))
    for column in range(count):
        for start in rng.choice(len(days), size=len(days) // 60, replace=False):
            table[start:start + 7, column] = rng.choice([0.08, 0.1, 0.15])
    for row, day in enumerate(days):
        if is_holiday_or_campaign(day):
            table[row] = rng.choice([0.05, 0.08, 0.1] if day.month in (8, 9) else [0.1, 0.12, 0.15, 0.2, 0.25], size=count)
    return table


def seed_data(end_date: datetime.date | None = None, reset: bool = False, low_stock: bool = False, seed: int = 42):
    if not settings.DEMO_PASSWORD:
        raise SystemExit("Hãy khai báo DEMO_PASSWORD trong tệp .env (mật khẩu của các tài khoản mẫu)")
    random.seed(seed)
    rng = np.random.default_rng(seed)
    end_date = end_date or datetime.date.today() - datetime.timedelta(days=1)

    print("Connecting to DB and creating tables...")
    if inspect(engine).has_table("brands"):
        if not reset:
            raise SystemExit("CSDL đã có dữ liệu. Thêm --reset nếu muốn XÓA toàn bộ và tạo lại.")
        Base.metadata.drop_all(engine)
        with engine.begin() as connection:
            connection.execute(text("DROP TABLE IF EXISTS alembic_version"))
    command.upgrade(Config(str(PROJECT_ROOT / "alembic.ini")), "head")

    Session = sessionmaker(bind=engine)
    session = Session()

    password_hash = hash_password(settings.DEMO_PASSWORD)
    session.add_all(
        User(username=u, full_name=n, role=role, password_hash=password_hash, is_active=True)
        for u, n, role in DEMO_USERS
    )

    print("Seeding Brands...")
    brand_names = ["Apple", "Samsung", "Xiaomi", "OPPO", "Vivo"]
    brand_objs = {name: Brand(name=name) for name in brand_names}
    session.add_all(brand_objs.values())
    session.commit()

    print("Seeding Products and Variants...")
    variants = []  # (SKU, hãng, ngày ra mắt, sức bán, số ngày kinh doanh)
    for name, brand, released, skus in CATALOG:
        product = Product(name=name, brand_id=brand_objs[brand].id, release_date=datetime.date.fromisoformat(released))
        session.add(product)
        session.flush()
        for sku, rom, ram, color, price, peak in skus:
            item = ProductVariant(product_id=product.id, sku=sku, rom=rom, ram=ram, color=color, base_price=price)
            session.add(item)
            session.flush()
            variants.append((item, brand, product.release_date, peak, LONG_LIFE.get(name, END_OF_LIFE)))
    session.commit()

    print("Generating 2 years of sales history (~730 days)...")
    days = [end_date - datetime.timedelta(days=i) for i in range(730, -1, -1)]
    discounts = daily_discounts(rng, days, len(variants))
    orders, details, items, serials = [], [], [], {}
    needed = {}  # (ngày nhập, hãng) -> {SKU: các máy thuộc phiếu nhập đó}

    def new_item(variant, brand, released, day, **extra) -> dict:
        """Mỗi hãng giao hàng đầu tháng, riêng hàng mới thì giao vào ngày ra mắt."""
        serials[variant.id] = serials.get(variant.id, 0) + 1
        arrival = max(min(day, max(day.replace(day=1), released)), days[0])
        row = {"variant_id": variant.id, "imei": generate_imei(variant.id, serials[variant.id]), "status": "IN_STOCK",
               "sales_order_id": None, "defect_note": None, **extra}
        needed.setdefault((arrival, brand), {}).setdefault(variant.id, []).append(row)
        items.append(row)
        return row

    for row, day in enumerate(days):
        if is_closed(day):
            continue
        baskets = []
        for column, (variant, brand, released, peak, life) in enumerate(variants):
            discount = float(discounts[row, column])
            left = int(rng.poisson(demand(day, (day - released).days, peak, discount, life)))
            while left:
                quantity = 2 if left > 1 and rng.random() < 0.08 else 1
                baskets.append((variant, brand, released, discount, quantity))
                left -= quantity
        random.shuffle(baskets)
        for variant, brand, released, discount, quantity in baskets:
            order_id = len(orders) + 1
            customer = "Khách vãng lai" if random.random() < 0.3 else " ".join(map(random.choice, (SURNAMES, MIDDLES, NAMES)))
            orders.append({"id": order_id, "order_date": day, "customer_info": customer,
                           "total_amount": round(quantity * variant.base_price * (1 - discount))})
            details.append({"order_id": order_id, "variant_id": variant.id, "quantity": quantity,
                            "price": variant.base_price, "discount": discount})
            for _ in range(quantity):
                new_item(variant, brand, released, day, status="SOLD", sales_order_id=order_id)
    print(f"Generated {len(orders)} orders.")

    print("Generating Current Inventory (IN_STOCK)...")
    for variant, brand, released, peak, life in variants:
        per_day = demand(end_date, (end_date - released).days, peak, 0.03, life)
        cover = rng.uniform(0, 9) if low_stock else rng.uniform(20, 45)  # số ngày bán mà tồn kho hiện tại đủ dùng
        for _ in range(int(per_day * cover) + int(rng.integers(0, 3))):
            new_item(variant, brand, released, end_date)
    for row in random.sample([i for i in items if i["status"] == "IN_STOCK"], 5):
        row.update(status="DEFECTIVE", defect_note=random.choice(DEFECTS))

    print("Generating purchase orders...")
    prices = {v.id: round(v.base_price * settings.PURCHASE_PRICE_RATIO) for v, *_ in variants}
    purchases, lines = [], []

    def new_purchase(day, supplier, status, content, received):
        """content, received: {mã SKU: số lượng đặt / đã nhận}"""
        purchases.append({"id": len(purchases) + 1, "order_date": day, "supplier": supplier, "status": status,
                          "total_amount": sum(prices[v] * q for v, q in content.items())})
        lines.extend({"order_id": len(purchases), "variant_id": v, "quantity": q, "received_quantity": received.get(v, 0),
                      "price": prices[v]} for v, q in content.items())
        return len(purchases)

    for (day, brand), content in sorted(needed.items()):
        counts = {v: len(rows) for v, rows in content.items()}
        order_id = new_purchase(day, SUPPLIERS[brand], "COMPLETED", counts, counts)
        for rows in content.values():
            for row in rows:
                row["purchase_order_id"] = order_id
    ids = {v.sku: v.id for v, *_ in variants}
    recent = end_date - datetime.timedelta(days=2)
    new_purchase(recent, SUPPLIERS["OPPO"], "CANCELLED", {ids["SKU-RENO14-256"]: 30}, {})
    new_purchase(recent, SUPPLIERS["Vivo"], "APPROVED", {ids["SKU-V60-256"]: 8}, {})
    new_purchase(end_date, SUPPLIERS["Samsung"], "PENDING", {ids["SKU-ZFLIP7-256"]: 6}, {})

    print("Bulk inserting into database...")
    for model, rows in ((PurchaseOrder, purchases), (PurchaseDetail, lines), (SalesOrder, orders), (SalesDetail, details), (InventoryItem, items)):
        for i in range(0, len(rows), 5000):
            session.execute(insert(model), rows[i:i + 5000])
    print(f"{len(orders)} đơn bán, {len(purchases)} đơn nhập, {len(items)} máy (đã bán và trong kho).")

    session.commit()
    session.close()
    print("Database seeding completed successfully!")
    print("Tài khoản mẫu: " + ", ".join(u for u, _, _ in DEMO_USERS) + " (mật khẩu: DEMO_PASSWORD trong .env)")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--end-date", type=datetime.date.fromisoformat, help="Ngày bán cuối cùng (YYYY-MM-DD)")
    parser.add_argument("--reset", action="store_true", help="Xóa toàn bộ dữ liệu cũ")
    parser.add_argument("--low-stock", action="store_true", help="Tồn kho ban đầu thấp (đủ bán dưới 10 ngày) để thấy ngay đề xuất nhập")
    args = parser.parse_args()
    seed_data(args.end_date, args.reset, args.low_stock)
