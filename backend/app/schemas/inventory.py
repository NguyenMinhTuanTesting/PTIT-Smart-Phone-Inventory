import re
from typing import List

from pydantic import BaseModel, Field, field_validator

from ..models import ItemStatus
from .product import Text


def check_imeis(imeis: List[str]) -> List[str]:
    imeis = [i.strip() for i in imeis]
    bad = [i for i in imeis if not re.fullmatch(r"[0-9]{15}", i)]
    if bad:
        raise ValueError(f"IMEI phải gồm đúng 15 chữ số. Sai: {', '.join(bad[:5])}")
    dup = sorted({i for i in imeis if imeis.count(i) > 1})
    if dup:
        raise ValueError(f"IMEI bị lặp trong danh sách: {', '.join(dup[:5])}")
    return imeis


class ImeiList(BaseModel):
    imeis: List[str] = Field(..., min_length=1, max_length=1000)
    _check = field_validator("imeis")(check_imeis)


class InboundRequest(ImeiList):
    variant_id: int = Field(..., gt=0)
    supplier: Text(255)
    price: float = Field(..., gt=0, allow_inf_nan=False)


class OutboundRequest(BaseModel):
    """Đơn giá không nhận từ phía gọi mà luôn lấy từ giá niêm yết trong CSDL."""

    variant_id: int = Field(..., gt=0)
    customer_info: Text(255)
    quantity: int = Field(..., gt=0, le=10000)
    discount: float = Field(0.0, ge=0.0, lt=1.0)


class OutboundResponse(BaseModel):
    message: str
    order_id: int
    total_amount: float
    imeis: List[str]


class StockResponse(BaseModel):
    variant_id: int
    sku: str
    in_stock_quantity: int


class StockRow(StockResponse):
    product_name: str
    on_order_quantity: int


class DefectiveRequest(BaseModel):
    note: Text(255)


class ItemResponse(BaseModel):
    imei: str
    sku: str
    product_name: str
    status: ItemStatus
    sales_order_id: int | None
    purchase_order_id: int | None
    defect_note: str | None
