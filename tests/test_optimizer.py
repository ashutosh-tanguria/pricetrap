"""Unit and brute-force oracle tests for the Smart Pack Combination Optimizer."""

from decimal import Decimal
from itertools import product
from math import ceil
import pytest

from src.normalization import NormalizationError
from src.optimizer import PackOption, optimize_pack_combination


def _pack(label: str, qty: int, price_rs: str, base_unit: str = "g", dim: str = "mass") -> PackOption:
    paise = int((Decimal(price_rs) * 100).to_integral_value())
    return PackOption(
        pack_label=label,
        base_quantity=qty,
        price_paise=paise,
        base_unit=base_unit,
        display_scale=Decimal("100") if base_unit in {"g", "mL"} else Decimal("1"),
        dimension=dim,
    )


def brute_force_oracle(packs: list[PackOption], target: int, exact_only: bool = False, max_budget_paise: int | None = None):
    """Exhaustive enumeration oracle for small synthetic instances."""
    ordered = sorted(packs, key=lambda p: (-p.base_quantity, p.price_paise, p.pack_label))
    max_counts = [ceil(target / p.base_quantity) + 1 for p in ordered]
    best = None

    for counts in product(*(range(m + 1) for m in max_counts)):
        total_qty = sum(c * p.base_quantity for c, p in zip(counts, ordered))
        if exact_only and total_qty != target:
            continue
        if not exact_only and total_qty < target:
            continue
        cost = sum(c * p.price_paise for c, p in zip(counts, ordered))
        if max_budget_paise is not None and cost > max_budget_paise:
            continue
        excess = total_qty - target
        pack_cnt = sum(counts)
        key = (cost, excess, pack_cnt, counts)
        if best is None or key < best:
            best = key

    return best


def test_matches_brute_force_oracle_on_synthetic_cases():
    packs = [
        _pack("200 g", 200, "89.00"),
        _pack("350 g", 350, "150.00"),
        _pack("500 g", 500, "210.00"),
        _pack("1 kg", 1000, "374.00"),
        _pack("1.25 kg", 1250, "492.00"),
    ]
    for target in [200, 350, 400, 600, 700, 1000, 1200, 1350, 1500]:
        for exact_only in [False, True]:
            oracle = brute_force_oracle(packs, target, exact_only=exact_only)
            res = optimize_pack_combination(packs, target_quantity_base=target, exact_only=exact_only)
            if oracle is None:
                assert res.is_feasible is False
            else:
                assert res.is_feasible is True
                assert res.total_cost_paise == oracle[0]
                assert res.excess_quantity_base == oracle[1]
                assert res.total_packs == oracle[2]


def test_greedy_unit_price_fails_due_to_overshoot():
    # 2.5 kg has lowest unit price (₹33.60/100g), but for a 1200 g target:
    # greedy buys 1 x 2.5 kg (₹840), while optimal buys 1 kg + 200 g = ₹463 (exact match)!
    packs = [
        _pack("200 g", 200, "89.00"),
        _pack("1 kg", 1000, "374.00"),
        _pack("1.25 kg", 1250, "492.00"),
        _pack("2.5 kg", 2500, "840.00"),
    ]
    res = optimize_pack_combination(packs, target_quantity_base=1200)
    assert res.is_feasible is True
    assert res.total_cost == Decimal("463.00")
    assert res.excess_quantity_base == 0
    assert res.combination_text == "1 × 1 kg + 1 × 200 g"
    assert res.greedy_unit_baseline_cost == Decimal("840.00")
    assert res.greedy_was_suboptimal is True
    assert res.savings_vs_greedy == Decimal("377.00")


def test_exact_vs_minimum_quantity_and_budget_infeasibility():
    packs = [
        _pack("200 g", 200, "92.00"),
        _pack("350 g", 350, "164.00"),
    ]
    # 300 g exact is impossible with 200 g and 350 g
    exact_res = optimize_pack_combination(packs, target_quantity_base=300, exact_only=True)
    assert exact_res.is_feasible is False

    # 300 g minimum buys 1 x 350 g (₹164) rather than 2 x 200 g (₹184)
    min_res = optimize_pack_combination(packs, target_quantity_base=300, exact_only=False)
    assert min_res.is_feasible is True
    assert min_res.total_cost == Decimal("164.00")
    assert min_res.excess_quantity_base == 50

    # Budget too tight -> infeasible
    tight = optimize_pack_combination(packs, target_quantity_base=300, max_budget=Decimal("100.00"))
    assert tight.is_feasible is False


def test_deterministic_tie_breaking_and_input_validation():
    # Two ways to reach 400 g at ₹200: 1 x 400 g vs 2 x 200 g -> prefers fewer packs (1 x 400 g)
    packs = [
        _pack("200 g", 200, "100.00"),
        _pack("400 g", 400, "200.00"),
    ]
    r1 = optimize_pack_combination(packs, target_quantity_base=400)
    r2 = optimize_pack_combination(list(reversed(packs)), target_quantity_base=400)
    assert r1 == r2
    assert r1.total_packs == 1
    assert r1.combination_text == "1 × 400 g"

    # Mixed dimensions rejected
    with pytest.raises(NormalizationError):
        optimize_pack_combination(
            [_pack("200 g", 200, "100.00", "g", "mass"), _pack("200 mL", 200, "100.00", "mL", "volume")],
            target_quantity_base=200,
        )
