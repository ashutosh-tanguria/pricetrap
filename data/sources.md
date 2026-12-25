# Data Sources and Collection Notes

All 40 price observations in `data/observations.csv` were collected on **2026-12-25** from public official brand storefronts and manufacturer price pages in India. No prices, pack sizes, discounts, or dates were invented.

## Sources

1. **Happilo Official Store** (`https://happilo.com`)
   - Products collected (19 observations across 4 groups):
     - `https://happilo.com/products/natural-premium-california-almonds` (7 pack sizes)
     - `https://happilo.com/products/premium-whole-cashew-nuts-online` (7 pack sizes)
     - `https://happilo.com/products/happilo-premium-international-king-medjoul-dates` (3 pack sizes)
     - `https://happilo.com/products/natural-kashmiri-walnut-kernels` (2 pack sizes)
   - Price type: Live storefront selling price (`price`) and crossed-out MRP (`compare_at_price`).
   - Note on data anomaly: On 2026-12-25, the 200g Californian Almonds listing had `compare_at_price = 275.00` while the selling price was `299.00`. PriceTrap keeps the raw value and flags it as `anomalous_mrp` instead of showing a fake discount.

2. **Pintola Official Revised MRP List** (`https://pintola.in/pages/revised-mrp-list`)
   - Products collected (11 observations across 2 groups):
     - All Natural Peanut Butter Creamy (200g, 350g, 1kg, 1.25kg, 2.5kg)
     - Classic Peanut Butter Creamy (200g, 350g, 500g, 1kg, 1.25kg, 2.5kg)
   - Price type: Official manufacturer old MRP (`mrp`) and GST-revised new MRP (`observed_selling_price`), clearly marked as `official_revised_mrp` so it is not confused with a store coupon discount.

3. **Dabur Honey Official Product Page** (`https://www.daburhoney.com/products`)
   - Products collected (4 observations in 1 group):
     - Dabur Honey standard jars (100g, 250g, 500g, 1kg).
   - Price type: Official manufacturer MRP listing (`official_mrp`). Squeezy packs (225g, 400g) were excluded from this group because they use different dispensing packaging.

4. **Patanjali Ayurved Official Store** (`https://www.patanjaliayurved.net`)
   - Products collected (6 observations in 1 group, volume measured in mL / L):
     - 200 mL: `https://www.patanjaliayurved.net/product/natural-health-care/ghee/patanjali-cows-ghee/962`
     - 450 mL: `https://www.patanjaliayurved.net/product/natural-health-care/ghee/patanjali-cows-ghee/6944`
     - 500 mL: `https://www.patanjaliayurved.net/product/natural-health-care/ghee/patanjali-cows-ghee/807`
     - 900 mL: `https://www.patanjaliayurved.net/product/natural-health-care/ghee/patanjali-cows-ghee/6945`
     - 1 L: `https://www.patanjaliayurved.net/product/natural-health-care/ghee/patanjali-cows-ghee/806`
     - 5 L: `https://www.patanjaliayurved.net/product/natural-health-care/ghee/patanjali-cows-ghee/924`
   - Price type: Live official store selling price inclusive of taxes. Separate MRP was not printed on those product pages, so `mrp` is left blank rather than guessed.

## Adding Local Shop or Receipt Observations

To add real receipts or local store shelf prices without exposing personal information, append rows to `data/observations.csv` following the exact header columns and re-run `python main.py sync`. Never include payment details, phone numbers, or private receipt images in the repository.
