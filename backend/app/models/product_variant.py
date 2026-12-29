from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy import String, ForeignKey, Double, Integer
from .base import Base

class ProductVariant(Base):
    __tablename__ = "product_variants"
    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"), index=True)
    sku: Mapped[str] = mapped_column(String(50), unique=True, index=True)
    ram: Mapped[str] = mapped_column(String(20))
    rom: Mapped[str] = mapped_column(String(20))
    color: Mapped[str] = mapped_column(String(50))
    base_price: Mapped[float] = mapped_column(Double)
    # Cấu hình nhập hàng theo SKU; để trống thì dùng giá trị mặc định trong .env
    lot_size: Mapped[int] = mapped_column(Integer, default=1)
    lead_time_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    service_z: Mapped[float | None] = mapped_column(Double, nullable=True)
    
    product = relationship("Product", back_populates="variants")
    inventory_items = relationship("InventoryItem", back_populates="variant")
    sales_details = relationship("SalesDetail", back_populates="variant")
