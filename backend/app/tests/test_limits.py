"""Dữ liệu biên: phải bị từ chối với thông báo rõ ràng, không được thành lỗi 500."""
from datetime import date, timedelta

import pytest
from sqlalchemy import make_url

from backend.app.core.config import Settings
from backend.app.models import Role

from .conftest import PASSWORD, client_for, imeis

HUGE = 10**30


@pytest.mark.parametrize("method,path,body", [
    ("GET", f"inventory/stock/{HUGE}", None), ("GET", f"inventory/items?skip={HUGE}", None),
    ("GET", f"inventory/items?variant_id={HUGE}", None), ("GET", f"products/{HUGE}", None),
    ("GET", f"sales-orders?variant_id={HUGE}", None), ("POST", f"purchase-orders/{HUGE}/approve", None),
    ("PATCH", f"auth/users/{HUGE}", {"full_name": "x"}), ("GET", "purchase-orders?status=XYZ", None),
    ("POST", "replenishment/create-po", {"items": [{"variant_id": HUGE, "quantity": 1}]}),
    ("POST", "replenishment/what-if", {"variant_id": HUGE, "discount": 0.1}),
])
def test_out_of_range_is_422(manager, method, path, body):
    assert manager.request(method, path, json=body).status_code == 422


@pytest.mark.parametrize("price", [0, 0.4, -1, 1e308])
def test_absurd_price_rejected(manager, variant, price):
    inbound = {"variant_id": variant.id, "supplier": "x", "price": price, "imeis": imeis(2)}
    assert manager.post("inventory/inbound", json=inbound).status_code == 422
    sku = {"product_id": variant.product_id, "sku": "MOI", "ram": "8", "rom": "8", "color": "x", "base_price": price}
    assert manager.post("catalog/variants", json=sku).status_code == 422
    assert manager.get("purchase-orders").json() == []


def test_reversed_dates_rejected(manager):
    assert manager.get("sales-orders?date_from=2026-02-01&date_to=2026-01-01").status_code == 400
    assert manager.get("sales-orders?date_from=2026-01-01&date_to=2026-01-01").status_code == 200


def test_release_date_range(manager, variant):
    body = {"brand_id": variant.product.brand_id, "name": "x"}
    for day, code in ((date(9999, 12, 31), 400), (date(1999, 1, 1), 400), (date.today() + timedelta(days=60), 201)):
        assert manager.post("products/", json={**body, "release_date": day.isoformat()}).status_code == code


def test_names_ignore_case(manager, variant):
    assert manager.post("catalog/brands", json={"name": "testBRAND"}).status_code == 409
    same = {"brand_id": variant.product.brand_id, "name": "testPHONE", "release_date": "2026-01-01"}
    assert manager.post("products/", json=same).status_code == 409
    assert manager.put(f"products/{variant.product_id}", json=same).status_code == 200
    user = {"username": "MANAGER", "full_name": "x", "role": "SALES", "password": "12345678"}
    assert manager.post("auth/users", json=user).status_code == 409
    assert manager.post("auth/users", json={**user, "username": "moi", "full_name": "  "}).status_code == 422
    assert client_for(None).post("auth/login", data={"username": " Manager ", "password": PASSWORD}).status_code == 200


def test_password_change_ends_old_sessions(manager, sales, users):
    assert sales.get("auth/me").status_code == 200
    path = f"auth/users/{users[Role.SALES].id}"
    manager.patch(path, json={"full_name": "Tên mới"})
    assert sales.get("auth/me").status_code == 200  # đổi thứ khác thì không bị đăng xuất
    manager.patch(path, json={"password": "mat-khau-moi"})
    assert sales.get("auth/me").status_code == 401


def test_database_password_with_special_characters():
    settings = Settings(_env_file=None, DATABASE_URL="", MYSQL_USER="nv kho", MYSQL_PASSWORD="p@ss%w:r/d +1")
    url = make_url(settings.db_url)
    assert (url.username, url.password) == ("nv kho", "p@ss%w:r/d +1")
