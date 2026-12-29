import logging
import threading

from fastapi import APIRouter, BackgroundTasks, Depends
from sqlalchemy.orm import Session

from ....core.database import SessionLocal, get_db
from ....core.errors import AppError, Conflict, NotFound
from ....core.security import require
from ....ml.train import train_and_evaluate
from ....models import ModelRun
from ....services import replenishment_service

logger = logging.getLogger(__name__)
router = APIRouter(dependencies=[Depends(require())])
_training = threading.Lock()
_last_error: dict = {"message": None}


@router.get("/metrics")
def metrics(db: Session = Depends(get_db)):
    run = db.query(ModelRun).order_by(ModelRun.id.desc()).first()
    if run is None:
        raise NotFound("Chưa có lần huấn luyện nào")
    return {
        "id": run.id, "trained_at": run.trained_at, "model_name": run.model_name, "mae": run.mae,
        "rmse": run.rmse, "r2": run.r2, "horizon_mae": run.horizon_mae, "details": run.details,
        "training": _training.locked(), "last_error": _last_error["message"],
    }


@router.get("/accuracy")
def accuracy(db: Session = Depends(get_db)):
    return replenishment_service.forecast_accuracy(db)


def _train():
    try:
        with SessionLocal() as db:
            train_and_evaluate(db, verbose=False)
        _last_error["message"] = None
    except AppError as exc:
        _last_error["message"] = exc.message
    except Exception:
        logger.exception("Huấn luyện mô hình thất bại")
        _last_error["message"] = "Huấn luyện thất bại, xem log máy chủ"
    finally:
        _training.release()


@router.post("/train", status_code=202)
def train(tasks: BackgroundTasks):
    if not _training.acquire(blocking=False):
        raise Conflict("Mô hình đang được huấn luyện, vui lòng đợi")
    tasks.add_task(_train)
    return {"message": "Đã bắt đầu huấn luyện, mất khoảng 1 phút"}
