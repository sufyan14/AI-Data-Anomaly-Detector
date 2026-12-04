# %% [markdown]
# # Sample dataset generator (demo data only)
# The detector works on ANY table. This script just makes a realistic demo file with
# known problems planted in it, plus an answer key (`data/injected_anomalies.csv`) so the
# Accuracy tab can show how many the detector catches. Same SEED -> same file every time.

# %% Settings
SEED = 42
START_DATE = "2026-05-01"
N_DAYS = 184                # May 1 - Oct 31 2026
BASE_ORDERS_PER_DAY = 80
DATA_DIR = "data"

# %% Product and store master data
import pandas as pd

products = pd.DataFrame(
    [
        ("P001", "Wireless Earbuds", "Electronics", 79.99),
        ("P002", "Bluetooth Speaker", "Electronics", 59.99),
        ("P003", "USB-C Charger", "Electronics", 24.99),
        ("P004", "Smartwatch", "Electronics", 199.99),
        ("P005", "10in Tablet", "Electronics", 329.00),
        ("P006", "Desk Lamp", "Home", 34.99),
        ("P007", "Coffee Maker", "Home", 89.00),
        ("P008", "Throw Pillow", "Home", 19.99),
        ("P009", "Cookware Set", "Home", 149.00),
        ("P010", "Storage Bins", "Home", 27.50),
        ("P011", "Ground Coffee 1kg", "Grocery", 12.49),
        ("P012", "Olive Oil 1L", "Grocery", 9.99),
        ("P013", "Protein Bars 12pk", "Grocery", 18.99),
        ("P014", "Sparkling Water 12pk", "Grocery", 6.49),
        ("P015", "Granola", "Grocery", 7.99),
        ("P016", "Running Shoes", "Apparel", 119.00),
        ("P017", "Rain Jacket", "Apparel", 89.99),
        ("P018", "Cotton T-Shirt", "Apparel", 17.99),
        ("P019", "Wool Socks 3pk", "Apparel", 12.99),
        ("P020", "Daypack", "Apparel", 64.99),
    ],
    columns=["product_id", "product_name", "category", "list_price"],
)
cost_ratio = {"Electronics": 0.70, "Home": 0.55, "Grocery": 0.65, "Apparel": 0.45}
products["unit_cost"] = (products["list_price"] * products["category"].map(cost_ratio)).round(2)

stores = pd.DataFrame({
    "store_id": [f"S{i:02d}" for i in range(1, 13)],
    "region": ["North"] * 3 + ["South"] * 3 + ["East"] * 3 + ["West"] * 3,
})

# %% Daily order volume: weekend lift + gentle upward trend
import numpy as np

rng = np.random.default_rng(SEED)
dates = pd.date_range(START_DATE, periods=N_DAYS, freq="D")
weekend_lift = np.where(dates.dayofweek >= 5, 1.35, 1.0)
trend = 1 + 0.0015 * np.arange(N_DAYS)
orders_per_day = rng.poisson(BASE_ORDERS_PER_DAY * weekend_lift * trend)
order_dates = np.repeat(dates.values, orders_per_day)
n = len(order_dates)

# %% Order lines
units_lambda = {"Electronics": 1.0, "Home": 1.2, "Grocery": 5.0, "Apparel": 1.3}  # units = 1 + Poisson(lambda)
product_weights = rng.dirichlet(np.ones(len(products)) * 5)
prod_idx = rng.choice(len(products), size=n, p=product_weights)
store_idx = rng.integers(0, len(stores), size=n)

orders = pd.DataFrame({
    "order_date": order_dates,
    "region": stores["region"].values[store_idx],
    "store_id": stores["store_id"].values[store_idx],
    "customer_id": [f"C{c:05d}" for c in rng.integers(1, 3001, size=n)],
    "product_id": products["product_id"].values[prod_idx],
    "category": products["category"].values[prod_idx],
})
orders["units"] = 1 + rng.poisson(orders["category"].map(units_lambda).values)
orders["unit_price"] = (products["list_price"].values[prod_idx] * rng.normal(1.0, 0.02, size=n)).round(2)
orders["discount_pct"] = rng.choice([0.0, 0.05, 0.10, 0.15, 0.20], size=n, p=[0.60, 0.15, 0.12, 0.08, 0.05])
orders["revenue"] = (orders["units"] * orders["unit_price"] * (1 - orders["discount_pct"])).round(2)
orders["cost"] = (orders["units"] * products["unit_cost"].values[prod_idx]).round(2)

# %% Time-series anomalies (whole region-days, not single rows)
truth = []

outage_days = pd.date_range("2026-09-10", "2026-09-12")
outage_mask = (orders["region"] == "North") & orders["order_date"].isin(outage_days)
orders = orders[~outage_mask]
for d in outage_days:
    truth.append({"key": f"North|{d.date()}", "anomaly_type": "ts_drop", "note": "No orders recorded (simulated data feed outage)"})

spike_day = pd.Timestamp("2026-08-20")
spike_rows = orders[orders["region"] == "West"].sample(70, random_state=SEED).copy()
spike_rows["order_date"] = spike_day
orders = pd.concat([orders, spike_rows])
truth.append({"key": f"West|{spike_day.date()}", "anomaly_type": "ts_spike", "note": "70 extra orders in one day"})

# %% Assign order IDs in date order
orders = orders.sort_values(["order_date", "store_id"], kind="stable").reset_index(drop=True)
orders.insert(0, "order_id", [f"ORD-{100001 + i}" for i in range(len(orders))])

