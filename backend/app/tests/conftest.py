"""Mặc định chạy trên SQLite tạm. Chạy trên MySQL: đặt TEST_DATABASE_URL trỏ tới một CSDL
CHỈ dùng để test, vì mọi bảng trong đó sẽ bị xóa."""
import os
import tempfile

_tmp = tempfile.mkdtemp(prefix="phone_test_")
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{_tmp}/test.db"
os.environ["MODEL_PATH"] = os.path.join(_tmp, "model.joblib")
os.environ["DEMO_PASSWORD"] = "mat-khau-test"
os.environ["JWT_SECRET"] = "khoa-chi-dung-cho-test-0123456789abcdef"

from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from backend.app.core.database import SessionLocal, engine
from backend.app.core.security import create_token, hash_password
from backend.app.main import app
from backend.app.models import Base, Brand, Product, ProductVariant, Role, User

PASSWORD = os.environ["DEMO_PASSWORD"]
PASSWORD_HASH = hash_password(PASSWORD)


def add_users(db):
    users = {role: User(username=role.value.lower(), full_name=role.value, role=role,
                        password_hash=PASSWORD_HASH, is_active=True) for role in Role}
    db.add_all(users.values())
    db.commit()
    return users


def client_for(user: User | None) -> TestClient:
    client = TestClient(app, base_url="http://testserver/api/v1/")
    if user:
        client.headers["Authorization"] = f"Bearer {create_token(user)}"
    return client


@pytest.fixture
def db():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    session = SessionLocal()
    yield session
    session.close()
    Base.metadata.drop_all(engine)


@pytest.fixture
def users(db):
    return add_users(db)


@pytest.fixture
def manager(users):
    return client_for(users[Role.MANAGER])


@pytest.fixture
def warehouse(users):
    return client_for(users[Role.WAREHOUSE])


@pytest.fixture
def sales(users):
    return client_for(users[Role.SALES])


@pytest.fixture
def variant(db):
    product = Product(name="TestPhone", brand=Brand(name="TestBrand"), release_date=date.today() - timedelta(days=100))
    item = ProductVariant(product=product, sku="SKU-TEST-1", ram="8GB", rom="256GB", color="Black", base_price=1000)
    other = ProductVariant(product=product, sku="SKU-TEST-2", ram="8GB", rom="512GB", color="Black", base_price=2000)
    db.add_all([item, other])
    db.commit()
    return item


def imeis(count, start=0):
    return [f"{35 * 10**13 + start + i}" for i in range(count)]


@pytest.fixture
def stocked(warehouse, variant):
    """SKU có sẵn 5 máy trong kho."""
    res = warehouse.post("inventory/inbound", json={
        "variant_id": variant.id, "supplier": "NCC", "price": 700, "imeis": imeis(5),
    })
    assert res.status_code == 200, res.text
    return variant
