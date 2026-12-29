import pandas as pd
import streamlit as st

from api_client import PRIORITY, get, money, short_money, start_page, submit

start_page("🧠 Đề xuất nhập hàng")
SUPPLIER = "Nhà phân phối chính hãng"

horizon = st.slider("Dự báo cho bao nhiêu ngày tới?", 1, 30, 7)
df = pd.DataFrame(get("/replenishment/suggestions", horizon_days=horizon))
if df.empty:
    st.info("Chưa có SKU nào trong danh mục.")
    st.stop()


def order_editor(rows: pd.DataFrame, key: str):
    """Bảng cho phép sửa số lượng rồi tạo đơn đặt hàng."""
    edited = st.data_editor(
        rows[["sku", "quantity"]], key=key, hide_index=True, disabled=["sku"],
        column_config={
            "sku": "SKU", "quantity": st.column_config.NumberColumn("Số lượng đặt", min_value=0, max_value=10000, step=1),
        },
    )
    supplier = st.text_input("Nhà cung cấp", SUPPLIER, key=f"{key}_supplier")
    if st.button("Tạo đơn đặt hàng", type="primary", key=f"{key}_create"):
        ids = dict(zip(rows["sku"], rows["variant_id"]))
        items = [
            {"variant_id": int(ids[r.sku]), "quantity": int(r.quantity)}
            for r in edited.itertuples() if pd.notna(r.quantity) and r.quantity > 0
        ]
        if not items:
            st.error("Chưa có SKU nào có số lượng lớn hơn 0.")
        else:
            created = submit("POST", "/replenishment/create-po", json={"items": items, "supplier": supplier})
            if created:
                st.session_state.pop("ga_result", None)  # tránh tạo trùng đơn từ kết quả cũ
                st.session_state["flash"] = f"Đã tạo đơn đặt hàng số {created['po_id']}. Vào trang Đơn hàng để duyệt."
                st.rerun()


tab_suggest, tab_optimize, tab_what_if = st.tabs(["Đề xuất", "Tối ưu theo ngân sách", "Thử khuyến mãi"])

with tab_suggest:
    colors = {"CRITICAL": "background-color: #b3261e; color: white", "WARNING": "background-color: #ffd166; color: black"}
    order = {"CRITICAL": 0, "WARNING": 1, "NORMAL": 2}
    table = df.assign(rank=df["priority"].map(order)).sort_values(["rank", "suggested_order_qty"], ascending=[True, False])
    names = {
        "priority": "Mức ưu tiên", "sku": "SKU", "suggested_order_qty": "Nên nhập", "current_stock": "Tồn kho", "on_order": "Đang về",
        "predicted_demand": f"Dự báo bán {horizon} ngày", "safety_stock": "Tồn kho an toàn",
        "reorder_point": "Điểm đặt hàng lại",
    }
    view = table[list(names)].rename(columns=names)
    st.dataframe(
        view.style.map(lambda p: colors.get(p, ""), subset=["Mức ưu tiên"])
        .format(lambda p: PRIORITY[p], subset=["Mức ưu tiên"])
        .format("{:.1f}", subset=[names[c] for c in ("predicted_demand", "safety_stock", "reorder_point")]),
        hide_index=True, width="stretch",
    )
    st.caption("Nên nhập = (dự báo bán + tồn kho an toàn, tối thiểu bằng điểm đặt hàng lại) − tồn kho − hàng đang về, làm tròn theo lô.")
    needed = table[table["suggested_order_qty"] > 0].rename(columns={"suggested_order_qty": "quantity"})
    if needed.empty:
        st.success("Kho đang đủ hàng, chưa cần nhập thêm SKU nào.")
    else:
        st.subheader("Tạo đơn từ đề xuất")
        order_editor(needed, f"suggest_{horizon}_{hash(tuple(needed['quantity']))}")