# %% Pick distinct rows for row-level injections (never on the spike day)
eligible = orders.index[orders["order_date"] != spike_day].to_numpy()
electronics = orders.index[(orders["order_date"] != spike_day) & (orders["category"] == "Electronics")].to_numpy()

multi_rows = rng.choice(electronics, size=3, replace=False)
remaining = np.setdiff1d(eligible, multi_rows)
picks = list(rng.choice(remaining, size=20, replace=False))

orders["order_date"] = orders["order_date"].dt.date.astype(object)
orders["units"] = orders["units"].astype(object)
orders["product_id"] = orders["product_id"].astype(object)
unit_cost = products.set_index("product_id")["unit_cost"]


def record(idx, anomaly_type, note):
    truth.append({"key": orders.at[idx, "order_id"], "anomaly_type": anomaly_type, "note": note})


def reprice(idx):
    orders.at[idx, "revenue"] = round(orders.at[idx, "units"] * orders.at[idx, "unit_price"] * (1 - orders.at[idx, "discount_pct"]), 2)


# %% Rule-breaking rows
for idx in [picks.pop(), picks.pop()]:
    orders.at[idx, "units"] = -orders.at[idx, "units"]
    reprice(idx)
    record(idx, "negative_units", "Units entered as negative")

for idx in [picks.pop(), picks.pop()]:
    orders.at[idx, "revenue"] = round(orders.at[idx, "revenue"] * 10, 2)
    record(idx, "revenue_mismatch", "Revenue keyed with an extra zero")

for idx, bad_id in zip([picks.pop(), picks.pop()], ["P099", "P0O7"]):
    orders.at[idx, "product_id"] = bad_id
    record(idx, "unknown_product", f"product_id {bad_id} not in the product list")

idx = picks.pop()
orders.at[idx, "discount_pct"] = 1.25
reprice(idx)
record(idx, "invalid_discount", "Discount of 125%")

idx = picks.pop()
orders.at[idx, "order_date"] = orders.at[idx, "order_date"].replace(year=2062)
record(idx, "future_date", "Year typed as 2062 instead of 2026")

# %% Statistical outliers (internally consistent rows with unusual values)
for idx, factor in zip([picks.pop(), picks.pop(), picks.pop()], [0.1, 0.1, 3.5]):
    orders.at[idx, "unit_price"] = round(orders.at[idx, "unit_price"] * factor, 2)
    reprice(idx)
    record(idx, "price_outlier", f"Unit price x{factor} (decimal slip / wrong price)")

for idx in [picks.pop(), picks.pop(), picks.pop()]:
    orders.at[idx, "units"] = int(rng.integers(60, 121))
    reprice(idx)
    orders.at[idx, "cost"] = round(orders.at[idx, "units"] * unit_cost[orders.at[idx, "product_id"]], 2)
    record(idx, "units_outlier", "Bulk quantity far above normal")

# Multivariate: each value is plausible alone, the combination is not
for idx in multi_rows:
    orders.at[idx, "units"] = 4
    orders.at[idx, "discount_pct"] = 0.35
    orders.at[idx, "revenue"] = round(4 * orders.at[idx, "unit_price"] * 0.65, 2)
    orders.at[idx, "cost"] = round(4 * unit_cost[orders.at[idx, "product_id"]], 2)
    record(idx, "multivariate", "35% discount + 4 units on Electronics -> negative margin")

# %% Duplicates and malformed rows (appended as if a batch was re-imported)
dup_exact = orders.loc[[picks.pop(), picks.pop()]].copy()
for idx in dup_exact.index:
    record(idx, "duplicate_order", "Exact duplicate row")

conflict_idx = picks.pop()
dup_conflict = orders.loc[[conflict_idx]].copy()
dup_conflict["units"] = dup_conflict["units"] + 2
dup_conflict["revenue"] = (dup_conflict["units"] * dup_conflict["unit_price"] * (1 - dup_conflict["discount_pct"])).astype(float).round(2)
record(conflict_idx, "duplicate_order", "Same order_id, different units")

orders = pd.concat([orders, dup_exact, dup_conflict], ignore_index=True)

malformed = [picks.pop(), picks.pop(), picks.pop()]
orders.at[malformed[0], "units"] = "twelve"
orders.at[malformed[1], "order_date"] = None
orders.at[malformed[2], "product_id"] = None
record(malformed[0], "malformed_row", "units typed as text")
record(malformed[1], "malformed_row", "order_date blank")
record(malformed[2], "malformed_row", "product_id blank")

# %% Write the workbook and the answer key
import os

os.makedirs(DATA_DIR, exist_ok=True)
with pd.ExcelWriter(os.path.join(DATA_DIR, "sales_data.xlsx"), engine="openpyxl") as writer:
    orders.to_excel(writer, sheet_name="Orders", index=False)
    products.to_excel(writer, sheet_name="Products", index=False)
    stores.to_excel(writer, sheet_name="Stores", index=False)

truth_df = pd.DataFrame(truth)
truth_df.to_csv(os.path.join(DATA_DIR, "injected_anomalies.csv"), index=False)

print(f"Wrote {len(orders):,} rows to {DATA_DIR}/sales_data.xlsx")
print(f"Planted {len(truth_df)} anomalies:")
print(truth_df["anomaly_type"].value_counts().to_string())
