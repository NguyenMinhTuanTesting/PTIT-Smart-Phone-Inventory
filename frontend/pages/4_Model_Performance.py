import pandas as pd
import streamlit as st

from api_client import get, start_page, submit

start_page("📈 Hiệu năng mô hình")
if st.button("Huấn luyện lại"):
    submit("POST", "/ml/train", success="Đã bắt đầu huấn luyện, thường mất 1–2 phút, lâu hơn nếu máy đang bận.")

data = get("/ml/metrics")
if data["training"]:
    st.info("Mô hình đang được huấn luyện. Số liệu bên dưới là của lần trước.")
    st.button("Kiểm tra lại")  # bấm là trang tự đọc lại trạng thái; F5 sẽ mất phiên đăng nhập
if data["last_error"]:
    st.error(f"Lần huấn luyện gần nhất thất bại: {data['last_error']}")
info = data["details"]
weekly = info["backtest"]

st.write(f"Mô hình đang dùng: **{data['model_name']}**, huấn luyện lúc {data['trained_at'][:16].replace('T', ' ')}.")
st.subheader("Dự báo tổng số máy bán trong 7 ngày")
st.caption(
    f"Kiểm tra trên {info['test_from']} đến {info['test_to']}. Mô hình chỉ được học dữ liệu trước mỗi giai đoạn "
    "và không biết trước mức giảm giá, đúng như khi chạy thật. So với cách lấy trung bình 7 ngày trước (MA7)."
)
for column, key, label in zip(st.columns(3), ("mae", "rmse", "r2"), ("Sai số trung bình (MAE)", "RMSE", "R²")):
    column.metric(
        label, f"{weekly['model'][key]:.3f}", f"{weekly['model'][key] - weekly['ma7'][key]:+.3f} so với MA7",
        delta_color="normal" if key == "r2" else "inverse",
    )

st.subheader("Dự báo và thực tế theo tuần (toàn cửa hàng)")
weeks = pd.DataFrame(weekly["weeks"]).assign(week=lambda d: pd.to_datetime(d["week"])).set_index("week")
st.line_chart(
    weeks[["actual", "forecast", "ma7"]].rename(columns={"actual": "Thực tế", "forecast": "Dự báo", "ma7": "MA7"}),
    x_label="Tuần", y_label="Số máy", color=["#e07a5f", "#3a86c8", "#8a8f98"],
)

st.subheader("So sánh các mô hình")
st.caption("Cột 7 ngày đo đúng điều kiện chạy thật. Cột theo ngày biết trước mức giảm giá của ngày đó nên lạc quan hơn.")
st.dataframe(
    # Chỉ định thứ tự cột vì MySQL không giữ thứ tự khóa trong JSON
    pd.DataFrame(info["candidates"])[["model", "weekly_mae", "weekly_rmse", "weekly_r2", "mae", "rmse", "r2"]].rename(columns={
        "model": "Mô hình", "mae": "MAE ngày", "rmse": "RMSE ngày", "r2": "R² ngày",
        "weekly_mae": "MAE 7 ngày", "weekly_rmse": "RMSE 7 ngày", "weekly_r2": "R² 7 ngày",
    }),
    hide_index=True, width="stretch",
)
left, right = st.columns(2)
with left:
    st.subheader("Cao điểm và ngày thường")
    labels = {"peak": "Cao điểm (giảm giá từ 10%)", "normal": "Ngày thường"}
    st.dataframe(pd.DataFrame([{
        "Giai đoạn": labels[k], "Số dòng": v["rows"], "RMSE mô hình": v["model"]["rmse"], "RMSE MA7": v["ma7"]["rmse"],
    } for k, v in info["periods"].items()]), hide_index=True, width="stretch")
    st.subheader("Độ ổn định theo giai đoạn")
    st.dataframe(pd.DataFrame(info["folds"])[["from", "to", "train_rows", "mae", "rmse", "r2"]].rename(columns={
        "from": "Từ", "to": "Đến", "train_rows": "Dòng huấn luyện", "mae": "MAE", "rmse": "RMSE", "r2": "R²",
    }), hide_index=True, width="stretch")
with right:
    st.subheader("Đặc trưng quan trọng nhất")
    st.bar_chart(
        pd.DataFrame(info["importance"].items(), columns=["feature", "value"]),
        x="feature", y="value", horizontal=True, sort="-value", x_label="", y_label="",
    )

st.subheader("Theo dõi dự báo khi chạy thật")
live = get("/ml/accuracy")
if live["rows"]:
    st.write(f"Sai số thực tế: **{live['live_mae']:.2f}** máy mỗi SKU (lúc kiểm tra: {live['expected_mae']:.2f}).")
    if live["drift"]:
        st.warning("Sai số thực tế đang cao hơn hẳn lúc kiểm tra, nên huấn luyện lại mô hình.")
    st.dataframe(pd.DataFrame(live["rows"]).rename(columns={
        "forecast_date": "Ngày dự báo", "sku": "SKU", "expected": "Dự báo 7 ngày", "actual": "Thực tế",
    }), hide_index=True, width="stretch")
else:
    st.info("Chưa có kỳ dự báo nào kết thúc. Bộ lập lịch ghi dự báo mỗi ngày và so sánh sau 7 ngày.")
