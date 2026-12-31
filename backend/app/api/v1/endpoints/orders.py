from datetime import date
from typing import List, Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from ....core.database import get_db
from ....core.security import require
from ....models import POStatus, Role
from ....schemas.common import MAX_INT, Id
from ....schemas.orders import OverviewResponse, POResponse, ReceiveRequest, SalePage
from ....services import order_service

router = APIRouter()
manager_only = [Depends(require())]
Status = Literal[POStatus.PENDING, POStatus.APPROVED, POStatus.PARTIAL, POStatus.COMPLETED, POStatus.CANCELLED]


@router.get("/purchase-orders", response_model=List[POResponse], dependencies=[Depends(require(Role.WAREHOUSE))])
def list_pos(
    status: Status | None = None, skip: int = Query(0, ge=0, le=MAX_INT), limit: int = Query(100, ge=1, le=1000),
    db: Session = Depends(get_db),
):
    return [order_service.po_to_dict(po) for po in order_service.list_pos(db, status, skip, limit)]


def _done(db: Session, po):
    db.commit()
    return order_service.po_to_dict(po)


@router.post("/purchase-orders/{po_id}/approve", response_model=POResponse, dependencies=manager_only)
def approve_po(po_id: Id, db: Session = Depends(get_db)):
    return _done(db, order_service.approve_po(db, po_id))


@router.post("/purchase-orders/{po_id}/cancel", response_model=POResponse, dependencies=manager_only)
def cancel_po(po_id: Id, db: Session = Depends(get_db)):
    return _done(db, order_service.cancel_po(db, po_id))


@router.post(
    "/purchase-orders/{po_id}/receive", response_model=POResponse,
    dependencies=[Depends(require(Role.WAREHOUSE))],
)
def receive_po(po_id: Id, req: ReceiveRequest, db: Session = Depends(get_db)):
    return _done(db, order_service.receive_po(db, po_id, req))


@router.get("/sales-orders", response_model=SalePage, dependencies=[Depends(require(Role.SALES))])
def list_sales(
    date_from: date | None = None, date_to: date | None = None, variant_id: Id | None = None,
    skip: int = Query(0, ge=0, le=MAX_INT), limit: int = Query(100, ge=1, le=1000), db: Session = Depends(get_db),
):
    return order_service.list_sales(db, date_from, date_to, variant_id, skip, limit)


@router.get("/reports/overview", response_model=OverviewResponse, dependencies=manager_only)
def overview(db: Session = Depends(get_db)):
    return order_service.overview(db)
