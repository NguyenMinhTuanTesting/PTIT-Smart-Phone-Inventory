from datetime import datetime

from sqlalchemy import JSON, DateTime, Double, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base


class ModelRun(Base):
    """Kết quả của mỗi lần huấn luyện mô hình dự báo."""

    __tablename__ = "model_runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    trained_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, index=True)
    model_name: Mapped[str] = mapped_column(String(50))
    mae: Mapped[float] = mapped_column(Double)
    rmse: Mapped[float] = mapped_column(Double)
    r2: Mapped[float] = mapped_column(Double)
    # Sai số tổng nhu cầu 7 ngày khi chạy đúng như thực tế
    horizon_mae: Mapped[float] = mapped_column(Double)
    details: Mapped[dict] = mapped_column(JSON)


class OptimizationRun(Base):
    """Lưu vết mỗi lần chạy giải thuật di truyền (M4)."""

    __tablename__ = "optimization_runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, index=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True, index=True)
    budget: Mapped[float] = mapped_column(Double)
    capacity: Mapped[int] = mapped_column(Integer)
    horizon_days: Mapped[int] = mapped_column(Integer)
    params: Mapped[dict] = mapped_column(JSON)
    items: Mapped[list] = mapped_column(JSON)
    total_cost: Mapped[float] = mapped_column(Double)
    expected_shortage: Mapped[float] = mapped_column(Double)
    fitness: Mapped[float] = mapped_column(Double)
    generations: Mapped[int] = mapped_column(Integer)
