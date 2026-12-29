"""Tạo tài khoản quản lý đầu tiên cho CSDL trống (không kèm dữ liệu mô phỏng).

python scripts/create_manager.py --username chucuahang --full-name "Nguyễn Văn A"
"""
import argparse
import getpass
import os
import sys

from pydantic import ValidationError

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend.app.core.database import SessionLocal
from backend.app.core.security import hash_password
from backend.app.models import Role, User
from backend.app.schemas.auth import UserCreate


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--username", required=True)
    parser.add_argument("--full-name", required=True)
    args = parser.parse_args()
    # Hỏi mật khẩu thay vì nhận qua tham số để không lưu lại trong lịch sử lệnh
    password = os.environ.get("MANAGER_PASSWORD") or getpass.getpass("Mật khẩu (tối thiểu 8 ký tự): ")
    try:
        data = UserCreate(username=args.username, full_name=args.full_name, role=Role.MANAGER, password=password)
    except ValidationError as exc:
        raise SystemExit("; ".join(f"{e['loc'][0]}: {e['msg']}" for e in exc.errors()))
    with SessionLocal() as db:
        if db.query(User.id).filter(User.username == data.username).first():
            raise SystemExit("Tên đăng nhập đã tồn tại")
        db.add(User(
            username=data.username, full_name=data.full_name, role=data.role,
            password_hash=hash_password(data.password), is_active=True,
        ))
        db.commit()
    print(f"Đã tạo tài khoản quản lý {data.username}")


if __name__ == "__main__":
    main()
