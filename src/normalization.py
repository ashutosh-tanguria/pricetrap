"""Unit normalization and monetary precision helpers for PriceTrap."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

UNIT_MAP: dict[str, tuple[str, str, str, Decimal, Decimal]] = {
    # unit_key: (dimension, base_unit, display_unit, factor_to_base, display_scale)
    "g": ("mass", "g", "per 100 g", Decimal("1"), Decimal("100")),
    "gm": ("mass", "g", "per 100 g", Decimal("1"), Decimal("100")),
    "gram": ("mass", "g", "per 100 g", Decimal("1"), Decimal("100")),
    "grams": ("mass", "g", "per 100 g", Decimal("1"), Decimal("100")),
    "kg": ("mass", "g", "per 100 g", Decimal("1000"), Decimal("100")),
    "kilogram": ("mass", "g", "per 100 g", Decimal("1000"), Decimal("100")),
    "kilograms": ("mass", "g", "per 100 g", Decimal("1000"), Decimal("100")),
    "ml": ("volume", "mL", "per 100 mL", Decimal("1"), Decimal("100")),
    "millilitre": ("volume", "mL", "per 100 mL", Decimal("1"), Decimal("100")),
    "millilitres": ("volume", "mL", "per 100 mL", Decimal("1"), Decimal("100")),
    "milliliter": ("volume", "mL", "per 100 mL", Decimal("1"), Decimal("100")),
    "milliliters": ("volume", "mL", "per 100 mL", Decimal("1"), Decimal("100")),
    "l": ("volume", "mL", "per 100 mL", Decimal("1000"), Decimal("100")),
    "ltr": ("volume", "mL", "per 100 mL", Decimal("1000"), Decimal("100")),
    "litre": ("volume", "mL", "per 100 mL", Decimal("1000"), Decimal("100")),
    "litres": ("volume", "mL", "per 100 mL", Decimal("1000"), Decimal("100")),
    "liter": ("volume", "mL", "per 100 mL", Decimal("1000"), Decimal("100")),
    "liters": ("volume", "mL", "per 100 mL", Decimal("1000"), Decimal("100")),
    "piece": ("count", "piece", "per piece", Decimal("1"), Decimal("1")),
    "pieces": ("count", "piece", "per piece", Decimal("1"), Decimal("1")),
    "pc": ("count", "piece", "per piece", Decimal("1"), Decimal("1")),
    "pcs": ("count", "piece", "per piece", Decimal("1"), Decimal("1")),
    "count": ("count", "piece", "per piece", Decimal("1"), Decimal("1")),
    "unit": ("count", "piece", "per piece", Decimal("1"), Decimal("1")),
    "units": ("count", "piece", "per piece", Decimal("1"), Decimal("1")),
}


class NormalizationError(ValueError):
    """Raised when a product quantity, unit, or price cannot be normalized safely."""


@dataclass(frozen=True)
class NormalizedQuantity:
    dimension: str
    base_unit: str
    display_unit: str
    total_base_quantity: Decimal
    display_scale: Decimal
    pack_label: str


def parse_decimal(value: str | int | float | Decimal | None, field_name: str, required: bool = True) -> Decimal | None:
    if value is None or (isinstance(value, str) and value.strip() == ""):
        if required:
            raise NormalizationError(f"Missing required decimal field: {field_name}")
        return None
    try:
        dec = Decimal(str(value).strip())
    except (InvalidOperation, ValueError) as exc:
        raise NormalizationError(f"Invalid decimal value for {field_name}: {value!r}") from exc
    if not dec.is_finite():
        raise NormalizationError(f"Non-finite decimal value for {field_name}: {value!r}")
    return dec


def to_paise(amount: Decimal) -> int:
    if amount <= 0:
        raise NormalizationError(f"Price must be positive, got {amount}")
    return int((amount * Decimal("100")).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def from_paise(paise: int) -> Decimal:
    return (Decimal(paise) / Decimal("100")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def format_quantity_number(qty: Decimal) -> str:
    normalized = qty.normalize()
    text = format(normalized, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text


def format_pack_label(package_quantity: Decimal, quantity_unit: str, pack_count: int) -> str:
    clean_unit = quantity_unit.strip()
    qty_str = format_quantity_number(package_quantity)
    base = f"{qty_str} {clean_unit}"
    if pack_count > 1:
        return f"{base} (Pack of {pack_count})"
    return base


def format_base_quantity(base_qty: int | Decimal, base_unit: str) -> str:
    qty = Decimal(base_qty)
    if base_unit == "g" and qty >= 1000 and qty % 100 == 0:
        return f"{format_quantity_number(qty / Decimal('1000'))} kg"
    if base_unit == "mL" and qty >= 1000 and qty % 100 == 0:
        return f"{format_quantity_number(qty / Decimal('1000'))} L"
    return f"{format_quantity_number(qty)} {base_unit}"


def normalize_quantity(
    package_quantity: str | int | float | Decimal,
    quantity_unit: str,
    pack_count: int = 1,
) -> NormalizedQuantity:
    qty = parse_decimal(package_quantity, "package_quantity", required=True)
    assert qty is not None
    if qty <= 0:
        raise NormalizationError(f"package_quantity must be positive, got {qty}")

    if not isinstance(pack_count, int) or isinstance(pack_count, bool) or pack_count <= 0:
        raise NormalizationError(f"pack_count must be a positive integer, got {pack_count!r}")

    unit_key = (quantity_unit or "").strip().lower()
    if unit_key not in UNIT_MAP:
        raise NormalizationError(f"Unsupported quantity unit: {quantity_unit!r}")

    dimension, base_unit, display_unit, factor, display_scale = UNIT_MAP[unit_key]
    total_base = (qty * factor * Decimal(pack_count)).quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)
    if total_base <= 0:
        raise NormalizationError("Normalized total quantity must be positive.")

    return NormalizedQuantity(
        dimension=dimension,
        base_unit=base_unit,
        display_unit=display_unit,
        total_base_quantity=total_base,
        display_scale=display_scale,
        pack_label=format_pack_label(qty, quantity_unit, pack_count),
    )


def compute_normalized_unit_price(
    selling_price: Decimal,
    total_base_quantity: Decimal,
    display_scale: Decimal,
) -> Decimal:
    if selling_price <= 0:
        raise NormalizationError(f"selling_price must be positive, got {selling_price}")
    if total_base_quantity <= 0:
        raise NormalizationError(f"total_base_quantity must be positive, got {total_base_quantity}")
    if display_scale <= 0:
        raise NormalizationError(f"display_scale must be positive, got {display_scale}")
    unit_price = (selling_price * display_scale) / total_base_quantity
    return unit_price.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)


def ensure_compatible_dimensions(dimensions: set[str], product_slug: str) -> str:
    if not dimensions:
        raise NormalizationError(f"No unit dimensions found for product {product_slug}")
    if len(dimensions) > 1:
        raise NormalizationError(
            f"Incompatible unit dimensions {sorted(dimensions)} mixed in product group {product_slug!r}"
        )
    return next(iter(dimensions))
