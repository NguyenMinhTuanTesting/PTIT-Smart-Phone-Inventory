"""Kiểm thử đầu - cuối trên CSDL đang cấu hình (cần đã seed và huấn luyện).

LƯU Ý: script tạo dữ liệu thật trong CSDL đó (một PO và 2 máy mới).
"""
import logging
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi.testclient import TestClient

from backend.app.core.config import settings
from backend.app.main import app

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
logger = logging.getLogger("smoke")


def run_smoke_test():
    client = TestClient(app)

    def call(method, path, **kwargs):
        res = client.request(method, "/api/v1" + path, **kwargs)
        assert res.is_success, f"{method} {path} -> {res.status_code}: {res.text}"
        return res.json()

    logger.info("1. Đăng nhập...")
    token = call("POST", "/auth/login", data={"username": "quanly", "password": settings.DEMO_PASSWORD})
    client.headers["Authorization"] = f"Bearer {token['access_token']}"

    logger.info("2. Danh sách sản phẩm và tồn kho...")
    products = call("GET", "/products/")
    variant = products[0]["variants"][0]
    before = call("GET", f"/inventory/stock/{variant['id']}")["in_stock_quantity"]
    logger.info("-> %d sản phẩm, %s còn %d máy", len(products), variant["sku"], before)

    logger.info("3. Dự báo và đề xuất nhập hàng...")
    suggestions = call("GET", "/replenishment/suggestions")
    assert suggestions, "Không có đề xuất nào"
    logger.info("-> Đề xuất cho %d SKU", len(suggestions))

    logger.info("4. Tối ưu đơn nhập bằng giải thuật di truyền...")
    plan = call("POST", "/replenishment/optimize", json={"budget": 5e8, "capacity": 1_000_000})
    assert plan["total_cost"] <= 5e8
    logger.info("-> %d SKU, tổng %.0f đ", len(plan["items"]), plan["total_cost"])

    logger.info("5. Tạo, duyệt và nhận đơn đặt hàng...")
    po = call("POST", "/replenishment/create-po", json={
        "items": [{"variant_id": variant["id"], "quantity": 2}], "supplier": "Smoke Test",
    })
    call("POST", f"/purchase-orders/{po['po_id']}/approve")
    serial = time.time_ns() // 1_000_000  # 13 chữ số, khác nhau ở mỗi lần chạy
    order = call("POST", f"/purchase-orders/{po['po_id']}/receive", json={
        "variant_id": variant["id"], "imeis": [f"{serial}{i:02d}" for i in range(2)],
    })
    assert order["status"] == "COMPLETED"

    logger.info("6. Kiểm tra tồn kho tăng đúng...")
    after = call("GET", f"/inventory/stock/{variant['id']}")["in_stock_quantity"]
    assert after == before + 2, f"Mong đợi {before + 2}, nhận {after}"
    logger.info("TẤT CẢ 6/6 BƯỚC ĐẠT")


if __name__ == "__main__":
    try:
        run_smoke_test()
    except Exception as exc:
        logger.error("KIỂM THỬ THẤT BẠI: %s", exc)
        sys.exit(1)
