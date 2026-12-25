"""Lightweight stdlib web companion for live custom-quantity pack optimization."""

from __future__ import annotations

import html
import json
import os
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from src.database import DEFAULT_CSV_PATH, compute_all_in_memory
from src.ingestion import load_observations_csv
from src.normalization import NormalizationError, parse_decimal
from src.optimizer import optimize_pack_combination


def _decimal_str(val: Decimal | None) -> str | None:
    return f"{val:.2f}" if val is not None else None


def create_server(host: str = "0.0.0.0", port: int = 8000, csv_path=DEFAULT_CSV_PATH) -> ThreadingHTTPServer:
    records = load_observations_csv(csv_path)
    state = compute_all_in_memory(records)
    metabase_url = os.environ.get("METABASE_PUBLIC_URL", "").strip()

    products_meta = {}
    for slug, norm_list in state["normalized"].items():
        sample = norm_list[0]
        products_meta[slug] = {
            "slug": slug,
            "label": f"{sample.observation.brand} — {sample.observation.product_name} ({sample.observation.variant})",
            "base_unit": sample.base_unit,
            "display_unit": sample.display_unit,
            "packs": [
                {
                    "pack_label": item.pack_label,
                    "base_qty": int(item.total_base_quantity),
                    "price_inr": f"{item.observation.observed_selling_price:.2f}",
                    "unit_price_inr": f"{item.normalized_unit_price:.2f}",
                }
                for item in norm_list
            ],
        }

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args) -> None:  # noqa: A002
            print(f"[pricetrap-web] {self.address_string()} - {format % args}")

        def _send(self, status: int, content_type: str, body: str) -> None:
            encoded = body.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(encoded)))
            self.end_headers()
            self.wfile.write(encoded)

        def do_GET(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            if parsed.path == "/healthz":
                self._send(200, "text/plain; charset=utf-8", "ok")
                return

            if parsed.path == "/api/optimize":
                params = parse_qs(parsed.query)
                slug = (params.get("product", [""])[0]).strip()
                target_raw = (params.get("target", [""])[0]).strip()
                budget_raw = (params.get("budget", [""])[0]).strip()
                exact_only = (params.get("exact", ["0"])[0]).strip() in {"1", "true", "yes"}

                if slug not in state["pack_options"]:
                    self._send(400, "application/json", json.dumps({"error": "Unknown product slug."}))
                    return
                try:
                    target_qty = int(target_raw)
                    max_budget = parse_decimal(budget_raw, "budget", required=False) if budget_raw else None
                    res = optimize_pack_combination(
                        state["pack_options"][slug],
                        target_quantity_base=target_qty,
                        exact_only=exact_only,
                        max_budget=max_budget,
                    )
                except (ValueError, NormalizationError) as exc:
                    self._send(400, "application/json", json.dumps({"error": str(exc)}))
                    return

                payload = {
                    "product": slug,
                    "target_quantity_base": res.target_quantity_base,
                    "target_quantity_label": res.target_quantity_label,
                    "exact_only": res.exact_only,
                    "is_feasible": res.is_feasible,
                    "infeasibility_reason": res.infeasibility_reason,
                    "recommended_combination": res.combination_text,
                    "actual_purchased_base": res.actual_purchased_base,
                    "excess_quantity_base": res.excess_quantity_base,
                    "total_cost_inr": _decimal_str(res.total_cost),
                    "effective_unit_price_inr": _decimal_str(res.effective_unit_price),
                    "largest_pack_baseline_inr": _decimal_str(res.largest_pack_baseline_cost),
                    "greedy_unit_baseline_inr": _decimal_str(res.greedy_unit_baseline_cost),
                    "savings_vs_largest_inr": _decimal_str(res.savings_vs_largest_pack),
                    "savings_vs_greedy_inr": _decimal_str(res.savings_vs_greedy),
                    "greedy_was_suboptimal": res.greedy_was_suboptimal,
                    "explanation": res.explanation,
                }
                self._send(200, "application/json", json.dumps(payload, indent=2))
                return

            if parsed.path == "/":
                params = parse_qs(parsed.query)
                default_slug = next(iter(products_meta))
                selected_slug = params.get("product", [default_slug])[0]
                if selected_slug not in products_meta:
                    selected_slug = default_slug
                target_str = params.get("target", ["1200"])[0]
                budget_str = params.get("budget", [""])[0]
                exact_only = params.get("exact", ["0"])[0] in {"1", "true", "on"}

                result_html = ""
                try:
                    target_qty = int(target_str)
                    max_budget = parse_decimal(budget_str, "budget", required=False) if budget_str.strip() else None
                    res = optimize_pack_combination(
                        state["pack_options"][selected_slug],
                        target_quantity_base=target_qty,
                        exact_only=exact_only,
                        max_budget=max_budget,
                    )
                    if res.is_feasible:
                        result_html = (
                            f"<div class='card ok'><h2>Best Pack Combination</h2>"
                            f"<p><strong>{html.escape(res.combination_text)}</strong> — "
                            f"<strong>₹{res.total_cost:.2f}</strong></p>"
                            f"<p>{html.escape(res.explanation)}</p>"
                            f"<ul>"
                            f"<li>Effective unit cost: ₹{res.effective_unit_price:.2f} {html.escape(products_meta[selected_slug]['display_unit'])}</li>"
                            f"<li>Largest-pack-only baseline: {('₹' + format(res.largest_pack_baseline_cost, '.2f')) if res.largest_pack_baseline_cost is not None else 'Infeasible'}</li>"
                            f"<li>Greedy unit-price baseline: {('₹' + format(res.greedy_unit_baseline_cost, '.2f')) if res.greedy_unit_baseline_cost is not None else 'Infeasible'}</li>"
                            f"</ul></div>"
                        )
                    else:
                        result_html = f"<div class='card warn'><h2>No Feasible Combination</h2><p>{html.escape(res.infeasibility_reason)}</p></div>"
                except (ValueError, NormalizationError) as exc:
                    result_html = f"<div class='card warn'><h2>Input Error</h2><p>{html.escape(str(exc))}</p></div>"

                options_html = "\n".join(
                    f"<option value='{html.escape(s)}' {'selected' if s == selected_slug else ''}>"
                    f"{html.escape(m['label'])} ({html.escape(m['base_unit'])})</option>"
                    for s, m in products_meta.items()
                )
                traps_total = sum(len(v) for v in state["traps"].values())
                mb_link = (
                    f"<p><a href='{html.escape(metabase_url)}' target='_blank' rel='noopener noreferrer'>"
                    f"Open Metabase Shopping Decision Centre Dashboard &rarr;</a></p>"
                    if metabase_url
                    else ""
                )
                page = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>PriceTrap — Smart Pack Optimizer</title>
<style>
  body{{font:16px/1.5 system-ui,sans-serif;max-width:760px;margin:32px auto;padding:0 16px;color:#0f172a;background:#f8fafc}}
  .card{{background:#fff;border:1px solid #e2e8f0;border-radius:8px;padding:16px 20px;margin:16px 0}}
  .ok{{border-left:4px solid #16a34a}}
  .warn{{border-left:4px solid #dc2626}}
  form{{display:grid;gap:12px}}
  label{{display:grid;gap:4px;font-weight:600;font-size:14px}}
  input,select,button{{font:inherit;padding:8px 10px;border:1px solid #cbd5e1;border-radius:6px}}
  button{{background:#0f172a;color:#fff;cursor:pointer;font-weight:600}}
  small{{color:#475569}}
</style>
</head>
<body>
<h1>PriceTrap</h1>
<p><strong>Are you actually saving money?</strong> Compare normalized unit prices across {len(products_meta)} real grocery products ({len(records)} observed packs, {traps_total} bigger-pack traps found) and calculate the cheapest pack combination.</p>
{mb_link}
<div class="card">
<form method="get" action="/">
  <label>Product
    <select name="product">{options_html}</select>
  </label>
  <label>Target Quantity ({html.escape(products_meta[selected_slug]['base_unit'])})
    <input name="target" type="number" min="1" value="{html.escape(target_str)}" required>
  </label>
  <label>Optional Max Budget (INR)
    <input name="budget" type="number" step="0.01" min="1" value="{html.escape(budget_str)}" placeholder="Leave blank for no cap">
  </label>
  <label style="display:flex;align-items:center;gap:8px;font-weight:400">
    <input name="exact" type="checkbox" value="1" {'checked' if exact_only else ''}> Require exact quantity (no extra)
  </label>
  <button type="submit">Find Cheapest Pack Combination</button>
</form>
</div>
{result_html}
<p><small>JSON API: <code>GET /api/optimize?product=pintola-classic-pb-creamy&amp;target=1200</code> &middot; Health: <code>GET /healthz</code></small></p>
</body>
</html>"""
                self._send(200, "text/html; charset=utf-8", page)
                return

            self._send(404, "text/plain; charset=utf-8", "Not found")

    return ThreadingHTTPServer((host, port), Handler)
