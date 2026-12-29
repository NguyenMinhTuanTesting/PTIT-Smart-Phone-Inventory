"""Tạo danh mục, 3 tài khoản mẫu và 2 năm lịch sử bán hàng mô phỏng.

python scripts/seed_data.py                        # lịch sử kết thúc vào hôm qua
python scripts/seed_data.py --end-date 2026-09-28  # đúng khoảng thời gian trong tiểu luận
python scripts/seed_data.py --low-stock             # tồn kho thấp để thấy ngay đề xuất nhập
python scripts/seed_data.py --reset                 # XÓA dữ liệu cũ rồi tạo lại
"""
import argparse
import datetime
import hashlib
import os
import random
import sys

from alembic import command
from alembic.config import Config
from sqlalchemy import insert, inspect, text
from sqlalchemy.orm import sessionmaker

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend.app.core.config import PROJECT_ROOT, settings
from backend.app.core.database import engine
from backend.app.core.security import hash_password
from backend.app.models import (
    Base, Brand, InventoryItem, Product, ProductVariant, Role, SalesDetail, SalesOrder, User,
)

DEMO_USERS = [
    ("quanly", "Quản lý cửa hàng", Role.MANAGER),
    ("kho", "Nhân viên kho", Role.WAREHOUSE),
    ("banhang", "Nhân viên bán hàng", Role.SALES),
]


def generate_imei(serial: int) -> str:
    """IMEI 15 chữ số, chữ số cuối là số kiểm tra Luhn như IMEI thật."""
    body = f"35{serial:012d}"
    total = sum(sum(divmod(int(c) * (2 if i % 2 else 1), 10)) for i, c in enumerate(body))
    return body + str(-total % 10)


