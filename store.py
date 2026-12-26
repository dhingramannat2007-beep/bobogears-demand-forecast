"""
Where the app keeps each business's data.

Two kinds of store, with the same buttons:
  - SupabaseStore: the real one. Sign-in with Google, and a
    database where each business only sees its own rows (rules are in
    supabase/setup.sql).
  - MemoryStore: used when Supabase isn't set up (for example on a laptop).
    No sign-in, and everything is forgotten when the tab closes, like the
    old app.

The app picks Supabase when SUPABASE_URL and SUPABASE_KEY are in Streamlit's
Secrets, and MemoryStore otherwise.
"""

import base64
import io
import json

import pandas as pd
from postgrest.types import ReturnMethod

PAGE = 1000   # the database hands back at most 1,000 rows at a time
CHUNK = 500   # rows sent per save


# ─── Turning tables into database rows and back ───────────────────────────────
def _sales_rows(bid, sales):
    return [{
        "business_id": bid, "order_id": str(r["Order Id"]), "upc": r["UPC"],
        "order_date": r["Order Date"].date().isoformat(), "product_name": r["Product Name"],
        "quantity": int(r["Quantity"]), "selling_price": float(r["Selling Price (Rs)"]),
    } for _, r in sales.iterrows()]


def _sales_df(rows):
    df = pd.DataFrame(rows)
    if df.empty:
        return None
    return pd.DataFrame({
        "Order Id": df["order_id"], "Order Date": pd.to_datetime(df["order_date"]),
        "UPC": df["upc"], "Product Name": df["product_name"],
        "Quantity": df["quantity"].astype(int), "Selling Price (Rs)": df["selling_price"].astype(float),
    })


def _inv_rows(bid, inv, on):
    return [{
        "business_id": bid, "generated_on": on.date().isoformat(), "warehouse": r["Warehouse"],
        "upc": r["UPC"], "item_name": r["Item Name"], "stock": int(r["Stock"]),
        "incoming": int(r["Incoming"]), "sold_7d": int(r["Sold 7d"]),
        "sold_15d": int(r["Sold 15d"]), "sold_30d": int(r["Sold 30d"]),
    } for _, r in inv.iterrows()]


def _inv_df(rows):
    df = pd.DataFrame(rows)
    if df.empty:
        return None
    return pd.DataFrame({
        "Date": pd.to_datetime(df["generated_on"]), "Warehouse": df["warehouse"], "UPC": df["upc"],
        "Item Name": df["item_name"], "Stock": df["stock"], "Incoming": df["incoming"],
        "Sold 7d": df["sold_7d"], "Sold 15d": df["sold_15d"], "Sold 30d": df["sold_30d"],
    })


def _limit_rows(bid, lim, on):
    return [{
        "business_id": bid, "read_on": on.date().isoformat(), "warehouse": r["Warehouse"],
        "upc": r["UPC"], "product": r.get("Product"),
        "current_stock": None if pd.isna(r.get("CurrentStock")) else int(r["CurrentStock"]),
        "min_units": int(r["Min"]), "max_units": int(r["Max"]),
    } for _, r in lim.iterrows()]


def _limit_df(rows):
    df = pd.DataFrame(rows)
    if df.empty:
        return None
    latest = df[df["read_on"] == df.groupby("warehouse")["read_on"].transform("max")]
    return pd.DataFrame({
        "Warehouse": latest["warehouse"], "UPC": latest["upc"], "Product": latest["product"],
        "CurrentStock": latest["current_stock"], "Min": latest["min_units"], "Max": latest["max_units"],
    })


def _plan_rows(bid, plan, on):
    return [{
        "business_id": bid, "planned_on": on.date().isoformat(), "warehouse": r["Warehouse"],
        "upc": r["UPC"], "units_a_day": float(r["Units a day"]), "cover_days": int(r["Cover days"]),
        "cushion": float(r["Cushion"]), "final_order": int(r["Final Order"]),
    } for _, r in plan.iterrows()]


def _bytea(value):
    """The database hands back file contents as hex text like '\\x504b…'."""
    if isinstance(value, str) and value.startswith("\\x"):
        return bytes.fromhex(value[2:])
    return bytes(value)


class InboxFile(io.BytesIO):
    """A file the extension sent, made to look like an uploaded file."""
    def __init__(self, data, name, inbox_id):
        super().__init__(data)
        self.name, self.inbox_id = name, inbox_id


