"""CLI and service entrypoint for PriceTrap."""

from __future__ import annotations

import argparse
import os
import sys

from src.database import DEFAULT_CSV_PATH, compute_all_in_memory, sync_csv_to_postgres
from src.ingestion import load_observations_csv
from src.web import create_server


def cmd_report(csv_path: str) -> int:
    records = load_observations_csv(csv_path)
    out = compute_all_in_memory(records)
    print(f"Loaded {len(records)} verified observations across {len(out['normalized'])} products.")
    total_traps = sum(len(v) for v in out["traps"].values())
    total_recs = sum(len(v) for v in out["recommendations"].values())
    greedy_wins = sum(
        1 for recs in out["recommendations"].values() for r in recs if r.greedy_was_suboptimal
    )
    print(f"Bigger-pack traps detected: {total_traps}")
    print(f"Precomputed pack recommendations: {total_recs} (greedy suboptimal in {greedy_wins} scenarios)")
    print("\nTop Bigger-Pack Traps:")
    all_traps = [t for ts in out["traps"].values() for t in ts]
    all_traps.sort(key=lambda t: (-t.extra_cost_for_larger_qty, -t.pct_more_expensive))
    for trap in all_traps[:8]:
        print(
            f"  - {trap.smaller.observation.brand} {trap.smaller.observation.product_name}: "
            f"{trap.larger.pack_label} (₹{trap.larger.normalized_unit_price:.2f} {trap.larger.display_unit}) "
            f"vs {trap.smaller.pack_label} (₹{trap.smaller.normalized_unit_price:.2f} {trap.smaller.display_unit}) "
            f"-> +{trap.pct_more_expensive:.2f}% (extra ₹{trap.extra_cost_for_larger_qty:.2f})"
        )
    print("\nNotable Optimizer Wins vs Greedy Unit-Price Strategy:")
    for slug, recs in out["recommendations"].items():
        for rec in recs:
            if rec.greedy_was_suboptimal:
                print(
                    f"  - {slug} @ {rec.target_quantity_label}: {rec.combination_text} "
                    f"(₹{rec.total_cost:.2f}) vs greedy ₹{rec.greedy_unit_baseline_cost:.2f} "
                    f"-> saves ₹{rec.savings_vs_greedy:.2f}"
                )
    return 0


def cmd_sync(csv_path: str) -> int:
    db_url = os.environ.get("DATABASE_URL", "").strip()
    if not db_url:
        print("ERROR: DATABASE_URL is not set.", file=sys.stderr)
        return 1
    summary = sync_csv_to_postgres(db_url, csv_path)
    print(
        f"Synced to PostgreSQL: {summary.products_synced} products, "
        f"{summary.observations_synced} observations, "
        f"{summary.traps_detected} traps, "
        f"{summary.recommendations_computed} recommendations."
    )
    return 0


def cmd_serve(csv_path: str) -> int:
    db_url = os.environ.get("DATABASE_URL", "").strip()
    if db_url:
        try:
            summary = sync_csv_to_postgres(db_url, csv_path)
            print(
                f"Startup PostgreSQL sync OK: {summary.products_synced} products, "
                f"{summary.observations_synced} observations, "
                f"{summary.traps_detected} traps, "
                f"{summary.recommendations_computed} recommendations."
            )
        except Exception as exc:
            print(f"WARNING: Startup PostgreSQL sync failed (web optimizer still starting): {exc}", file=sys.stderr)
    else:
        print("INFO: DATABASE_URL not set; running web optimizer from CSV without PostgreSQL sync.")

    host = os.environ.get("HOST", "0.0.0.0")
    port = int(os.environ.get("PORT", "8000"))
    server = create_server(host=host, port=port, csv_path=csv_path)
    print(f"PriceTrap listening on http://{host}:{port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="PriceTrap — Grocery Pack Value & Optimizer")
    parser.add_argument("command", nargs="?", default="serve", choices=["report", "sync", "serve"])
    parser.add_argument("--csv", default=str(DEFAULT_CSV_PATH), help="Path to observations CSV")
    args = parser.parse_args()

    if args.command == "report":
        return cmd_report(args.csv)
    if args.command == "sync":
        return cmd_sync(args.csv)
    return cmd_serve(args.csv)


if __name__ == "__main__":
    raise SystemExit(main())
