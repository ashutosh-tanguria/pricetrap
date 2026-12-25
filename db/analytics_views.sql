-- Metabase-ready analytics views for PriceTrap — Shopping Decision Centre.

CREATE OR REPLACE VIEW pricetrap.v_dashboard_summary AS
SELECT
    (SELECT COUNT(*) FROM pricetrap.products) AS products_analyzed,
    (SELECT COUNT(*) FROM pricetrap.product_observations) AS comparable_observations,
    (SELECT COUNT(DISTINCT product_id) FROM pricetrap.bigger_pack_traps) AS products_with_traps,
    (SELECT COUNT(*) FROM pricetrap.bigger_pack_traps) AS total_bigger_pack_traps,
    (SELECT COALESCE(MAX(unit_price_gap_pct), 0) FROM pricetrap.normalized_prices) AS max_unit_price_gap_pct,
    (SELECT COALESCE(MAX(extra_cost_for_larger_qty), 0) FROM pricetrap.bigger_pack_traps) AS max_single_trap_overpay_inr,
    (SELECT COUNT(*) FROM pricetrap.purchase_recommendations WHERE greedy_was_suboptimal) AS greedy_suboptimal_scenarios,
    (SELECT MAX(observed_date) FROM pricetrap.product_observations) AS last_observation_date,
    (SELECT MAX(computed_at) FROM pricetrap.normalized_prices) AS last_computed_at;

CREATE OR REPLACE VIEW pricetrap.v_best_value_finder AS
SELECT
    p.product_slug,
    p.brand || ' — ' || p.product_name || ' (' || p.variant || ')' AS product_label,
    p.brand,
    p.category,
    o.pack_label,
    n.total_base_quantity,
    p.base_unit,
    o.observed_selling_price AS price_inr,
    o.mrp AS mrp_inr,
    ROUND(n.normalized_unit_price, 2) AS unit_price_inr,
    p.display_unit,
    n.unit_price_rank,
    n.unit_price_gap_pct AS pct_above_best,
    n.is_best_value_in_group,
    o.price_basis,
    o.retailer_source,
    o.observed_date
FROM pricetrap.normalized_prices n
JOIN pricetrap.product_observations o ON o.id = n.observation_id
JOIN pricetrap.products p ON p.id = n.product_id
ORDER BY p.category, p.brand, p.product_name, n.unit_price_rank, n.total_base_quantity;

CREATE OR REPLACE VIEW pricetrap.v_bigger_pack_traps AS
SELECT
    p.product_slug,
    p.brand || ' — ' || p.product_name AS product_label,
    p.category,
    t.smaller_pack_label,
    t.smaller_price AS smaller_price_inr,
    ROUND(t.smaller_unit_price, 2) AS smaller_unit_price_inr,
    t.larger_pack_label,
    t.larger_price AS larger_price_inr,
    ROUND(t.larger_unit_price, 2) AS larger_unit_price_inr,
    p.display_unit,
    t.pct_more_expensive,
    t.extra_cost_for_larger_qty AS extra_paid_inr,
    t.retailer_source,
    t.observed_date
FROM pricetrap.bigger_pack_traps t
JOIN pricetrap.products p ON p.id = t.product_id
ORDER BY t.extra_cost_for_larger_qty DESC, t.pct_more_expensive DESC;

CREATE OR REPLACE VIEW pricetrap.v_smart_purchase_planner AS
SELECT
    p.product_slug,
    p.brand || ' — ' || p.product_name || ' (' || p.variant || ')' AS product_label,
    p.category,
    r.target_quantity_base,
    r.target_quantity_label,
    p.base_unit,
    r.recommended_combination,
    r.recommended_pack_count,
    r.actual_purchased_base,
    r.excess_quantity_base,
    r.total_cost AS optimal_cost_inr,
    ROUND(r.effective_unit_price, 2) AS effective_unit_price_inr,
    p.display_unit,
    r.largest_pack_baseline_cost AS largest_pack_only_inr,
    r.smallest_pack_baseline_cost AS smallest_pack_only_inr,
    r.greedy_unit_baseline_cost AS greedy_unit_price_inr,
    r.savings_vs_largest_pack AS saved_vs_largest_inr,
    r.savings_vs_greedy AS saved_vs_greedy_inr,
    r.greedy_was_suboptimal,
    r.explanation
FROM pricetrap.purchase_recommendations r
JOIN pricetrap.products p ON p.id = r.product_id
WHERE r.is_feasible = true
ORDER BY p.brand, p.product_name, r.target_quantity_base;

CREATE OR REPLACE VIEW pricetrap.v_discount_reality_check AS
SELECT
    p.product_slug,
    p.brand || ' — ' || p.product_name AS product_label,
    o.pack_label,
    o.price_basis,
    o.mrp AS mrp_inr,
    o.observed_selling_price AS selling_price_inr,
    n.discount_from_mrp_amt AS discount_inr,
    n.discount_from_mrp_pct AS discount_pct,
    n.discount_status,
    ROUND(n.normalized_unit_price, 2) AS unit_price_inr,
    ROUND(n.group_best_unit_price, 2) AS group_best_unit_price_inr,
    p.display_unit,
    n.unit_price_gap_pct AS pct_worse_than_best_pack,
    o.offer_conditions,
    o.retailer_source,
    o.observed_date
FROM pricetrap.normalized_prices n
JOIN pricetrap.product_observations o ON o.id = n.observation_id
JOIN pricetrap.products p ON p.id = n.product_id
ORDER BY p.brand, p.product_name, n.unit_price_rank;

CREATE OR REPLACE VIEW pricetrap.v_data_sources AS
SELECT
    o.retailer_source,
    p.brand,
    p.product_name,
    p.category,
    o.price_basis,
    COUNT(*) AS pack_variants,
    MIN(o.observed_date) AS first_observed,
    MAX(o.observed_date) AS last_observed,
    MIN(o.source_url) AS sample_source_url
FROM pricetrap.product_observations o
JOIN pricetrap.products p ON p.id = o.product_id
GROUP BY o.retailer_source, p.brand, p.product_name, p.category, o.price_basis
ORDER BY o.retailer_source, p.brand, p.product_name;
