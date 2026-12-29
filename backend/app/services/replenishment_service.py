import math
from dataclasses import asdict
from datetime import date, timedelta
from typing import Dict, List

import numpy as np
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..core.config import settings
from ..core.errors import AppError
from ..ml.features import closed_days
from ..ml.inference import ForecastContext, load_context
from ..models import (
    ForecastLog, ModelRun, OptimizationRun, ProductVariant, SalesDetail, SalesOrder, User,
)
from ..schemas.replenishment import OptimizeRequest, WhatIfRequest
from .inventory_service import get_variant, on_order_by_variant, stock_by_variant
from .optimizer import GAParams, Problem, genetic_search, greedy

PRIORITY_WEIGHT = {"CRITICAL": 1.5, "WARNING": 1.2, "NORMAL": 1.0}
PRIORITY_RANK = {"CRITICAL": 0, "WARNING": 1, "NORMAL": 2}


def classify(stock: int, position: int, rop: float, demand: float) -> str:
    """`position` là tồn kho cộng hàng đang về."""
    if rop == 0 and demand < 0.5:
        return "NORMAL"  # không còn nhu cầu thì hết hàng cũng không cần nhập
    if position <= rop or (stock == 0 and position == 0):
        return "CRITICAL"
    if position <= 1.2 * rop:
        return "WARNING"
    return "NORMAL"


def get_suggestions(db: Session, horizon: int = 7, context: ForecastContext | None = None) -> List[dict]:
    context = context or load_context(db)
    demands = context.demand(horizon)
    stock, on_order = stock_by_variant(db), on_order_by_variant(db)
    variants = {v.id: v for v in db.query(ProductVariant)}
    suggestions = []
    for i, variant_id in enumerate(context.variants["variant_id"]):
        variant = variants[int(variant_id)]
        days = context.history[i][~np.isnan(context.history[i])]
        mean, std = (float(days.mean()), float(days.std())) if len(days) else (0.0, 0.0)
        lead_time = variant.lead_time_days or settings.LEAD_TIME_DAYS
        z = settings.SERVICE_LEVEL_Z if variant.service_z is None else variant.service_z

        safety_stock = z * std * math.sqrt(lead_time)
        rop = mean * lead_time + safety_stock
        demand = float(demands[i])
        current, coming = stock.get(variant.id, 0), on_order.get(variant.id, 0)
        # Đủ bán tới hết kỳ dự báo và không để tồn nằm dưới điểm đặt hàng lại
        target = max(demand + safety_stock, rop)
        need = target - current - coming
        # Làm tròn lên theo lô giao hàng của nhà cung cấp
        quantity = math.ceil(max(0.0, round(need, 6)) / variant.lot_size) * variant.lot_size
        suggestions.append({
            "variant_id": variant.id, "sku": variant.sku, "current_stock": current, "on_order": coming,
            "predicted_demand": round(demand, 2), "safety_stock": round(safety_stock, 2),
            "reorder_point": round(rop, 2), "target_stock": round(target, 2),
            "suggested_order_qty": quantity,
            "priority": classify(current, current + coming, rop, demand),
        })
    return suggestions


def what_if(db: Session, req: WhatIfRequest) -> dict:
    get_variant(db, req.variant_id)
    context = load_context(db)
    baseline = float(context.demand(req.horizon_days, variant_id=req.variant_id)[0])
    simulated = float(context.demand(req.horizon_days, req.discount, req.variant_id)[0])
    known = context.bundle["max_discount"]
    return {
        "baseline_demand": round(baseline, 2), "simulated_demand": round(simulated, 2),
        "extra_quantity": math.ceil(max(0.0, round(simulated - baseline, 2))),
        "max_known_discount": round(known, 4), "reliable": req.discount <= known + 0.005,
    }


def build_problem(db: Session, req: OptimizeRequest) -> tuple[Problem, List[dict]]:
    suggestions = get_suggestions(db, req.horizon_days)
    variants: Dict[int, ProductVariant] = {v.id: v for v in db.query(ProductVariant)}
    rows = [variants[s["variant_id"]] for s in suggestions]
    position = np.array([s["current_stock"] + s["on_order"] for s in suggestions], dtype=float)
    space = req.capacity - int(position.sum())
    if space < 0:
        raise AppError(
            f"Kho đang có và sắp nhận tổng cộng {int(position.sum())} máy, đã vượt sức chứa {req.capacity}"
        )
    price = np.array([v.base_price for v in rows], dtype=float)
    cost = np.round(price * settings.PURCHASE_PRICE_RATIO)
    weight = np.array([PRIORITY_WEIGHT[s["priority"]] for s in suggestions])
    problem = Problem(
        need=np.array([s["target_stock"] for s in suggestions]) - position,
        cost=cost, penalty=weight * (price - cost),
        holding=req.holding_rate * cost * req.horizon_days / 365,
        lot=np.array([v.lot_size for v in rows], dtype=int), budget=req.budget, space=space,
    )
    return problem, suggestions


