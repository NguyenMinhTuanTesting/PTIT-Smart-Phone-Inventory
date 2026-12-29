import logging

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError

from .api.v1.api import api_router
from .core.config import settings
from .core.errors import AppError

logger = logging.getLogger(__name__)

app = FastAPI(title=settings.PROJECT_NAME)
app.include_router(api_router, prefix="/api/v1")


@app.exception_handler(AppError)
def handle_app_error(_: Request, exc: AppError):
    return JSONResponse({"detail": exc.message}, status_code=exc.status_code)


@app.exception_handler(IntegrityError)
def handle_integrity_error(_: Request, exc: IntegrityError):
    # Chi tiết CSDL chỉ ghi vào log máy chủ, không trả ra ngoài
    logger.warning("Vi phạm ràng buộc CSDL: %s", exc.orig)
    return JSONResponse({"detail": "Dữ liệu bị trùng hoặc đang được sử dụng"}, status_code=409)


@app.exception_handler(Exception)
def handle_unexpected(_: Request, exc: Exception):
    logger.exception("Lỗi không mong đợi", exc_info=exc)
    return JSONResponse({"detail": "Hệ thống gặp lỗi, vui lòng thử lại sau"}, status_code=500)


@app.get("/")
def root():
    return {"message": "Welcome to Phone Management API"}
