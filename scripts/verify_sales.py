"""Xem nhanh doanh số theo tháng và theo mùa để kiểm tra dữ liệu mô phỏng."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend.app.core.database import SessionLocal
from backend.app.ml.features import is_holiday_or_campaign, load_sales


def period(day):
    if day.month == 11 and (day.day >= 20 or day.day == 11):
        return "11/11 và Black Friday"
    if day.month in (8, 9):
        return "Tựu trường (8-9)"
    return "Ba tuần trước Tết" if is_holiday_or_campaign(day) else "Ngày thường"


def verify():
    with SessionLocal() as db:
        daily = load_sales(db).groupby("order_date")["daily_sales"].sum()
    print("--- DOANH SỐ THEO THÁNG ---")
    print(daily.groupby(daily.index.strftime("%Y-%m")).sum().astype(int).to_string())
    print("\n--- SỐ MÁY BÁN TRUNG BÌNH MỖI NGÀY ---")
    print(daily.groupby(daily.index.map(period)).mean().round(1).sort_values(ascending=False).to_string())


if __name__ == "__main__":
    verify()
