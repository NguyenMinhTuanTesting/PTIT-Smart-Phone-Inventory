from datetime import date
from typing import List

from pydantic import BaseModel, Field

from .common import Id, Price, Text


class BrandIn(BaseModel):
    name: Text(100)


class BrandResponse(BrandIn):
    id: int
    model_config = {"from_attributes": True}


class VariantIn(BaseModel):
    sku: Text(50)
    ram: Text(20)
    rom: Text(20)
    color: Text(50)
    base_price: Price
    lot_size: int = Field(1, ge=1, le=1000, description="Nhà cung cấp giao theo bội số này")
    lead_time_days: int | None = Field(None, ge=1, le=90)
    service_z: float | None = Field(None, ge=0, le=4)


class VariantCreate(VariantIn):
    product_id: Id


class ProductVariantResponse(VariantIn):
    id: int
    product_id: int
    base_price: float  # dữ liệu cũ ngoài giới hạn vẫn phải đọc được để còn sửa
    model_config = {"from_attributes": True}


class ProductIn(BaseModel):
    brand_id: Id
    name: Text(200)
    release_date: date


class ProductResponse(ProductIn):
    id: int
    variants: List[ProductVariantResponse] = []
    model_config = {"from_attributes": True}
