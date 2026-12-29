"""Giải thuật di truyền phân bổ đơn nhập hàng khi giới hạn ngân sách và sức chứa (module M4).

Cực tiểu hóa F(k) = Σ (w·p·S + h·E), trong đó số máy đặt x = k·q,
    S = max(0, need − x) là lượng thiếu,  E = max(0, x − need) là lượng dư,
với Σ c·x ≤ ngân sách và Σ x ≤ chỗ trống trong kho.
Mô-đun này chỉ dùng NumPy, không phụ thuộc CSDL hay HTTP.
"""
from dataclasses import dataclass

import numpy as np


@dataclass
class Problem:
    need: np.ndarray      # D + SS − tồn khả dụng (âm nghĩa là đang dư)
    cost: np.ndarray      # c: giá nhập một máy
    penalty: np.ndarray   # w·p: thiệt hại khi thiếu một máy, đã nhân trọng số ưu tiên
    holding: np.ndarray   # h: chi phí lưu một máy dư
    lot: np.ndarray       # q: kích thước lô
    budget: float
    space: int            # số máy còn chứa thêm được

    def __post_init__(self):
        # Đặt quá mức này chỉ làm tăng hàng dư nên không bao giờ có lợi
        self.max_lots = np.ceil(np.maximum(self.need, 0) / self.lot).astype(int)

    def objective(self, k: np.ndarray) -> np.ndarray:
        gap = self.need - k * self.lot
        return (self.penalty * np.maximum(gap, 0) + self.holding * np.maximum(-gap, 0)).sum(axis=-1)

    def feasible(self, k: np.ndarray) -> np.ndarray:
        x = k * self.lot
        return ((x * self.cost).sum(axis=-1) <= self.budget + 1e-6) & (x.sum(axis=-1) <= self.space)


@dataclass
class GAParams:
    population: int = 100
    generations: int = 200
    patience: int = 30
    tournament: int = 3
    crossover: float = 0.8
    elite: int = 2
    seed: int = 42


def scarcity(pb: Problem, rng: np.random.Generator, rows: int) -> np.ndarray:
    """"Giá" của một lô theo nguồn lực đang khan hiếm, mỗi cá thể một hàng.

    Chỉ thiếu ngân sách thì tính theo tiền, chỉ thiếu chỗ thì tính theo số máy. Thiếu cả hai
    thì mỗi cá thể nhận một tỉ lệ pha trộn ngẫu nhiên để quần thể đa dạng.
    """
    full = pb.max_lots * pb.lot
    budget_tight, space_tight = (full * pb.cost).sum() > pb.budget, full.sum() > pb.space
    mix = rng.random((rows, 1)) if budget_tight and space_tight else np.full((rows, 1), float(not space_tight))
    return mix * pb.cost * pb.lot / pb.budget + (1 - mix) * pb.lot / pb.space


def repair(pb: Problem, k: np.ndarray, price: np.ndarray) -> np.ndarray:
    """Bớt dần lô ở SKU có tỉ số "giảm chi phí thiếu hàng / nguồn lực tiêu tốn" thấp nhất."""
    k = k.copy()
    lot_cost = pb.cost * pb.lot
    rows = np.arange(len(k))
    while True:
        over_budget = (k * lot_cost).sum(axis=1) - pb.budget
        over_space = (k * pb.lot).sum(axis=1) - pb.space
        bad = (over_budget > 1e-6) | (over_space > 0)
        if not bad.any():
            return k
        # Phần thiếu hụt mà lô cuối cùng của mỗi SKU thực sự bù được
        useful = np.clip(pb.need - (k - 1) * pb.lot, 0, pb.lot)
        ratio = np.where(k > 0, pb.penalty * useful / price, np.inf)
        worst = ratio.argmin(axis=1)
        full = useful[rows, worst] >= pb.lot[worst]
        need_lots = np.ceil(np.maximum(over_budget / lot_cost[worst], over_space / pb.lot[worst]))
        # Lô cuối chưa dùng hết thì chỉ bớt đúng 1 lô rồi tính lại tỉ số
        drop = np.where(full, np.clip(need_lots, 1, k[rows, worst]), 1).astype(int)
        k[rows[bad], worst[bad]] -= drop[bad]


