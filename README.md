# BoboGears Demand Forecast

Tells you how many units of each product to send to each Blinkit warehouse.

**Live app:** https://bobogears-demand-forecast.streamlit.app

## Option A: the website (main way)

Sign in with your Google account. Then drop your Blinkit files into the one upload box. Everything is saved, so next time you only add new files. Setup steps: [docs/setup-supabase.md](docs/setup-supabase.md). Without that setup the app still works, but forgets files when you close the tab. The app works out which file is which:

1. **Sales reports** (Excel): monthly, last 7 days or month to date. Repeated orders are counted once.
2. **Inventory report** (Excel). This is the only file you must add.
3. **Min/Max limit files** (CSV, one per warehouse), from the "Get Blinkit Limits" bookmarklet. Optional.
4. **Ageing report** (CSV), so the app knows Blinkit's storage fee. Optional.

To run it on your own computer instead:

```bash
cd ~/Desktop/bobo_gear
python -m streamlit run app.py
```

## Option B: manager types the Min/Max limits by hand (no website)

1. Run `python make_limits_template.py`. This creates `limits_template.xlsx`.
2. Open it and type **Min Limit** and **Max Limit** only for the warehouses you want to restock. Leave the other rows blank, then save.
3. Run `python forecast.py`. This creates `order_recommendations.xlsx`.

Both scripts read the inventory report from `reports/InventoryData1.xlsx`. Change `STOCK_FILE` at the top of each script to use a different file.

## How the order is worked out (website)

All the maths lives in `engine.py`:

- **Speed**: units a day at each warehouse. The last 7 days count 50%, days 8 to 15 count 30%, days 16 to 30 count 20%.
- **Cover**: days the shipment must last = days between shipments + delivery time. Both are learned per warehouse from saved inventory reports (when "Incoming" goes up, a shipment was booked; when it goes down, it landed). Until then: every 7 days, 3 days delivery.
- **Sold out**: if a product is sold out, its recent sales understate demand, so the app uses its best month from the last 90 days.
- **Cushion**: extra units in case sales jump. Bigger for products whose sales swing a lot, and bigger when running out costs much more than Blinkit's storage fee.
- **Order** = speed × cover + cushion − stock − stock on the way, kept between that product's Min and Max.

Every line in the result says why, in words.

The hand-entry version (Option B) still uses the old formula: last 30 days × 1.15 − stock.

### Checking accuracy

`python backtest.py reports/` tests the speed estimate against today's formula on your own reports. Nothing leaves the laptop.

## Chrome extension (automatic reports)

The `extension/` folder is a Chrome extension that sends Blinkit reports from Seller
Hub to the app by itself, using the seller's existing Seller Hub login (it never sees
passwords, OTPs or cookies). The seller links it once with a code from the app's sidebar.
Files it sends wait in the `inbox` table and are read the next time the app opens.
See [`extension/README.md`](extension/README.md) for install steps and status.

## Files

| File | What it does |
|---|---|
| `app.py` | The website (screens only) |
| `engine.py` | All the forecast maths, and learning delivery time and shipping rhythm |
| `store.py` | Saving and loading each business's data (Supabase) |
| `supabase/setup.sql` | Creates the database tables and privacy rules |
| `extension/` | Chrome extension that sends Seller Hub reports to the app |
| `backtest.py` | Accuracy test on your own reports |
| `requirements.txt` | Python packages the website needs |
| `.streamlit/config.toml` | Website colours |
| `make_limits_template.py` | Makes the blank Min/Max sheet for hand entry |
| `forecast.py` | Works out orders from the hand-filled sheet |

Blinkit data files go in `reports/`. They are never uploaded to GitHub.
