"""Pricing analysis: unit-price ranking, Bigger Pack Trap Detector, and Discount Reality Check."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal, ROUND_HALF_UP

from src.normalization import (
    NormalizationError,
    compute_normalized_unit_price,
    ensure_compatible_dimensions,
    normalize_quantity,
    to_paise,
)


@dataclass(frozen=True)
class ObservationRecord:
    product_slug: str
    product_name: str
    brand: str
    variant: str
    category: str
    package_quantity: Decimal
    quantity_unit: str
    pack_count: int
    mrp: Decimal | None
    observed_selling_price: Decimal
    price_basis: str
    offer_conditions: str
    retailer_source: str
    source_url: str
    observed_date: date
    currency: str = "INR"
    observation_id: int | None = None


@dataclass(frozen=True)
class NormalizedPriceResult:
    observation: ObservationRecord
    dimension: str
    base_unit: str
    display_unit: str
    display_scale: Decimal
    pack_label: str
    total_base_quantity: Decimal
    price_paise: int
    normalized_unit_price: Decimal
    group_best_unit_price: Decimal
    unit_price_rank: int
    unit_price_gap_pct: Decimal
    discount_from_mrp_amt: Decimal | None
    discount_from_mrp_pct: Decimal | None
    discount_status: str
    is_best_value_in_group: bool


@dataclass(frozen=True)
class BiggerPackTrap:
    product_slug: str
    smaller: NormalizedPriceResult
    larger: NormalizedPriceResult
    pct_more_expensive: Decimal
    extra_cost_for_larger_qty: Decimal


def evaluate_discount(
    mrp: Decimal | None,
    selling_price: Decimal,
    price_basis: str,
) -> tuple[Decimal | None, Decimal | None, str]:
    """Compute honest MRP vs selling-price discount without misrepresenting MRP."""
    if mrp is None:
        return None, None, "mrp_unavailable"
    if mrp <= 0:
        return None, None, "anomalous_mrp"
    if selling_price > mrp:
        return None, None, "anomalous_mrp"

    diff = (mrp - selling_price).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if diff == Decimal("0.00"):
        return Decimal("0.00"), Decimal("0.00"), "no_discount"

    pct = ((diff / mrp) * Decimal("100")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    status = "revised_mrp" if price_basis == "official_revised_mrp" else "discounted"
    return diff, pct, status


def analyze_product_group(observations: list[ObservationRecord]) -> list[NormalizedPriceResult]:
    """Normalize and rank all observations belonging to one comparable product group."""
    if not observations:
        return []

    slug = observations[0].product_slug
    prelim: list[tuple[ObservationRecord, str, str, str, Decimal, str, Decimal, int, Decimal]] = []
    dimensions: set[str] = set()

    for obs in observations:
        if obs.product_slug != slug:
            raise NormalizationError(f"Mixed product slugs in group analysis: {slug} vs {obs.product_slug}")
        nq = normalize_quantity(obs.package_quantity, obs.quantity_unit, obs.pack_count)
        dimensions.add(nq.dimension)
        price_paise = to_paise(obs.observed_selling_price)
        unit_price = compute_normalized_unit_price(
            obs.observed_selling_price,
            nq.total_base_quantity,
            nq.display_scale,
        )
        prelim.append(
            (
                obs,
                nq.dimension,
                nq.base_unit,
                nq.display_unit,
                nq.display_scale,
                nq.pack_label,
                nq.total_base_quantity,
                price_paise,
                unit_price,
            )
        )

    ensure_compatible_dimensions(dimensions, slug)

    best_unit_price = min(item[8] for item in prelim)

    # Sort deterministically by normalized unit price ascending, then smaller total quantity, then pack label
    sorted_prelim = sorted(prelim, key=lambda x: (x[8], x[6], x[5]))

    results: list[NormalizedPriceResult] = []
    current_rank = 0
    last_unit_price: Decimal | None = None

    for idx, item in enumerate(sorted_prelim, start=1):
        obs, dim, base_unit, display_unit, display_scale, pack_label, total_base, paise, unit_price = item
        if last_unit_price is None or unit_price > last_unit_price:
            current_rank = idx
            last_unit_price = unit_price

        gap_pct = (
            ((unit_price - best_unit_price) / best_unit_price) * Decimal("100")
        ).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

        disc_amt, disc_pct, disc_status = evaluate_discount(
            obs.mrp,
            obs.observed_selling_price,
            obs.price_basis,
        )

        results.append(
            NormalizedPriceResult(
                observation=obs,
                dimension=dim,
                base_unit=base_unit,
                display_unit=display_unit,
                display_scale=display_scale,
                pack_label=pack_label,
                total_base_quantity=total_base,
                price_paise=paise,
                normalized_unit_price=unit_price,
                group_best_unit_price=best_unit_price,
                unit_price_rank=current_rank,
                unit_price_gap_pct=gap_pct,
                discount_from_mrp_amt=disc_amt,
                discount_from_mrp_pct=disc_pct,
                discount_status=disc_status,
                is_best_value_in_group=(unit_price == best_unit_price),
            )
        )

    return results


def detect_bigger_pack_traps(normalized: list[NormalizedPriceResult]) -> list[BiggerPackTrap]:
    """Identify every pair where a larger comparable pack costs more per unit than a smaller pack."""
    if len(normalized) < 2:
        return []

    by_size = sorted(normalized, key=lambda r: (r.total_base_quantity, r.normalized_unit_price, r.pack_label))
    traps: list[BiggerPackTrap] = []

    for i, smaller in enumerate(by_size):
        for larger in by_size[i + 1 :]:
            if larger.total_base_quantity <= smaller.total_base_quantity:
                continue
            if larger.dimension != smaller.dimension:
                raise NormalizationError(
                    f"Cannot compare {smaller.dimension} against {larger.dimension} in trap detector"
                )
            if larger.normalized_unit_price > smaller.normalized_unit_price:
                pct_more = (
                    ((larger.normalized_unit_price - smaller.normalized_unit_price) / smaller.normalized_unit_price)
                    * Decimal("100")
                ).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

                equivalent_cost_at_smaller_rate = (
                    smaller.observation.observed_selling_price
                    * (larger.total_base_quantity / smaller.total_base_quantity)
                )
                extra_paid = (
                    larger.observation.observed_selling_price - equivalent_cost_at_smaller_rate
                ).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

                if extra_paid > Decimal("0.00"):
                    traps.append(
                        BiggerPackTrap(
                            product_slug=smaller.observation.product_slug,
                            smaller=smaller,
                            larger=larger,
                            pct_more_expensive=pct_more,
                            extra_cost_for_larger_qty=extra_paid,
                        )
                    )

    traps.sort(key=lambda t: (-t.extra_cost_for_larger_qty, -t.pct_more_expensive, t.smaller.pack_label, t.larger.pack_label))
    return traps
