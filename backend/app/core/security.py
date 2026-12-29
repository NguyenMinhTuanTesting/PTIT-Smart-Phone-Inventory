import base64
import hashlib
import hmac
import logging
import secrets
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import Depends, HTTPException
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from ..models import Role, User
from .config import settings
from .database import get_db

ALGORITHM = "HS256"
if settings.JWT_SECRET:
    _SECRET = settings.JWT_SECRET
else:
    logging.getLogger(__name__).warning(
        "Chưa khai báo JWT_SECRET: dùng khóa tạm, người dùng phải đăng nhập lại khi khởi động lại."
    )
    _SECRET = secrets.token_hex(32)

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login", auto_error=False)


def _scrypt(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    return ".".join(base64.b64encode(x).decode() for x in (salt, _scrypt(password, salt)))


def verify_password(password: str, stored: str) -> bool:
    salt, digest = (base64.b64decode(x) for x in stored.split("."))
    return hmac.compare_digest(_scrypt(password, salt), digest)


# Dùng khi tài khoản không tồn tại, để thời gian trả lời không tiết lộ điều đó
_DUMMY_HASH = hash_password(secrets.token_hex(8))


def authenticate(db: Session, username: str, password: str) -> User | None:
    user = db.query(User).filter(User.username == username).first()
    ok = verify_password(password, user.password_hash if user else _DUMMY_HASH)
    return user if user and ok and user.is_active else None


def create_token(user: User) -> str:
    expires = datetime.now(timezone.utc) + timedelta(minutes=settings.JWT_EXPIRE_MINUTES)
    return jwt.encode({"sub": str(user.id), "exp": expires}, _SECRET, algorithm=ALGORITHM)


def current_user(token: str | None = Depends(oauth2_scheme), db: Session = Depends(get_db)) -> User:
    error = HTTPException(
        401, "Vui lòng đăng nhập (phiên không hợp lệ hoặc đã hết hạn)",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if not token:
        raise error
    try:
        user_id = int(jwt.decode(token, _SECRET, algorithms=[ALGORITHM])["sub"])
    except (jwt.PyJWTError, KeyError, ValueError):
        raise error
    user = db.get(User, user_id)
    if user is None or not user.is_active:
        raise error
    return user


def require(*roles: Role):
    """Chỉ cho phép các vai trò được liệt kê; quản lý luôn được phép."""

    def check(user: User = Depends(current_user)) -> User:
        if user.role != Role.MANAGER and user.role not in roles:
            raise HTTPException(403, "Tài khoản của bạn không có quyền thực hiện thao tác này")
        return user

    return check
