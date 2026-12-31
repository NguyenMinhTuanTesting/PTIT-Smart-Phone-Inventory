"""Đọc lịch sử bán và dựng đặc trưng cho mô hình dự báo.

Điểm quan trọng: chuỗi doanh số được dựng theo LỊCH. Ngày không bán được máy nào nhận
giá trị 0 thay vì bị bỏ qua, nhờ đó SKU đã ngừng bán có trung bình trượt bằng 0.
"""
from datetime import date, timedelta

import numpy as np
import pandas as pd
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..models import Product, ProductVariant, SalesDetail, SalesOrder

FEATURES = [
    "variant_id", "base_price", "days_since_release", "expected_decay", "discount_rate",
    "is_holiday_or_campaign", "rolling_mean_7d", "rolling_mean_14d", "day_of_week", "month",
]
WINDOW = 14
CLOSED_RUN = 3  # cả cửa hàng không bán gì từ 3 ngày liền: coi như nghỉ
HISTORY_DAYS = 90  # đọc đủ xa để vẫn gom được WINDOW ngày mở cửa sau một đợt nghỉ dài


def load_variants(db: Session) -> pd.DataFrame:
    rows = (
        db.query(ProductVariant.id, ProductVariant.base_price, Product.release_date)
        .join(Product, Product.id == ProductVariant.product_id).order_by(ProductVariant.id).all()
    )
    df = pd.DataFrame(rows, columns=["variant_id", "base_price", "release_date"])
    df["release_date"] = pd.to_datetime(df["release_date"])
    return df


def last_sales_day(db: Session, before: date) -> date | None:
    """Ngày gần nhất (trước `before`) mà cửa hàng có bán bất kỳ máy nào.

    Lấy theo cả cửa hàng để phân biệt "SKU không bán được" với "chưa có dữ liệu".
    """
    return db.query(func.max(SalesOrder.order_date)).filter(SalesOrder.order_date < before).scalar()


def load_sales(db: Session, start: date | None = None, end: date | None = None) -> pd.DataFrame:
    query = (
        db.query(
            SalesOrder.order_date, SalesDetail.variant_id,
            func.sum(SalesDetail.quantity), func.avg(SalesDetail.discount),
        )
        .join(SalesDetail, SalesDetail.order_id == SalesOrder.id)
        .group_by(SalesOrder.order_date, SalesDetail.variant_id)
    )
    if start:
        query = query.filter(SalesOrder.order_date >= start)
    if end:
        query = query.filter(SalesOrder.order_date <= end)
    df = pd.DataFrame(query.all(), columns=["order_date", "variant_id", "daily_sales", "discount_rate"])
    df["order_date"] = pd.to_datetime(df["order_date"])
    df["daily_sales"] = df["daily_sales"].astype(float)
    df["discount_rate"] = df["discount_rate"].astype(float).round(6)
    # Mỗi CSDL trả về một thứ tự khác nhau; sắp lại để huấn luyện ở đâu cũng ra cùng kết quả
    return df.sort_values(["order_date", "variant_id"], ignore_index=True)


def closed_days(sold_days, start: date, end: date) -> set[date]:
    """Những ngày cả cửa hàng không bán máy nào suốt từ CLOSED_RUN ngày liên tiếp trở lên.

    Đó là nghỉ bán hoặc chưa nhập số liệu, không phải khách không mua, nên không được tính là 0.
    """
    sold_days = set(sold_days)
    closed, run = set(), []
    for i in range((end - start).days + 1):
        day = start + timedelta(days=i)
        if day in sold_days:
            run = []
            continue
        run.append(day)
        if len(run) >= CLOSED_RUN:
            closed.update(run)
    return closed


# Mùng 1 Tết Âm lịch; ba tuần trước đó là mùa mua sắm cao điểm
TET = [date(2024, 2, 10), date(2025, 1, 29), date(2026, 2, 17), date(2027, 2, 6), date(2028, 1, 26), date(2029, 2, 13), date(2030, 2, 3)]


def is_holiday_or_campaign(day) -> int:
    tet = any(0 < (t - date(day.year, day.month, day.day)).days <= 21 for t in TET)
    sale = day.month == 11 and (day.day == 11 or day.day >= 20)
    back_to_school = day.month in (8, 9)
    return int(tet or sale or back_to_school)


