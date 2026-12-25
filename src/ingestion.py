"""CSV ingestion and strict validation for PriceTrap observations."""

from __future__ import annotations

import csv
from datetime import date
from pathlib import Path

from src.normalization import NormalizationError, normalize_quantity, parse_decimal
from src.pricing import ObservationRecord

REQUIRED_COLUMNS = {
    "product_slug",
    "product_name",
    "brand",
    "variant",
    "category",
    "package_quantity",
    "quantity_unit",
    "pack_count",
    "mrp",
    "observed_selling_price",
    "price_basis",
    "offer_conditions",
    "retailer_source",
    "source_url",
    "observed_date",
    "currency",
}

VALID_PRICE_BASES = {"retail_selling_price", "official_revised_mrp", "official_mrp"}


def load_observations_csv(csv_path: str | Path) -> list[ObservationRecord]:
    """Read, validate, and deduplicate observations from CSV."""
    path = Path(csv_path)
    if not path.exists():
        raise FileNotFoundError(f"Observations CSV not found: {path}")

    records: list[ObservationRecord] = []
    seen_keys: dict[tuple[str, str, str, int, str, date], ObservationRecord] = {}

    with path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None:
            raise NormalizationError("CSV file is empty or missing a header row.")
        missing = REQUIRED_COLUMNS - set(reader.fieldnames)
        if missing:
            raise NormalizationError(f"CSV missing required columns: {sorted(missing)}")

        for line_num, row in enumerate(reader, start=2):
            try:
                slug = (row["product_slug"] or "").strip()
                name = (row["product_name"] or "").strip()
                brand = (row["brand"] or "").strip()
                variant = (row["variant"] or "").strip()
                category = (row["category"] or "").strip()
                unit = (row["quantity_unit"] or "").strip()
                price_basis = (row["price_basis"] or "").strip()
                retailer = (row["retailer_source"] or "").strip()
                source_url = (row["source_url"] or "").strip()
                currency = (row["currency"] or "INR").strip().upper()
                offer_conditions = (row["offer_conditions"] or "").strip()

                if not all([slug, name, brand, variant, category, unit, retailer, source_url]):
                    raise NormalizationError("Missing required text metadata field.")
                if price_basis not in VALID_PRICE_BASES:
                    raise NormalizationError(f"Invalid price_basis {price_basis!r}")
                if not (source_url.startswith("http://") or source_url.startswith("https://") or source_url.startswith("local:")):
                    raise NormalizationError(f"Invalid source_url {source_url!r}")

                qty = parse_decimal(row["package_quantity"], "package_quantity", required=True)
                assert qty is not None
                pack_count = int((row["pack_count"] or "").strip())
                mrp = parse_decimal(row["mrp"], "mrp", required=False)
                selling_price = parse_decimal(row["observed_selling_price"], "observed_selling_price", required=True)
                assert selling_price is not None
                if selling_price <= 0:
                    raise NormalizationError("observed_selling_price must be positive.")

                obs_date = date.fromisoformat((row["observed_date"] or "").strip())
                # Validate unit + quantity + pack_count immediately
                normalize_quantity(qty, unit, pack_count)

                rec = ObservationRecord(
                    product_slug=slug,
                    product_name=name,
                    brand=brand,
                    variant=variant,
                    category=category,
                    package_quantity=qty,
                    quantity_unit=unit,
                    pack_count=pack_count,
                    mrp=mrp,
                    observed_selling_price=selling_price,
                    price_basis=price_basis,
                    offer_conditions=offer_conditions,
                    retailer_source=retailer,
                    source_url=source_url,
                    observed_date=obs_date,
                    currency=currency,
                )
            except Exception as exc:
                raise NormalizationError(f"Row {line_num} validation failed: {exc}") from exc

            natural_key = (
                rec.product_slug,
                str(rec.package_quantity),
                rec.quantity_unit.lower(),
                rec.pack_count,
                rec.retailer_source,
                rec.observed_date,
            )
            seen_keys[natural_key] = rec

    records.extend(seen_keys.values())
    return records
