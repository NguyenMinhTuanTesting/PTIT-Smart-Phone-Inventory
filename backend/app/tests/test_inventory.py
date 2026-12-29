from concurrent.futures import ThreadPoolExecutor

import pytest

from .conftest import imeis


def stock(client, variant):
    return client.get(f"inventory/stock/{variant.id}").json()["in_stock_quantity"]


def inbound(client, variant_id, items, price=700):
    return client.post("inventory/inbound", json={
        "variant_id": variant_id, "supplier": "NCC", "price": price, "imeis": items})


def outbound(client, variant_id, quantity, **extra):
    return client.post("inventory/outbound", json={
        "variant_id": variant_id, "customer_info": "Khách", "quantity": quantity, **extra})


def test_inbound_creates_completed_order(manager, stocked):
    assert stock(manager, stocked) == 5
    po = manager.get("purchase-orders").json()[0]
    assert po["status"] == "COMPLETED" and po["total_amount"] == 3500
    assert po["lines"][0]["received_quantity"] == 5


@pytest.mark.parametrize("items", [
    [], ["1" * 14], ["1" * 16], ["ABCDEFGHIJKLMNO"], ["1" * 15, "1" * 15], ["１" * 15],
])
def test_bad_imeis_rejected(warehouse, variant, items):
    assert inbound(warehouse, variant.id, items).status_code == 422
    assert stock(warehouse, variant) == 0


def test_duplicate_imei_rejects_whole_lot(warehouse, stocked):
    res = inbound(warehouse, stocked.id, [imeis(1)[0], "9" * 15])
    assert res.status_code == 400
    assert imeis(1)[0] in res.json()["detail"] and "SQL" not in res.text
    assert stock(warehouse, stocked) == 5
    assert warehouse.get("inventory/items", params={"imei": "9" * 15}).json() == []


def test_inbound_unknown_variant(warehouse, variant):
    assert inbound(warehouse, 9999, ["9" * 15]).status_code == 404


def test_outbound(sales, manager, stocked):
    # Giá phía gọi gửi lên bị bỏ qua, luôn dùng giá niêm yết 1000
    res = outbound(sales, stocked.id, 2, discount=0.05, price=1).json()
    assert res["total_amount"] == 1900
    assert res["imeis"] == imeis(2)  # nhập trước xuất trước
    assert stock(sales, stocked) == 3
    sold = sales.get("inventory/items", params={"status": "SOLD"}).json()
    assert {i["imei"] for i in sold} == set(imeis(2))
    assert {i["sales_order_id"] for i in sold} == {res["order_id"]}
    history = sales.get("sales-orders").json()
    assert history["total"] == 1 and history["items"][0]["total_amount"] == 1900


def test_outbound_errors(sales, stocked):
    res = outbound(sales, stocked.id, 6)
    assert res.status_code == 400 and "5" in res.json()["detail"]
    assert outbound(sales, stocked.id, 1, discount=1).status_code == 422
    assert outbound(sales, stocked.id, 0).status_code == 422
    assert outbound(sales, 9999, 1).status_code == 404
    assert stock(sales, stocked) == 5
    assert sales.get("sales-orders").json()["total"] == 0


def test_concurrent_sales_never_double_sell(sales, stocked):
    """8 người cùng mua 1 máy khi kho chỉ còn 5."""
    with ThreadPoolExecutor(8) as pool:
        results = list(pool.map(lambda _: outbound(sales, stocked.id, 1), range(8)))
    sold = [r.json()["imeis"][0] for r in results if r.status_code == 200]
    assert len(sold) == len(set(sold))
    assert {r.status_code for r in results} <= {200, 400, 409}
    assert stock(sales, stocked) == 5 - len(sold)
    assert len(sold) >= 1


def test_defective(warehouse, sales, stocked):
    imei = imeis(1)[0]
    assert warehouse.post(f"inventory/items/{imei}/defective", json={"note": "Vỡ màn"}).status_code == 200
    assert stock(warehouse, stocked) == 4
    assert warehouse.post(f"inventory/items/{imei}/defective", json={"note": "x"}).status_code == 400
    assert warehouse.post("inventory/items/000/defective", json={"note": "x"}).status_code == 404
    assert imei not in outbound(sales, stocked.id, 4).json()["imeis"]