def build_calendar(sales: pd.DataFrame, variants: pd.DataFrame, seed: int = 42) -> pd.DataFrame:
    """Mỗi SKU có đủ một dòng cho mỗi ngày kể từ khi ra mắt; ngày không bán nhận 0.

    Bỏ hẳn những ngày cửa hàng nghỉ (xem closed_days).
    """
    first, last = sales["order_date"].min(), sales["order_date"].max()
    closed = closed_days(sales["order_date"].dt.date, first.date(), last.date())
    days = pd.DatetimeIndex([d for d in pd.date_range(first, last) if d.date() not in closed])
    grid = variants.merge(pd.DataFrame({"order_date": days}), how="cross")
    grid = grid[grid["order_date"] >= grid["release_date"]]
    df = grid.merge(sales, on=["variant_id", "order_date"], how="left")
    df["daily_sales"] = df["daily_sales"].fillna(0.0)

    # Ngày không bán thì không biết mức chiết khấu. Nếu điền 0 mô hình sẽ học "vẹt" rằng
    # chiết khấu 0 nghĩa là không bán được. Vì vậy mượn chiết khấu của một SKU bất kỳ có bán
    # trong cùng ngày để phân phối của hai nhóm giống nhau.
    rng = np.random.default_rng(seed)
    donors = {d: g.to_numpy() for d, g in sales.groupby("order_date")["discount_rate"]}
    empty = df["discount_rate"].isna()
    df.loc[empty, "discount_rate"] = [
        rng.choice(donors[d]) if d in donors else 0.0 for d in df.loc[empty, "order_date"]
    ]
    return df.sort_values(["variant_id", "order_date"], ignore_index=True)


def add_calendar_features(df: pd.DataFrame) -> pd.DataFrame:
    """Đặc trưng chỉ phụ thuộc ngày và SKU, dùng chung cho huấn luyện lẫn suy luận."""
    df = df.copy()
    df["days_since_release"] = (df["order_date"] - df["release_date"]).dt.days
    df["expected_decay"] = np.exp(-0.002 * df["days_since_release"])
    df["is_holiday_or_campaign"] = [is_holiday_or_campaign(d) for d in df["order_date"]]
    df["day_of_week"] = df["order_date"].dt.dayofweek
    df["month"] = df["order_date"].dt.month
    return df


def extract_features(calendar: pd.DataFrame) -> pd.DataFrame:
    df = add_calendar_features(calendar)
    by_variant = df.groupby("variant_id")["daily_sales"]
    for window in (7, WINDOW):
        # shift(1): không dùng doanh số của chính ngày cần dự báo
        df[f"rolling_mean_{window}d"] = by_variant.transform(
            lambda s: s.shift(1).rolling(window, min_periods=1).mean()
        ).fillna(0.0)
    return df


def promo_profile(df: pd.DataFrame) -> dict:
    """Mức chiết khấu thông thường theo (tháng, có phải đợt cao điểm hay không)."""
    mean = df.groupby(["month", "is_holiday_or_campaign"])["discount_rate"].mean()
    return {(int(m), int(h)): float(v) for (m, h), v in mean.items()}


def history_matrix(sales: pd.DataFrame, variants: pd.DataFrame, end: date) -> np.ndarray:
    """Doanh số WINDOW ngày mở cửa gần nhất tính tới `end`, mỗi SKU một hàng.

    Những ngày trước khi SKU ra mắt hoặc trước khi có số liệu để NaN, tức là không tính vào trung bình.
    """
    recent = sales[sales["order_date"].between(pd.Timestamp(end - timedelta(days=HISTORY_DAYS)), pd.Timestamp(end))]
    if recent.empty:
        return np.full((len(variants), WINDOW), np.nan)
    first = recent["order_date"].min().date()
    closed = closed_days(recent["order_date"].dt.date, first, end)
    days = pd.DatetimeIndex([d for d in pd.date_range(first, end) if d.date() not in closed][-WINDOW:])
    table = (
        sales.pivot_table(index="variant_id", columns="order_date", values="daily_sales", aggfunc="sum")
        .reindex(index=variants["variant_id"], columns=days).fillna(0.0).to_numpy(copy=True)
    )
    table[variants["release_date"].to_numpy()[:, None] > days.to_numpy()[None, :]] = np.nan
    return np.column_stack([np.full((len(variants), WINDOW - len(days)), np.nan), table])
