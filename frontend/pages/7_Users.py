import pandas as pd
import streamlit as st

from api_client import ROLES, get, start_page, submit

start_page("👤 Tài khoản")
users = get("/auth/users")
st.dataframe(
    pd.DataFrame([{
        "Tên đăng nhập": u["username"], "Họ tên": u["full_name"], "Vai trò": ROLES[u["role"]],
        "Trạng thái": "Đang dùng" if u["is_active"] else "Đã khóa",
    } for u in users]),
    hide_index=True, width="stretch",
)

add, edit = st.tabs(["Thêm tài khoản", "Sửa tài khoản"])
with add, st.form("add_user"):
    username = st.text_input("Tên đăng nhập")
    full_name = st.text_input("Họ tên")
    role = st.selectbox("Vai trò", list(ROLES), format_func=ROLES.get, index=1)
    password = st.text_input("Mật khẩu (tối thiểu 8 ký tự)", type="password")
    if st.form_submit_button("Thêm", type="primary"):
        submit("POST", "/auth/users", success="Đã thêm tài khoản {username}.", json={
            "username": username, "full_name": full_name, "role": role, "password": password,
        })

with edit:
    user = {u["username"]: u for u in users}[st.selectbox("Tài khoản", [u["username"] for u in users])]
    with st.form(f"edit_{user['id']}"):
        full_name = st.text_input("Họ tên", user["full_name"])
        role = st.selectbox("Vai trò", list(ROLES), format_func=ROLES.get, index=list(ROLES).index(user["role"]))
        active = st.checkbox("Cho phép đăng nhập", user["is_active"])
        password = st.text_input("Mật khẩu mới (để trống nếu không đổi)", type="password")
        if st.form_submit_button("Lưu", type="primary"):
            submit("PATCH", f"/auth/users/{user['id']}", success="Đã cập nhật tài khoản {username}.", json={
                "full_name": full_name, "role": role, "is_active": active, "password": password or None,
            })
