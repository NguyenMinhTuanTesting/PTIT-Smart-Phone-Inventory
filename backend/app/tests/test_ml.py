"""Kiểm thử dự báo và đề xuất trên bộ dữ liệu mô phỏng đầy đủ."""
from datetime import date, timedelta

import joblib
import numpy as np
import pandas as pd
import pytest
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import Ridge

from backend.app.core.config import settings
from backend.app.core.database import SessionLocal, engine
from backend.app.ml import train as train_module
from backend.app.ml.features import build_calendar, extract_features, history_matrix, load_sales, load_variants
from backend.app.ml.inference import forecast
from backend.app.ml.models import TrendCorrection
from backend.app.models import Base, ForecastLog, ModelRun, ProductVariant, Role, SalesDetail, SalesOrder, User
from backend.app.scheduler import daily_job
from backend.app.services.replenishment_service import classify, forecast_accuracy
from scripts.seed_data import seed_data

from .conftest import client_for

IP16, IP14 = 7, 2  # iPhone 16 Pro Max còn bán đều; iPhone 14 Pro Max đã ngừng bán từ lâu


@pytest.fixture(scope="module")
def manager():
    seed_data(reset=True)
    patch = pytest.MonkeyPatch()
    # Hai mô hình nhanh là đủ để kiểm thử; train.py chạy thật có 7 mô hình
    patch.setattr(train_module, "candidates", lambda: {
        "Ridge": Ridge(), "GB": TrendCorrection(HistGradientBoostingRegressor(random_state=0)),
    })
    with SessionLocal() as db:
        train_module.train_and_evaluate(db, verbose=False)
        user = db.query(User).filter(User.role == Role.MANAGER).one()
        yield client_for(user)
    patch.undo()
    with engine.begin() as connection:
        connection.exec_driver_sql("DROP TABLE IF EXISTS alembic_version")
    Base.metadata.drop_all(engine)


def suggestion(client, variant_id, **params):
    rows = client.get("replenishment/suggestions", params=params).json()
    return next(r for r in rows if r["variant_id"] == variant_id)


def test_calendar_fills_zero_and_never_uses_future():
    days = pd.to_datetime(["2026-01-01", "2026-01-04", "2026-01-05"])
    sales = pd.DataFrame({"order_date": days, "variant_id": 1, "daily_sales": [4.0, 2.0, 99.0], "discount_rate": 0.1})
    variants = pd.DataFrame({"variant_id": [1], "base_price": [1.0], "release_date": pd.to_datetime(["2025-01-01"])})
    df = extract_features(build_calendar(sales, variants))
    assert df["daily_sales"].tolist() == [4, 0, 0, 2, 99]
    assert df["rolling_mean_7d"].tolist() == [0, 4, 2, pytest.approx(4 / 3), 1.5]
    history = history_matrix(sales, variants, date(2026, 1, 5))
    assert history[0, -5:].tolist() == [4, 0, 0, 2, 99] and np.isnan(history[0, :9]).all()


def test_history_ignores_days_before_release():
    # SKU 2 bán đều từ trước nên cửa hàng có số liệu; SKU 1 mới ra mắt ngày 04/01
    days = pd.date_range("2025-12-20", "2026-01-05")
    sales = pd.DataFrame({"order_date": [*days, days[-1]], "variant_id": [2] * len(days) + [1], "daily_sales": 6.0, "discount_rate": 0.0})
    variants = pd.DataFrame({"variant_id": [1], "base_price": [1.0], "release_date": pd.to_datetime(["2026-01-04"])})
    history = history_matrix(sales, variants, date(2026, 1, 5))
    assert np.isnan(history[0, :-2]).all() and np.nanmean(history) == 3


def test_store_closure_is_not_zero_demand():
    """Cửa hàng nghỉ 10 ngày rồi bán lại 1 máy: nhu cầu cũ không được tụt về gần 0."""
    open_days = [*pd.date_range("2026-01-01", "2026-01-20"), pd.Timestamp("2026-01-31")]
    sales = pd.DataFrame({"order_date": open_days, "variant_id": 1, "daily_sales": 5.0, "discount_rate": 0.0})
    variants = pd.DataFrame({"variant_id": [1], "base_price": [1.0], "release_date": pd.to_datetime(["2025-01-01"])})
    assert history_matrix(sales, variants, date(2026, 1, 31))[0].tolist() == [5.0] * 14
    calendar = build_calendar(sales, variants)
    assert len(calendar) == 21 and calendar["daily_sales"].min() == 5


