"""PostgreSQL persistence and analytics sync pipeline for PriceTrap."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from src.ingestion import load_observations_csv
from src.normalization import ensure_compatible_dimensions, normalize_quantity
from src.optimizer import PackOption, default_target_quantities, optimize_pack_combination
from src.pricing import ObservationRecord, analyze_product_group, detect_bigger_pack_traps

ROOT_DIR = Path(__file__).resolve().parent.parent
SCHEMA_SQL_PATH = ROOT_DIR / "db" / "schema.sql"
VIEWS_SQL_PATH = ROOT_DIR / "db" / "analytics_views.sql"
DEFAULT_CSV_PATH = ROOT_DIR / "data" / "observations.csv"


@dataclass(frozen=True)
class SyncSummary:
    products_synced: int
    observations_synced: int
    traps_detected: int
    recommendations_computed: int


def compute_all_in_memory(records: list[ObservationRecord]) -> dict[str, Any]:
    """Run normalization, trap detection, and recommendation generation purely in memory."""
    grouped: dict[str, list[ObservationRecord]] = defaultdict(list)
    for rec in records:
        grouped[rec.product_slug].append(rec)

    normalized_by_slug = {}
    traps_by_slug = {}
    recs_by_slug = {}
    pack_options_by_slug = {}

    for slug, group in sorted(grouped.items()):
        norm = analyze_product_group(group)
        traps = detect_bigger_pack_traps(norm)
        pack_options = [
            PackOption(
                pack_label=item.pack_label,
                base_quantity=int(item.total_base_quantity),
                price_paise=item.price_paise,
                base_unit=item.base_unit,
                display_scale=item.display_scale,
                dimension=item.dimension,
            )
            for item in norm
        ]
        targets = default_target_quantities(norm[0].base_unit, [p.base_quantity for p in pack_options])
        recs = [optimize_pack_combination(pack_options, target_quantity_base=t) for t in targets]

        normalized_by_slug[slug] = norm
        traps_by_slug[slug] = traps
        recs_by_slug[slug] = recs
        pack_options_by_slug[slug] = pack_options

    return {
        "normalized": normalized_by_slug,
        "traps": traps_by_slug,
        "recommendations": recs_by_slug,
        "pack_options": pack_options_by_slug,
    }


def sync_csv_to_postgres(database_url: str, csv_path: str | Path = DEFAULT_CSV_PATH) -> SyncSummary:
    """Apply schema, idempotently upsert observations, compute analytics, and refresh SQL views."""
    import psycopg

    records = load_observations_csv(csv_path)
    grouped: dict[str, list[ObservationRecord]] = defaultdict(list)
    for rec in records:
        grouped[rec.product_slug].append(rec)

    schema_sql = SCHEMA_SQL_PATH.read_text(encoding="utf-8")
    views_sql = VIEWS_SQL_PATH.read_text(encoding="utf-8")

    total_traps = 0
    total_recs = 0

    with psycopg.connect(database_url, autocommit=False) as conn:
        with conn.cursor() as cur:
            cur.execute(schema_sql)

            product_ids: dict[str, int] = {}
            obs_ids_by_slug: dict[str, list[ObservationRecord]] = defaultdict(list)

            for slug, group in sorted(grouped.items()):
                sample = group[0]
                dims = set()
                sample_nq = None
                for rec in group:
                    nq = normalize_quantity(rec.package_quantity, rec.quantity_unit, rec.pack_count)
                    dims.add(nq.dimension)
                    sample_nq = nq
                dim = ensure_compatible_dimensions(dims, slug)
                assert sample_nq is not None

                cur.execute(
                    """
                    INSERT INTO pricetrap.products
                        (product_slug, product_name, brand, variant, category, unit_dimension, base_unit, display_unit)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (product_slug) DO UPDATE SET
                        product_name = EXCLUDED.product_name,
                        brand = EXCLUDED.brand,
                        variant = EXCLUDED.variant,
                        category = EXCLUDED.category,
                        unit_dimension = EXCLUDED.unit_dimension,
                        base_unit = EXCLUDED.base_unit,
                        display_unit = EXCLUDED.display_unit,
                        updated_at = now()
                    RETURNING id
                    """,
                    (
                        slug,
                        sample.product_name,
                        sample.brand,
                        sample.variant,
                        sample.category,
                        dim,
                        sample_nq.base_unit,
                        sample_nq.display_unit,
                    ),
                )
                product_id = int(cur.fetchone()[0])
                product_ids[slug] = product_id

                for rec in group:
                    nq = normalize_quantity(rec.package_quantity, rec.quantity_unit, rec.pack_count)
                    cur.execute(
                        """
                        INSERT INTO pricetrap.product_observations (
                            product_id, package_quantity, quantity_unit, pack_count, pack_label,
                            mrp, observed_selling_price, price_basis, offer_conditions,
                            retailer_source, source_url, observed_date, currency
                        )
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                        ON CONFLICT (product_id, package_quantity, quantity_unit, pack_count, retailer_source, observed_date)
                        DO UPDATE SET
                            pack_label = EXCLUDED.pack_label,
                            mrp = EXCLUDED.mrp,
                            observed_selling_price = EXCLUDED.observed_selling_price,
                            price_basis = EXCLUDED.price_basis,
                            offer_conditions = EXCLUDED.offer_conditions,
                            source_url = EXCLUDED.source_url,
                            currency = EXCLUDED.currency,
                            updated_at = now()
                        RETURNING id
                        """,
                        (
                            product_id,
                            rec.package_quantity,
                            rec.quantity_unit,
                            rec.pack_count,
                            nq.pack_label,
                            rec.mrp,
                            rec.observed_selling_price,
                            rec.price_basis,
                            rec.offer_conditions,
                            rec.retailer_source,
                            rec.source_url,
                            rec.observed_date,
                            rec.currency,
                        ),
                    )
                    obs_id = int(cur.fetchone()[0])
                    obs_ids_by_slug[slug].append(
                        ObservationRecord(
                            product_slug=rec.product_slug,
                            product_name=rec.product_name,
                            brand=rec.brand,
                            variant=rec.variant,
                            category=rec.category,
                            package_quantity=rec.package_quantity,
                            quantity_unit=rec.quantity_unit,
                            pack_count=rec.pack_count,
                            mrp=rec.mrp,
                            observed_selling_price=rec.observed_selling_price,
                            price_basis=rec.price_basis,
                            offer_conditions=rec.offer_conditions,
                            retailer_source=rec.retailer_source,
                            source_url=rec.source_url,
                            observed_date=rec.observed_date,
                            currency=rec.currency,
                            observation_id=obs_id,
                        )
                    )

            # Refresh derived analytics tables cleanly within the same transaction
            cur.execute("DELETE FROM pricetrap.bigger_pack_traps")
            cur.execute("DELETE FROM pricetrap.purchase_recommendations")
            cur.execute("DELETE FROM pricetrap.normalized_prices")

            for slug, obs_list in sorted(obs_ids_by_slug.items()):
                product_id = product_ids[slug]
                norm_list = analyze_product_group(obs_list)

                for item in norm_list:
                    cur.execute(
                        """
                        INSERT INTO pricetrap.normalized_prices (
                            observation_id, product_id, total_base_quantity, base_unit, display_unit,
                            price_paise, normalized_unit_price, group_best_unit_price, unit_price_rank,
                            unit_price_gap_pct, discount_from_mrp_amt, discount_from_mrp_pct,
                            discount_status, is_best_value_in_group
                        )
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                        """,
                        (
                            item.observation.observation_id,
                            product_id,
                            item.total_base_quantity,
                            item.base_unit,
                            item.display_unit,
                            item.price_paise,
                            item.normalized_unit_price,
                            item.group_best_unit_price,
                            item.unit_price_rank,
                            item.unit_price_gap_pct,
                            item.discount_from_mrp_amt,
                            item.discount_from_mrp_pct,
                            item.discount_status,
                            item.is_best_value_in_group,
                        ),
                    )

                traps = detect_bigger_pack_traps(norm_list)
                total_traps += len(traps)
                for trap in traps:
                    cur.execute(
                        """
                        INSERT INTO pricetrap.bigger_pack_traps (
                            product_id, smaller_observation_id, larger_observation_id,
                            smaller_pack_label, larger_pack_label,
                            smaller_base_qty, larger_base_qty,
                            smaller_price, larger_price,
                            smaller_unit_price, larger_unit_price,
                            pct_more_expensive, extra_cost_for_larger_qty,
                            retailer_source, observed_date
                        )
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                        """,
                        (
                            product_id,
                            trap.smaller.observation.observation_id,
                            trap.larger.observation.observation_id,
                            trap.smaller.pack_label,
                            trap.larger.pack_label,
                            trap.smaller.total_base_quantity,
                            trap.larger.total_base_quantity,
                            trap.smaller.observation.observed_selling_price,
                            trap.larger.observation.observed_selling_price,
                            trap.smaller.normalized_unit_price,
                            trap.larger.normalized_unit_price,
                            trap.pct_more_expensive,
                            trap.extra_cost_for_larger_qty,
                            trap.larger.observation.retailer_source,
                            trap.larger.observation.observed_date,
                        ),
                    )

                pack_options = [
                    PackOption(
                        pack_label=item.pack_label,
                        base_quantity=int(item.total_base_quantity),
                        price_paise=item.price_paise,
                        base_unit=item.base_unit,
                        display_scale=item.display_scale,
                        dimension=item.dimension,
                    )
                    for item in norm_list
                ]
                targets = default_target_quantities(norm_list[0].base_unit, [p.base_quantity for p in pack_options])
                for target_qty in targets:
                    rec = optimize_pack_combination(pack_options, target_quantity_base=target_qty)
                    total_recs += 1
                    cur.execute(
                        """
                        INSERT INTO pricetrap.purchase_recommendations (
                            product_id, target_quantity_base, target_quantity_label, exact_only, max_budget,
                            is_feasible, infeasibility_reason, recommended_combination, recommended_pack_count,
                            actual_purchased_base, excess_quantity_base, total_cost, effective_unit_price,
                            largest_pack_baseline_cost, smallest_pack_baseline_cost, greedy_unit_baseline_cost,
                            savings_vs_largest_pack, savings_vs_greedy, greedy_was_suboptimal, explanation
                        )
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                        """,
                        (
                            product_id,
                            rec.target_quantity_base,
                            rec.target_quantity_label,
                            rec.exact_only,
                            rec.max_budget,
                            rec.is_feasible,
                            rec.infeasibility_reason,
                            rec.combination_text,
                            rec.total_packs,
                            rec.actual_purchased_base,
                            rec.excess_quantity_base,
                            rec.total_cost,
                            rec.effective_unit_price,
                            rec.largest_pack_baseline_cost,
                            rec.smallest_pack_baseline_cost,
                            rec.greedy_unit_baseline_cost,
                            rec.savings_vs_largest_pack,
                            rec.savings_vs_greedy,
                            rec.greedy_was_suboptimal,
                            rec.explanation,
                        ),
                    )

            cur.execute(views_sql)
        conn.commit()

    return SyncSummary(
        products_synced=len(grouped),
        observations_synced=len(records),
        traps_detected=total_traps,
        recommendations_computed=total_recs,
    )
