import pytest

from backend.app.models import Role

from .conftest import PASSWORD, client_for


def test_login_and_me(users):
    client = client_for(None)
    assert client.post("auth/login", data={"username": "manager", "password": "sai"}).status_code == 401
    assert client.post("auth/login", data={"username": "khongco", "password": PASSWORD}).status_code == 401
    token = client.post("auth/login", data={"username": "manager", "password": PASSWORD}).json()["access_token"]
    me = client.get("auth/me", headers={"Authorization": f"Bearer {token}"}).json()
    assert me["role"] == "MANAGER" and "password_hash" not in me


def test_everything_needs_login(users):
    client = client_for(None)
    schema = client.get("http://testserver/openapi.json").json()["paths"]
    checked = 0
    for path, methods in schema.items():
        if path in ("/", "/api/v1/auth/login"):
            continue
        for method in methods:
            url = "http://testserver" + "/".join("1" if p.startswith("{") else p for p in path.split("/"))
            assert client.request(method, url, json={}).status_code == 401, (method, path)
            checked += 1
    assert checked > 25


def test_tampered_token_rejected(users):
    client = client_for(users[Role.MANAGER])
    client.headers["Authorization"] = client.headers["Authorization"][:-3] + "abc"
    assert client.get("auth/me").status_code == 401


@pytest.mark.parametrize("path", [
    "auth/users", "replenishment/suggestions", "ml/metrics", "reports/overview",
])
def test_manager_only_reads(sales, warehouse, path):
    assert sales.get(path).status_code == 403
    assert warehouse.get(path).status_code == 403


def test_roles_separated(sales, warehouse, variant):
    inbound = {"variant_id": variant.id, "supplier": "x", "price": 1, "imeis": ["1" * 15]}
    outbound = {"variant_id": variant.id, "customer_info": "x", "quantity": 1}
    assert sales.post("inventory/inbound", json=inbound).status_code == 403
    assert warehouse.post("inventory/outbound", json=outbound).status_code == 403
    assert sales.get("purchase-orders").status_code == 403
    assert warehouse.get("sales-orders").status_code == 403
    assert sales.post("catalog/brands", json={"name": "x"}).status_code == 403


def test_user_management(manager, users):
    new = {"username": "nhanvien1", "full_name": "NV", "role": "SALES", "password": "12345678"}
    user_id = manager.post("auth/users", json=new).json()["id"]
    assert manager.post("auth/users", json=new).status_code == 409
    login = {"username": "nhanvien1", "password": "12345678"}
    token = client_for(None).post("auth/login", data=login).json()["access_token"]
    assert manager.patch(f"auth/users/{user_id}", json={"is_active": False}).status_code == 200
    # Khóa tài khoản có hiệu lực ngay cả với phiên đang đăng nhập
    assert client_for(None).get("auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401
    assert client_for(None).post("auth/login", data=login).status_code == 401
    me = users[Role.MANAGER].id
    assert manager.patch(f"auth/users/{me}", json={"role": "SALES"}).status_code == 400
    assert manager.patch(f"auth/users/{me}", json={"is_active": False}).status_code == 400


def test_catalog_crud(manager):
    brand = manager.post("catalog/brands", json={"name": "Nokia"}).json()
    assert manager.post("catalog/brands", json={"name": " Nokia "}).status_code == 409
    product = manager.post("products/", json={
        "brand_id": brand["id"], "name": "N95", "release_date": "2026-01-01"}).json()
    variant = {"product_id": product["id"], "sku": "N95-1", "ram": "1", "rom": "2", "color": "Đen", "base_price": 100}
    created = manager.post("catalog/variants", json=variant).json()
    assert created["lot_size"] == 1
    assert manager.post("catalog/variants", json=variant).status_code == 409
    assert manager.post("catalog/variants", json={**variant, "sku": "a", "base_price": 0}).status_code == 422
    updated = manager.put(f"catalog/variants/{created['id']}", json={**variant, "base_price": 200, "lot_size": 5})
    assert (updated.json()["base_price"], updated.json()["lot_size"]) == (200, 5)
    assert manager.get(f"products/{product['id']}").json()["variants"][0]["base_price"] == 200

    assert manager.delete(f"catalog/brands/{brand['id']}").status_code == 409
    assert manager.delete(f"products/{product['id']}").status_code == 409
    assert manager.delete(f"catalog/variants/{created['id']}").status_code == 204
    assert manager.delete(f"products/{product['id']}").status_code == 204
    assert manager.delete(f"catalog/brands/{brand['id']}").status_code == 204
    assert manager.get(f"products/{product['id']}").status_code == 404


def test_cannot_delete_used_variant(manager, stocked):
    assert manager.delete(f"catalog/variants/{stocked.id}").status_code == 409
