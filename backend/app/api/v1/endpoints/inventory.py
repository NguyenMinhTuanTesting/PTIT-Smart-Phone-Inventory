from typing import List

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from ....core.database import get_db
from ....core.security import current_user, require
from ....models import ItemStatus, Role
from ....schemas.common import MAX_INT, Id
from ....schemas.inventory import (
    DefectiveRequest, InboundRequest, ItemResponse, OutboundRequest, OutboundResponse, StockResponse, StockRow,
)
from ....services import inventory_service

router = APIRouter(dependencies=[Depends(current_user)])


@router.get("/stock", response_model=List[StockRow])
def list_stock(db: Session = Depends(get_db)):
    return inventory_service.list_stock(db)


@router.get("/stock/{variant_id}", response_model=StockResponse)
def check_stock(variant_id: Id, db: Session = Depends(get_db)):
    return inventory_service.get_stock(db, variant_id)


@router.get("/items", response_model=List[ItemResponse])
def search_items(
    imei: str | None = None, variant_id: Id | None = None, status: ItemStatus | None = None,
    skip: int = Query(0, ge=0, le=MAX_INT), limit: int = Query(100, ge=1, le=1000), db: Session = Depends(get_db),
):
    return inventory_service.search_items(db, imei, variant_id, status, skip, limit)


@router.post("/inbound", dependencies=[Depends(require(Role.WAREHOUSE))])
def create_inbound(req: InboundRequest, db: Session = Depends(get_db)):
    po = inventory_service.handle_inbound(db, req)
    db.commit()
    return {"message": "Nhập kho thành công", "po_id": po.id}


@router.post("/outbound", response_model=OutboundResponse, dependencies=[Depends(require(Role.SALES))])
def create_outbound(req: OutboundRequest, db: Session = Depends(get_db)):
    order, imeis = inventory_service.handle_outbound(db, req)
    db.commit()
    return {
        "message": "Xuất bán thành công", "order_id": order.id,
        "total_amount": order.total_amount, "imeis": imeis,
    }


@router.post("/items/{imei}/defective", dependencies=[Depends(require(Role.WAREHOUSE))])
def mark_defective(imei: str, req: DefectiveRequest, db: Session = Depends(get_db)):
    inventory_service.mark_defective(db, imei, req.note)
    db.commit()
    return {"message": "Đã chuyển máy sang trạng thái lỗi"}
