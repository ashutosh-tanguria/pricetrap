-- PriceTrap isolated PostgreSQL schema.
-- Kept in its own schema so it never mixes with Linkdrop's public.links table.

CREATE SCHEMA IF NOT EXISTS pricetrap;

CREATE TABLE IF NOT EXISTS pricetrap.products (
    id              bigserial PRIMARY KEY,
    product_slug    text NOT NULL UNIQUE,
    product_name    text NOT NULL,
    brand           text NOT NULL,
    variant         text NOT NULL,
    category        text NOT NULL,
    unit_dimension  text NOT NULL CHECK (unit_dimension IN ('mass', 'volume', 'count')),
    base_unit       text NOT NULL CHECK (base_unit IN ('g', 'mL', 'piece')),
    display_unit    text NOT NULL,
    created_at      timestamptz NOT NULL DEFAULT now(),
    updated_at      timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS pricetrap.product_observations (
    id                      bigserial PRIMARY KEY,
    product_id              bigint NOT NULL REFERENCES pricetrap.products(id) ON DELETE CASCADE,
    package_quantity        numeric(12, 3) NOT NULL CHECK (package_quantity > 0),
    quantity_unit           text NOT NULL,
    pack_count              integer NOT NULL CHECK (pack_count > 0),
    pack_label              text NOT NULL,
    mrp                     numeric(12, 2),
    observed_selling_price  numeric(12, 2) NOT NULL CHECK (observed_selling_price > 0),
    price_basis             text NOT NULL CHECK (price_basis IN ('retail_selling_price', 'official_revised_mrp', 'official_mrp')),
    offer_conditions        text NOT NULL DEFAULT '',
    retailer_source         text NOT NULL,
    source_url              text NOT NULL,
    observed_date           date NOT NULL,
    currency                text NOT NULL DEFAULT 'INR',
    created_at              timestamptz NOT NULL DEFAULT now(),
    updated_at              timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT uq_pricetrap_observation UNIQUE (
        product_id,
        package_quantity,
        quantity_unit,
        pack_count,
        retailer_source,
        observed_date
    )
);

CREATE TABLE IF NOT EXISTS pricetrap.normalized_prices (
    observation_id          bigint PRIMARY KEY REFERENCES pricetrap.product_observations(id) ON DELETE CASCADE,
    product_id              bigint NOT NULL REFERENCES pricetrap.products(id) ON DELETE CASCADE,
    total_base_quantity     numeric(14, 3) NOT NULL CHECK (total_base_quantity > 0),
    base_unit               text NOT NULL,
    display_unit            text NOT NULL,
    price_paise             integer NOT NULL CHECK (price_paise > 0),
    normalized_unit_price   numeric(12, 4) NOT NULL CHECK (normalized_unit_price > 0),
    group_best_unit_price   numeric(12, 4) NOT NULL CHECK (group_best_unit_price > 0),
    unit_price_rank         integer NOT NULL CHECK (unit_price_rank > 0),
    unit_price_gap_pct      numeric(8, 2) NOT NULL,
    discount_from_mrp_amt   numeric(12, 2),
    discount_from_mrp_pct   numeric(8, 2),
    discount_status         text NOT NULL CHECK (discount_status IN ('discounted', 'no_discount', 'mrp_unavailable', 'anomalous_mrp', 'revised_mrp')),
    is_best_value_in_group  boolean NOT NULL DEFAULT false,
    computed_at             timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS pricetrap.bigger_pack_traps (
    id                          bigserial PRIMARY KEY,
    product_id                  bigint NOT NULL REFERENCES pricetrap.products(id) ON DELETE CASCADE,
    smaller_observation_id      bigint NOT NULL REFERENCES pricetrap.product_observations(id) ON DELETE CASCADE,
    larger_observation_id       bigint NOT NULL REFERENCES pricetrap.product_observations(id) ON DELETE CASCADE,
    smaller_pack_label          text NOT NULL,
    larger_pack_label           text NOT NULL,
    smaller_base_qty            numeric(14, 3) NOT NULL,
    larger_base_qty             numeric(14, 3) NOT NULL,
    smaller_price               numeric(12, 2) NOT NULL,
    larger_price                numeric(12, 2) NOT NULL,
    smaller_unit_price          numeric(12, 4) NOT NULL,
    larger_unit_price           numeric(12, 4) NOT NULL,
    pct_more_expensive          numeric(8, 2) NOT NULL,
    extra_cost_for_larger_qty   numeric(12, 2) NOT NULL,
    retailer_source             text NOT NULL,
    observed_date               date NOT NULL,
    computed_at                 timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT uq_pricetrap_trap_pair UNIQUE (smaller_observation_id, larger_observation_id)
);

CREATE TABLE IF NOT EXISTS pricetrap.purchase_recommendations (
    id                              bigserial PRIMARY KEY,
    product_id                      bigint NOT NULL REFERENCES pricetrap.products(id) ON DELETE CASCADE,
    target_quantity_base            integer NOT NULL CHECK (target_quantity_base > 0),
    target_quantity_label           text NOT NULL,
    exact_only                      boolean NOT NULL DEFAULT false,
    max_budget                      numeric(12, 2),
    is_feasible                     boolean NOT NULL,
    infeasibility_reason            text NOT NULL DEFAULT '',
    recommended_combination         text NOT NULL DEFAULT '',
    recommended_pack_count          integer NOT NULL DEFAULT 0,
    actual_purchased_base           integer NOT NULL DEFAULT 0,
    excess_quantity_base            integer NOT NULL DEFAULT 0,
    total_cost                      numeric(12, 2),
    effective_unit_price            numeric(12, 4),
    largest_pack_baseline_cost      numeric(12, 2),
    smallest_pack_baseline_cost     numeric(12, 2),
    greedy_unit_baseline_cost       numeric(12, 2),
    savings_vs_largest_pack         numeric(12, 2),
    savings_vs_greedy               numeric(12, 2),
    greedy_was_suboptimal           boolean NOT NULL DEFAULT false,
    explanation                     text NOT NULL DEFAULT '',
    computed_at                     timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT uq_pricetrap_rec UNIQUE (product_id, target_quantity_base, exact_only)
);

CREATE INDEX IF NOT EXISTS idx_pricetrap_obs_product ON pricetrap.product_observations(product_id);
CREATE INDEX IF NOT EXISTS idx_pricetrap_norm_product ON pricetrap.normalized_prices(product_id);
CREATE INDEX IF NOT EXISTS idx_pricetrap_traps_product ON pricetrap.bigger_pack_traps(product_id);
CREATE INDEX IF NOT EXISTS idx_pricetrap_recs_product ON pricetrap.purchase_recommendations(product_id);