def test_model_beats_moving_average(manager):
    data = manager.get("ml/metrics").json()
    weekly = data["details"]["backtest"]
    assert weekly["model"]["rmse"] < weekly["ma7"]["rmse"]
    assert weekly["model"]["r2"] > 0.85
    # Lỗi cũ: SKU ngừng bán vẫn được dự báo khoảng 20 máy mỗi tuần
    slow = weekly["slow_moving"]
    assert abs(slow["forecast_mean"] - slow["actual_mean"]) < 1.5
    assert sum(data["details"]["importance"].values()) == pytest.approx(1, abs=0.01)


def test_discontinued_sku_not_suggested(manager):
    row = suggestion(manager, IP14)
    assert row["predicted_demand"] < 1 and row["suggested_order_qty"] == 0 and row["priority"] == "NORMAL"


def test_longer_horizon_needs_more(manager):
    assert suggestion(manager, IP16, horizon_days=30)["predicted_demand"] > suggestion(manager, IP16)["predicted_demand"]


def test_what_if(manager):
    def run(discount):
        return manager.post("replenishment/what-if", json={"variant_id": IP16, "discount": discount}).json()
    deep = run(0.2)
    assert deep["simulated_demand"] > deep["baseline_demand"] and deep["extra_quantity"] > 0 and deep["reliable"]
    assert run(0.25)["reliable"] and not run(0.5)["reliable"]
    assert manager.post("replenishment/what-if", json={"variant_id": 999, "discount": 0.1}).status_code == 404


def test_order_then_no_repeat_suggestion(manager):
    """Bán gần hết -> cần nhập ngay -> tạo PO -> hệ thống không giục đặt lần nữa."""
    stock = suggestion(manager, IP16)["current_stock"]
    sale = {"variant_id": IP16, "customer_info": "Đại lý", "quantity": stock - 2}
    assert manager.post("inventory/outbound", json=sale).status_code == 200
    before = suggestion(manager, IP16)
    assert before["priority"] == "CRITICAL" and before["suggested_order_qty"] > 0
    expected = max(before["predicted_demand"] + before["safety_stock"], before["reorder_point"]) - 2
    assert before["suggested_order_qty"] == pytest.approx(expected, abs=1.02)

    plan = manager.post("replenishment/optimize", json={"budget": 2e8, "capacity": 10_000}).json()
    assert 0 < plan["total_cost"] <= 2e8 and plan["fitness"] >= plan["params"]["greedy_fitness"]
    assert manager.get("replenishment/optimization-runs").json()[0]["id"] == plan["id"]
    assert manager.post("replenishment/optimize", json={"budget": 2e8, "capacity": 5}).status_code == 400

    items = [{"variant_id": IP16, "quantity": before["suggested_order_qty"]}]
    assert manager.post("replenishment/create-po", json={"items": items}).status_code == 200
    after = suggestion(manager, IP16)
    assert after["on_order"] == before["suggested_order_qty"]
    assert after["suggested_order_qty"] == 0 and after["priority"] != "CRITICAL"


def test_reading_suggestions_writes_nothing(manager):
    with SessionLocal() as db:
        before = db.query(ForecastLog).count()
        manager.get("replenishment/suggestions")
        assert db.query(ForecastLog).count() == before