def optimize(db: Session, req: OptimizeRequest, user: User | None = None) -> OptimizationRun:
    problem, suggestions = build_problem(db, req)
    params = GAParams()
    rank = np.array([PRIORITY_RANK[s["priority"]] for s in suggestions])
    manual = greedy(problem, rank)
    lots, generations = genetic_search(problem, params, seeds=[manual])
    quantity = lots * problem.lot
    run = OptimizationRun(
        user_id=user.id if user else None, budget=req.budget, capacity=req.capacity, horizon_days=req.horizon_days,
        params={
            **asdict(params), "holding_rate": req.holding_rate,
            "greedy_fitness": -float(problem.objective(manual)),
            "full_order_cost": float((problem.max_lots * problem.lot * problem.cost).sum()),
        },
        items=[
            {"variant_id": s["variant_id"], "sku": s["sku"], "quantity": int(q), "unit_cost": float(c)}
            for s, q, c in zip(suggestions, quantity, problem.cost) if q > 0
        ],
        total_cost=float((quantity * problem.cost).sum()),
        expected_shortage=round(float(np.maximum(problem.need - quantity, 0).sum()), 2),
        fitness=-float(problem.objective(lots)), generations=generations,
    )
    db.add(run)
    db.flush()
    return run


def log_forecasts(db: Session, horizon: int = 7) -> int:
    """Ghi dự báo của hôm nay; chạy lại trong ngày thì thay bản cũ chứ không nhân đôi."""
    context = load_context(db)
    db.query(ForecastLog).filter(
        ForecastLog.forecast_date == context.today, ForecastLog.horizon_days == horizon
    ).delete()
    db.add_all(
        ForecastLog(
            variant_id=int(v), forecast_date=context.today, horizon_days=horizon,
            expected_sales=float(d), model_run_id=context.bundle["run_id"],
        )
        for v, d in zip(context.variants["variant_id"], context.demand(horizon))
    )
    db.flush()
    return len(context.variants)


def forecast_accuracy(db: Session, today: date | None = None, days: int = 14) -> dict:
    """So sánh dự báo đã ghi với doanh số thật, trên các kỳ kết thúc trong `days` ngày qua.

    Chỉ báo cần học lại (drift) khi mô hình đã dùng từ 3 ngày: sai số đang đo là của mô hình
    cũ, nếu không sẽ huấn luyện lại mỗi đêm dù vừa làm xong.
    """
    today = today or date.today()
    logs = (
        db.query(ForecastLog, ProductVariant.sku)
        .join(ProductVariant, ProductVariant.id == ForecastLog.variant_id)
        .filter(ForecastLog.forecast_date >= today - timedelta(days=days + 7), ForecastLog.horizon_days == 7)
        .order_by(ForecastLog.forecast_date, ForecastLog.variant_id).all()
    )
    logs = [(f, sku) for f, sku in logs if f.forecast_date + timedelta(days=f.horizon_days) <= today]
    latest = db.query(ModelRun).order_by(ModelRun.id.desc()).first()
    result = {"rows": [], "live_mae": None, "expected_mae": latest.horizon_mae if latest else None, "drift": False}
    if not logs:
        return result
    sold = {
        (d, v): int(q)
        for d, v, q in db.query(SalesOrder.order_date, SalesDetail.variant_id, func.sum(SalesDetail.quantity))
        .join(SalesDetail, SalesDetail.order_id == SalesOrder.id)
        .filter(SalesOrder.order_date >= logs[0][0].forecast_date)
        .group_by(SalesOrder.order_date, SalesDetail.variant_id)
    }
    closed = closed_days({d for d, _ in sold}, logs[0][0].forecast_date, today - timedelta(days=1))
    for f, sku in logs:
        if any(f.forecast_date + timedelta(days=i) in closed for i in range(f.horizon_days)):
            continue  # cửa hàng nghỉ bán hoặc chưa nhập số liệu: không so sánh được
        actual = sum(sold.get((f.forecast_date + timedelta(days=i), f.variant_id), 0) for i in range(f.horizon_days))
        result["rows"].append({
            "forecast_date": f.forecast_date, "sku": sku, "expected": round(f.expected_sales, 2), "actual": actual,
        })
    if not result["rows"]:
        return result
    result["live_mae"] = round(sum(abs(r["expected"] - r["actual"]) for r in result["rows"]) / len(result["rows"]), 4)
    if latest:
        # Cộng 0,5 máy để không báo động khi cả hai sai số đều rất nhỏ
        high = result["live_mae"] > settings.DRIFT_RATIO * latest.horizon_mae + 0.5
        result["drift"] = high and (today - latest.trained_at.date()).days >= 3
    return result
