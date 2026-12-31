from datetime import date, timedelta

import pandas as pd
import streamlit as st

from api_client import STATUS, blanks, get, money, parse_imeis, start_page, submit, variants

user = start_page("🧾 Đơn hàng")
manager = user["role"] == "MANAGER"


def purchase_tab():
    status = st.selectbox(
        "Trạng thái", ["", "PENDING", "APPROVED", "PARTIAL", "COMPLETED", "CANCELLED"],
        format_func=lambda s: STATUS.get(s, "Tất cả"),
    )
    orders = get("/purchase-orders", status=status or None, limit=200)
    if not orders:
        st.info("Chưa có đơn đặt hàng nào.")
        return
    st.dataframe(
        pd.DataFrame([{
            "Số đơn": o["id"], "Ngày": o["order_date"], "Nhà cung cấp": o["supplier"],
            "Trạng thái": STATUS[o["status"]], "Tổng tiền": money(o["total_amount"]),
            "Đã nhận": f"{sum(x['received_quantity'] for x in o['lines'])}/{sum(x['quantity'] for x in o['lines'])}",
        } for o in orders]),
        hide_index=True, width="stretch",
    )
    if len(orders) == 200:
        st.caption("Chỉ hiện 200 đơn mới nhất, chọn trạng thái để thu hẹp.")
    by_id = {o["id"]: o for o in orders}
    order = by_id[st.selectbox("Xem đơn số", list(by_id))]
    st.subheader(f"Đơn số {order['id']}: {STATUS[order['status']]}")
    st.dataframe(
        pd.DataFrame([{
            "SKU": x["sku"], "Đặt": x["quantity"], "Đã nhận": x["received_quantity"], "Đơn giá": money(x["price"]),
        } for x in order["lines"]]),
        hide_index=True, width="stretch",
    )
    path = f"/purchase-orders/{order['id']}"
    if manager and order["status"] == "PENDING" and st.button("Duyệt đơn", type="primary"):
        submit("POST", f"{path}/approve", success="Đã duyệt đơn số {id}.")
    if order["status"] in ("APPROVED", "PARTIAL"):
        waiting = {x["sku"]: x for x in order["lines"] if x["received_quantity"] < x["quantity"]}
        with st.form(f"receive_{order['id']}"):
            st.write("**Nhận hàng về kho**")
            sku = st.selectbox(
                "SKU", list(waiting),
                format_func=lambda s: f"{s} (còn chờ {waiting[s]['quantity'] - waiting[s]['received_quantity']} máy)",
            )
            text = st.text_area("Danh sách IMEI, mỗi IMEI gồm 15 chữ số, cách nhau bằng dấu phẩy hoặc xuống dòng")
            if st.form_submit_button("Nhận hàng", type="primary"):
                imeis = parse_imeis(text)
                if not imeis:
                    st.error("Hãy nhập ít nhất một IMEI.")
                else:
                    submit(
                        "POST", f"{path}/receive", success=f"Đã nhận {len(imeis)} máy {sku}.",
                        json={"variant_id": waiting[sku]["variant_id"], "imeis": imeis},
                    )
    if manager and order["status"] in ("PENDING", "APPROVED", "PARTIAL"):
        with st.popover("Hủy đơn"):
            st.write("Phần hàng chưa về sẽ không được nhận nữa. Không thể hoàn tác.")
            if st.button("Xác nhận hủy"):
                submit("POST", f"{path}/cancel", success="Đã hủy đơn số {id}.")


def create_tab():
    st.caption("Đặt hàng tùy ý, không phụ thuộc đề xuất của hệ thống. Đơn giá tạm tính theo tỉ lệ giá nhập trên giá niêm yết đã cấu hình (mặc định 70%).")
    skus = variants()
    chosen = st.multiselect("Các SKU cần đặt", list(skus), format_func=lambda s: f"{s} - {skus[s]['product_name']}")
    if not chosen:
        return
    with st.form("manual_po"):
        quantities = {
            sku: st.number_input(f"Số lượng {sku}", min_value=1, max_value=10000, value=10, key=f"po_{sku}") for sku in chosen
        }
        supplier = st.text_input("Nhà cung cấp", "Nhà phân phối chính hãng")
        if st.form_submit_button("Tạo đơn", type="primary"):
            submit("POST", "/replenishment/create-po", success="Đã tạo đơn số {po_id}, đang chờ duyệt.", json={
                "items": [{"variant_id": skus[s]["id"], "quantity": q} for s, q in quantities.items()], "supplier": supplier,
            })


def sales_tab():
    skus = variants()
    left, middle, right, page_col = st.columns(4)
    start = left.date_input("Từ ngày", date.today() - timedelta(days=30), format="DD/MM/YYYY")
    end = middle.date_input("Đến ngày", date.today(), format="DD/MM/YYYY")
    sku = right.selectbox("SKU", ["Tất cả", *skus])
    if start > end:
        st.error("Ngày bắt đầu phải trước hoặc bằng ngày kết thúc.")
        return
    page = page_col.number_input("Trang", min_value=1, value=1)
    data = get(
        "/sales-orders", date_from=start, date_to=end, skip=(page - 1) * 100, limit=100,
        variant_id=skus[sku]["id"] if sku in skus else None,
    )
    st.caption(f"Có {data['total']} đơn, mỗi trang 100 đơn.")
    if data["items"]:
        st.dataframe(
            pd.DataFrame(blanks(data["items"], "customer_info")).assign(
                price=lambda d: d["price"].map(money), total_amount=lambda d: d["total_amount"].map(money),
                discount=lambda d: d["discount"].map("{:.1%}".format),
            ).rename(columns={
                "order_id": "Mã đơn", "order_date": "Ngày", "customer_info": "Khách hàng", "sku": "SKU",
                "quantity": "Số lượng", "price": "Đơn giá", "discount": "Chiết khấu", "total_amount": "Thành tiền",
            }),
            hide_index=True, width="stretch",
        )


sections = []
if user["role"] in ("MANAGER", "WAREHOUSE"):
    sections.append(("Đơn đặt nhà cung cấp", purchase_tab))
if manager:
    sections.append(("Tạo đơn mới", create_tab))
if user["role"] in ("MANAGER", "SALES"):
    sections.append(("Lịch sử bán hàng", sales_tab))
for tab, (_, draw) in zip(st.tabs([name for name, _ in sections]), sections):
    with tab:
        draw()
