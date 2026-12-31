import pandas as pd
import streamlit as st

from api_client import MAX_PRICE, STATUS, blanks, get, money, parse_imeis, start_page, submit, variants

user = start_page("📦 Nhập / xuất kho")
role = user["role"]
can_receive, can_sell = role in ("MANAGER", "WAREHOUSE"), role in ("MANAGER", "SALES")
skus = variants()
stock = get("/inventory/stock")
in_stock = {s["sku"]: s["in_stock_quantity"] for s in stock}


def stock_tab():
    if not stock:
        st.info("Chưa có SKU nào. Quản lý thêm hãng, sản phẩm và SKU ở trang Danh mục.")
        return
    st.dataframe(
        pd.DataFrame(stock)[["sku", "product_name", "in_stock_quantity", "on_order_quantity"]].rename(columns={
            "sku": "SKU", "product_name": "Sản phẩm", "in_stock_quantity": "Trong kho", "on_order_quantity": "Đang về",
        }),
        hide_index=True, width="stretch",
    )


def inbound_tab():
    st.caption("Dùng khi nhập hàng không qua đơn đặt hàng. Hàng về theo đơn thì nhận ở trang Đơn hàng.")
    # SKU nằm ngoài form để giá gợi ý đổi theo ngay khi chọn SKU khác
    sku = st.selectbox("SKU", list(skus), key="in_sku")
    with st.form("inbound"):
        supplier = st.text_input("Nhà cung cấp", "Nhà phân phối chính hãng")
        price = st.number_input(
            "Giá nhập một máy (đ)", min_value=1, max_value=MAX_PRICE, step=100_000, value=max(1, round(skus[sku]["base_price"] * 0.7)),
            key=f"in_price_{sku}",
        )
        text = st.text_area("Danh sách IMEI, mỗi IMEI gồm 15 chữ số, cách nhau bằng dấu phẩy hoặc xuống dòng", height=180)
        if st.form_submit_button("Nhập kho", type="primary"):
            imeis = parse_imeis(text)
            if not imeis:
                st.error("Hãy nhập ít nhất một IMEI.")
            else:
                submit(
                    "POST", "/inventory/inbound", success=f"Đã nhập {len(imeis)} máy {sku}.",
                    json={"variant_id": skus[sku]["id"], "supplier": supplier, "price": price, "imeis": imeis},
                )


def outbound_tab():
    sku = st.selectbox("SKU", list(skus), key="out_sku")
    left, middle = st.columns(2)
    left.metric("Còn trong kho", f"{in_stock[sku]} máy")
    middle.metric("Giá niêm yết", money(skus[sku]["base_price"]))
    if in_stock[sku] == 0:
        st.warning("SKU này đã hết hàng.")
        return
    customer = st.text_input("Khách hàng", "Khách vãng lai")
    quantity = st.number_input("Số lượng", min_value=1, max_value=in_stock[sku], value=1, key=f"out_qty_{sku}")
    discount = st.slider("Chiết khấu (%)", 0, 50, 0)
    st.write(f"Thành tiền: **{money(skus[sku]['base_price'] * quantity * (1 - discount / 100))}**")
    if st.button("Xuất bán", type="primary"):
        submit(
            "POST", "/inventory/outbound",
            success="Đã xuất bán. Mã đơn {order_id}, IMEI: {imeis}",
            json={
                "variant_id": skus[sku]["id"], "customer_info": customer,
                "quantity": quantity, "discount": discount / 100,
            },
        )


def lookup_tab():
    left, middle = st.columns(2)
    imei = left.text_input("Tìm theo IMEI (có thể nhập vài số đầu)")
    status = middle.selectbox("Trạng thái", ["", "IN_STOCK", "SOLD", "DEFECTIVE"], format_func=lambda s: STATUS.get(s, "Tất cả"))
    items = get("/inventory/items", imei=imei.strip() or None, status=status or None, limit=200)
    if not items:
        st.info("Không tìm thấy máy nào.")
        return
    st.dataframe(
        pd.DataFrame(blanks(items, "sales_order_id", "purchase_order_id", "defect_note")).assign(status=lambda d: d["status"].map(STATUS)).rename(columns={
            "imei": "IMEI", "sku": "SKU", "product_name": "Sản phẩm", "status": "Trạng thái",
            "sales_order_id": "Đơn bán", "purchase_order_id": "Phiếu nhập", "defect_note": "Ghi chú lỗi",
        }),
        hide_index=True, width="stretch",
    )
    st.caption("Hiển thị tối đa 200 máy mới nhất.")
    if can_receive:
        with st.form("defective", clear_on_submit=False):
            st.write("**Báo máy lỗi** (máy sẽ không còn bán được)")
            bad = st.text_input("IMEI máy lỗi")
            note = st.text_input("Mô tả lỗi")
            if st.form_submit_button("Chuyển sang máy lỗi"):
                if not bad.strip().isdigit() or not note.strip():
                    st.error("Hãy nhập đủ IMEI (chỉ gồm chữ số) và mô tả lỗi.")
                else:
                    submit(
                        "POST", f"/inventory/items/{bad.strip()}/defective",
                        success="Đã chuyển máy sang trạng thái lỗi.", json={"note": note},
                    )


sections = [("Tồn kho", stock_tab)]
if skus and can_sell:
    sections.append(("Xuất bán", outbound_tab))
if skus and can_receive:
    sections.append(("Nhập kho", inbound_tab))
sections.append(("Tra cứu IMEI", lookup_tab))
for tab, (_, draw) in zip(st.tabs([name for name, _ in sections]), sections):
    with tab:
        draw()
