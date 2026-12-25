"""Unit tests for Bigger Pack Trap Detector and Discount Reality Check."""

from datetime import date
from decimal import Decimal
import pytest

from src.normalization import NormalizationError
from src.pricing import (
    ObservationRecord,
    analyze_product_group,
    detect_bigger_pack_traps,
    evaluate_discount,
)


def _obs(slug, qty, unit, pack_count, price, mrp=None, basis="retail_selling_price"):
    return ObservationRecord(
        product_slug=slug,
        product_name="Test Product",
        brand="TestBrand",
        variant="Standard",
        category="Test",
        package_quantity=Decimal(str(qty)),
        quantity_unit=unit,
        pack_count=pack_count,
        mrp=Decimal(str(mrp)) if mrp is not None else None,
        observed_selling_price=Decimal(str(price)),
        price_basis=basis,
        offer_conditions="",
        retailer_source="Test Store",
        source_url="https://example.com/item",
        observed_date=date(2026, 12, 25),
    )


def test_detects_genuine_bigger_pack_trap():
    # Synthetic test fixture: 1 kg pack is ₹1100 (₹110/100g), 2x1 kg bundle is ₹2480 (₹124/100g)
    rows = [
        _obs("demo-almonds", 1, "kg", 1, "1100.00", "1350.00"),
        _obs("demo-almonds", 1, "kg", 2, "2480.00", "2700.00"),
    ]
    norm = analyze_product_group(rows)
    traps = detect_bigger_pack_traps(norm)

    assert len(traps) == 1
    assert traps[0].smaller.pack_label == "1 kg"
    assert traps[0].larger.pack_label == "1 kg (Pack of 2)"
    assert traps[0].extra_cost_for_larger_qty == Decimal("280.00")
    assert traps[0].pct_more_expensive == Decimal("12.73")


def test_reports_zero_traps_when_bigger_pack_is_actually_cheaper():
    rows = [
        _obs("demo-ghee", 200, "ml", 1, "185.00"),
        _obs("demo-ghee", 500, "ml", 1, "443.00"),
        _obs("demo-ghee", 1, "l", 1, "835.00"),
    ]
    norm = analyze_product_group(rows)
    traps = detect_bigger_pack_traps(norm)
    assert traps == []


def test_rejects_mixed_mass_and_volume_in_same_group():
    rows = [
        _obs("bad-mix", 500, "g", 1, "200.00"),
        _obs("bad-mix", 1, "l", 1, "380.00"),
    ]
    with pytest.raises(NormalizationError):
        analyze_product_group(rows)


def test_discount_reality_check_cases():
    assert evaluate_discount(Decimal("1000.00"), Decimal("850.00"), "retail_selling_price") == (
        Decimal("150.00"),
        Decimal("15.00"),
        "discounted",
    )
    assert evaluate_discount(Decimal("250.00"), Decimal("250.00"), "official_mrp") == (
        Decimal("0.00"),
        Decimal("0.00"),
        "no_discount",
    )
    assert evaluate_discount(None, Decimal("443.00"), "retail_selling_price") == (
        None,
        None,
        "mrp_unavailable",
    )
    assert evaluate_discount(Decimal("275.00"), Decimal("299.00"), "retail_selling_price") == (
        None,
        None,
        "anomalous_mrp",
    )
    assert evaluate_discount(Decimal("449.00"), Decimal("420.00"), "official_revised_mrp") == (
        Decimal("29.00"),
        Decimal("6.46"),
        "revised_mrp",
    )
