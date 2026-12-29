"""Huấn luyện, so sánh và lưu mô hình dự báo nhu cầu.

Chạy: python -m backend.app.ml.train
"""
import os
from datetime import date, datetime, timedelta

import joblib
import numpy as np
import pandas as pd
from sklearn.base import clone
from sklearn.ensemble import HistGradientBoostingRegressor, RandomForestRegressor
from sklearn.inspection import permutation_importance
from sklearn.linear_model import LinearRegression, Ridge
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sqlalchemy.orm import Session

from ..core.config import settings
from ..core.errors import AppError
from ..models import ModelRun
from .features import (
    FEATURES, build_calendar, closed_days, extract_features, history_matrix, load_sales, load_variants, promo_profile,
)
from .inference import forecast, one_thread
from .models import MovingAverage, SeasonalBlend, TrendCorrection

HORIZON = 7
MIN_DAYS = 60
TEST_DAYS = 364  # đánh giá trên trọn một năm để có đủ mọi mùa vụ
FOLDS = 4


def candidates() -> dict:
    forest = RandomForestRegressor(n_estimators=100, min_samples_leaf=3, random_state=42, n_jobs=-1)
    return {
        "Linear Regression": LinearRegression(),
        "Ridge": Ridge(),
        "Gradient Boosting": HistGradientBoostingRegressor(random_state=42),
        "Random Forest": forest,
        "Random Forest + MA7": SeasonalBlend(forest),
        "MA7 + Random Forest hiệu chỉnh": TrendCorrection(forest),
        "MA7 + Gradient Boosting hiệu chỉnh": TrendCorrection(HistGradientBoostingRegressor(random_state=42)),
    }


def baselines() -> dict:
    return {"MA7": MovingAverage(), "MA14": MovingAverage("rolling_mean_14d")}


def scores(y, predicted) -> dict:
    return {
        "mae": round(float(mean_absolute_error(y, predicted)), 4),
        "rmse": round(float(np.sqrt(mean_squared_error(y, predicted))), 4),
        "r2": round(float(r2_score(y, predicted)), 4),
    }


def single_thread(model):
    """Suy luận từng lô nhỏ, chạy song song chỉ chậm hơn."""
    for part in (model, getattr(model, "model_", None)):
        if hasattr(part, "n_jobs"):
            part.n_jobs = 1
    return model


