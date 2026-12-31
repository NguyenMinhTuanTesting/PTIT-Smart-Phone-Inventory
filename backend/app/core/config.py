import sys
from pathlib import Path
from urllib.parse import quote

from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    PROJECT_NAME: str = "Phone Management API"

    # Nếu có DATABASE_URL thì dùng trực tiếp, ngược lại ghép từ các biến MYSQL_*
    DATABASE_URL: str = ""
    MYSQL_HOST: str = "localhost"
    MYSQL_PORT: int = 3307
    MYSQL_USER: str = "root"
    MYSQL_PASSWORD: str = ""
    MYSQL_DATABASE: str = "phone_management"

    # Để trống: mỗi lần khởi động sinh khóa ngẫu nhiên (người dùng phải đăng nhập lại)
    JWT_SECRET: str = ""
    JWT_EXPIRE_MINUTES: int = 480
    DEMO_PASSWORD: str = ""

    # Tham số tồn kho mặc định, có thể ghi đè theo từng SKU
    LEAD_TIME_DAYS: int = 3
    SERVICE_LEVEL_Z: float = 1.65
    PURCHASE_PRICE_RATIO: float = 0.7
    # Sai số thực tế vượt mức này so với lúc kiểm thử thì cần huấn luyện lại
    DRIFT_RATIO: float = 1.5

    MODEL_PATH: str = str(PROJECT_ROOT / "backend/app/ml/artifacts/demand_model.joblib")

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env", env_file_encoding="utf-8", extra="ignore", env_ignore_empty=True
    )

    @property
    def db_url(self) -> str:
        if self.DATABASE_URL:
            return self.DATABASE_URL
        # quote chứ không phải quote_plus: quote_plus đổi dấu cách thành "+" và sẽ sai mật khẩu
        user, password = quote(self.MYSQL_USER, safe=""), quote(self.MYSQL_PASSWORD, safe="")
        return (
            f"mysql+pymysql://{user}:{password}"
            f"@{self.MYSQL_HOST}:{self.MYSQL_PORT}/{self.MYSQL_DATABASE}"
        )


settings = Settings()

# Windows mặc định dùng cp1252 khi ghi ra file/pipe, in tiếng Việt sẽ báo lỗi
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8")
