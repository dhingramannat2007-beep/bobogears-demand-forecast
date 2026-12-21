import hashlib
import io

import pandas as pd
import streamlit as st

import engine
import store as stores

# ──────────────────────────────────────────────────────────────────────────────
# BoboGears Demand Forecast — web app (version 3: accounts and memory)
#
# What it does:
#   1. The seller signs in with a 6-digit code sent to their email.
#   2. They drop their Blinkit files in one box. The app works out which file
#      is which and SAVES them, so next time only new files are needed.
#   3. engine.py learns each warehouse's delivery time and shipping rhythm
#      from the saved reports, and works out how much to send.
#
# Without Supabase set up (no secrets), the app still works, but forgets
# everything when the tab closes, like before.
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



# ─── Which store? ─────────────────────────────────────────────────────────────
def secret(name):
    try:
        return st.secrets.get(name)
    except Exception:  # no secrets file at all
        return None


if "store" not in st.session_state:
    url, key = secret("SUPABASE_URL"), secret("SUPABASE_KEY")
    # One store per browser tab, so one seller's sign-in never leaks to another.
    st.session_state.store = stores.SupabaseStore(url, key) if url and key else stores.MemoryStore()
db = st.session_state.store

st.title("📦 BoboGears Demand Forecast")

# ─── Sign-in ──────────────────────────────────────────────────────────────────
if db.needs_sign_in and not st.session_state.get("email"):
    st.caption("Sign in with your email. We'll send you a 6-digit code, so there's no password.")
    email = st.text_input("Email")
    if st.button("Send me a code", disabled=not email):
        try:
            db.send_code(email)
            st.session_state.code_sent_to = email
        except Exception as e:
            st.error(f"Couldn't send the code: {e}")
    if st.session_state.get("code_sent_to"):
        st.info(f"Code sent to {st.session_state.code_sent_to}. It can take a minute to arrive.")
        code = st.text_input("6-digit code", max_chars=6)
        if st.button("Sign in", disabled=len(code.strip()) < 6):
            try:
                if db.verify_code(st.session_state.code_sent_to, code):
                    st.session_state.email = st.session_state.code_sent_to
                    st.rerun()
            except Exception:
                st.error("That code didn't work. Check it, or ask for a new one.")
    st.stop()

# ─── Which business? ──────────────────────────────────────────────────────────
if db.needs_sign_in:
    businesses = db.my_businesses()
    if not businesses:
        st.subheader("Welcome! What's your business called?")
        name = st.text_input("Business name", placeholder="e.g. BOBO Gears")
        if st.button("Create", disabled=not name.strip()):
            db.create_business(name.strip())
            st.rerun()
        st.stop()
    names = {b["name"]: b["id"] for b in businesses}
    chosen = st.sidebar.selectbox("Business", list(names)) if len(names) > 1 else list(names)[0]
    db.business_id = names[chosen]
    st.sidebar.write(f"Signed in as **{st.session_state.email}**")
    st.sidebar.write(f"Business: **{chosen}**")
    with st.sidebar.expander("Invite a teammate"):
        mate = st.text_input("Their email")
        if st.button("Invite", disabled="@" not in mate):
            db.invite(mate)
            st.success(f"Done. When {mate} signs in, they'll see {chosen}.")
    if st.sidebar.button("Sign out"):
        db.sign_out()
        st.session_state.clear()
        st.rerun()

# ─── Step 1: one upload box ───────────────────────────────────────────────────
st.header("1. Add your latest Blinkit files")
st.write(
    "Drop any mix of: **sales reports** (monthly, last 7 days or month to date), the "
    "**inventory report**, **Min/Max limit files** from the bookmarklet, and the **ageing "
    "report**. "
    + ("Everything is saved, so next time you only need to add new files."
       if db.needs_sign_in else
       "Supabase isn't set up, so files are forgotten when you close this tab.")
)
uploads = st.file_uploader("Blinkit files", type=["xlsx", "csv"], accept_multiple_files=True)