def make_folds(df: pd.DataFrame) -> list[tuple[date, date]]:
    """Chia giai đoạn kiểm tra (tối đa 12 tháng cuối) thành FOLDS đoạn liên tiếp, mỗi đoạn tròn tuần."""
    first, last = df["order_date"].min().date(), df["order_date"].max().date()
    total = min(TEST_DAYS, (last - first).days // 2)
    length = total // FOLDS // HORIZON * HORIZON
    start = last - timedelta(days=length * FOLDS - 1)
    return [(start + timedelta(days=i * length), start + timedelta(days=(i + 1) * length - 1)) for i in range(FOLDS)]


def walk_forward(model, df, sales, variants, folds) -> dict:
    """Ở mỗi đoạn, mô hình chỉ được học dữ liệu TRƯỚC đoạn đó rồi mới dự báo."""
    tests, details, weekly = [], [], []
    for start, end in folds:
        train = df[df["order_date"] < pd.Timestamp(start)]
        test = df[df["order_date"].between(pd.Timestamp(start), pd.Timestamp(end))]
        if train.empty or test.empty:
            continue
        fitted = single_thread(clone(model).fit(train[FEATURES], train["daily_sales"]))
        test = test.assign(predicted=fitted.predict(test[FEATURES]))
        tests.append(test)
        details.append({"from": str(start), "to": str(end), "train_rows": len(train),
                        **scores(test["daily_sales"], test["predicted"])})
        weekly.append(backtest(fitted, promo_profile(train), sales, variants, start, end))
    test = pd.concat(tests)
    return {"test": test, "folds": details, "daily": scores(test["daily_sales"], test["predicted"]),
            "weekly": pd.concat(weekly, ignore_index=True)}


def backtest(model, profile: dict, sales: pd.DataFrame, variants: pd.DataFrame, start: date, end: date) -> pd.DataFrame:
    """Giả lập đúng cách hệ thống chạy thật: cứ 7 ngày dự báo tổng 7 ngày kế tiếp cho mọi SKU,
    không biết trước doanh số và chiết khấu của tương lai."""
    actual_table = sales.pivot_table(
        index="variant_id", columns="order_date", values="daily_sales", aggfunc="sum"
    ).reindex(index=variants["variant_id"], columns=pd.date_range(start, end)).fillna(0.0)
    closed = closed_days(sales["order_date"].dt.date, start, end)
    parts = []
    for offset in range(0, (end - start).days + 1, HORIZON):
        day = start + timedelta(days=offset)
        if any(day + timedelta(days=i) in closed for i in range(HORIZON)):
            continue  # tuần có ngày nghỉ bán thì không đánh giá được
        history = history_matrix(sales, variants, day - timedelta(days=1))
        parts.append(pd.DataFrame({
            "week": str(day), "variant_id": variants["variant_id"],
            "actual": actual_table[pd.date_range(day, periods=HORIZON)].sum(axis=1).to_numpy(),
            "forecast": forecast(model, profile, variants, history, day, HORIZON).sum(axis=1),
            "last_week": np.nansum(history[:, -7:], axis=1),
        }))
    if not parts:
        return pd.DataFrame(columns=["week", "variant_id", "actual", "forecast", "last_week"])
    return pd.concat(parts, ignore_index=True)


def summarize_weekly(weekly: pd.DataFrame) -> dict:
    slow = weekly[weekly["last_week"] <= 1]  # SKU gần như ngừng bán: 7 ngày trước đó không quá 1 máy
    by_week = weekly.groupby("week")[["actual", "forecast", "ma7"]].sum().round(1).reset_index()
    return {
        "model": scores(weekly["actual"], weekly["forecast"]), "ma7": scores(weekly["actual"], weekly["ma7"]),
        "weeks": by_week.to_dict("records"),
        "slow_moving": {
            "rows": len(slow),
            "actual_mean": round(float(slow["actual"].mean()), 2) if len(slow) else None,
            "forecast_mean": round(float(slow["forecast"].mean()), 2) if len(slow) else None,
        },
    }


def importance(model, sample: pd.DataFrame) -> dict:
    """Mức độ quan trọng: sai số tăng bao nhiêu khi xáo trộn từng đặc trưng (tổng bằng 1)."""
    result = permutation_importance(
        model, sample[FEATURES], sample["daily_sales"], n_repeats=3, random_state=42,
        scoring="neg_mean_squared_error",
    )
    values = np.maximum(result.importances_mean, 0)
    values = values / (values.sum() or 1)
    return {k: round(float(v), 4) for k, v in sorted(zip(FEATURES, values), key=lambda t: -t[1])}


@one_thread()
def train_and_evaluate(db: Session, verbose: bool = True) -> ModelRun:
    log = print if verbose else (lambda *a: None)
    # Ngày hôm nay chưa bán xong nên không đưa vào huấn luyện
    sales = load_sales(db, end=date.today() - timedelta(days=1))
    if sales.empty or (sales["order_date"].max() - sales["order_date"].min()).days < MIN_DAYS:
        raise AppError(f"Cần tối thiểu {MIN_DAYS} ngày lịch sử bán để huấn luyện mô hình")
    variants = load_variants(db)
    df = extract_features(build_calendar(sales, variants)).sort_values(["order_date", "variant_id"], ignore_index=True)
    folds = make_folds(df)

    table, results = [], {}
    log(f"Đánh giá {folds[0][0]} -> {folds[-1][1]}, học lại sau mỗi đoạn")
    log(f"{'':<36}{'--- từng ngày ---':^27}{'--- tổng 7 ngày ---':^27}")
    log(f"{'Mô hình':<36}" + f"{'MAE':>9}{'RMSE':>9}{'R2':>9}" * 2)
    for name, model in {**candidates(), **baselines()}.items():
        result = results[name] = walk_forward(model, df, sales, variants, folds)
        weekly = scores(result["weekly"]["actual"], result["weekly"]["forecast"])
        table.append({"model": name, **result["daily"], **{f"weekly_{k}": v for k, v in weekly.items()}})
        log(f"{name:<36}" + "".join(f"{v:>9.3f}" for v in (*result["daily"].values(), *weekly.values())))

    # Chọn theo sai số tổng 7 ngày vì đây chính là con số dùng để đề xuất nhập hàng
    best_row = min((r for r in table if r["model"] in candidates()), key=lambda r: r["weekly_rmse"])
    best_name = best_row["model"]
    log(f"Mô hình được chọn: {best_name}")

    best = results[best_name]
    test = best["test"]
    peak = test["discount_rate"] >= 0.1
    periods = {
        label: {"rows": int(mask.sum()), "model": scores(test["daily_sales"][mask], test["predicted"][mask]),
                "ma7": scores(test["daily_sales"][mask], test["rolling_mean_7d"][mask])}
        for label, mask in (("peak", peak), ("normal", ~peak)) if mask.sum() > 1
    }
    # Mô hình đưa vào sử dụng được học lại trên toàn bộ dữ liệu để không bỏ phí mùa gần nhất
    final = single_thread(candidates()[best_name].fit(df[FEATURES], df["daily_sales"]))

    run = ModelRun(
        trained_at=datetime.now(), model_name=best_name,
        mae=best_row["mae"], rmse=best_row["rmse"], r2=best_row["r2"], horizon_mae=best_row["weekly_mae"],
        details={
            "candidates": table, "periods": periods, "folds": best["folds"],
            "backtest": summarize_weekly(best["weekly"].assign(ma7=results["MA7"]["weekly"]["forecast"])), "importance": importance(final, test),
            "total_rows": len(df), "test_rows": len(test),
            "data_from": str(df["order_date"].min().date()),
            "test_from": str(folds[0][0]), "test_to": str(folds[-1][1]),
        },
    )
    db.add(run)
    db.flush()

    os.makedirs(os.path.dirname(settings.MODEL_PATH), exist_ok=True)
    temporary = settings.MODEL_PATH + ".tmp"
    joblib.dump(
        {"model": final, "promo_profile": promo_profile(df), "max_discount": float(sales["discount_rate"].max()),
         "run_id": run.id},
        temporary, compress=3,
    )
    db.commit()
    os.replace(temporary, settings.MODEL_PATH)  # thay thế một lần, API không bao giờ đọc tệp dở dang
    log(f"Đã lưu mô hình: {settings.MODEL_PATH}")
    return run


if __name__ == "__main__":
    from ..core.database import SessionLocal

    with SessionLocal() as session:
        train_and_evaluate(session)
