from typing import List

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from ....core.database import get_db
from ....core.security import require
from ....models import OptimizationRun, User
from ....schemas.orders import CreatePORequest
from ....schemas.replenishment import (
    OptimizeRequest, OptimizeResponse, ReplenishmentSuggestion, WhatIfRequest, WhatIfResponse,
)
from ....services import order_service, replenishment_service

router = APIRouter(dependencies=[Depends(require())])


@router.get("/suggestions", response_model=List[ReplenishmentSuggestion])
def get_suggestions(horizon_days: int = Query(7, ge=1, le=30), db: Session = Depends(get_db)):
    return replenishment_service.get_suggestions(db, horizon_days)


@router.post("/what-if", response_model=WhatIfResponse)
def what_if(req: WhatIfRequest, db: Session = Depends(get_db)):
    return replenishment_service.what_if(db, req)


@router.post("/optimize", response_model=OptimizeResponse)
def optimize(req: OptimizeRequest, db: Session = Depends(get_db), user: User = Depends(require())):
    run = replenishment_service.optimize(db, req, user)
    db.commit()
    return run


@router.get("/optimization-runs", response_model=List[OptimizeResponse])
def optimization_runs(limit: int = Query(20, ge=1, le=100), db: Session = Depends(get_db)):
    return db.query(OptimizationRun).order_by(OptimizationRun.id.desc()).limit(limit).all()


@router.post("/create-po")
def create_po(req: CreatePORequest, db: Session = Depends(get_db)):
    po = order_service.create_po(db, req.items, req.supplier)
    db.commit()
    return {"message": "Đã tạo đơn đặt hàng, đang chờ duyệt", "po_id": po.id, "total_amount": po.total_amount}
