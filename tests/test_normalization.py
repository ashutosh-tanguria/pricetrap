"""Unit tests for unit conversion and price normalization."""

from decimal import Decimal
import pytest

from src.normalization import (
    NormalizationError,
    compute_normalized_unit_price,
    ensure_compatible_dimensions,
    normalize_quantity,
    to_paise,
)


def test_grams_and_kilograms_conversion():
    g500 = normalize_quantity("500", "g", 1)
    kg1 = normalize_quantity("1", "kg", 1)
    kg125 = normalize_quantity("1.25", "kg", 1)

    assert g500.dimension == "mass"
    assert g500.base_unit == "g"
    assert g500.total_base_quantity == Decimal("500.000")
    assert kg1.total_base_quantity == Decimal("1000.000")
    assert kg125.total_base_quantity == Decimal("1250.000")


def test_millilitres_and_litres_conversion():
    ml200 = normalize_quantity(200, "ml", 1)
    l1 = normalize_quantity(1, "L", 1)
    l5 = normalize_quantity(5, "ltr", 1)

    assert ml200.dimension == "volume"
    assert ml200.base_unit == "mL"
    assert ml200.total_base_quantity == Decimal("200.000")
    assert l1.total_base_quantity == Decimal("1000.000")
    assert l5.total_base_quantity == Decimal("5000.000")


def test_pack_count_normalization():
    multi = normalize_quantity(200, "g", 5)
    assert multi.total_base_quantity == Decimal("1000.000")
    assert multi.pack_label == "200 g (Pack of 5)"

    pieces = normalize_quantity(10, "pcs", 2)
    assert pieces.dimension == "count"
    assert pieces.total_base_quantity == Decimal("20.000")
    assert pieces.display_unit == "per piece"


def test_exact_decimal_unit_price():
    # ₹335.75 for 200 g => ₹167.8750 per 100 g
    up = compute_normalized_unit_price(Decimal("335.75"), Decimal("200"), Decimal("100"))
    assert up == Decimal("167.8750")
    assert to_paise(Decimal("335.75")) == 33575


@pytest.mark.parametrize(
    "qty,unit,pack_count",
    [
        (0, "g", 1),
        (-250, "g", 1),
        ("abc", "g", 1),
        (250, "boxes", 1),
        (250, "g", 0),
        (250, "g", -2),
    ],
)
def test_invalid_or_zero_quantities_rejected(qty, unit, pack_count):
    with pytest.raises(NormalizationError):
        normalize_quantity(qty, unit, pack_count)


def test_missing_or_zero_price_rejected():
    with pytest.raises(NormalizationError):
        compute_normalized_unit_price(Decimal("0"), Decimal("200"), Decimal("100"))
    with pytest.raises(NormalizationError):
        to_paise(Decimal("-10.00"))


def test_incompatible_unit_dimensions_rejected():
    with pytest.raises(NormalizationError):
        ensure_compatible_dimensions({"mass", "volume"}, "mixed-product")
