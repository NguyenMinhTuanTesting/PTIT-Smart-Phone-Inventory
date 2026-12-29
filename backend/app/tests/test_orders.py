from concurrent.futures import ThreadPoolExecutor
from datetime import date

import pytest

from backend.app.models import SalesDetail, SalesOrder
from backend.app.services.order_service import overview

from .conftest import imeis


def create(manager, items, **extra):
    return manager.post("replenishment/create-po", json={"items": items, **extra})


def on_order(client, variant):
    return next(s for s in client.get("inventory/stock").json() if s["variant_id"] == variant.id)["on_order_quantity"]


def test_invalid_po_rejected(manager, variant):
    assert create(manager, []).status_code == 422
    assert create(manager, [{"variant_id": variant.id, "quantity": 0}]).status_code == 422
    assert create(manager, [{"variant_id": variant.id, "quantity": -5}]).status_code == 422
    assert create(manager, [{"variant_id": variant.id, "quantity": 1}, {"variant_id": 999, "quantity": 1}]).status_code == 404
    assert manager.get("purchase-orders").json() == []


def test_full_po_flow(manager, warehouse, variant):
    line = {"variant_id": variant.id, "quantity": 2}
    created = create(manager, [line, {**line, "quantity": 1}, {"variant_id": variant.id + 1, "quantity": 1}]).json()
    path = f"purchase-orders/{created['po_id']}"
    assert created["total_amount"] == 3 * 700 + 1400
    assert on_order(manager, variant) == 3

    def receive(items, variant_id=variant.id):
        return warehouse.post(f"{path}/receive", json={"variant_id": variant_id, "imeis": items})

    assert receive(imeis(1)).status_code == 400  # chưa duyệt
    assert warehouse.post(f"{path}/approve").status_code == 403
    assert manager.post(f"{path}/approve").json()["status"] == "APPROVED"
    assert manager.post(f"{path}/approve").status_code == 400
    assert receive(imeis(4)).status_code == 400  # nhiều hơn số đặt
    assert receive(imeis(1), 999).status_code == 400
    assert receive(imeis(2)).json()["status"] == "PARTIAL"
    assert on_order(manager, variant) == 1
    assert receive([imeis(1)[0]]).status_code == 400  # IMEI trùng
    assert receive(imeis(1, start=10)).json()["status"] == "PARTIAL"  # còn SKU thứ hai
    assert receive(imeis(1, start=20), variant.id + 1).json()["status"] == "COMPLETED"
    assert receive(imeis(1, start=30)).status_code == 400
    assert manager.post(f"{path}/cancel").status_code == 400
    assert on_order(manager, variant) == 0
    assert manager.get(f"inventory/stock/{variant.id}").json()["in_stock_quantity"] == 3
    item = manager.get("inventory/items", params={"imei": imeis(1)[0]}).json()[0]
    assert item["purchase_order_id"] == created["po_id"]


def test_cancel_removes_on_order(manager, variant):
    po = create(manager, [{"variant_id": variant.id, "quantity": 2}]).json()["po_id"]
    assert manager.post(f"purchase-orders/{po}/cancel").json()["status"] == "CANCELLED"
    assert on_order(manager, variant) == 0
    assert manager.post(f"purchase-orders/{po}/approve").status_code == 400
    assert manager.post("purchase-orders/999/cancel").status_code == 404


def test_overview_counts_only_this_month_of_this_year(db, variant):
    for day, quantity in ((date(2026, 3, 2), 3), (date(2025, 3, 2), 50), (date(2026, 2, 28), 7), (date(2026, 3, 20), 9)):
        order = SalesOrder(order_date=day, customer_info="x", total_amount=0)
        order.details.append(SalesDetail(variant_id=variant.id, quantity=quantity, price=1, discount=0))
        db.add(order)
    db.commit()
    report = overview(db, today=date(2026, 3, 5))
    assert report["sold_this_month"] == 3
    assert len(report["daily_sales"]) == 30
    assert sum(d["quantity"] for d in report["daily_sales"]) == 10
    assert report["inventory_value"] == 0


def test_large_amounts_are_exact(manager, warehouse, variant):
    """MySQL FLOAT chỉ giữ khoảng 7 chữ số; số tiền hàng tỷ đồng phải chính xác từng đồng."""
    res = warehouse.post("inventory/inbound", json={
        "variant_id": variant.id, "supplier": "x", "price": 1_234_567_891, "imeis": imeis(1)})
    assert res.status_code == 200
    assert manager.get("purchase-orders").json()[0]["total_amount"] == 1_234_567_891


@pytest.mark.parametrize("round_", range(3))
def test_concurrent_receiving_never_exceeds_order(manager, warehouse, variant, round_):
    """4 người cùng nhận 2 máy cho đơn chỉ đặt 2 máy."""
    po = create(manager, [{"variant_id": variant.id, "quantity": 2}]).json()["po_id"]
    manager.post(f"purchase-orders/{po}/approve")

    def receive(i):
        return warehouse.post(f"purchase-orders/{po}/receive", json={
            "variant_id": variant.id, "imeis": imeis(2, start=10 * i)}).status_code

    with ThreadPoolExecutor(4) as pool:
        codes = sorted(pool.map(receive, range(4)))
    assert codes[0] == 200 and set(codes[1:]) <= {400, 409}
    assert manager.get(f"inventory/stock/{variant.id}").json()["in_stock_quantity"] == 2
    order = manager.get("purchase-orders").json()[0]
    assert order["status"] == "COMPLETED" and order["lines"][0]["received_quantity"] == 2
