from datetime import date

from sqlalchemy import Date, Double, ForeignKey, Integer, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base


class ForecastLog(Base):
    """Dự báo tổng lượng bán trong horizon_days ngày, tính từ forecast_date."""

    __tablename__ = "forecast_logs"
    __table_args__ = (UniqueConstraint("variant_id", "forecast_date", "horizon_days", name="uq_forecast"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    variant_id: Mapped[int] = mapped_column(ForeignKey("product_variants.id"), index=True)
    forecast_date: Mapped[date] = mapped_column(Date, index=True)
    horizon_days: Mapped[int] = mapped_column(Integer, default=7)
    expected_sales: Mapped[float] = mapped_column(Double)
    model_run_id: Mapped[int | None] = mapped_column(ForeignKey("model_runs.id"), nullable=True, index=True)

    variant = relationship("ProductVariant")