# ─── The real store ───────────────────────────────────────────────────────────
class SupabaseStore:
    needs_sign_in = True

    def __init__(self, url, key):
        from supabase import create_client
        self.db = create_client(url, key)
        self.business_id = None

    # Sign-in: Streamlit signs the person in with Google, then hands
    # Google's ID token to Supabase, which checks it and opens a session.
    def sign_in_with_google(self, id_token):
        res = self.db.auth.sign_in_with_id_token({"provider": "google", "token": id_token})
        return res.user is not None

    def user_email(self):
        u = self.db.auth.get_user()
        return u.user.email if u and u.user else None

    def sign_out(self):
        self.db.auth.sign_out()

    # Businesses
    def my_businesses(self):
        self.db.rpc("accept_invites").execute()  # join any business that invited me
        return self.db.table("businesses").select("id,name").order("created_at").execute().data

    def create_business(self, name):
        return self.db.rpc("create_business", {"business_name": name}).execute().data

    def invite(self, email):
        self.db.table("invites").upsert({"business_id": self.business_id, "email": email.strip().lower()},
                                        ignore_duplicates=True).execute()

    # Chrome extension link codes
    def new_link_code(self, url, key, label=None):
        """
        A one-time code for the extension. It packs the database address,
        the public key and a secret part into one line the seller pastes once.
        Only a fingerprint of the secret part is kept in the database.
        """
        secret = self.db.rpc("create_sync_code", {"bid": self.business_id, "link_label": label}).execute().data
        packed = json.dumps({"u": url, "k": key, "c": secret}, separators=(",", ":")).encode()
        return "BOBO-" + base64.urlsafe_b64encode(packed).decode().rstrip("=")

    def links(self):
        return (self.db.table("sync_links").select("id,label,created_at,last_used")
                .eq("business_id", self.business_id).eq("revoked", False).order("created_at").execute().data)

    def revoke_link(self, link_id):
        self.db.table("sync_links").update({"revoked": True}).eq("id", link_id).execute()

    def inbox_waiting(self):
        """Files the extension sent that the app hasn't read yet, oldest first."""
        rows = (self.db.table("inbox").select("id,filename,content,received_at")
                .eq("business_id", self.business_id).is_("processed_at", "null")
                .order("id").limit(50).execute().data)
        return [InboxFile(_bytea(r["content"]), r["filename"], r["id"]) for r in rows]

    def inbox_done(self, inbox_id, note=None):
        self.db.table("inbox").update({"processed_at": pd.Timestamp.now(tz="UTC").isoformat(), "note": note}).eq("id", inbox_id).execute()

    def inbox_recent(self, n=10):
        return (self.db.table("inbox").select("filename,received_at,note")
                .eq("business_id", self.business_id).order("id", desc=True).limit(n).execute().data)

    # Saving (rows already saved are skipped, so re-uploading is harmless)
    def _save(self, table, rows, keys):
        for i in range(0, len(rows), CHUNK):
            self.db.table(table).upsert(rows[i:i + CHUNK], on_conflict=keys, ignore_duplicates=True,
                                        returning=ReturnMethod.minimal).execute()

    def save_sales(self, sales):
        self._save("sales", _sales_rows(self.business_id, sales), "business_id,order_id,upc")

    def save_inventory(self, inv, on):
        self._save("inventory_snapshots", _inv_rows(self.business_id, inv, on),
                   "business_id,generated_on,warehouse,upc")

    def save_limits(self, lim, on):
        self._save("limits", _limit_rows(self.business_id, lim, on), "business_id,read_on,warehouse,upc")

    def save_plan(self, plan, on):
        # A newer plan on the same day replaces the older one.
        rows = _plan_rows(self.business_id, plan, on)
        for i in range(0, len(rows), CHUNK):
            self.db.table("plans").upsert(rows[i:i + CHUNK], on_conflict="business_id,planned_on,warehouse,upc",
                                          returning=ReturnMethod.minimal).execute()

    # Loading
    def _all(self, table):
        out, start = [], 0
        while True:
            page = (self.db.table(table).select("*").eq("business_id", self.business_id)
                    .range(start, start + PAGE - 1).execute().data)
            out += page
            if len(page) < PAGE:
                return out
            start += PAGE

    def load_sales(self):
        return _sales_df(self._all("sales"))

    def load_snapshots(self):
        return _inv_df(self._all("inventory_snapshots"))

    def load_limits(self):
        return _limit_df(self._all("limits"))


# ─── Stand-in store (no Supabase) ─────────────────────────────────────────────
class MemoryStore:
    """Keeps data only for this browser tab, like the old app."""
    needs_sign_in = False

    def inbox_waiting(self):
        return []  # the extension needs the real database

    def __init__(self):
        self.business_id = "local"
        self.rows = {"sales": {}, "inventory_snapshots": {}, "limits": {}}

    def _save(self, table, rows, keys):
        for r in rows:
            self.rows[table].setdefault(tuple(r[k] for k in keys), r)

    def save_sales(self, sales):
        self._save("sales", _sales_rows(self.business_id, sales), ["order_id", "upc"])

    def save_inventory(self, inv, on):
        self._save("inventory_snapshots", _inv_rows(self.business_id, inv, on),
                   ["generated_on", "warehouse", "upc"])

    def save_limits(self, lim, on):
        self._save("limits", _limit_rows(self.business_id, lim, on), ["read_on", "warehouse", "upc"])

    def save_plan(self, plan, on):
        pass

    def load_sales(self):
        return _sales_df(list(self.rows["sales"].values()))

    def load_snapshots(self):
        return _inv_df(list(self.rows["inventory_snapshots"].values()))

    def load_limits(self):
        return _limit_df(list(self.rows["limits"].values()))