def test_daily_job_and_accuracy(manager):
    daily_job()
    daily_job()  # chạy lại trong ngày không nhân đôi dữ liệu
    today = date.today()
    with SessionLocal() as db:
        assert db.query(ForecastLog).count() == db.query(ProductVariant).count()
        assert forecast_accuracy(db, today + timedelta(days=6))["rows"] == []
        order = SalesOrder(order_date=today + timedelta(days=1), customer_info="x", total_amount=0)
        order.details.append(SalesDetail(variant_id=IP14, quantity=400, price=1, discount=0))
        db.add(order)
        db.commit()
        # Các ngày còn lại chưa có số liệu: không được coi là bán 0
        assert forecast_accuracy(db, today + timedelta(days=7))["rows"] == []
        for i in (3, 5, 6):
            other = SalesOrder(order_date=today + timedelta(days=i), customer_info="x", total_amount=0)
            other.details.append(SalesDetail(variant_id=IP16, quantity=1, price=1, discount=0))
            db.add(other)
        db.commit()
        report = forecast_accuracy(db, today + timedelta(days=7))
        row = next(r for r in report["rows"] if r["sku"] == "SKU-IP14PM-256")
        assert row["actual"] == 400 and report["drift"]
        # Vừa huấn luyện lại thì không báo động nữa, nếu không sẽ học lại mỗi đêm
        run = db.query(ModelRun).order_by(ModelRun.id.desc()).first()
        trained_at, run.trained_at = run.trained_at, run.trained_at + timedelta(days=6)
        db.commit()
        assert not forecast_accuracy(db, today + timedelta(days=7))["drift"]
        run.trained_at = trained_at
        db.delete(order.details[0])
        db.delete(order)
        db.commit()


def test_training_through_api(manager):
    assert manager.post("ml/train").status_code == 202
    with SessionLocal() as db:
        assert db.query(ModelRun).count() == 2
        variants = db.query(ProductVariant).count()
    assert manager.get("ml/metrics").json()["last_error"] is None
    assert len(manager.get("replenishment/suggestions").json()) == variants


def test_seed_refuses_to_overwrite(manager):
    with pytest.raises(SystemExit):
        seed_data()


def test_seed_imeis_are_real_format(manager):
    for item in manager.get("inventory/items", params={"limit": 50}).json():
        digits = [int(c) for c in item["imei"]]
        assert len(digits) == 15
        assert sum(sum(divmod(d * (2 if i % 2 else 1), 10)) for i, d in enumerate(digits)) % 10 == 0


@pytest.mark.parametrize("stock,position,rop,demand,expected", [
    (0, 0, 10, 5, "CRITICAL"), (10, 10, 10, 5, "CRITICAL"), (12, 12, 10, 5, "WARNING"), (13, 13, 10, 5, "NORMAL"),
    (0, 0, 0, 0.1, "NORMAL"), (0, 0, 0, 3, "CRITICAL"), (2, 50, 10, 5, "NORMAL"),
])
def test_priority_rules(stock, position, rop, demand, expected):
    assert classify(stock, position, rop, demand) == expected


def test_load_sales_matches_variants(manager):
    with SessionLocal() as db:
        assert set(load_sales(db)["variant_id"]) <= set(load_variants(db)["variant_id"])


@pytest.mark.parametrize("content", [None, "mô hình phiên bản cũ"])
def test_missing_or_old_model_gives_clear_message(manager, monkeypatch, tmp_path, content):
    path = tmp_path / "model.joblib"
    if content:
        joblib.dump(content, path)
    monkeypatch.setattr(settings, "MODEL_PATH", str(path))
    res = manager.get("replenishment/suggestions")
    assert res.status_code == 503 and "huấn luyện" in res.json()["detail"].lower()


def test_long_lead_time_is_consistent(manager):
    """Đã báo cần nhập ngay thì phải đề xuất số lượng lớn hơn 0."""
    sku = next(v for p in manager.get("products/").json() for v in p["variants"] if v["id"] == 14)
    try:
        assert manager.put("catalog/variants/14", json={**sku, "lead_time_days": 90}).status_code == 200
        row = suggestion(manager, 14)
        assert row["reorder_point"] > row["predicted_demand"] + row["safety_stock"]
        assert (row["priority"] == "CRITICAL") == (row["current_stock"] <= row["reorder_point"])
        assert row["suggested_order_qty"] >= row["reorder_point"] - row["current_stock"]
    finally:
        manager.put("catalog/variants/14", json=sku)


def test_absurd_capacity_rejected(manager):
    assert manager.post("replenishment/optimize", json={"budget": 1e8, "capacity": 10**20}).status_code == 422


def test_forecast_with_empty_catalog():
    empty = pd.DataFrame({"variant_id": [], "base_price": [], "release_date": pd.to_datetime([])})
    assert forecast(None, {}, empty, np.zeros((0, 14)), date.today(), 7).shape == (0, 7)
