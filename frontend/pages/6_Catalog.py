from datetime import date

import pandas as pd
import streamlit as st

from api_client import MAX_PRICE, get, money, start_page, submit

start_page("🗂️ Danh mục")
NEW = "➕ Thêm mới"
brands = {b["name"]: b for b in get("/catalog/brands")}
brand_names = {b["id"]: name for name, b in brands.items()}
products = get("/products/", limit=1000)


def save_or_delete(key: str, path: str, new_path: str, obj: dict | None, payload: dict, label: str):
    """Hai nút Lưu / Xóa dùng chung cho ba loại danh mục, đặt trong form."""
    left, right = st.columns(2)
    if left.form_submit_button("Lưu", type="primary", key=f"{key}_save"):
        if obj:
            submit("PUT", f"{path}/{obj['id']}", success=f"Đã cập nhật {label}.", json=payload)
        else:
            submit("POST", new_path, success=f"Đã thêm {label}.", json=payload)
    if obj and right.form_submit_button("Xóa", key=f"{key}_delete"):
        submit("DELETE", f"{path}/{obj['id']}", success=f"Đã xóa {label}.")


tab_sku, tab_product, tab_brand = st.tabs(["SKU", "Sản phẩm", "Hãng"])

with tab_sku:
    rows = [{**v, "product": f"{p['name']} (mã {p['id']})"} for p in products for v in p["variants"]]
    if rows:
        st.dataframe(
            pd.DataFrame(rows).assign(base_price=lambda d: d["base_price"].map(money))[
                ["sku", "product", "ram", "rom", "color", "base_price", "lot_size"]
            ].rename(columns={
                "sku": "SKU", "product": "Sản phẩm", "ram": "RAM", "rom": "ROM", "color": "Màu",
                "base_price": "Giá niêm yết", "lot_size": "Lô giao",
            }),
            hide_index=True, width="stretch",
        )
    if not products:
        st.info("Hãy thêm sản phẩm trước khi thêm SKU.")
    else:
        by_sku = {r["sku"]: r for r in rows}
        chosen = by_sku.get(st.selectbox("Chọn SKU để sửa", [NEW, *by_sku]))
        value = chosen or {}
        key = f"sku_{value.get('id', 'new')}"
        with st.form(key):
            by_name = {f"{p['name']} (mã {p['id']})": p["id"] for p in products}
            product = st.selectbox("Sản phẩm", list(by_name), index=list(by_name).index(value["product"]) if chosen else 0, disabled=bool(chosen))
            a, b, c, d = st.columns(4)
            payload = {
                "sku": a.text_input("Mã SKU", value.get("sku", "")), "ram": b.text_input("RAM", value.get("ram", "")),
                "rom": c.text_input("ROM", value.get("rom", "")), "color": d.text_input("Màu", value.get("color", "")),
            }
            a, b, c, d = st.columns(4)
            payload["base_price"] = a.number_input("Giá niêm yết (đ)", min_value=1, max_value=MAX_PRICE, step=100_000, value=min(MAX_PRICE, max(1, int(value.get("base_price", 10_000_000)))))
            payload["lot_size"] = b.number_input("Lô giao (máy)", min_value=1, max_value=1000, value=value.get("lot_size", 1))
            payload["lead_time_days"] = c.number_input("Số ngày chờ hàng", min_value=1, max_value=90, value=value.get("lead_time_days"), placeholder="Mặc định")
            payload["service_z"] = d.number_input("Hệ số an toàn Z", min_value=0.0, max_value=4.0, value=value.get("service_z"), placeholder="Mặc định")
            if not chosen:
                payload["product_id"] = by_name[product]
            save_or_delete(key, "/catalog/variants", "/catalog/variants", chosen, payload, "SKU")

with tab_product:
    if products:
        st.dataframe(
            pd.DataFrame([{
                "Sản phẩm": p["name"], "Hãng": brand_names[p["brand_id"]], "Ngày ra mắt": p["release_date"], "Số SKU": len(p["variants"]),
            } for p in products]),
            hide_index=True, width="stretch",
        )
    if not brands:
        st.info("Hãy thêm hãng trước khi thêm sản phẩm.")
    else:
        labels = {f"{p['name']} (mã {p['id']})": p for p in products}
        chosen = labels.get(st.selectbox("Chọn sản phẩm để sửa", [NEW, *labels]))
        key = f"product_{chosen['id'] if chosen else 'new'}"
        with st.form(key):
            name = st.text_input("Tên sản phẩm", chosen["name"] if chosen else "")
            brand = st.selectbox("Hãng", list(brands), index=list(brands).index(brand_names[chosen["brand_id"]]) if chosen else 0)
            released = st.date_input("Ngày ra mắt", date.fromisoformat(chosen["release_date"]) if chosen else date.today(), format="DD/MM/YYYY", min_value=date(2000, 1, 1))
            save_or_delete(key, "/products", "/products/", chosen, {
                "name": name, "brand_id": brands[brand]["id"], "release_date": released.isoformat(),
            }, "sản phẩm")

with tab_brand:
    chosen = brands.get(st.selectbox("Chọn hãng để sửa", [NEW, *brands]))
    key = f"brand_{chosen['id'] if chosen else 'new'}"
    with st.form(key):
        name = st.text_input("Tên hãng", chosen["name"] if chosen else "")
        save_or_delete(key, "/catalog/brands", "/catalog/brands", chosen, {"name": name}, "hãng")
