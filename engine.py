"""
BoboGears forecast engine (version 2).

This file holds all the forecasting logic, with no screen code in it.
The website (app.py) and the accuracy test (backtest.py) both use it.

How an order is worked out, in plain words:
  1. Speed   - how many units a day this product sells at this warehouse,
               giving the most recent week the most weight.
  2. Cover   - how many days this shipment must last: until the NEXT
               shipment arrives (days between shipments + delivery time).
  3. Need    - speed x cover days.
  4. Cushion - extra units in case sales jump. Bigger for products whose
               sales swing a lot, and bigger when running out costs much
               more than storing a spare unit.
  5. Order   - need + cushion - stock at the warehouse - stock on the way,
               rounded up to full cartons and kept within Blinkit's Min/Max.
"""

import math
import re
from statistics import NormalDist

import pandas as pd

# ─── Defaults the app starts with ─────────────────────────────────────────────
# Each one is a safe starting guess. Once the app keeps history (phase 2),
# it will learn the real value for each seller and warehouse instead.
DEFAULTS = {
    "lead_time_days": 3,         # dispatch -> stock live at the warehouse
    "ship_every_days": 7,        # how often the seller sends stock
    "carton_size": 1,            # 1 = no rounding to cartons
    "margin_share": 0.30,        # profit as a share of selling price (assumed)
    "storage_fee_per_day": 1.25, # Blinkit fee per unit per day (Rs), from the ageing report
    "min_in_stock": 0.85,        # never aim lower than 85% in-stock
    "max_in_stock": 0.98,        # never aim higher than 98% in-stock
}

# How much weight each slice of the last 30 days gets when working out speed.
# Tuned with backtest.py on March to June 2026 data.
SPEED_WEIGHTS = {"last_7": 0.5, "days_8_15": 0.3, "days_16_30": 0.2}


# ─── Reading Blinkit files ────────────────────────────────────────────────────
def detect_kind(file):
    """
    Look inside an uploaded file and say what it is, so the seller can drop
    all files into one box. Returns 'sales', 'inventory', 'limits', 'ageing'
    or 'unknown'.
    """
    name = getattr(file, "name", str(file)).lower()
    try:
        if name.endswith(".csv"):
            cols = set(pd.read_csv(file, nrows=0).columns)
        else:
            head = pd.read_excel(file, header=None, nrows=4)
            cols = set(head.astype(str).values.ravel())
    finally:
        if hasattr(file, "seek"):
            file.seek(0)  # rewind so the file can be read again
    if {"Order Id", "Order Date", "Quantity"} <= cols:
        return "sales"
    if {"Warehouse Facility Name", "Total sellable", "Last 30 days"} <= cols:
        return "inventory"
    if {"Warehouse", "UPC", "Min", "Max"} <= cols:
        return "limits"
    if {"Age Slab", "Per unit charge (Rs)"} <= cols:
        return "ageing"
    return "unknown"


def read_sales(files):
    """All sales reports combined into one table of orders, each order once."""
    frames = []
    for f in files:
        d = pd.read_excel(f)[["Order Id", "Order Date", "UPC", "Product Name",
                              "Quantity", "Selling Price (Rs)"]].copy()
        frames.append(d)
    s = pd.concat(frames, ignore_index=True)
    s["UPC"] = s["UPC"].astype(str).str.strip()
    s["Order Date"] = pd.to_datetime(s["Order Date"]).dt.normalize()
    # The "last 7 days" and "month to date" files overlap with the monthly
    # ones, so drop repeated orders.
    s = s.drop_duplicates(subset=["Order Id", "UPC"])
    return s


