"""
Accuracy test: is the new speed estimate better than today's formula?

Run:  python backtest.py reports/
It reads the sales reports and two inventory reports in that folder and
prints a score for each method. Nothing is saved; no data leaves the laptop.

Score = 100% minus the average miss (weighted by units). 100% = perfect.
Bias  = whether a method guesses too high (+) or too low (-) on average.

Two tests:
  A. All-India, per product: stand on a past day, predict the next 7 and
     14 days, then check against what really sold. Repeated every week.
  B. Per warehouse: use the older inventory report to predict each
     warehouse's next 7 days, then check against the newer report's
     "Last 7 days" column.
"""

import glob
import os
import sys

import pandas as pd

import engine


def score(pred, actual):
    pred, actual = pd.Series(pred, dtype=float), pd.Series(actual, dtype=float)
    miss = (pred - actual).abs().sum() / actual.sum()
    bias = (pred - actual).sum() / actual.sum()
    return f"score {100 * (1 - miss):5.1f}%   bias {100 * bias:+5.1f}%"


def poisson_mean_abs_dev(lam):
    """Average miss of a perfect forecast when sales are random arrivals (Poisson)."""
    from math import exp, factorial
    out = []
    for l in lam:
        out.append(sum(abs(k - l) * exp(-l) * l ** k / factorial(k) for k in range(0, int(l * 4 + 20))))
    return pd.Series(out, index=lam.index)


def old_trend(sales, upc, origin):
    """Today's app: latest full month / average of full months, kept 0.7-1.4."""
    s = sales[(sales["Order Date"] <= origin) & (sales["UPC"] == upc)]
    monthly = s.groupby(s["Order Date"].dt.to_period("M"))["Quantity"].sum()
    months = sorted(sales[sales["Order Date"] <= origin]["Order Date"].dt.to_period("M").unique())
    full = months[:-1] if len(months) > 1 else months
    vals = [monthly.get(m, 0) for m in full]
    if not vals or not sum(vals):
        return 1.0
    return max(0.7, min(vals[-1] / (sum(vals) / len(vals)), 1.4))


WEIGHT_SETS = {
    "30-day average (no recent weight)": {"last_7": 7 / 30, "days_8_15": 8 / 30, "days_16_30": 15 / 30},
    "new blend 50/30/20": {"last_7": 0.5, "days_8_15": 0.3, "days_16_30": 0.2},
    "new blend 40/35/25": {"last_7": 0.4, "days_8_15": 0.35, "days_16_30": 0.25},
    "last 7 days only": {"last_7": 1.0, "days_8_15": 0.0, "days_16_30": 0.0},
}


def test_a(sales, horizons=(7, 14)):
    daily = engine.daily_sales(sales)
    first, last = daily.index.min(), daily.index.max()
    print("\nA. All-India, per product (rolling weekly)")
    for h in horizons:
        origins = pd.date_range(first + pd.Timedelta(days=34), last - pd.Timedelta(days=h), freq="7D")
        rows = []
        for o in origins:
            past = daily.loc[:o]
            future = daily.loc[o + pd.Timedelta(days=1): o + pd.Timedelta(days=h)]
            for upc in daily.columns:
                s7, s15, s30 = (past[upc].tail(n).sum() for n in (7, 15, 30))
                row = {"actual": future[upc].sum(),
                       "today's app (30-day x trend)": s30 / 30 * old_trend(sales, upc, o) * h}
                for name, w in WEIGHT_SETS.items():
                    row[name] = engine.blended_speed(s7, s15, s30, w) * h
                rows.append(row)
        r = pd.DataFrame(rows)
        print(f"  next {h} days, {len(origins)} start dates x {daily.shape[1]} products")
        for c in r.columns.drop("actual"):
            print(f"    {c:38s} {score(r[c], r['actual'])}")


def test_b(sales, inv_old, inv_new, old_date):
    print(f"\nB. Per warehouse: predict the 7 days after {old_date.date()}")
    a = inv_old.merge(inv_new[["UPC", "Warehouse", "Sold 7d"]].rename(columns={"Sold 7d": "actual"}),
                      on=["UPC", "Warehouse"])
    trend = {u: old_trend(sales, u, old_date) for u in a["UPC"].unique()}
    preds = {"today's app (30-day x trend)": a["Sold 30d"] / 30 * a["UPC"].map(trend) * 7}
    for name, w in WEIGHT_SETS.items():
        preds[name] = engine.blended_speed(a["Sold 7d"], a["Sold 15d"], a["Sold 30d"], w).clip(lower=0) * 7
    # Top-down: each warehouse's share of the product's last 30 days,
    # times the product's all-India speed (lots of data, so less noisy).
    daily = engine.daily_sales(sales, old_date)
    national = {u: engine.blended_speed(*(daily[u].tail(n).sum() for n in (7, 15, 30)))
                for u in daily.columns}
    share = a["Sold 30d"] / a.groupby("UPC")["Sold 30d"].transform("sum").where(lambda x: x > 0)
    preds["top-down (warehouse share x all-India)"] = share.fillna(0) * a["UPC"].map(national).fillna(0) * 7
    preds["half new blend, half top-down"] = (preds["new blend 50/30/20"]
                                              + preds["top-down (warehouse share x all-India)"]) / 2
    print(f"  {len(a)} product-warehouse lines, {int(a['actual'].sum())} units actually sold")
    # Even a perfect forecast misses here, because a few units a week at one
    # warehouse is mostly luck. This estimates the best score possible.
    lam = preds["new blend 50/30/20"].clip(lower=0.01)
    best = 1 - poisson_mean_abs_dev(lam).sum() / lam.sum()
    print(f"    (best score possible with this much luck involved: about {100 * best:.0f}%)")
    for name, p in preds.items():
        print(f"    {name:38s} {score(p, a['actual'])}")


def main(folder):
    sales_files = sorted(glob.glob(os.path.join(folder, "*sales*.xlsx")))
    sales = engine.read_sales(sales_files)
    print(f"Sales: {len(sales)} orders, {sales['Order Date'].min().date()} to {sales['Order Date'].max().date()}")
    test_a(sales)

    invs = []
    for f in sorted(glob.glob(os.path.join(folder, "Inventory*.xlsx"))):
        inv, when = engine.read_inventory(f)
        invs.append((when, inv))
    invs.sort(key=lambda x: x[0])
    if len(invs) >= 2:
        (d_old, i_old), (d_new, i_new) = invs[-2], invs[-1]
        test_b(sales[sales["Order Date"] <= d_old], i_old, i_new, d_old)
    else:
        print("\nB skipped: needs two inventory reports about a week apart.")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "reports")
