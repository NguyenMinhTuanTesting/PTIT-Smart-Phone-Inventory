from datetime import date
from typing import List

from pydantic import BaseModel, Field

from .inventory import ImeiList
from .product import Text


class POLineIn(BaseModel):
    variant_id: int = Field(..., gt=0)
    quantity: int = Field(..., gt=0, le=10000)


class CreatePORequest(BaseModel):
    items: List[POLineIn] = Field(..., min_length=1)
    supplier: Text(255) = "Nhà phân phối chính hãng"


class ReceiveRequest(ImeiList):
    variant_id: int = Field(..., gt=0)


class POLine(BaseModel):
    variant_id: int
    sku: str
    quantity: int
    received_quantity: int
    price: float


class POResponse(BaseModel):
    id: int
    order_date: date
    supplier: str
    status: str
    total_amount: float
    lines: List[POLine]


class SaleRow(BaseModel):
    order_id: int
    order_date: date
    customer_info: str | None
    sku: str
    quantity: int
    price: float
    discount: float
    total_amount: float


class SalePage(BaseModel):
    total: int
    items: List[SaleRow]


class BrandStock(BaseModel):
    brand: str
    stock: int


class DailySales(BaseModel):
    day: date
    quantity: int


class OverviewResponse(BaseModel):
    total_skus: int
    inventory_value: float
    sold_this_month: int
    stock_by_brand: List[BrandStock]
    daily_sales: List[DailySales]