def read_inventory(file):
    """
    The Blinkit inventory report: one row per product per warehouse.
    Also returns the date the report was generated (written in its first cell).
    """
    first = str(pd.read_excel(file, header=None, nrows=1).iloc[0, 0])
    if hasattr(file, "seek"):
        file.seek(0)
    m = re.search(r"(\d{4}-\d{2}-\d{2})", first)
    generated = pd.Timestamp(m.group(1)) if m else None

    raw = pd.read_excel(file, header=2)
    num = lambda c: pd.to_numeric(raw[c], errors="coerce").fillna(0).astype(int)
    inv = pd.DataFrame({
        "Item Name": raw["Item Name"],
        "UPC": raw["UPC"].astype(str).str.strip(),
        "Warehouse": raw["Warehouse Facility Name"].astype(str).str.strip(),
        "Stock": num("Total sellable"),
        "Incoming": num("Incoming scheduled inventory"),
        "Sold 7d": num("Last 7 days"),
        "Sold 15d": num("Last 15 days"),
        "Sold 30d": num("Last 30 days"),
    })
    return inv, generated


def read_limits(files):
    """Min/Max CSVs from the 'Get Blinkit Limits' bookmarklet (one per warehouse)."""
    lim = pd.concat([pd.read_csv(f) for f in files], ignore_index=True)
    lim["UPC"] = lim["UPC"].astype(str).str.strip()
    lim["Warehouse"] = lim["Warehouse"].astype(str).str.strip()
    for c in ["Min", "Max", "CurrentStock"]:
        lim[c] = pd.to_numeric(lim.get(c), errors="coerce")
    return lim.dropna(subset=["Min", "Max"])


def storage_fee_from_ageing(file):
    """Average storage fee per unit per day (Rs) from Blinkit's ageing report."""
    a = pd.read_csv(file)
    fee = a["Per unit charge (Rs)"].astype(str).str.extract(r"([\d.]+)")[0].astype(float)
    units = pd.to_numeric(a["Sellable Inventory (in Units)"], errors="coerce").fillna(0)
    return float((fee * units).sum() / units.sum()) if units.sum() else DEFAULTS["storage_fee_per_day"]


def normalize_wh(name):
    """
    Reduce a warehouse name to its core 'city code' (e.g. 'hyderabad h3') so
    'Hyderabad H3' matches 'Hyderabad H3 - Feeder'. 'Mumbai M12' still won't
    match 'Mumbai M10'.
    """
    s = str(name).lower().replace("-", " ")
    s = re.sub(r"[^a-z0-9 ]", " ", s)
    s = re.sub(r"\b(feeder|warehouse|sr)\b", " ", s)
    return re.sub(r"\s+", " ", s).strip()


# ─── Step 1: speed (units a day) ──────────────────────────────────────────────
def blended_speed(sold_7, sold_15, sold_30, weights=SPEED_WEIGHTS):
    """
    Units a day, giving recent days more weight.
    The last 30 days are cut into three slices: days 1-7, days 8-15 and
    days 16-30. Each slice's daily speed is weighted and added up.
    """
    last_7 = sold_7 / 7
    days_8_15 = (sold_15 - sold_7) / 8
    days_16_30 = (sold_30 - sold_15) / 15
    return (weights["last_7"] * last_7
            + weights["days_8_15"] * days_8_15
            + weights["days_16_30"] * days_16_30)


def daily_sales(sales, end=None):
    """All-India units sold per product per day (days with no sales count as 0)."""
    end = end or sales["Order Date"].max()
    s = sales[sales["Order Date"] <= end]
    days = pd.date_range(s["Order Date"].min(), end, freq="D")
    table = s.pivot_table(index="Order Date", columns="UPC", values="Quantity",
                          aggfunc="sum").reindex(days, fill_value=0).fillna(0)
    return table


def swing_factor(sales, end=None, days=56):
    """
    How jumpy each product's daily sales are, compared with a steady
    product (1.0 = steady, 2.0 = twice as jumpy). Measured on all-India
    daily sales over the last 8 weeks.
    """
    d = daily_sales(sales, end).tail(days)
    mean = d.mean()
    ratio = (d.var() / mean.where(mean > 0)).fillna(1.0)
    return ratio.clip(lower=1.0)