def fill(pb: Problem, k: np.ndarray, price: np.ndarray) -> np.ndarray:
    """Dùng nốt ngân sách và chỗ trống còn dư: thêm lô ở SKU có lợi nhất còn mua được."""
    k = k.copy()
    lot_cost = pb.cost * pb.lot
    rows = np.arange(len(k))
    while True:
        budget = pb.budget - (k * lot_cost).sum(axis=1, keepdims=True)
        space = pb.space - (k * pb.lot).sum(axis=1, keepdims=True)
        left = pb.need - k * pb.lot
        useful = np.clip(left, 0, pb.lot)
        gain = pb.penalty * useful - pb.holding * (pb.lot - useful)
        allowed = (left > 0) & (gain > 0) & (lot_cost <= budget) & (pb.lot <= space)
        if not allowed.any():
            return k
        best = np.where(allowed, gain / price, -np.inf).argmax(axis=1)
        ok = allowed.any(axis=1)
        whole = left[rows, best] // pb.lot[best]
        lots = np.minimum(np.minimum(budget[:, 0] // lot_cost[best], space[:, 0] // pb.lot[best]), whole)
        k[rows[ok], best[ok]] += np.maximum(lots, 1).astype(int)[ok]


def genetic_search(pb: Problem, params: GAParams = GAParams(), seeds: list[np.ndarray] = ()) -> tuple[np.ndarray, int]:
    """Trả về (số lô tốt nhất cho từng SKU, số thế hệ đã chạy)."""
    n, size = len(pb.need), params.population
    if n == 0 or pb.max_lots.sum() == 0 or pb.space <= 0:
        return np.zeros(n, dtype=int), 0
    rng = np.random.default_rng(params.seed)

    half = size // 2
    near = pb.max_lots + rng.integers(-2, 3, size=(half, n))
    spread = rng.integers(0, pb.max_lots + 1, size=(size - half, n))
    pop = np.clip(np.vstack([near, spread]), 0, pb.max_lots)
    # Giữ nguyên nghiệm của M2 và các nghiệm cho trước (không cộng nhiễu): nhờ các cá thể ưu tú
    # luôn được giữ lại, kết quả cuối không bao giờ kém hơn những nghiệm này
    for i, start in enumerate([pb.max_lots, *seeds]):
        pop[i] = np.clip(start, 0, pb.max_lots)

    def fix(k):
        price = scarcity(pb, rng, len(k))
        return fill(pb, repair(pb, k, price), price)

    pop = fix(pop)
    cost = pb.objective(pop)

    best, stale, generation = cost.min(), 0, 0
    while generation < params.generations and stale < params.patience:
        generation += 1
        children = size - params.elite

        def select():
            contenders = rng.integers(0, size, size=(children, params.tournament))
            return pop[contenders[np.arange(children), cost[contenders].argmin(axis=1)]]

        father, mother = select(), select()
        mix = (rng.random((children, n)) < 0.5) & (rng.random((children, 1)) < params.crossover)
        child = np.where(mix, mother, father)
        mutate = rng.random((children, n)) < 1 / n
        step = rng.integers(1, 4, size=(children, n)) * rng.choice([-1, 1], size=(children, n))
        child = np.clip(child + mutate * step, 0, pb.max_lots)

        elite = pop[np.argsort(cost)[: params.elite]]
        pop = np.vstack([elite, fix(child)])
        cost = pb.objective(pop)
        if cost.min() < best - 1e-6:
            best, stale = cost.min(), 0
        else:
            stale += 1
    return pop[cost.argmin()], generation


def greedy(pb: Problem, priority_rank: np.ndarray) -> np.ndarray:
    """Cách làm thủ công để đối chứng: nhập lần lượt theo mức ưu tiên tới khi hết tiền hoặc hết chỗ."""
    k = np.zeros(len(pb.need), dtype=int)
    budget, space = pb.budget, pb.space
    for i in np.lexsort((-pb.need, priority_rank)):
        lots = min(pb.max_lots[i], int(budget // (pb.cost[i] * pb.lot[i])), int(space // pb.lot[i]))
        k[i] = max(lots, 0)
        budget -= k[i] * pb.cost[i] * pb.lot[i]
        space -= k[i] * pb.lot[i]
    return k


def exact(pb: Problem) -> np.ndarray:
    """Nghiệm tối ưu bằng quy hoạch nguyên (SciPy/HiGHS), dùng làm mốc so sánh chất lượng của GA."""
    from scipy.optimize import Bounds, LinearConstraint, milp

    n = len(pb.need)
    eye, zero = np.eye(n), np.zeros((n, n))
    # Biến: [k, S, E]
    rows = [
        LinearConstraint(np.hstack([np.diag(pb.lot.astype(float)), eye, zero]), lb=pb.need),
        LinearConstraint(np.hstack([np.diag(-pb.lot.astype(float)), zero, eye]), lb=-pb.need),
        LinearConstraint(np.concatenate([pb.cost * pb.lot, np.zeros(2 * n)]), ub=pb.budget),
        LinearConstraint(np.concatenate([pb.lot, np.zeros(2 * n)]), ub=pb.space),
    ]
    result = milp(
        np.concatenate([np.zeros(n), pb.penalty, pb.holding]), constraints=rows,
        integrality=np.concatenate([np.ones(n), np.zeros(2 * n)]),
        bounds=Bounds(0, np.concatenate([pb.max_lots, np.full(2 * n, np.inf)])),
    )
    if result.x is None:
        raise RuntimeError(result.message)
    return np.round(result.x[:n]).astype(int)
