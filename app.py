import io

import pandas as pd
import streamlit as st

import engine

# ──────────────────────────────────────────────────────────────────────────────
# BoboGears Demand Forecast — web app (version 2)
#
# What it does:
#   1. The seller drops ALL their Blinkit files into one box. The app works
#      out which file is which (sales, inventory, Min/Max limits, ageing).
#   2. engine.py works out how much to send to each warehouse.
#   3. The seller sees the list, a reason for every number, and an Excel file.
#
# There are no sliders to set. The app starts from safe defaults (see
# engine.DEFAULTS) and, once it keeps history, will learn each seller's own.
# ──────────────────────────────────────────────────────────────────────────────

st.set_page_config(page_title="BoboGears Demand Forecast", page_icon="📦", layout="wide")

# ─── Colour theme (Navy / Teal / Sky Blue / Beige) ────────────────────────────
st.markdown("""
<style>
    /* palette: navy #2F4156, teal #567C8D, sky #C8D9E6, beige #F5EFEB */
    .stApp { background-color: #FFFFFF; }
    h1, h2, h3 { color: #2F4156 !important; font-family: Georgia, serif; }
    .stCaption, .st-emotion-cache-1rsyhoq { color: #567C8D; }

    /* primary buttons */
    .stButton > button, .stDownloadButton > button {
        background-color: #2F4156; color: #FFFFFF;
        border: none; border-radius: 8px; font-weight: 600;
    }
    .stButton > button:hover, .stDownloadButton > button:hover {
        background-color: #567C8D; color: #FFFFFF;
    }

    /* sidebar in beige */
    section[data-testid="stSidebar"] { background-color: #F5EFEB; }

    /* info / success boxes tinted to palette */
    .stAlert { border-radius: 8px; }

    /* metric accent */
    div[data-testid="stMetricValue"] { color: #567C8D; }

    /* uploaders with sky-blue dashed border */
    section[data-testid="stFileUploaderDropzone"] {
        background-color: #F5EFEB; border: 2px dashed #C8D9E6;
    }
</style>
""", unsafe_allow_html=True)

st.title("📦 BoboGears Demand Forecast")
st.caption("Drop your Blinkit files below. The app works out what to send to each warehouse.")

# ─── Step 1: one upload box ───────────────────────────────────────────────────
st.header("1. Drop your Blinkit files here")
st.write(
    "Any mix of: monthly / last-7-days / month-to-date **sales reports**, the **inventory "
    "report**, the **Min/Max limit files** from the bookmarklet, and the **ageing (storage "
    "fee) report**. Only the inventory report is required. The more you add, the better."
)
uploads = st.file_uploader("Blinkit files", type=["xlsx", "csv"], accept_multiple_files=True)

files = {"sales": [], "inventory": [], "limits": [], "ageing": [], "unknown": []}
for f in uploads or []:
    files[engine.detect_kind(f)].append(f)

if uploads:
    found = ", ".join(f"{len(v)} {k}" for k, v in files.items() if v and k != "unknown")
    st.success(f"Found: {found}.")
    if files["unknown"]:
        st.warning("Couldn't tell what these are, so they were skipped: "
                   + ", ".join(f.name for f in files["unknown"]))

if not files["inventory"]:
    st.info("⬆️ Add at least the inventory report to begin.")
    st.stop()

# ─── Step 2: read everything ──────────────────────────────────────────────────
# If several inventory reports were dropped, use the newest one.
invs = [engine.read_inventory(f) for f in files["inventory"]]
inv, inv_date = max(invs, key=lambda x: x[1] or pd.Timestamp.min)
sales = engine.read_sales(files["sales"]) if files["sales"] else None
limits = engine.read_limits(files["limits"]) if files["limits"] else None

settings = dict(engine.DEFAULTS)
if files["ageing"]:
    settings["storage_fee_per_day"] = round(engine.storage_fee_from_ageing(files["ageing"][0]), 2)

with st.expander("What the app is assuming (you don't need to change these)"):
    st.write(
        "These are safe starting values. When the app starts keeping your history, "
        "it will learn your real ones for each warehouse."
    )
    c1, c2 = st.columns(2)
    settings["ship_every_days"] = c1.number_input(
        "You send stock every … days", 1, 60, settings["ship_every_days"])
    settings["lead_time_days"] = c2.number_input(
        "Stock takes … days to reach the warehouse", 0, 30, settings["lead_time_days"])
    settings["carton_size"] = c1.number_input(
        "Units per carton (1 = no rounding)", 1, 500, settings["carton_size"])
    settings["margin_share"] = c2.slider(
        "Your profit as a share of selling price", 0.05, 0.80, settings["margin_share"], 0.05,
        help="Used to judge how costly running out is. Blinkit's reports don't show cost price.")
    st.caption(f"Storage fee used: ₹{settings['storage_fee_per_day']} per unit per day"
               + (" (from your ageing report)." if files["ageing"] else " (default)."))

# ─── Step 3: plan ─────────────────────────────────────────────────────────────
plan = engine.plan_orders(inv, sales, limits, settings)

if limits is not None and plan.empty:
    st.error("None of the Min/Max files matched the inventory report. This is almost "
             "always a warehouse-name mismatch.")
    st.caption("Names in your limit files: " + ", ".join(sorted(limits["Warehouse"].unique())))
    st.caption("Names in your inventory report: " + ", ".join(sorted(inv["Warehouse"].unique())))
    st.stop()

st.header("✅ What to send")
when = inv_date.strftime("%d %b %Y") if inv_date is not None else "unknown date"
st.caption(f"Based on the inventory report from {when}"
           + (f" and {sales['Order Date'].nunique()} days of sales." if sales is not None else "."))

speed = plan["Units a day"].sum()
c1, c2, c3 = st.columns(3)
c1.metric("Units to send", int(plan["Final Order"].sum()))
c2.metric("Warehouse lines to restock", int((plan["Final Order"] > 0).sum()))
c3.metric("Days your current stock lasts", f"{plan['Stock'].sum() / speed:.0f}" if speed else "–")

to_send = plan[plan["Final Order"] > 0]
show = ["Warehouse", "Item Name", "Final Order", "Stock", "Incoming", "Units a day",
        "Cushion", "In-stock target", "Min", "Max", "Why"]
if limits is None:
    show = [c for c in show if c not in ("Min", "Max")]  # no Min/Max files uploaded
if to_send.empty:
    st.success("Nothing needs sending right now. Every warehouse has enough stock "
               "until the next shipment.")
else:
    st.dataframe(to_send[show].sort_values(["Warehouse", "Item Name"]),
                 use_container_width=True, hide_index=True)

with st.expander("See every product at every warehouse"):
    st.dataframe(plan[show].sort_values(["Warehouse", "Item Name"]),
                 use_container_width=True, hide_index=True)

buffer = io.BytesIO()
plan[show].sort_values(["Warehouse", "Item Name"]).to_excel(buffer, index=False)
st.download_button(
    "⬇️ Download as Excel",
    data=buffer.getvalue(),
    file_name="order_recommendations.xlsx",
    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
)
