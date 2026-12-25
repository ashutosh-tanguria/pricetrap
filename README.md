# PriceTrap

**Are you actually saving money?**

PriceTrap is a small grocery value checker and smart pack optimizer built with Python, PostgreSQL, and Metabase on Selfhost.dev.

When you buy everyday groceries like almonds, cashews, peanut butter, honey, or ghee, bigger packs and multi-pack bundles are often assumed to be cheaper per gram or per millilitre. Using 40 real product prices observed across 8 everyday grocery product groups, PriceTrap normalizes unit prices, flags genuine bigger-pack traps, checks whether listed MRP discounts actually give the best value, and computes the exact lowest-cost pack combination for any target quantity.

## What It Does

1. **Unit Price Normalization** — Converts `g`/`kg` to price per 100 g and `mL`/`L` to price per 100 mL using exact `Decimal` arithmetic (and integer paise in the optimizer). Refuses to mix mass and volume.
2. **Bigger Pack Trap Detector** — Finds pairs where a larger pack or multi-pack bundle costs more per normalized unit than a smaller pack of the same product, and reports the extra rupees paid.
3. **Discount Reality Check** — Compares MRP vs observed selling price honestly without treating official MRP tables as store discounts, and flags anomalous MRPs where a store lists a compare-at price below its selling price.
4. **Smart Pack Combination Optimizer** — Exact dynamic programming solver that finds the cheapest feasible pack combination for a required quantity (with optional budget cap and exact-quantity mode), using deterministic tie-breaking (lowest cost, lowest excess, fewest packs) and comparing against largest-pack-only and greedy unit-price baselines.
5. **Metabase Shopping Decision Centre** — Pre-built PostgreSQL views (`pricetrap.v_*`) power a public Metabase dashboard, paired with a tiny live web calculator (`GET /` and `GET /api/optimize`) for custom target quantities.

## Repository Layout

```text
pricetrap/
├── main.py                     # CLI: report, sync, serve
├── requirements.txt            # psycopg[binary], pytest
├── .env.example
├── data/
│   ├── observations.csv        # 40 verified observations (2026-12-25)
│   └── sources.md              # Source URLs and collection notes
├── db/
│   ├── schema.sql              # Isolated pricetrap schema and tables
│   └── analytics_views.sql     # Metabase views
├── docs/
│   └── METABASE_SQL_QUERIES.md # Ready-to-paste SQL for Metabase cards
├── src/
│   ├── normalization.py        # Unit conversions & Decimal/paise helpers
│   ├── pricing.py              # Ranking, trap detector, discount check
│   ├── optimizer.py            # Exact DP pack combination solver
│   ├── ingestion.py            # CSV validation & deduplication
│   ├── database.py             # Idempotent PostgreSQL sync pipeline
│   └── web.py                  # Lightweight live optimizer web UI + API
└── tests/
    ├── test_normalization.py
    ├── test_pricing.py
    ├── test_optimizer.py       # Includes brute-force oracle verification
    └── test_ingestion.py
```

## Run Locally

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# Run all automated tests
pytest -v

# Preview analysis in terminal without a database
python main.py report

# Sync schema, real observations, recommendations, and views into PostgreSQL
cp .env.example .env            # edit DATABASE_URL
set -a && source .env && set +a
python main.py sync

# Start the lightweight web optimizer (syncs to Postgres on startup if DATABASE_URL is set)
python main.py serve
```

## Deploy on Selfhost.dev

1. Keep this app in the same Selfhost.dev `assessment` project alongside Linkdrop, PostgreSQL (`linkdrop-db`), and Metabase.
2. Add a GitHub service pointing to this repository using Nixpacks, with start command `python main.py serve` and port `8000`.
3. Set `DATABASE_URL` using the exact private PostgreSQL container hostname copied from **linkdrop-db → Logs → Resource usage → Measure now**:

   ```text
   DATABASE_URL=postgresql://<DB_USER>:<URL_ENCODED_PASSWORD>@<EXACT_CONTAINER_NAME>:5432/<DB_NAME>
   ```

4. On startup, PriceTrap creates the isolated `pricetrap` schema (without touching Linkdrop's `public.links` table), upserts all observations idempotently, computes traps and optimal pack combinations, and creates the `pricetrap.v_*` views for Metabase.
5. Connect Metabase to the same private PostgreSQL container and build the dashboard from `docs/METABASE_SQL_QUERIES.md`.