# ─── Step 4: how often it's OK to run out ─────────────────────────────────────
def in_stock_target(price, cover_days, cfg=DEFAULTS):
    """
    Balance the cost of running out (lost profit on a sale) against the cost
    of a spare unit (storage fee while it waits for the next cycle).
    Running out of a Rs 1,299 mount loses about Rs 390 of profit, while a
    spare unit costs about Rs 12 to store for 10 days, so the app aims high.
    """
    lost_profit = cfg["margin_share"] * price
    storage = cfg["storage_fee_per_day"] * cover_days
    target = lost_profit / (lost_profit + storage) if lost_profit + storage else 0.95
    return min(max(target, cfg["min_in_stock"]), cfg["max_in_stock"])


# ─── All steps together ───────────────────────────────────────────────────────
def plan_orders(inv, sales=None, limits=None, cfg=None):
    """
    Work out how much to send to each warehouse.
    inv    : inventory report (from read_inventory)
    sales  : sales history (from read_sales), optional but improves the cushion
    limits : Min/Max files (from read_limits), optional
    """
    cfg = {**DEFAULTS, **(cfg or {})}
    df = inv.copy()
    cover = cfg["ship_every_days"] + cfg["lead_time_days"]

    # Live stock from the Min/Max page beats the inventory report, if we have it.
    if limits is not None and len(limits):
        lim = limits.copy()
        lim["_wh"] = lim["Warehouse"].map(normalize_wh)
        df["_wh"] = df["Warehouse"].map(normalize_wh)
        df = df.merge(lim[["_wh", "UPC", "Min", "Max", "CurrentStock"]],
                      on=["_wh", "UPC"], how="inner")
        df["Stock"] = df["CurrentStock"].where(df["CurrentStock"].notna(), df["Stock"]).astype(int)
        df = df.drop(columns=["_wh", "CurrentStock"])
    else:
        df["Min"] = pd.NA
        df["Max"] = pd.NA

    # 1. Speed
    df["Units a day"] = blended_speed(df["Sold 7d"], df["Sold 15d"], df["Sold 30d"]).clip(lower=0)

    # Swing and price per product come from the sales history, if uploaded.
    if sales is not None and len(sales):
        swing = swing_factor(sales)
        price = sales.groupby("UPC")["Selling Price (Rs)"].median()
    else:
        swing, price = pd.Series(dtype=float), pd.Series(dtype=float)
    df["Swing"] = df["UPC"].map(swing).fillna(1.5)
    df["Price"] = df["UPC"].map(price).fillna(1000)

    # 2-3. Cover and need
    df["Cover days"] = cover
    df["Need"] = df["Units a day"] * cover

    # 4. Cushion = z x (typical swing over the cover period)
    df["In-stock target"] = df["Price"].map(lambda p: in_stock_target(p, cover, cfg))
    z = df["In-stock target"].map(NormalDist().inv_cdf)
    df["Cushion"] = z * (df["Units a day"] * df["Swing"] * cover) ** 0.5

    # 5. Order
    raw = df["Need"] + df["Cushion"] - df["Stock"] - df["Incoming"]
    carton = max(int(cfg["carton_size"]), 1)
    df["Order"] = raw.clip(lower=0).map(lambda x: int(math.ceil(x / carton) * carton) if x > 0 else 0)

    def clamp(r):
        if r["Order"] <= 0 or pd.isna(r["Min"]) or pd.isna(r["Max"]):
            return r["Order"]
        return int(max(r["Min"], min(r["Order"], r["Max"])))
    df["Final Order"] = df.apply(clamp, axis=1)

    df["Why"] = df.apply(lambda r: (
        f"Sells {r['Units a day']:.1f}/day; needs {cover} days of cover = {r['Need']:.0f}"
        f" + {r['Cushion']:.0f} cushion ({r['In-stock target']:.0%} in-stock aim)"
        f" - {r['Stock']} in stock - {r['Incoming']} on the way"
        + (f"; kept within Min {int(r['Min'])}/Max {int(r['Max'])}"
           if not pd.isna(r["Min"]) and r["Final Order"] != r["Order"] else "")
    ), axis=1)

    for c in ["Units a day", "Need", "Cushion", "Swing"]:
        df[c] = df[c].round(1)
    df["In-stock target"] = (df["In-stock target"] * 100).round().astype(int).astype(str) + "%"
    return df