with tab_optimize:
    st.write("Khi tiền hoặc chỗ chứa không đủ để nhập hết, giải thuật di truyền sẽ tìm cách chia đơn nhập có lợi nhất.")
    total = int((df["current_stock"] + df["on_order"]).sum())
    with st.form("optimize"):
        left, middle, right = st.columns(3)
        budget = left.number_input("Ngân sách (triệu đồng)", min_value=1, value=1500, step=50)
        capacity = middle.number_input("Sức chứa kho (máy)", min_value=1, value=max(2500, total + 200), step=50)
        rate = right.number_input("Chi phí lưu kho (%/năm)", min_value=0, max_value=500, value=20)
        run_it = st.form_submit_button("Tối ưu đơn nhập", type="primary")
    if run_it:
        st.session_state.pop("ga_result", None)
        result = submit("POST", "/replenishment/optimize", json={
            "budget": budget * 1_000_000, "capacity": capacity, "horizon_days": horizon, "holding_rate": rate / 100,
        })
        if result:
            st.session_state["ga_result"] = result
    if result := st.session_state.get("ga_result"):
        left, middle, right = st.columns(3)
        left.metric("Tiền nhập hàng", short_money(result["total_cost"]))
        middle.metric("Còn thiếu dự kiến", f"{result['expected_shortage']:.1f} máy")
        saved = result["fitness"] - result["params"]["greedy_fitness"]
        right.metric("Lợi hơn nhập theo ưu tiên", short_money(max(saved, 0)))
        st.caption(
            f"Lần chạy số {result['id']}: dự báo {result['horizon_days']} ngày, ngân sách {money(result['budget'])}, "
            f"sức chứa {result['capacity']} máy, {result['generations']} thế hệ. "
            f"Nhập đủ theo đề xuất cần {money(result['params']['full_order_cost'])}."
        )
        if result["items"]:
            order_editor(pd.DataFrame(result["items"]), f"ga_{result['id']}")
        else:
            st.info("Không cần nhập, hoặc ngân sách và chỗ chứa không đủ cho lô nào.")
    with st.expander("Các lần tối ưu gần đây"):
        runs = get("/replenishment/optimization-runs")
        if runs:
            st.dataframe(
                pd.DataFrame([{
                    "Lần": r["id"], "Thời điểm": r["created_at"][:16].replace("T", " "), "Ngân sách": money(r["budget"]),
                    "Sức chứa": r["capacity"], "Tiền nhập": money(r["total_cost"]), "Còn thiếu": r["expected_shortage"],
                    "Phương án": ", ".join(f"{i['sku']} × {i['quantity']}" for i in r["items"]),
                } for r in runs]),
                hide_index=True, width="stretch",
            )
        else:
            st.write("Chưa có lần chạy nào.")

with tab_what_if:
    with st.form("what_if"):
        sku = st.selectbox("SKU", df.sort_values("predicted_demand", ascending=False)["sku"])
        discount = st.slider("Mức giảm giá giả định (%)", 0, 50, 10)
        simulate = st.form_submit_button("Chạy mô phỏng", type="primary")
    if simulate:
        variant_id = int(df.loc[df["sku"] == sku, "variant_id"].iloc[0])
        result = submit("POST", "/replenishment/what-if", json={
            "variant_id": variant_id, "discount": discount / 100, "horizon_days": horizon,
        })
        if result:
            left, middle, right = st.columns(3)
            left.metric("Bán bình thường", f"{result['baseline_demand']:.1f} máy")
            middle.metric(f"Khi giảm giá {discount}%", f"{result['simulated_demand']:.1f} máy")
            right.metric("Nên chuẩn bị thêm", f"{result['extra_quantity']} máy")
            st.caption(f"Tính cho {horizon} ngày tới. Bán bình thường là theo mức giảm giá thông thường của thời điểm này trong năm.")
            if not result["reliable"]:
                st.warning(
                    f"Cửa hàng chưa từng giảm quá {result['max_known_discount']:.0%}, "
                    "nên kết quả ở mức này chỉ để tham khảo."
                )
