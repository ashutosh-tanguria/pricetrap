"""Exact dynamic programming pack combination optimizer for PriceTrap."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
from math import ceil, gcd

from src.normalization import (
    NormalizationError,
    compute_normalized_unit_price,
    format_base_quantity,
    from_paise,
    to_paise,
)

MAX_SCALED_DP_STATES = 200_000


@dataclass(frozen=True)
class PackOption:
    pack_label: str
    base_quantity: int  # integer base units (g, mL, or piece)
    price_paise: int
    base_unit: str
    display_scale: Decimal
    dimension: str

    @property
    def price_rupees(self) -> Decimal:
        return from_paise(self.price_paise)

    @property
    def unit_price(self) -> Decimal:
        return compute_normalized_unit_price(
            self.price_rupees,
            Decimal(self.base_quantity),
            self.display_scale,
        )


@dataclass(frozen=True)
class PackSelection:
    pack_label: str
    count: int
    pack_base_quantity: int
    pack_price_paise: int


@dataclass(frozen=True)
class OptimizationResult:
    target_quantity_base: int
    target_quantity_label: str
    exact_only: bool
    max_budget: Decimal | None
    is_feasible: bool
    infeasibility_reason: str
    selections: tuple[PackSelection, ...]
    combination_text: str
    total_packs: int
    actual_purchased_base: int
    excess_quantity_base: int
    total_cost_paise: int | None
    total_cost: Decimal | None
    effective_unit_price: Decimal | None
    largest_pack_baseline_cost: Decimal | None
    smallest_pack_baseline_cost: Decimal | None
    cheapest_single_pack_baseline_cost: Decimal | None
    greedy_unit_baseline_cost: Decimal | None
    savings_vs_largest_pack: Decimal | None
    savings_vs_greedy: Decimal | None
    greedy_was_suboptimal: bool
    explanation: str


def _dedupe_latest_packs(packs: list[PackOption]) -> list[PackOption]:
    """Keep the cheapest price for identical (pack_label, base_quantity) if duplicates appear."""
    best: dict[tuple[str, int], PackOption] = {}
    for p in packs:
        key = (p.pack_label, p.base_quantity)
        if key not in best or p.price_paise < best[key].price_paise:
            best[key] = p
    return sorted(best.values(), key=lambda p: (p.base_quantity, p.price_paise, p.pack_label))


def _format_combination(selections: tuple[PackSelection, ...]) -> str:
    return " + ".join(f"{s.count} × {s.pack_label}" for s in selections)


def _single_pack_baseline(
    pack: PackOption,
    target_qty: int,
    exact_only: bool,
    max_budget_paise: int | None,
) -> int | None:
    if exact_only:
        if target_qty % pack.base_quantity != 0:
            return None
        count = target_qty // pack.base_quantity
    else:
        count = ceil(target_qty / pack.base_quantity)
    cost = count * pack.price_paise
    if max_budget_paise is not None and cost > max_budget_paise:
        return None
    return cost


def _greedy_unit_price_baseline(
    packs: list[PackOption],
    target_qty: int,
    exact_only: bool,
    max_budget_paise: int | None,
) -> int | None:
    """Naive shopper strategy: repeatedly pick the lowest unit-price pack until remaining qty is covered."""
    ranked = sorted(packs, key=lambda p: (p.unit_price, -p.base_quantity, p.price_paise, p.pack_label))
    remaining = target_qty
    cost = 0

    if exact_only:
        for p in ranked:
            if p.base_quantity <= remaining:
                cnt = remaining // p.base_quantity
                cost += cnt * p.price_paise
                remaining -= cnt * p.base_quantity
        if remaining != 0:
            return None
    else:
        # Take as many full units of best unit-price pack as fit without exceeding target,
        # then cover the remainder with the single lowest unit-price pack (or smallest cost single pack?
        # Standard greedy-by-unit-price takes the best unit-price pack repeatedly until covered).
        best = ranked[0]
        cnt = ceil(target_qty / best.base_quantity)
        cost = cnt * best.price_paise

        # Also check a slightly smarter greedy: fill with best unit-price while <= remaining,
        # then finish remainder with the cheapest single pack >= remainder.
        rem = target_qty
        cost_hybrid = 0
        for p in ranked:
            if p.base_quantity <= rem:
                c = rem // p.base_quantity
                cost_hybrid += c * p.price_paise
                rem -= c * p.base_quantity
        if rem > 0:
            covers = [p for p in packs if p.base_quantity >= rem]
            if covers:
                finisher = min(covers, key=lambda p: (p.price_paise, p.base_quantity))
                cost_hybrid += finisher.price_paise
                rem = 0
            else:
                smallest = min(packs, key=lambda p: p.base_quantity)
                c = ceil(rem / smallest.base_quantity)
                cost_hybrid += c * smallest.price_paise
                rem = 0
        # Use the pure greedy-by-unit-price cost (always picking best unit-price pack)
        # only if hybrid didn't do better; wait—taking the pure greedy-by-unit-price is the
        # clearest, textbook baseline ("always buy the pack with the lowest ₹/100g").
        # Keep pure greedy-by-unit-price so the baseline definition is 100% unambiguous!
        _ = cost_hybrid

    if max_budget_paise is not None and cost > max_budget_paise:
        return None
    return cost


def optimize_pack_combination(
    packs: list[PackOption],
    target_quantity_base: int,
    exact_only: bool = False,
    max_budget: Decimal | None = None,
) -> OptimizationResult:
    """Find the mathematically optimal lowest-cost feasible pack combination via exact DP.

    Deterministic tie-breaking:
      1. Lowest total cost (integer paise)
      2. Lowest excess quantity (actual_qty - target_qty)
      3. Fewest total packs
      4. Lexicographically smallest pack breakdown
    """
    if not packs:
        raise NormalizationError("At least one pack option is required for optimization.")
    if not isinstance(target_quantity_base, int) or isinstance(target_quantity_base, bool) or target_quantity_base <= 0:
        raise NormalizationError(f"target_quantity_base must be a positive integer, got {target_quantity_base!r}")

    dimensions = {p.dimension for p in packs}
    if len(dimensions) > 1:
        raise NormalizationError(f"Incompatible pack dimensions in optimizer: {sorted(dimensions)}")
    base_units = {p.base_unit for p in packs}
    if len(base_units) > 1:
        raise NormalizationError(f"Incompatible base units in optimizer: {sorted(base_units)}")

    base_unit = packs[0].base_unit
    display_scale = packs[0].display_scale
    target_label = format_base_quantity(target_quantity_base, base_unit)

    max_budget_paise: int | None = None
    if max_budget is not None:
        if max_budget <= 0:
            return OptimizationResult(
                target_quantity_base=target_quantity_base,
                target_quantity_label=target_label,
                exact_only=exact_only,
                max_budget=max_budget,
                is_feasible=False,
                infeasibility_reason="Budget must be greater than zero.",
                selections=(),
                combination_text="",
                total_packs=0,
                actual_purchased_base=0,
                excess_quantity_base=0,
                total_cost_paise=None,
                total_cost=None,
                effective_unit_price=None,
                largest_pack_baseline_cost=None,
                smallest_pack_baseline_cost=None,
                cheapest_single_pack_baseline_cost=None,
                greedy_unit_baseline_cost=None,
                savings_vs_largest_pack=None,
                savings_vs_greedy=None,
                greedy_was_suboptimal=False,
                explanation="Infeasible: budget must be positive.",
            )
        max_budget_paise = to_paise(max_budget)

    clean_packs = _dedupe_latest_packs(packs)
    for p in clean_packs:
        if p.base_quantity <= 0 or p.price_paise <= 0:
            raise NormalizationError(f"Invalid pack option: {p}")

    # Scale quantities by GCD to shrink DP table safely without losing exactness.
    step = target_quantity_base
    for p in clean_packs:
        step = gcd(step, p.base_quantity)

    scaled_target = target_quantity_base // step
    scaled_sizes = [p.base_quantity // step for p in clean_packs]
    max_scaled_pack = max(scaled_sizes)

    # Any optimal solution with >= target never needs quantity >= target + max_pack_size.
    upper_limit = scaled_target if exact_only else scaled_target + max_scaled_pack - 1
    if upper_limit > MAX_SCALED_DP_STATES:
        raise NormalizationError(
            f"Target quantity {target_quantity_base} {base_unit} exceeds optimizer safety limit."
        )

    # DP state at quantity q: (cost_paise, pack_count, breakdown_tuple)
    # breakdown_tuple stores counts aligned to clean_packs in descending pack-size order for deterministic display.
    ordered_packs = sorted(clean_packs, key=lambda p: (-p.base_quantity, p.price_paise, p.pack_label))
    ordered_scaled = [p.base_quantity // step for p in ordered_packs]
    n_packs = len(ordered_packs)

    dp: list[tuple[int, int, tuple[int, ...]] | None] = [None] * (upper_limit + 1)
    dp[0] = (0, 0, (0,) * n_packs)

    for q in range(1, upper_limit + 1):
        best_state: tuple[int, int, tuple[int, ...]] | None = None
        for idx, pack in enumerate(ordered_packs):
            sz = ordered_scaled[idx]
            if sz <= q and dp[q - sz] is not None:
                prev_cost, prev_count, prev_counts = dp[q - sz]  # type: ignore[misc]
                cand_cost = prev_cost + pack.price_paise
                if max_budget_paise is not None and cand_cost > max_budget_paise:
                    continue
                cand_count = prev_count + 1
                cand_counts = list(prev_counts)
                cand_counts[idx] += 1
                cand_state = (cand_cost, cand_count, tuple(cand_counts))
                if best_state is None or cand_state < best_state:
                    best_state = cand_state
        dp[q] = best_state

    # Pick best feasible quantity in [scaled_target, upper_limit]
    best_q: int | None = None
    best_key: tuple[int, int, int, tuple[int, ...]] | None = None

    start_q = scaled_target
    end_q = scaled_target if exact_only else upper_limit
    for q in range(start_q, end_q + 1):
        state = dp[q]
        if state is None:
            continue
        cost, count, counts = state
        excess = (q - scaled_target) * step
        key = (cost, excess, count, counts)
        if best_key is None or key < best_key:
            best_key = key
            best_q = q

    if best_q is None or best_key is None:
        reason = (
            f"No exact pack combination matches {target_label}"
            if exact_only
            else f"No pack combination satisfies {target_label}"
        )
        if max_budget is not None:
            reason += f" within budget ₹{max_budget:.2f}."
        else:
            reason += "."
        return OptimizationResult(
            target_quantity_base=target_quantity_base,
            target_quantity_label=target_label,
            exact_only=exact_only,
            max_budget=max_budget,
            is_feasible=False,
            infeasibility_reason=reason,
            selections=(),
            combination_text="",
            total_packs=0,
            actual_purchased_base=0,
            excess_quantity_base=0,
            total_cost_paise=None,
            total_cost=None,
            effective_unit_price=None,
            largest_pack_baseline_cost=None,
            smallest_pack_baseline_cost=None,
            cheapest_single_pack_baseline_cost=None,
            greedy_unit_baseline_cost=None,
            savings_vs_largest_pack=None,
            savings_vs_greedy=None,
            greedy_was_suboptimal=False,
            explanation=reason,
        )

    opt_cost_paise, excess_base, total_packs, opt_counts = best_key
    actual_base = best_q * step
    opt_cost_rs = from_paise(opt_cost_paise)
    eff_unit_price = compute_normalized_unit_price(opt_cost_rs, Decimal(actual_base), display_scale)

    selections = tuple(
        PackSelection(
            pack_label=ordered_packs[i].pack_label,
            count=opt_counts[i],
            pack_base_quantity=ordered_packs[i].base_quantity,
            pack_price_paise=ordered_packs[i].price_paise,
        )
        for i in range(n_packs)
        if opt_counts[i] > 0
    )
    combo_text = _format_combination(selections)

    # Clear, feasible-only baselines
    largest_pack = max(ordered_packs, key=lambda p: (p.base_quantity, -p.price_paise))
    smallest_pack = min(ordered_packs, key=lambda p: (p.base_quantity, p.price_paise))
    cheapest_pack = min(ordered_packs, key=lambda p: (p.price_paise, -p.base_quantity))

    largest_base_paise = _single_pack_baseline(largest_pack, target_quantity_base, exact_only, max_budget_paise)
    smallest_base_paise = _single_pack_baseline(smallest_pack, target_quantity_base, exact_only, max_budget_paise)
    cheapest_base_paise = _single_pack_baseline(cheapest_pack, target_quantity_base, exact_only, max_budget_paise)
    greedy_base_paise = _greedy_unit_price_baseline(ordered_packs, target_quantity_base, exact_only, max_budget_paise)

    largest_cost = from_paise(largest_base_paise) if largest_base_paise is not None else None
    smallest_cost = from_paise(smallest_base_paise) if smallest_base_paise is not None else None
    cheapest_cost = from_paise(cheapest_base_paise) if cheapest_base_paise is not None else None
    greedy_cost = from_paise(greedy_base_paise) if greedy_base_paise is not None else None

    savings_largest = (
        (largest_cost - opt_cost_rs).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        if largest_cost is not None and largest_cost >= opt_cost_rs
        else None
    )
    savings_greedy = (
        (greedy_cost - opt_cost_rs).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        if greedy_cost is not None and greedy_cost >= opt_cost_rs
        else None
    )
    greedy_suboptimal = greedy_cost is not None and greedy_cost > opt_cost_rs

    parts = [
        f"Buy {combo_text} for ₹{opt_cost_rs:.2f} (total {format_base_quantity(actual_base, base_unit)}"
        + (f", {format_base_quantity(excess_base, base_unit)} extra)." if excess_base > 0 else ", exact match).")
    ]
    if savings_largest is not None and savings_largest > 0:
        parts.append(f"Saves ₹{savings_largest:.2f} compared to buying only the largest pack ({largest_pack.pack_label}).")
    if greedy_suboptimal and savings_greedy is not None:
        parts.append(
            f"Beats greedy lowest-unit-price buying by ₹{savings_greedy:.2f} by avoiding unnecessary pack overshoot."
        )

    return OptimizationResult(
        target_quantity_base=target_quantity_base,
        target_quantity_label=target_label,
        exact_only=exact_only,
        max_budget=max_budget,
        is_feasible=True,
        infeasibility_reason="",
        selections=selections,
        combination_text=combo_text,
        total_packs=total_packs,
        actual_purchased_base=actual_base,
        excess_quantity_base=excess_base,
        total_cost_paise=opt_cost_paise,
        total_cost=opt_cost_rs,
        effective_unit_price=eff_unit_price,
        largest_pack_baseline_cost=largest_cost,
        smallest_pack_baseline_cost=smallest_cost,
        cheapest_single_pack_baseline_cost=cheapest_cost,
        greedy_unit_baseline_cost=greedy_cost,
        savings_vs_largest_pack=savings_largest,
        savings_vs_greedy=savings_greedy,
        greedy_was_suboptimal=greedy_suboptimal,
        explanation=" ".join(parts),
    )


def default_target_quantities(base_unit: str, pack_sizes: list[int]) -> list[int]:
    """Generate practical household shopping targets for precomputed Metabase planner rows."""
    if base_unit == "g":
        candidates = [200, 400, 500, 700, 1000, 1200, 1500, 2000, 2500]
    elif base_unit == "mL":
        candidates = [200, 500, 900, 1000, 1400, 2000, 3000, 5000]
    else:
        candidates = [1, 2, 4, 6, 10]
    max_reasonable = max(pack_sizes) * 2
    return [q for q in candidates if q <= max_reasonable]
