import os
import threading
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import date, timedelta
from functools import lru_cache

import joblib
import numpy as np
import pandas as pd
from sqlalchemy.orm import Session
from threadpoolctl import ThreadpoolController

from ..core.config import settings
from ..core.errors import AppError
from .features import (
    FEATURES, HISTORY_DAYS, WINDOW, add_calendar_features, history_matrix, last_sales_day, load_sales, load_variants,
)

_cache: dict = {"key": None, "bundle": None}
_lock = threading.Lock()


@lru_cache
def _threads() -> ThreadpoolController:
    # Tạo ở lần dự báo đầu tiên, khi thư viện của mô hình đã được nạp
    return ThreadpoolController()


@contextmanager
def one_thread():
    """Dữ liệu nhỏ nên chia nhiều luồng không lợi, còn chậm hơn hẳn khi máy đang bận."""
    with _threads().limit(limits=1, user_api="openmp"):
        yield


def load_bundle() -> dict:
    """Nạp mô hình một lần rồi giữ trong bộ nhớ; tự nạp lại khi tệp thay đổi."""
    path = settings.MODEL_PATH
    try:
        key = (path, os.stat(path).st_mtime_ns)
    except FileNotFoundError:
        raise AppError("Chưa có mô hình dự báo. Vào trang Hiệu năng mô hình, bấm \"Huấn luyện lại\" (cần ít nhất 60 ngày lịch sử bán).", 503)
    with _lock:
        if _cache["key"] != key:
            bundle = joblib.load(path)
            if not isinstance(bundle, dict) or "promo_profile" not in bundle:
                raise AppError("Tệp mô hình thuộc phiên bản cũ. Vào trang Hiệu năng mô hình, bấm \"Huấn luyện lại\".", 503)
            _cache.update(bundle=bundle, key=key)
        return _cache["bundle"]


def usual_discount(profile: dict, month: int, flag: int) -> float:
    if (month, flag) in profile:
        return profile[(month, flag)]
    same_kind = [v for (_, f), v in profile.items() if f == flag]
    return float(np.mean(same_kind)) if same_kind else 0.0


def forecast(
    model, profile: dict, variants: pd.DataFrame, history: np.ndarray, start: date, horizon: int,
    discount: float | None = None,
) -> np.ndarray:
    """Dự báo từng ngày, trả về ma trận (số SKU, horizon).

    Dự báo cuốn chiếu: kết quả của ngày trước được đưa vào trung bình trượt của ngày sau.
    discount=None nghĩa là dùng mức chiết khấu thông thường của thời điểm đó trong năm.
    """
    if variants.empty:
        return np.zeros((0, horizon))
    history = history.copy()
    out = np.zeros((len(variants), horizon))
    for i in range(horizon):
        day = pd.Timestamp(start + timedelta(days=i))
        X = add_calendar_features(variants.assign(order_date=day))
        X["discount_rate"] = (
            usual_discount(profile, day.month, X["is_holiday_or_campaign"].iloc[0]) if discount is None else discount
        )
        known = ~np.isnan(history)
        for window in (7, WINDOW):
            total = np.nansum(history[:, -window:], axis=1)
            X[f"rolling_mean_{window}d"] = total / np.maximum(known[:, -window:].sum(axis=1), 1)
        with one_thread():
            predicted = np.maximum(model.predict(X[FEATURES]), 0.0)
        predicted[X["days_since_release"].to_numpy() < 0] = 0.0
        out[:, i] = predicted
        history = np.column_stack([history[:, 1:], predicted])
    return out


@dataclass
class ForecastContext:
    """Dữ liệu đầu vào đã đọc sẵn, dùng lại được cho nhiều kịch bản chiết khấu."""

    bundle: dict
    variants: pd.DataFrame
    history: np.ndarray
    today: date
    index: dict = field(init=False)

    def __post_init__(self):
        self.index = {int(v): i for i, v in enumerate(self.variants["variant_id"])}

    def demand(self, horizon: int, discount: float | None = None, variant_id: int | None = None) -> np.ndarray:
        rows = slice(None) if variant_id is None else [self.index[variant_id]]
        return forecast(
            self.bundle["model"], self.bundle["promo_profile"], self.variants.iloc[rows].reset_index(drop=True),
            self.history[rows], self.today, horizon, discount,
        ).sum(axis=1)


def load_context(db: Session, today: date | None = None) -> ForecastContext:
    today = today or date.today()
    bundle = load_bundle()
    variants = load_variants(db)
    end = last_sales_day(db, before=today) or today - timedelta(days=1)
    sales = load_sales(db, start=end - timedelta(days=HISTORY_DAYS), end=end)
    return ForecastContext(bundle, variants, history_matrix(sales, variants, end), today)
