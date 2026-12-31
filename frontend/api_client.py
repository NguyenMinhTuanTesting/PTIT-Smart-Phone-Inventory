"""Mọi trang giao diện chỉ nói chuyện với hệ thống qua tệp này, không truy cập thẳng CSDL."""
import os
import re

import requests
import streamlit as st
from dotenv import load_dotenv

load_dotenv()
API_URL = os.getenv("API_URL", "http://127.0.0.1:8000/api/v1").rstrip("/")

STATUS = {
    "PENDING": "Chờ duyệt", "APPROVED": "Đã duyệt, chờ hàng", "PARTIAL": "Nhận một phần",
    "COMPLETED": "Hoàn tất", "CANCELLED": "Đã hủy",
    "IN_STOCK": "Trong kho", "SOLD": "Đã bán", "DEFECTIVE": "Máy lỗi",
}
PRIORITY = {"CRITICAL": "Cần nhập ngay", "WARNING": "Sắp cần nhập", "NORMAL": "Chưa gấp"}
ROLES = {"MANAGER": "Quản lý", "WAREHOUSE": "Nhân viên kho", "SALES": "Nhân viên bán hàng"}

FIELDS = {
    "imeis": "Danh sách IMEI", "imei": "IMEI", "supplier": "Nhà cung cấp", "price": "Giá nhập", "quantity": "Số lượng",
    "customer_info": "Khách hàng", "discount": "Chiết khấu", "note": "Mô tả lỗi", "name": "Tên", "sku": "Mã SKU",
    "ram": "RAM", "rom": "ROM", "color": "Màu", "base_price": "Giá niêm yết", "lot_size": "Lô giao",
    "lead_time_days": "Thời gian chờ hàng", "service_z": "Hệ số Z", "release_date": "Ngày ra mắt",
    "username": "Tên đăng nhập", "full_name": "Họ tên", "password": "Mật khẩu", "role": "Vai trò",
    "budget": "Ngân sách", "capacity": "Sức chứa kho", "horizon_days": "Số ngày dự báo", "items": "Danh sách hàng",
}
ERRORS = {  # loại lỗi của Pydantic -> câu tiếng Việt
    "missing": "chưa nhập", "string_too_short": "cần ít nhất {min_length} ký tự",
    "string_too_long": "tối đa {max_length} ký tự", "too_short": "cần ít nhất {min_length} mục",
    "too_long": "tối đa {max_length} mục", "string_pattern_mismatch": "không đúng định dạng",
    "greater_than": "phải lớn hơn {gt}", "greater_than_equal": "phải từ {ge} trở lên",
    "less_than": "phải nhỏ hơn {lt}", "less_than_equal": "không được quá {le}",
}


class ApiError(Exception):
    pass


def _message(res: requests.Response) -> str:
    try:
        detail = res.json()["detail"]
    except (ValueError, KeyError, TypeError):
        return f"Máy chủ trả về lỗi {res.status_code}"
    if isinstance(detail, list):  # lỗi kiểm tra dữ liệu của FastAPI
        return "; ".join(_field_error(d) for d in detail)
    return str(detail)


def _field_error(error: dict) -> str:
    message = error["msg"].removeprefix("Value error, ")
    if error["type"] == "value_error":
        return message  # câu do hệ thống tự viết, đã đủ nghĩa
    if error["type"] in ERRORS:
        message = ERRORS[error["type"]].format(**error.get("ctx", {}))
    field = next((x for x in reversed(error["loc"]) if isinstance(x, str)), "")
    return f"{FIELDS.get(field, field)}: {message}"


def call(method: str, path: str, **kwargs):
    token = st.session_state.get("token")
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    try:
        res = requests.request(method, API_URL + path, headers=headers, timeout=60, **kwargs)
    except requests.RequestException:
        raise ApiError(f"Không kết nối được máy chủ tại {API_URL}. Hãy kiểm tra Backend đã chạy chưa.")
    if res.status_code == 401 and token:
        st.session_state.clear()
        st.session_state["notice"] = "Phiên đăng nhập đã hết hạn hoặc mật khẩu vừa đổi, vui lòng đăng nhập lại."
        st.rerun()
    if not res.ok:
        raise ApiError(_message(res))
    return res.json() if res.content else None


def get(path: str, **params):
    """Đọc dữ liệu cho trang; lỗi thì hiển thị và dừng trang."""
    try:
        return call("GET", path, params={k: v for k, v in params.items() if v is not None})
    except ApiError as exc:
        st.error(str(exc))
        st.stop()


def submit(method: str, path: str, success: str | None = None, **kwargs):
    """Gửi thao tác. Thành công thì trả dữ liệu, thất bại thì hiển thị lỗi và trả None.

    Có `success` thì tải lại trang để số liệu cập nhật ngay và hiện thông báo sau khi tải lại.
    """
    try:
        data = call(method, path, **kwargs)
    except ApiError as exc:
        st.error(str(exc))
        return None
    if success:
        values = {k: ", ".join(map(str, v)) if isinstance(v, list) else v for k, v in (data or {}).items()}
        st.session_state["flash"] = success.format(**values)
        st.rerun()
    return data if data is not None else {}


def start_page(title: str) -> dict:
    """Đặt ở đầu mỗi trang: kiểm tra đăng nhập, hiện tiêu đề và thông báo của thao tác trước."""
    if "user" not in st.session_state:
        st.warning("Vui lòng đăng nhập từ trang chính.")
        st.stop()
    st.title(title)
    # Luôn giữ chỗ cho thông báo: thêm bớt phần tử ở đây sẽ làm các tab bên dưới nhảy về tab đầu
    notice = st.empty()
    if message := st.session_state.pop("flash", None):
        notice.success(message)
    return st.session_state["user"]


MAX_PRICE = 10_000_000_000


def money(value: float) -> str:
    return f"{value:,.0f} đ".replace(",", ".")


def short_money(value: float) -> str:
    """Dạng rút gọn cho ô số lớn, tránh bị cắt chữ khi cửa sổ hẹp."""
    for unit, name, digits in ((1e9, "tỷ", 2), (1e6, "tr", 1)):
        if abs(value) >= unit:
            return f"{value / unit:,.{digits}f} {name}".translate(str.maketrans(",.", ".,"))
    return money(value)


def blanks(rows: list[dict], *keys: str) -> list[dict]:
    """Để trống ô chưa có giá trị, nếu không bảng sẽ hiện chữ "None"."""
    return [{**row, **{k: "" if row[k] is None else str(row[k]) for k in keys}} for row in rows]


def variants() -> dict:
    """{mã SKU: thông tin biến thể kèm tên sản phẩm}"""
    return {
        v["sku"]: {**v, "product_name": p["name"]}
        for p in get("/products/", limit=1000) for v in p["variants"]
    }


def parse_imeis(text: str) -> list[str]:
    return [part for part in re.split(r"[\s,;]+", text) if part]
