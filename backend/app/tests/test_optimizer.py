import numpy as np
import pytest

from backend.app.services.optimizer import Problem, exact, genetic_search, greedy


def random_problem(seed, n=19, lot=1, budget_share=0.5, space_share=None):
    rng = np.random.default_rng(seed)
    price = rng.choice([7, 12, 20, 23, 30, 35], n) * 1e6
    cost = price * 0.7
    pb = Problem(
        need=rng.uniform(-10, 90, n), cost=cost, penalty=rng.choice([1, 1.2, 1.5], n) * (price - cost),
        holding=0.2 * cost * 7 / 365, lot=np.full(n, lot), budget=1.0, space=10**9,
    )
    quantity = pb.max_lots * pb.lot
    pb.budget = budget_share * float((quantity * cost).sum())
    if space_share:
        pb.space = int(quantity.sum() * space_share)
    return pb


@pytest.mark.parametrize("seed", range(4))
@pytest.mark.parametrize("lot", [1, 5])
@pytest.mark.parametrize("space", [None, 0.6])
def test_ga_feasible_and_near_optimal(seed, lot, space):
    pb = random_problem(seed, lot=lot, space_share=space)
    manual = greedy(pb, np.arange(19) % 3)
    best, _ = genetic_search(pb, seeds=[manual])
    assert pb.feasible(best) and pb.feasible(manual)
    assert (best >= 0).all() and (best <= pb.max_lots).all()
    optimum = pb.objective(exact(pb))
    assert optimum - 1 <= pb.objective(best) <= pb.objective(manual) + 1e-6
    assert pb.objective(best) <= optimum * 1.01


def test_enough_budget_orders_everything():
    pb = random_problem(1, budget_share=1.0)
    assert (genetic_search(pb)[0] == pb.max_lots).all()


def test_edge_cases():
    pb = random_problem(1)
    pb.space = 0
    assert genetic_search(pb)[0].sum() == 0
    pb = random_problem(1)
    pb.budget = 1.0
    assert genetic_search(pb)[0].sum() == 0
    pb = random_problem(1)
    pb.need = -np.ones(19)
    pb.__post_init__()
    assert genetic_search(pb)[0].sum() == 0
    one = random_problem(3, n=1)
    assert one.feasible(genetic_search(one)[0])


def test_same_seed_same_answer():
    a, b = (genetic_search(random_problem(2))[0] for _ in range(2))
    assert (a == b).all()
