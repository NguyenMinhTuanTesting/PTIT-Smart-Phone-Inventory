from datetime import datetime
from typing import List

from pydantic import BaseModel, Field

from .common import Id


class ReplenishmentSuggestion(BaseModel):
    variant_id: int
    sku: str
    current_stock: int
    on_order: int
    predicted_demand: float
    safety_stock: float
    reorder_point: float
    target_stock: float
    suggested_order_qty: int
    priority: str


class WhatIfRequest(BaseModel):
    variant_id: Id
    discount: float = Field(..., ge=0, lt=1)
    horizon_days: int = Field(7, ge=1, le=30)


class WhatIfResponse(BaseModel):
    baseline_demand: float
    simulated_demand: float
    extra_quantity: int
    max_known_discount: float
    reliable: bool


class OptimizeRequest(BaseModel):
    budget: float = Field(..., gt=0, le=1e15, allow_inf_nan=False)
    capacity: int = Field(..., gt=0, le=10_000_000)
    horizon_days: int = Field(7, ge=1, le=30)
    holding_rate: float = Field(0.2, ge=0, le=5, description="Chi phí lưu kho theo năm")


class OptimizeItem(BaseModel):
    variant_id: int
    sku: str
    quantity: int
    unit_cost: float


class OptimizeResponse(BaseModel):
    id: int
    created_at: datetime
    budget: float
    capacity: int
    horizon_days: int
    items: List[OptimizeItem]
    total_cost: float
    expected_shortage: float
    fitness: float
    generations: int
    params: dict

    model_config = {"from_attributes": True}
