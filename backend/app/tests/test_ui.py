"""Mở từng trang giao diện bằng Streamlit AppTest, nối thẳng vào API thật."""
from pathlib import Path
from urllib.parse import urlsplit

import pytest
import requests
from streamlit.testing.v1 import AppTest

from backend.app.core.database import SessionLocal
from backend.app.ml import inference
from backend.app.models import ModelRun

from .conftest import PASSWORD, client_for, imeis

FRONTEND = Path(__file__).resolve().parents[3] / "frontend"
PAGES = sorted(p.name for p in (FRONTEND / "pages").glob("*.py"))
SHARED = ["2_Inventory.py", "5_Orders.py"]


class FlatModel:
    """Mô hình giả: luôn dự báo 2 máy mỗi ngày."""

    def predict(self, X):
        return [2.0] * len(X)


@pytest.fixture(autouse=True)
def backend(monkeypatch, users, stocked):
    plain = client_for(None)

    def request(method, url, headers=None, timeout=None, **kwargs):
        res = plain.request(method, urlsplit(url)._replace(scheme="http", netloc="testserver").geturl(), headers=headers, **kwargs)
        out = requests.Response()
        out.status_code, out._content, out.encoding = res.status_code, res.content, "utf-8"
        return out

    monkeypatch.setattr(requests, "request", request)
    bundle = {"model": FlatModel(), "promo_profile": {}, "max_discount": 0.25, "run_id": None}
    monkeypatch.setattr(inference, "load_bundle", lambda: bundle)
    score = {"mae": 1.0, "rmse": 1.0, "r2": 0.9}
    with SessionLocal() as db:
        db.add(ModelRun(model_name="Test", mae=1, rmse=1, r2=0.9, horizon_mae=1, details={
            "candidates": [{"model": "Test", **score, **{f"weekly_{k}": v for k, v in score.items()}}], "periods": {"peak": {"rows": 1, "model": score, "ma7": score}},
            "folds": [{"from": "2026-01-01", "to": "2026-01-07", "train_rows": 1, **score}],
            "backtest": {"model": score, "ma7": score, "weeks": [{"week": "2026-01-01", "actual": 1, "forecast": 1, "ma7": 1}]},
            "importance": {"month": 1.0}, "test_from": "2026-01-01", "test_to": "2026-01-07",
        }))
        db.commit()


def login(role) -> dict:
    app = AppTest.from_file(str(FRONTEND / "main.py"), default_timeout=30).run()
    app.text_input[0].set_value(role)
    app.text_input[1].set_value(PASSWORD)
    app.button[0].click().run()
    assert not app.exception and not app.error, [e.value for e in app.error]
    return {k: app.session_state[k] for k in ("token", "user")}


def open_page(name, role="manager"):
    app = AppTest.from_file(str(FRONTEND / "pages" / name), default_timeout=30)
    for key, value in login(role).items():
        app.session_state[key] = value
    app.run()
    check(app)
    return app


def check(app):
    assert not app.exception, [e.value for e in app.exception]
    assert not app.error, [e.value for e in app.error]


def click(app, label):
    next(b for b in app.button if b.label == label).click().run()
    return app


def labelled(widgets, label):
    return next(w for w in widgets if w.label.startswith(label))


@pytest.mark.parametrize("role,page", [
    *[("manager", p) for p in PAGES], *[(r, p) for r in ("warehouse", "sales") for p in SHARED],
])
def test_page_opens(role, page):
    open_page(page, role)


def test_wrong_password_shows_message():
    app = AppTest.from_file(str(FRONTEND / "main.py"), default_timeout=30).run()
    app.text_input[0].set_value("manager")
    app.text_input[1].set_value("sai")
    app.button[0].click().run()
    assert "Sai tên đăng nhập" in app.error[0].value


def test_page_without_login_is_blocked():
    app = AppTest.from_file(str(FRONTEND / "pages/1_Overview.py"), default_timeout=30).run()
    assert "đăng nhập" in app.warning[0].value and not app.metric