saved = st.session_state.setdefault("saved_files", set())
new = [f for f in uploads or [] if hashlib.md5(f.getvalue()).hexdigest() not in saved]
if new:
    kinds = {"sales": [], "inventory": [], "limits": [], "ageing": [], "unknown": []}
    for f in new:
        kinds[engine.detect_kind(f)].append(f)
    with st.spinner("Saving your files…"):
        if kinds["sales"]:
            db.save_sales(engine.read_sales(kinds["sales"]))
        for f in kinds["inventory"]:
            inv, on = engine.read_inventory(f)
            db.save_inventory(inv, on or pd.Timestamp.today().normalize())
        if kinds["limits"]:
            db.save_limits(engine.read_limits(kinds["limits"]), pd.Timestamp.today().normalize())
        if kinds["ageing"]:
            st.session_state.storage_fee = round(engine.storage_fee_from_ageing(kinds["ageing"][0]), 2)
    for f in new:
        if engine.detect_kind(f) != "unknown":
            saved.add(hashlib.md5(f.getvalue()).hexdigest())
    found = ", ".join(f"{len(v)} {k}" for k, v in kinds.items() if v and k != "unknown")
    if found:
        st.success(f"Saved: {found}.")
    if kinds["unknown"]:
        st.warning("Couldn't tell what these are, so they were skipped: "
                   + ", ".join(f.name for f in kinds["unknown"]))

# ─── Step 2: everything saved so far ──────────────────────────────────────────
sales = db.load_sales()
snapshots = db.load_snapshots()
limits = db.load_limits()

if snapshots is None:
    st.info("⬆️ Add at least one inventory report to begin.")
    st.stop()

latest_date = snapshots["Date"].max()
latest = snapshots[snapshots["Date"] == latest_date].drop(columns="Date")
rules = engine.learn_rules(snapshots)

with st.expander("What the app knows so far"):
    st.write(f"- **Inventory reports saved:** {snapshots['Date'].nunique()} "
             f"(newest {latest_date:%d %b %Y})")
    if sales is not None:
        st.write(f"- **Sales saved:** {len(sales):,} orders, "
                 f"{sales['Order Date'].min():%d %b %Y} to {sales['Order Date'].max():%d %b %Y}")
    st.write(f"- **Min/Max limits saved for:** {limits['Warehouse'].nunique() if limits is not None else 0} warehouses")
    if len(rules):
        st.write("- **Learned from your reports** (delivery time and how often stock arrives):")
        st.dataframe(rules, hide_index=True, use_container_width=True)
    st.caption(
        f"Everywhere else the app assumes stock is sent every {engine.DEFAULTS['ship_every_days']} days and "
        f"takes {engine.DEFAULTS['lead_time_days']} days to arrive, until it has seen at least two "
        "shipments land in your saved inventory reports. Adding an inventory report every few days "
        "teaches it faster."
    )

settings = dict(engine.DEFAULTS)
if "storage_fee" in st.session_state:
    settings["storage_fee_per_day"] = st.session_state.storage_fee

# ─── Step 3: plan ─────────────────────────────────────────────────────────────
plan = engine.plan_orders(latest, sales, limits, settings, rules, snapshots)

if limits is not None and plan.empty:
    st.error("None of the Min/Max files matched the inventory report. This is almost "
             "always a warehouse-name mismatch.")
    st.caption("Names in your limit files: " + ", ".join(sorted(limits["Warehouse"].unique())))
    st.caption("Names in your inventory report: " + ", ".join(sorted(latest["Warehouse"].unique())))
    st.stop()

plan_key = (db.business_id, latest_date, len(plan), int(plan["Final Order"].sum()))
if st.session_state.get("plan_saved") != plan_key:
    db.save_plan(plan, pd.Timestamp.today().normalize())  # kept so the app can check itself later
    st.session_state.plan_saved = plan_key

st.header("2. What to send")
st.caption(f"Based on the inventory report from {latest_date:%d %b %Y}"
           + (f" and {sales['Order Date'].nunique()} days of sales." if sales is not None else "."))

speed = plan["Units a day"].sum()
c1, c2, c3 = st.columns(3)
c1.metric("Units to send", int(plan["Final Order"].sum()))
c2.metric("Warehouse lines to restock", int((plan["Final Order"] > 0).sum()))
c3.metric("Days your current stock lasts", f"{plan['Stock'].sum() / speed:.0f}" if speed else "–")

show = ["Warehouse", "Item Name", "Final Order", "Stock", "Incoming", "Units a day",
        "Cushion", "In-stock target", "Min", "Max", "Why"]
if limits is None:
    show = [c for c in show if c not in ("Min", "Max")]  # no Min/Max files uploaded
to_send = plan[plan["Final Order"] > 0]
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
