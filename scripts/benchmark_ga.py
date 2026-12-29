"""So sánh GA với cách nhập theo mức ưu tiên và nghiệm tối ưu (tiểu luận, mục 4.6.5).

Dùng nhu cầu dự báo thật của hệ thống nhưng giả định kho đang trống để bài toán đủ khó.
"""
import os
import sys
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend.app.core.database import SessionLocal
from backend.app.schemas.replenishment import OptimizeRequest
from backend.app.services.optimizer import exact, genetic_search, greedy
from backend.app.services.replenishment_service import PRIORITY_RANK, build_problem


def main():
    with SessionLocal() as db:
        problem, suggestions = build_problem(db, OptimizeRequest(budget=1, capacity=10_000_000))
    stock = np.array([s["current_stock"] + s["on_order"] for s in suggestions])
    problem.need = problem.need + stock
    problem.__post_init__()
    rank = np.array([PRIORITY_RANK[s["priority"]] for s in suggestions])
    full = float((problem.max_lots * problem.lot * problem.cost).sum())

    print(f"Tổng giá trị đề xuất: {full:,.0f} đ")
    print(f"{'Ngân sách':>10}{'Phương án':>12}{'Chi phí F':>18}{'Thiếu (máy)':>13}{'Hơn tối ưu':>12}{'Thời gian':>11}")
    for share in (0.5, 0.75, 1.0):
        problem.budget = full * share
        manual = greedy(problem, rank)
        methods = {
            "Ưu tiên": lambda: greedy(problem, rank),
            "GA": lambda: genetic_search(problem, seeds=[manual])[0],
            "Tối ưu": lambda: exact(problem),
        }
        rows = {}
        for name, run in methods.items():
            started = time.perf_counter()
            k = run()
            rows[name] = (k, time.perf_counter() - started)
        best = float(problem.objective(rows["Tối ưu"][0]))
        for name, (k, seconds) in rows.items():
            assert problem.feasible(k), name
            cost = float(problem.objective(k))
            shortage = np.maximum(problem.need - k * problem.lot, 0).sum()
            print(f"{share:>10.0%}{name:>12}{cost:>18,.0f}{shortage:>13.1f}{(abs(cost - best) / best if best else 0):>12.2%}{seconds:>10.2f}s")


if __name__ == "__main__":
    main()
