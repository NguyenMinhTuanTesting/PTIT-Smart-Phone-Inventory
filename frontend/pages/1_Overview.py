import pandas as pd
import streamlit as st

from api_client import get, short_money, start_page

start_page("📊 Tổng quan")
data = get("/reports/overview")

left, middle, right = st.columns(3)
left.metric("Tổng số SKU", data["total_skus"])
middle.metric("Tổng giá trị tồn kho", short_money(data["inventory_value"]))
right.metric("Đã bán trong tháng này", f"{data['sold_this_month']} máy")

st.subheader("Số máy bán mỗi ngày (30 ngày gần nhất)")
st.line_chart(
    pd.DataFrame(data["daily_sales"]).assign(day=lambda d: pd.to_datetime(d["day"])),
    x="day", y="quantity", x_label="Ngày", y_label="Số máy",
)

st.subheader("Tồn kho theo hãng")
if data["stock_by_brand"]:
    st.bar_chart(pd.DataFrame(data["stock_by_brand"]), x="brand", y="stock", x_label="Hãng", y_label="Số máy")
else:
    st.info("Kho đang trống.")
