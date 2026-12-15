# BoboGears Demand Forecast

Tells you how many units of each product to send to each Blinkit warehouse.

**Live app:** https://bobogears-demand-forecast.streamlit.app

## Option A: the website (main way)

Upload three things and download the order sheet:

1. **Monthly sales reports** (Excel, from Blinkit). More months give better predictions.
2. **Inventory report** (Excel, from Blinkit). The app uses its "Last 30 days" column.
3. **Min/Max limit files** (CSV, one per warehouse), from the "Get Blinkit Limits" bookmarklet.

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

## How the order is worked out

- **Predicted demand** = warehouse's sales in the last 30 days × product trend × (1 + safety buffer)
- **Ideal order** = predicted demand − current stock (never below 0)
- **Final order** = ideal order, kept between that product's Min and Max

The website also adjusts for whether each product is selling more or less than usual (the "trend"). The hand-entry version doesn't.

## Files

| File | What it does |
|---|---|
| `app.py` | The website |
| `requirements.txt` | Python packages the website needs |
| `.streamlit/config.toml` | Website colours |
| `make_limits_template.py` | Makes the blank Min/Max sheet for hand entry |
| `forecast.py` | Works out orders from the hand-filled sheet |

Blinkit data files go in `reports/`. They are never uploaded to GitHub.
