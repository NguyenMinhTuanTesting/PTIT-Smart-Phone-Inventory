from typing import List

from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session

from ....core.database import get_db
from ....core.errors import AppError, Conflict, NotFound
from ....core.security import authenticate, create_token, current_user, find_user, hash_password, require
from ....models import User
from ....schemas.auth import Token, UserCreate, UserResponse, UserUpdate
from ....schemas.common import Id

router = APIRouter()


@router.post("/login", response_model=Token)
def login(form: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    user = authenticate(db, form.username, form.password)
    if user is None:
        raise HTTPException(401, "Sai tên đăng nhập hoặc mật khẩu")
    return Token(access_token=create_token(user))


@router.get("/me", response_model=UserResponse)
def me(user: User = Depends(current_user)):
    return user


@router.get("/users", response_model=List[UserResponse], dependencies=[Depends(require())])
def list_users(db: Session = Depends(get_db)):
    return db.query(User).order_by(User.id).all()


@router.post("/users", response_model=UserResponse, status_code=201, dependencies=[Depends(require())])
def create_user(req: UserCreate, db: Session = Depends(get_db)):
    if find_user(db, req.username):
        raise Conflict("Tên đăng nhập đã tồn tại")
    user = User(
        username=req.username, full_name=req.full_name, role=req.role,
        password_hash=hash_password(req.password), is_active=True,
    )
    db.add(user)
    db.commit()
    return user


@router.patch("/users/{user_id}", response_model=UserResponse)
def update_user(
    user_id: Id, req: UserUpdate, db: Session = Depends(get_db), manager: User = Depends(require())
):
    user = db.get(User, user_id)
    if user is None:
        raise NotFound("Không tìm thấy tài khoản")
    data = req.model_dump(exclude_none=True)
    if user.id == manager.id and (data.get("is_active") is False or data.get("role", user.role) != user.role):
        raise AppError("Không thể tự khóa hoặc tự đổi vai trò của chính mình")
    if password := data.pop("password", None):
        user.password_hash = hash_password(password)
    for key, value in data.items():
        setattr(user, key, value)
    db.commit()
    return user
