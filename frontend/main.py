import streamlit as st

from api_client import ROLES, ApiError, call

st.set_page_config(page_title="Quản lý kho điện thoại", page_icon="📱", layout="wide")


def login_page():
    st.title("📱 Quản lý kho điện thoại")
    if notice := st.session_state.pop("notice", None):
        st.info(notice)
    with st.form("login"):
        username = st.text_input("Tên đăng nhập")
        password = st.text_input("Mật khẩu", type="password")
        if st.form_submit_button("Đăng nhập", type="primary"):
            try:
                token = call("POST", "/auth/login", data={"username": username, "password": password})
                st.session_state["token"] = token["access_token"]
                st.session_state["user"] = call("GET", "/auth/me")
            except ApiError as exc:
                st.session_state.pop("token", None)
                st.error("Hãy nhập tên đăng nhập và mật khẩu" if not (username and password) else str(exc))
            else:
                st.rerun()


user = st.session_state.get("user")
if user is None:
    st.navigation([st.Page(login_page, title="Đăng nhập")], position="hidden").run()
else:
    manager = user["role"] == "MANAGER"
    pages = []
    if manager:
        pages.append(st.Page("pages/1_Overview.py", title="Tổng quan", icon="📊", default=True))
    pages.append(st.Page("pages/2_Inventory.py", title="Nhập / xuất kho", icon="📦", default=not manager))
    pages.append(st.Page("pages/5_Orders.py", title="Đơn hàng", icon="🧾"))
    if manager:
        pages += [
            st.Page("pages/3_Replenishment.py", title="Đề xuất nhập hàng", icon="🧠"),
            st.Page("pages/4_Model_Performance.py", title="Hiệu năng mô hình", icon="📈"),
            st.Page("pages/6_Catalog.py", title="Danh mục", icon="🗂️"),
            st.Page("pages/7_Users.py", title="Tài khoản", icon="👤"),
        ]
    page = st.navigation(pages)
    with st.sidebar:
        st.write(f"**{user['full_name']}**")
        st.caption(ROLES[user["role"]])
        if st.button("Đăng xuất"):
            st.session_state.clear()
            st.rerun()
    page.run()
