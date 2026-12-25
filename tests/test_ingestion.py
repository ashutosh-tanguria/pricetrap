"""Tests for CSV ingestion, deduplication, real dataset sanity, and web endpoints."""

import json
import threading
import urllib.request
from pathlib import Path

from src.database import DEFAULT_CSV_PATH, compute_all_in_memory
from src.ingestion import load_observations_csv
from src.web import create_server


def test_real_dataset_loads_and_computes_cleanly():
    records = load_observations_csv(DEFAULT_CSV_PATH)
    assert len(records) == 40
    out = compute_all_in_memory(records)
    assert len(out["normalized"]) == 8
    # Confirm non-trap groups report 0 traps honestly
    assert out["traps"]["dabur-honey"] == []
    assert out["traps"]["patanjali-cow-ghee"] == []
    # Confirm genuine traps exist where larger packs actually cost more per unit
    assert len(out["traps"]["happilo-whole-cashews"]) > 0
    assert len(out["traps"]["pintola-all-natural-pb-creamy"]) > 0


def test_duplicate_rows_are_deduplicated_idempotently(tmp_path: Path):
    original = DEFAULT_CSV_PATH.read_text(encoding="utf-8").splitlines()
    dup_file = tmp_path / "dup.csv"
    dup_file.write_text("\n".join(original + [original[1], original[2]]) + "\n", encoding="utf-8")

    records = load_observations_csv(dup_file)
    assert len(records) == 40


def test_web_companion_endpoints():
    server = create_server(host="127.0.0.1", port=0)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/healthz", timeout=5) as r:
            assert r.status == 200
            assert r.read().decode("utf-8") == "ok"

        with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=5) as r:
            assert r.status == 200
            body = r.read().decode("utf-8")
            assert "PriceTrap" in body

        with urllib.request.urlopen(
            f"http://127.0.0.1:{port}/api/optimize?product=pintola-classic-pb-creamy&target=1200",
            timeout=5,
        ) as r:
            assert r.status == 200
            payload = json.loads(r.read().decode("utf-8"))
            assert payload["is_feasible"] is True
            assert payload["total_cost_inr"] == "463.00"
            assert payload["greedy_was_suboptimal"] is True
    finally:
        server.shutdown()
        server.server_close()