def test_price_follows_selected_sku():
    app = open_page("2_Inventory.py", "warehouse")
    assert labelled(app.number_input, "Giá nhập").value == 700
    app.selectbox(key="in_sku").set_value("SKU-TEST-2").run()
    assert labelled(app.number_input, "Giá nhập").value == 1400


def test_sell_and_inbound():
    app = click(open_page("2_Inventory.py", "sales"), "Xuất bán")
    check(app)
    assert imeis(1)[0] in app.success[0].value
    app = open_page("2_Inventory.py", "warehouse")
    labelled(app.number_input, "Giá nhập").set_value(1000)
    app.text_area[0].set_value("ABC")
    assert "15 chữ số" in click(app, "Nhập kho").error[0].value
    app.text_area[0].set_value("\n".join(imeis(3, start=50)))
    app = click(app, "Nhập kho")
    check(app)
    assert "3 máy" in app.success[0].value


def test_suggestion_to_receiving(manager):
    app = open_page("3_Replenishment.py")
    app = click(app, "Tối ưu đơn nhập")
    check(app)
    assert any(m.label == "Tiền nhập hàng" for m in app.metric)
    app = click(app, "Chạy mô phỏng")
    check(app)
    assert any(m.label == "Nên chuẩn bị thêm" for m in app.metric)
    app = click(app, "Tạo đơn đặt hàng")
    check(app)
    po = manager.get("purchase-orders", params={"status": "PENDING"}).json()
    assert len(po) == 1

    app = click(open_page("5_Orders.py"), "Duyệt đơn")
    check(app)
    app = open_page("5_Orders.py", "warehouse")
    app.text_area[0].set_value(imeis(1, start=70)[0])
    app = click(app, "Nhận hàng")
    check(app)
    assert manager.get("purchase-orders").json()[0]["status"] == "PARTIAL"
    check(click(open_page("5_Orders.py"), "Xác nhận hủy"))
    assert manager.get("purchase-orders").json()[0]["status"] == "CANCELLED"


def test_catalog_and_users(manager):
    app = open_page("6_Catalog.py")
    labelled(app.text_input, "Tên hãng").set_value("Nokia")
    app.button(key="brand_new_save").click().run()
    check(app)
    assert "Nokia" in [b["name"] for b in manager.get("catalog/brands").json()]
    labelled(app.text_input, "Tên hãng").set_value("Nokia")
    app.button(key="brand_new_save").click().run()
    assert "đã tồn tại" in app.error[0].value

    app = open_page("7_Users.py")
    app.text_input[0].set_value("nv_moi")
    app.text_input[1].set_value("Nhân viên mới")
    app.text_input[2].set_value("matkhau123")
    check(click(app, "Thêm"))
    assert "nv_moi" in [u["username"] for u in manager.get("auth/users").json()]


def test_manual_order(manager):
    app = open_page("5_Orders.py")
    labelled(app.multiselect, "Các SKU").set_value(["SKU-TEST-2"]).run()
    labelled(app.number_input, "Số lượng SKU-TEST-2").set_value(7)
    check(click(app, "Tạo đơn"))
    line = manager.get("purchase-orders").json()[0]["lines"][0]
    assert (line["sku"], line["quantity"]) == ("SKU-TEST-2", 7)


def test_messages_are_readable():
    app = open_page("7_Users.py")
    app.text_input[0].set_value("nv_moi")
    app.text_input[1].set_value("Nhân viên mới")
    app.text_input[2].set_value("ngan")
    assert "Mật khẩu: cần ít nhất 8 ký tự" in click(app, "Thêm").error[0].value
    app = click(open_page("2_Inventory.py", "sales"), "Xuất bán")
    assert app.success[0].value.endswith(f"IMEI: {imeis(1)[0]}")


def test_empty_cells_stay_blank():
    app = open_page("2_Inventory.py")
    items = next(d.value for d in app.dataframe if "Ghi chú lỗi" in d.value)
    assert (items["Ghi chú lỗi"] == "").all() and not items.isna().any().any()
