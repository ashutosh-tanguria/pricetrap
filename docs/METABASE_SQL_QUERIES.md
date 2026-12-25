# Metabase Dashboard Setup — PriceTrap Shopping Decision Centre

Connect Metabase to the private PostgreSQL database (`linkdrop-db`) using:

- **Host:** `<EXACT_POSTGRES_CONTAINER_NAME>` (copied via the copy button in Selfhost.dev → `linkdrop-db` → Logs → Resource usage → Measure now)
- **Port:** `5432`
- **Database name:** `appdb`
- **Username:** `pricetrap_reader` (if read-only role created) or `appuser`
- **Password:** `<DB_PASSWORD>`

> Tip: If your database user has role-creation permission, create a restricted read-only role for Metabase first:
> ```sql
> CREATE ROLE pricetrap_reader LOGIN PASSWORD '<STRONG_READONLY_PASSWORD>';
> GRANT USAGE ON SCHEMA pricetrap TO pricetrap_reader;
> GRANT SELECT ON ALL TABLES IN SCHEMA pricetrap TO pricetrap_reader;
> ALTER DEFAULT PRIVILEGES IN SCHEMA pricetrap GRANT SELECT ON TABLES TO pricetrap_reader;
> ```
> If Selfhost.dev's managed user does not allow `CREATE ROLE`, connect with `appuser` and query only the `pricetrap.*` views below.

## Dashboard Cards (Native SQL Questions)

### 1. Top KPI Cards (Single-Value Number Cards)

- **Products Analyzed:**
  ```sql
  SELECT products_analyzed FROM pricetrap.v_dashboard_summary;
  ```
- **Comparable Observations:**
  ```sql
  SELECT comparable_observations FROM pricetrap.v_dashboard_summary;
  ```
- **Bigger-Pack Traps Found:**
  ```sql
  SELECT total_bigger_pack_traps FROM pricetrap.v_dashboard_summary;
  ```
- **Highest Overpay on One Trap (₹):**
  ```sql
  SELECT max_single_trap_overpay_inr FROM pricetrap.v_dashboard_summary;
  ```
- **Last Observation Date:**
  ```sql
  SELECT last_observation_date FROM pricetrap.v_dashboard_summary;
  ```

### 2. Best Value Finder (Table + Bar Chart)

```sql
SELECT
  product_label AS "Product",
  pack_label AS "Pack Size",
  price_inr AS "Price (₹)",
  unit_price_inr AS "Unit Price (₹)",
  display_unit AS "Unit",
  unit_price_rank AS "Rank",
  pct_above_best AS "% Above Best",
  retailer_source AS "Source"
FROM pricetrap.v_best_value_finder
WHERE 1=1
  [[AND product_slug = {{product_slug}}]]
ORDER BY product_label, unit_price_rank;
```

### 3. Bigger Pack Trap Detector (Table + Bar Chart of Extra Paid ₹)

```sql
SELECT
  product_label AS "Product",
  smaller_pack_label AS "Smaller Pack",
  smaller_unit_price_inr AS "Smaller Unit Price (₹)",
  larger_pack_label AS "Larger Pack (Trap)",
  larger_unit_price_inr AS "Larger Unit Price (₹)",
  display_unit AS "Unit",
  pct_more_expensive AS "% More Expensive",
  extra_paid_inr AS "Extra Paid (₹)",
  retailer_source AS "Source",
  observed_date AS "Observed"
FROM pricetrap.v_bigger_pack_traps
ORDER BY extra_paid_inr DESC;
```

### 4. Smart Purchase Planner (Filterable by Product & Target Quantity)

```sql
SELECT
  product_label AS "Product",
  target_quantity_label AS "Target Qty",
  recommended_combination AS "Best Pack Combination",
  optimal_cost_inr AS "Best Cost (₹)",
  effective_unit_price_inr AS "Effective Unit Cost (₹)",
  display_unit AS "Unit",
  excess_quantity_base AS "Extra Qty",
  largest_pack_only_inr AS "Largest-Pack Only (₹)",
  greedy_unit_price_inr AS "Greedy Unit-Price (₹)",
  saved_vs_largest_inr AS "Saved vs Largest (₹)",
  saved_vs_greedy_inr AS "Saved vs Greedy (₹)",
  explanation AS "Why This Wins"
FROM pricetrap.v_smart_purchase_planner
WHERE 1=1
  [[AND product_slug = {{product_slug}}]]
  [[AND target_quantity_base = {{target_quantity_base}}]]
ORDER BY product_label, target_quantity_base;
```

### 5. Discount Reality Check (Table)

```sql
SELECT
  product_label AS "Product",
  pack_label AS "Pack Size",
  price_basis AS "Price Type",
  mrp_inr AS "MRP (₹)",
  selling_price_inr AS "Observed Price (₹)",
  discount_pct AS "MRP Discount (%)",
  discount_status AS "Discount Status",
  unit_price_inr AS "Unit Price (₹)",
  pct_worse_than_best_pack AS "% Worse Than Best Pack",
  offer_conditions AS "Notes"
FROM pricetrap.v_discount_reality_check
ORDER BY product_label, unit_price_inr;
```

### 6. Data Sources (Table)

```sql
SELECT
  retailer_source AS "Source",
  brand AS "Brand",
  product_name AS "Product",
  category AS "Category",
  price_basis AS "Price Type",
  pack_variants AS "Packs Checked",
  last_observed AS "Date Observed",
  sample_source_url AS "Source URL"
FROM pricetrap.v_data_sources;
```