def seed_data(end_date: datetime.date | None = None, reset: bool = False, low_stock: bool = False, seed: int = 42):
    if not settings.DEMO_PASSWORD:
        raise SystemExit("Hãy khai báo DEMO_PASSWORD trong tệp .env (mật khẩu của các tài khoản mẫu)")
    random.seed(seed)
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
    products_data = [
        # Apple
        ("iPhone 13", "Apple", "2021-09-14", [
            ("SKU-IP13-128", "128GB", "4GB", "Midnight", 15000000),
        ]),
        ("iPhone 14 Pro Max", "Apple", "2022-09-07", [
            ("SKU-IP14PM-256", "256GB", "6GB", "Deep Purple", 23000000),
            ("SKU-IP14PM-512", "512GB", "6GB", "Silver", 27000000),
        ]),
        ("iPhone 15", "Apple", "2023-09-12", [
            ("SKU-IP15-128", "128GB", "6GB", "Pink", 20000000),
            ("SKU-IP15-256", "256GB", "6GB", "Black", 23000000),
        ]),
        ("iPhone 15 Pro Max", "Apple", "2023-09-12", [
            ("SKU-IP15PM-256", "256GB", "8GB", "Natural Titanium", 30000000),
        ]),
        ("iPhone 16 Pro Max", "Apple", "2024-09-10", [
            ("SKU-IP16PM-256", "256GB", "8GB", "Desert Titanium", 35000000),
        ]),
        
        # Samsung
        ("Galaxy S23 Ultra", "Samsung", "2023-02-01", [
            ("SKU-S23U-256", "256GB", "8GB", "Green", 22000000),
        ]),
        ("Galaxy S24 Ultra", "Samsung", "2024-01-17", [
            ("SKU-S24U-256", "256GB", "12GB", "Titanium Gray", 30000000),
            ("SKU-S24U-512", "512GB", "12GB", "Titanium Black", 34000000),
        ]),
        ("Galaxy Z Fold 5", "Samsung", "2023-07-26", [
            ("SKU-ZF5-512", "512GB", "12GB", "Phantom Black", 35000000),
        ]),
        ("Galaxy Z Flip 5", "Samsung", "2023-07-26", [
            ("SKU-ZFLIP5-256", "256GB", "8GB", "Mint", 20000000),
        ]),
        
        # Xiaomi
        ("Xiaomi 13 Pro", "Xiaomi", "2022-12-11", [
            ("SKU-MI13P-256", "256GB", "12GB", "Ceramic Black", 18000000),
        ]),
        ("Xiaomi 14 Ultra", "Xiaomi", "2024-02-22", [
            ("SKU-MI14U-512", "512GB", "16GB", "White", 26000000),
        ]),
        ("Redmi Note 13 Pro", "Xiaomi", "2023-09-21", [
            ("SKU-RN13P-256", "256GB", "8GB", "Midnight Dark", 7000000),
        ]),
        
        # OPPO
        ("Reno 10 Pro", "OPPO", "2023-05-24", [
            ("SKU-RENO10P-256", "256GB", "12GB", "Silvery Grey", 12000000),
        ]),
        ("Find N3", "OPPO", "2023-10-19", [
            ("SKU-FN3-512", "512GB", "16GB", "Classic Black", 40000000),
        ]),
        
        # Vivo
        ("Vivo V29", "Vivo", "2023-08-01", [
            ("SKU-V29-256", "256GB", "8GB", "Starry Purple", 10000000),
        ]),
        ("Vivo X100 Pro", "Vivo", "2023-11-13", [
            ("SKU-X100P-512", "512GB", "16GB", "Asteroid Black", 22000000),
        ])
    ]

    for p_name, b_name, r_date_str, variants_list in products_data:
        r_date = datetime.datetime.strptime(r_date_str, "%Y-%m-%d").date()
        product = Product(name=p_name, brand_id=brand_objs[b_name].id, release_date=r_date)
        session.add(product)
        session.flush() # to get product.id
        
        for sku, rom, ram, color, price in variants_list:
            v = ProductVariant(product_id=product.id, sku=sku, rom=rom, ram=ram, color=color, base_price=price)
            session.add(v)

    session.commit()

    print("Generating 2 years of sales history (~730 days)...")
    variants = session.query(ProductVariant).all()
    
    start_date = end_date - datetime.timedelta(days=730)

    orders_to_insert = []
    details_to_insert = []
    inventory_to_insert = []
    
    order_id_counter = 1
    imei_serial = 0

    # To optimize insertion speed, we collect dicts
    for day_offset in range(731):
        current_date = start_date + datetime.timedelta(days=day_offset)
        
        # Seasonality logic
        is_tet = current_date.month == 2 and 1 <= current_date.day <= 15
        is_black_friday = current_date.month == 11 and 20 <= current_date.day <= 30
        is_11_11 = current_date.month == 11 and current_date.day == 11
        is_back_to_school = current_date.month in [8, 9]
        
        for v in variants:
            release_date = v.product.release_date
            days_since_launch = (current_date - release_date).days
            
            if days_since_launch < 0:
                continue # Product not released yet
                
            # Base daily sales expectation - FIXED per variant so it's not random noise
            hash_val = int(hashlib.md5(str(v.id).encode()).hexdigest(), 16)
            base_sales = (hash_val % 10) + 10 # 10 to 19 base sales
            
            # Seasonal multiplier
            multiplier = 1.0
            if days_since_launch <= 30:
                multiplier = 2.0 # Launch month
            if is_tet:
                multiplier = 2.5
            if is_black_friday or is_11_11:
                multiplier = 3.0
            if is_back_to_school:
                multiplier = 1.5
            # Discounts
            discount_percent = 0.0
            if multiplier > 1.5:
                discount_percent = random.uniform(0.1, 0.25)
            else:
                discount_percent = random.uniform(0.0, 0.05)
                
            # Additive trend for Linear Regression to perform well
            expected_sales = base_sales - (days_since_launch * 0.02) + (multiplier * 5) + (discount_percent * 20)
            
            # Add proportional noise +/- 5%
            sales_qty = max(0, int(expected_sales * random.uniform(0.95, 1.05)))
            
            if sales_qty > 0:
                total_amount = sales_qty * v.base_price * (1 - discount_percent)
                
                orders_to_insert.append({
                    "id": order_id_counter,
                    "order_date": current_date,
                    "customer_info": f"Customer_{random.randint(1000, 9999)}",
                    "total_amount": total_amount
                })
                
                details_to_insert.append({
                    "order_id": order_id_counter,
                    "variant_id": v.id,
                    "quantity": sales_qty,
                    "price": v.base_price,
                    "discount": discount_percent
                })
                
                # Generate IMEI for sold items
                for _ in range(sales_qty):
                    inventory_to_insert.append({
                        "variant_id": v.id,
                        "imei": generate_imei(imei_serial := imei_serial + 1),
                        "status": "SOLD",
                        "sales_order_id": order_id_counter
                    })
                
                order_id_counter += 1

    print(f"Generated {len(orders_to_insert)} orders with {len(details_to_insert)} details.")
    
    print("Generating Current Inventory (IN_STOCK)...")
    for v in variants:
        current_stock = random.randint(0, 20) if low_stock else random.randint(30, 150)
        for _ in range(current_stock):
            inventory_to_insert.append({
                "variant_id": v.id,
                "imei": generate_imei(imei_serial := imei_serial + 1),
                "status": "IN_STOCK",
                "sales_order_id": None
            })

    print(f"Total inventory items (SOLD + IN_STOCK): {len(inventory_to_insert)}")
    
    print("Bulk inserting into database...")
    chunk_size = 5000
    
    for i in range(0, len(orders_to_insert), chunk_size):
        session.execute(insert(SalesOrder), orders_to_insert[i:i+chunk_size])
        
    for i in range(0, len(details_to_insert), chunk_size):
        session.execute(insert(SalesDetail), details_to_insert[i:i+chunk_size])
        
    for i in range(0, len(inventory_to_insert), chunk_size):
        session.execute(insert(InventoryItem), inventory_to_insert[i:i+chunk_size])

    session.commit()
    session.close()
    print("Database seeding completed successfully!")
    print("Tài khoản mẫu: " + ", ".join(u for u, _, _ in DEMO_USERS) + " (mật khẩu: DEMO_PASSWORD trong .env)")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--end-date", type=datetime.date.fromisoformat, help="Ngày bán cuối cùng (YYYY-MM-DD)")
    parser.add_argument("--reset", action="store_true", help="Xóa toàn bộ dữ liệu cũ")
    parser.add_argument("--low-stock", action="store_true", help="Tồn kho ban đầu thấp (0-20 máy) để thấy ngay đề xuất nhập")
    args = parser.parse_args()
    seed_data(args.end_date, args.reset, args.low_stock)
