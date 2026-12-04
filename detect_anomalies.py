# %% [markdown]
# # Anomaly detection for any table
# Reads a CSV / XLS / XLSX file, works out what each column is (ID, date, number, category, text),
# and runs four layers of checks that need no knowledge of the dataset:
#   1. Data quality rules  - missing values, unreadable values, duplicates, impossible negatives,
#                            future dates, one-off category values
#   2. Single columns      - values far outside a column's normal range (robust z / IQR)
#   3. Column pairs + rows - broken relationships between correlated columns, Isolation Forest
#   4. Time series         - if there is a date column: daily row counts and totals vs a baseline
#
# Outputs (read by agent.py and app.py):
#   output/anomalies.csv         one row per finding
#   output/summary_metrics.json  dataset profile + trends
#   output/dataset.pkl           the loaded table, so the AI agent can look up rows
# Detection is deterministic. The AI layer only reads these outputs.

# %% Settings (each can be overridden by an environment variable of the same name,
# or by a variable passed in by the app, which keeps each visitor's run separate)
import os


def setting(name, default=None):
    return globals().get("SETTINGS", {}).get(name) or os.environ.get(name) or default


DATA_PATH = setting("DATA_PATH", "data/sales_data.xlsx")
SHEET = setting("SHEET") or None                                # Excel sheet; None = the largest sheet
OUTPUT_DIR = setting("OUTPUT_DIR", "output")
AS_OF_DATE = setting("AS_OF_DATE") or None                      # dates after this are "future"; None = today
Z_THRESHOLD = float(setting("Z_THRESHOLD", 5.0))                # robust z for single-column outliers
RELATION_Z_THRESHOLD = float(setting("RELATION_Z_THRESHOLD", 6.0))  # robust z for broken column relationships
IF_CONTAMINATION = float(setting("IF_CONTAMINATION", 0.0005))   # share of rows Isolation Forest flags
TS_Z_THRESHOLD = float(setting("TS_Z_THRESHOLD", 4.0))          # robust z for a daily spike / drop
TS_WINDOW_DAYS = 28
RANDOM_STATE = 42

# %% Load the file
import numpy as np
import pandas as pd

ext = os.path.splitext(DATA_PATH)[1].lower()
sheets_available = []
if ext in (".csv", ".txt", ".tsv"):
    try:
        raw = pd.read_csv(DATA_PATH, sep=None, engine="python", dtype=str, keep_default_na=True)
    except UnicodeDecodeError:
        raw = pd.read_csv(DATA_PATH, sep=None, engine="python", dtype=str, keep_default_na=True, encoding="latin-1")
    sheet_used = None
elif ext in (".xlsx", ".xlsm", ".xls"):
    all_sheets = pd.read_excel(DATA_PATH, sheet_name=None)
    sheets_available = list(all_sheets)
    sheet_used = SHEET if SHEET in all_sheets else max(all_sheets, key=lambda s: len(all_sheets[s]))
    raw = all_sheets[sheet_used]
else:
    raise ValueError(f"Unsupported file type '{ext}'. Use .csv, .xlsx, .xls or .xlsm")

raw = raw.dropna(how="all").dropna(axis=1, how="all")
raw.columns = [str(c).strip() if not str(c).startswith("Unnamed") else f"column_{i + 1}" for i, c in enumerate(raw.columns)]
raw = raw.reset_index(drop=True)
if raw.empty:
    raise ValueError("The file has no data rows.")
FIRST_DATA_ROW = 2  # row 1 is the header in both CSV and Excel
row_number = pd.Series(raw.index + FIRST_DATA_ROW, index=raw.index)
print(f"Loaded {len(raw):,} rows x {raw.shape[1]} columns from {DATA_PATH}" + (f" (sheet '{sheet_used}')" if sheet_used else ""))

# %% Work out what each column is
import re

as_of = pd.Timestamp(AS_OF_DATE) if AS_OF_DATE else pd.Timestamp.today().normalize()
data = pd.DataFrame(index=raw.index)   # typed copy of the table
roles, unparsed = {}, {}               # column -> role; column -> mask of values that failed to parse
ID_NAME = re.compile(r"(^|_|\b)(id|key|code|uuid|guid|number|no|ref)($|_|\b)", re.I)

for col in raw.columns:
    s = raw[col]
    present = s.notna() & (s.astype(str).str.strip() != "")
    n_present = present.sum()
    if n_present == 0:
        continue
    if pd.api.types.is_datetime64_any_dtype(s):
        data[col], roles[col] = s, "date"
        continue
    if pd.api.types.is_bool_dtype(s):
        data[col], roles[col] = s.astype("string"), "category"
        continue
    num = pd.to_numeric(s.astype(str).str.replace(",", "", regex=False).str.strip().where(present), errors="coerce") \
        if not pd.api.types.is_numeric_dtype(s) else s.astype(float)
    num_share = num.notna().sum() / n_present
    if num_share >= 0.9:
        data[col], roles[col] = num, "numeric"
        unparsed[col] = present & num.isna()
        continue
    dt = pd.to_datetime(s.where(present), errors="coerce", format="mixed") if s.dtype == object else pd.Series(pd.NaT, index=s.index)
    if dt.notna().sum() / n_present >= 0.9:
        data[col], roles[col] = dt, "date"
        unparsed[col] = present & dt.isna()
        continue
    text = s.astype("string").str.strip().where(present)
    data[col] = text
    unique_ratio = text.nunique() / n_present
    if unique_ratio >= 0.95 and (ID_NAME.search(col) or text.str.len().median() <= 40):
        roles[col] = "id"
    elif text.nunique() <= max(50, 0.02 * n_present) or text.nunique() <= 200:
        roles[col] = "category"
    else:
        roles[col] = "text"

# Numbers that are really identifiers (unique integers named like an ID, or a 1..n counter)
for col in [c for c, r in roles.items() if r == "numeric"]:
    s = data[col].dropna()
    is_int = (s % 1 == 0).all()
    if is_int and s.nunique() / max(len(s), 1) >= 0.98 and (ID_NAME.search(col) or s.is_monotonic_increasing):
        roles[col] = "id"
        data[col] = data[col].astype("Int64").astype("string")
    elif s.nunique() <= 2:
        roles[col] = "category"
        data[col] = data[col].astype("string")

cols_by = lambda role: [c for c, r in roles.items() if r == role]
id_col = next(iter(sorted(cols_by("id"), key=lambda c: (not ID_NAME.search(c), raw.columns.get_loc(c)))), None)
date_col = max(cols_by("date"), key=lambda c: data[c].nunique(), default=None)
numeric_cols = cols_by("numeric")

MEASURE_HINT = ["revenue", "sales", "amount", "total", "value", "price", "cost", "spend", "profit", "qty", "quantity", "count"]
measure_col = next((c for h in MEASURE_HINT for c in numeric_cols if h in c.lower()), None)

SEGMENT_HINT = ["region", "country", "state", "city", "store", "branch", "site", "segment", "channel", "department", "category", "type"]
segment_options = [c for c in cols_by("category") if 2 <= data[c].nunique() <= 12]
segment_col = next((c for h in SEGMENT_HINT for c in segment_options if h in c.lower()), segment_options[0] if segment_options else None)

print("Column roles:", {r: cols_by(r) for r in ["id", "date", "numeric", "category", "text"] if cols_by(r)})
print(f"Record ID: {id_col} | date: {date_col} | main measure: {measure_col} | segment: {segment_col}")

# %% Helpers shared by the checks
# Above this many rows, a check reports one summary (or only the most extreme rows). If 1 row in 10
# is "unusual", that is just what the column looks like, so small files get a smaller limit.
ROW_LIMIT = min(50, max(5, len(raw) // 20))

finding_frames = []


def row_findings(mask, check, method, severity, details, column=None, impact=None):
    """Add one finding per flagged row (or one summary finding if there are too many)."""
    mask = mask.fillna(False).astype(bool)
    idx = raw.index[mask]
    if len(idx) == 0:
        return
    details = pd.Series(details, index=raw.index) if not isinstance(details, pd.Series) else details
    severity = pd.Series(severity, index=raw.index) if not isinstance(severity, pd.Series) else severity
    if len(idx) > ROW_LIMIT:
        examples = ", ".join(str(r) for r in row_number[idx[:8]])
        finding_frames.append(pd.DataFrame([{
            "row": pd.NA, "record_id": pd.NA, "date": pd.NA, "segment": pd.NA, "column": column,
            "check": check, "method": method, "severity_hint": "medium", "impact": np.nan,
            "detail": f"{len(idx):,} rows ({len(idx) / len(raw):.1%}) - {details.loc[idx[0]]} ... e.g. rows {examples}",
        }]))
        return
    f = pd.DataFrame({
        "row": row_number[idx].values,
        "record_id": data[id_col][idx].values if id_col else pd.NA,
        "date": data[date_col][idx].values if date_col else pd.NaT,
        "segment": data[segment_col][idx].values if segment_col else pd.NA,
        "column": column,
        "check": check,
        "method": method,
        "severity_hint": severity.loc[idx].values,
        "impact": (impact.loc[idx].values if impact is not None else (data[measure_col][idx].values if measure_col else np.nan)),
        "detail": details.loc[idx].values,
    })
    finding_frames.append(f)


def robust_z(values):
    """Robust z-score (median / MAD). Falls back to the IQR when the MAD is zero."""
    med = values.median()
    mad = (values - med).abs().median()
    if mad > 0:
        return 0.6745 * (values - med) / mad
    q1, q3 = values.quantile(0.25), values.quantile(0.75)
    iqr = q3 - q1
    if iqr > 0:
        return (values - med) / (iqr / 1.349)
    return pd.Series(0.0, index=values.index)


def transformed(col):
    """Log-scale skewed columns so 'long tail' values don't look like outliers (sign is kept,
    so a few negative values don't switch the transform off)."""
    s = data[col].astype(float)
    if abs(s.skew()) > 1:
        return np.sign(s) * np.log1p(s.abs()), True
    return s, False


def fmt(v):
    if isinstance(v, (float, np.floating)):
        return f"{v:,.2f}" if abs(v) < 1e6 else f"{v:,.0f}"
    return str(v)


# %% Check 1: missing values
for col in raw.columns:
    if col not in roles:
        continue
    missing = data[col].isna() & ~unparsed.get(col, pd.Series(False, index=raw.index))
    n_miss = int(missing.sum())
    if n_miss == 0:
        continue
    fill = 1 - n_miss / len(raw)
    if fill >= 0.99 and n_miss <= ROW_LIMIT:
        row_findings(missing, "missing_value", "rule", "medium", f"'{col}' is blank (it is filled in {fill:.1%} of rows)", column=col)
    else:
        finding_frames.append(pd.DataFrame([{
            "row": pd.NA, "record_id": pd.NA, "date": pd.NA, "segment": pd.NA, "column": col, "check": "missing_value",
            "method": "rule", "severity_hint": "medium" if 0.5 <= fill < 0.99 else "low", "impact": np.nan,
            "detail": f"Column '{col}' is empty in {n_miss:,} rows ({1 - fill:.1%})",
        }]))

# %% Check 2: values that can't be read as the column's type (text in a number column, bad dates)
for col, mask in unparsed.items():
    if mask.any():
        row_findings(mask, "unreadable_value", "rule", "medium",
                     "'" + col + "' = '" + raw[col].astype(str) + f"' is not a valid {roles[col]}", column=col)

# %% Check 3: duplicate rows and duplicate IDs
dup_rows = raw.duplicated(keep=False)
copies = raw.groupby(list(raw.columns), dropna=False).ngroup()
dup_detail = "Exact duplicate row (rows " + copies.map(row_number.groupby(copies).apply(lambda s: ", ".join(map(str, s)))) + ")"
row_findings(dup_rows, "duplicate_row", "rule", "high", dup_detail)

if id_col:
    dup_id = data[id_col].notna() & data[id_col].duplicated(keep=False) & ~dup_rows
    if dup_id.any():
        rows_per_id = row_number[dup_id].groupby(data[id_col][dup_id]).apply(lambda s: ", ".join(map(str, s)))
        row_findings(dup_id, "duplicate_id", "rule", "high",
                     f"'{id_col}' " + data[id_col].astype(str) + " is used by different rows (rows " + data[id_col].map(rows_per_id).fillna("") + ")",
                     column=id_col)

# %% Check 4: negative values in columns that are otherwise never negative
for col in numeric_cols:
    s = data[col]
    neg = s < 0
    if neg.any() and (s.dropna() >= 0).mean() >= 0.99:
        row_findings(neg, "negative_value", "rule", "high",
                     f"'{col}' = " + s.map(fmt) + f" is negative, but {(s.dropna() >= 0).mean():.1%} of values are >= 0", column=col)

# %% Check 5: dates in the future
for col in cols_by("date"):
    s = data[col]
    future = s > as_of + pd.Timedelta(days=1)
    if future.any() and (s.dropna() <= as_of + pd.Timedelta(days=1)).mean() >= 0.95:
        row_findings(future, "future_date", "rule", "medium",
                     f"'{col}' = " + s.dt.strftime("%Y-%m-%d").fillna("") + f" is after today ({as_of.date()})", column=col)

# %% Check 6: one-off category values (possible typos or unknown codes)
if len(raw) >= 300:
    for col in cols_by("category"):
        counts = data[col].value_counts()
        if not 3 <= len(counts) <= 200:
            continue
        rare_values = counts[(counts <= 2) & (counts / len(raw) < 0.001)].index
        if len(rare_values) == 0 or len(rare_values) > max(3, 0.2 * len(counts)):
            continue
        common = ", ".join(map(str, counts.drop(rare_values).index[:4]))
        rare = data[col].isin(rare_values)
        row_findings(rare, "rare_category", "rule", "medium",
                     f"'{col}' = '" + data[col].astype(str) + f"' appears only once or twice (common values: {common})", column=col)

# %% Check 7: single-column outliers (robust z-score, log scale for skewed columns)
flagged_by_value = set()
for col in numeric_cols:
    values, logged = transformed(col)
    if values.nunique() < 5:
        continue
    z = robust_z(values)
    out = z.abs() > Z_THRESHOLD
    if not out.any():
        continue
    if out.sum() > ROW_LIMIT:  # keep the most extreme
        out = z.abs() >= z.abs()[out].nlargest(ROW_LIMIT).min()
    flagged_by_value |= set(raw.index[out])
    med = data[col].median()
    row_findings(out, "value_outlier", "robust_zscore" + ("_log" if logged else ""),
                 np.where(z.abs() > 2 * Z_THRESHOLD, "high", "medium"),
                 f"'{col}' = " + data[col].map(fmt) + f" vs a typical {fmt(med)} (robust z = " + z.round(1).astype(str) + ")",
                 column=col)

# %% Check 8: broken relationships between strongly related columns
# If two columns normally move together (e.g. revenue and cost), a row where one is far off
# from what the other predicts is suspicious even when both values look normal on their own.
relation_cols = numeric_cols[:15]
residual_z = {}
for i, a in enumerate(relation_cols):
    for b in relation_cols[i + 1:]:
        pair = pd.concat([transformed(a)[0], transformed(b)[0]], axis=1).dropna()
        if len(pair) < 50 or pair.iloc[:, 0].nunique() < 5 or pair.iloc[:, 1].nunique() < 5:
            continue
        if abs(pair.iloc[:, 0].corr(pair.iloc[:, 1], method="spearman")) < 0.8:
            continue
        slope, intercept = np.polyfit(pair.iloc[:, 0], pair.iloc[:, 1], 1)
        z = robust_z(pair.iloc[:, 1] - (slope * pair.iloc[:, 0] + intercept))
        residual_z[(a, b)] = z

if residual_z:
    rel = pd.DataFrame(residual_z).abs()
    worst = rel.max(axis=1).reindex(raw.index).fillna(0)
    out = worst > RELATION_Z_THRESHOLD
    if out.sum() > ROW_LIMIT:
        out = worst >= worst[out].nlargest(ROW_LIMIT).min()
    details = pd.Series("", index=raw.index)
    for i in raw.index[out]:
        pairs = rel.loc[i][rel.loc[i] > RELATION_Z_THRESHOLD].sort_values(ascending=False).index[:2]
        details[i] = "Columns that normally move together disagree: " + "; ".join(
            f"'{a}' = {fmt(data.at[i, a])} with '{b}' = {fmt(data.at[i, b])}" for a, b in pairs) + f" (z = {worst[i]:.1f})"
    row_findings(out, "broken_relationship", "pairwise_regression", np.where(worst > 2 * RELATION_Z_THRESHOLD, "high", "medium"), details)

# %% Check 9: unusual combinations across all numeric columns (Isolation Forest)
if len(numeric_cols) >= 2 and len(raw) >= 100:
    from sklearn.ensemble import IsolationForest

    feats = pd.DataFrame({c: robust_z(transformed(c)[0]) for c in numeric_cols}).clip(-10, 10).fillna(0)
    # Also give it the "do related columns agree?" signals, so a big-but-consistent row
    # (e.g. a large order) looks less odd than a row whose columns contradict each other.
    for (a, b), z in residual_z.items():
        feats[f"{a}~{b}"] = z.reindex(raw.index).clip(-10, 10).fillna(0)
    model = IsolationForest(n_estimators=300, max_samples=min(4096, len(feats)), contamination=IF_CONTAMINATION,
                            random_state=RANDOM_STATE)
    iso = pd.Series(model.fit_predict(feats) == -1, index=raw.index)
    details = pd.Series("", index=raw.index)
    for i in raw.index[iso]:
        top = feats.loc[i, numeric_cols].abs().sort_values(ascending=False).index[:3]
        text = "Unusual combination: " + ", ".join(f"'{c}' = {fmt(data.at[i, c])} (typical {fmt(data[c].median())})" for c in top)
        details[i] = text + (" - also a single-column outlier" if i in flagged_by_value else "")
    row_findings(iso, "multivariate_outlier", "isolation_forest", "medium", details)

# %% Check 10: daily volume per segment vs a weekday-adjusted rolling baseline
daily = pd.DataFrame()
ts_ok = False
if date_col:
    keep = ~raw.duplicated() & data[date_col].notna() & (data[date_col] <= as_of + pd.Timedelta(days=1))
    base = pd.DataFrame({"day": data[date_col][keep].dt.normalize(),
                         "segment": data[segment_col][keep].fillna("(blank)") if segment_col else "All",
                         "value": data[measure_col][keep] if measure_col else 1.0})
    span_days = (base["day"].max() - base["day"].min()).days + 1 if len(base) else 0
    rows_per_day = len(base) / max(span_days, 1)
    if segment_col and rows_per_day / base["segment"].nunique() < 5:  # too thin per segment: use the whole table
        base["segment"] = "All"
    ts_ok = span_days >= 42 and rows_per_day >= 5

if ts_ok:
    days = pd.date_range(base["day"].min(), base["day"].max(), freq="D")
    segs = sorted(base["segment"].unique())
    daily = base.groupby(["day", "segment"]).agg(rows=("value", "size"), total=("value", "sum"))
    daily = daily.reindex(pd.MultiIndex.from_product([days, segs], names=["day", "segment"]), fill_value=0)
    for metric in ["rows", "total"]:
        wide = daily[metric].unstack("segment")
        weekday_factor = (wide.groupby(wide.index.dayofweek).transform("median") / wide.median()).replace(0, np.nan).fillna(1)
        adjusted = wide / weekday_factor
        if metric == "total" and (adjusted.min().min() >= 0):
            adjusted = np.log1p(adjusted)
        baseline = adjusted.shift(1).rolling(TS_WINDOW_DAYS, min_periods=14).median()
        residual = adjusted - baseline
        spread = (residual - residual.median()).abs().median().replace(0, np.nan)
        expected = np.expm1(baseline) if metric == "total" and (wide.min().min() >= 0) else baseline
        daily[f"{metric}_baseline"] = (expected * weekday_factor).stack()
        daily[f"{metric}_z"] = (0.6745 * residual / spread).stack()
    daily = daily.reset_index()

    ts_mask = (daily["rows_z"].abs() > TS_Z_THRESHOLD) | (daily["total_z"].abs() > TS_Z_THRESHOLD) \
        | ((daily["rows"] == 0) & daily["rows_baseline"].notna() & (daily["rows_baseline"] >= 3))
    ts = daily[ts_mask]
    is_drop = ts["rows_z"].fillna(0) + ts["total_z"].fillna(0) < 0
    label = measure_col or "rows"
    finding_frames.append(pd.DataFrame({
        "row": pd.NA, "record_id": pd.NA, "date": ts["day"].values, "segment": ts["segment"].values, "column": date_col,
        "check": np.where(is_drop, "volume_drop", "volume_spike"), "method": "rolling_robust_zscore", "severity_hint": "high",
        "impact": (ts["total"] - ts["total_baseline"]).abs().values,
        "detail": [
            (f"No rows recorded for {s} (possible data feed gap). " if r == 0 else f"{s}: ")
            + f"{r:.0f} rows vs expected {rb:.0f} (z={rz:+.1f})" + (f"; {label} {fmt(t)} vs expected {fmt(tb)} (z={tz:+.1f})" if measure_col else "")
            for s, r, rb, rz, t, tb, tz in zip(ts["segment"], ts["rows"], ts["rows_baseline"], ts["rows_z"],
                                               ts["total"], ts["total_baseline"], ts["total_z"])
        ],
    }))

# %% Combine findings
cols = ["row", "record_id", "date", "segment", "column", "check", "method", "severity_hint", "impact", "detail"]
frames = [fr[cols].astype(object) for fr in finding_frames if len(fr)]
findings = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(columns=cols)
findings["severity_rank"] = findings["severity_hint"].map({"high": 0, "medium": 1, "low": 2})
findings["impact"] = pd.to_numeric(findings["impact"], errors="coerce").abs().round(2)
findings = findings.sort_values(["severity_rank", "impact"], ascending=[True, False], na_position="last").drop(columns="severity_rank")
findings.insert(0, "finding_id", [f"F{i:03d}" for i in range(1, len(findings) + 1)])
findings["date"] = pd.to_datetime(findings["date"], errors="coerce").dt.strftime("%Y-%m-%d")
findings["row"] = findings["row"].astype("Int64")

# %% Dataset profile and trends (the AI agent's view of the whole table)
clean = data[~raw.duplicated()]
profiles = []
for col in raw.columns:
    if col not in roles:
        continue
    s = data[col]
    p = {"column": col, "role": roles[col], "missing_pct": round(100 * s.isna().mean(), 1), "unique": int(s.nunique())}
    if roles[col] == "numeric":
        p.update({"min": float(s.min()), "median": float(s.median()), "mean": round(float(s.mean()), 4),
                  "max": float(s.max()), "sum": round(float(s.sum()), 2)})
    elif roles[col] == "date":
        p.update({"min": str(s.min().date()), "max": str(s.max().date())})
    else:
        p["top_values"] = {str(k): int(v) for k, v in s.value_counts().head(5).items()}
    profiles.append(p)

trend, last30, segments = [], None, []
if date_col:
    dated = clean[clean[date_col].notna() & (clean[date_col] <= as_of + pd.Timedelta(days=1))]
    if len(dated):
        month = dated[date_col].dt.to_period("M").astype(str)
        g = dated.groupby(month)
        mt = pd.DataFrame({"rows": g.size()})
        if measure_col:
            mt["total"] = g[measure_col].sum()
        key = "total" if measure_col else "rows"
        mt["change_pct"] = (mt[key].pct_change() * 100).round(1)
        trend = [{"month": m, **{k: (None if pd.isna(v) else round(float(v), 2)) for k, v in r.items()}} for m, r in mt.iterrows()]
        end = dated[date_col].max()
        cur = dated[dated[date_col] > end - pd.Timedelta(days=30)]
        prev = dated[(dated[date_col] <= end - pd.Timedelta(days=30)) & (dated[date_col] > end - pd.Timedelta(days=60))]
        cv = cur[measure_col].sum() if measure_col else len(cur)
        pv = prev[measure_col].sum() if measure_col else len(prev)
        last30 = {"metric": measure_col or "rows", "last_30_days": round(float(cv), 2), "prior_30_days": round(float(pv), 2),
                  "change_pct": round(100 * (cv - pv) / pv, 1) if pv else None}
if segment_col:
    g = clean.groupby(segment_col)
    seg = pd.DataFrame({"rows": g.size()})
    if measure_col:
        seg["total"] = g[measure_col].sum()
    key = "total" if measure_col else "rows"
    seg["share_pct"] = (100 * seg[key] / seg[key].sum()).round(1)
    segments = [{"segment": str(s), **{k: round(float(v), 2) for k, v in r.items()}} for s, r in seg.sort_values(key, ascending=False).iterrows()]

metrics = {
    "as_of_date": str(as_of.date()),
    "dataset": {
        "file": os.path.basename(DATA_PATH), "sheet": sheet_used, "other_sheets": [s for s in sheets_available if s != sheet_used],
        "rows": len(raw), "columns": raw.shape[1],
        "missing_cells_pct": round(100 * raw.isna().mean().mean(), 2), "duplicate_rows": int(raw.duplicated().sum()),
    },
    "detected_structure": {"record_id": id_col, "date": date_col, "main_measure": measure_col, "segment": segment_col,
                           "roles": {r: cols_by(r) for r in ["id", "date", "numeric", "category", "text"]}},
    "period": {"start": str(data[date_col][data[date_col] <= as_of + pd.Timedelta(days=1)].min().date()),
               "end": str(data[date_col][data[date_col] <= as_of + pd.Timedelta(days=1)].max().date())} if date_col else None,
    "columns": profiles[:80],
    "monthly_trend": trend,
    "last_30_vs_prior_30_days": last30,
    "by_segment": segments,
    "anomalies": {
        "total": len(findings),
        "by_severity": findings["severity_hint"].value_counts().to_dict(),
        "by_check": findings["check"].value_counts().to_dict(),
    },
}

# %% Save outputs
import json

os.makedirs(OUTPUT_DIR, exist_ok=True)
findings.to_csv(os.path.join(OUTPUT_DIR, "anomalies.csv"), index=False)
with open(os.path.join(OUTPUT_DIR, "summary_metrics.json"), "w", encoding="utf-8") as fh:
    json.dump(metrics, fh, indent=2, default=lambda o: o.item() if hasattr(o, "item") else str(o))
table = raw.copy()
table.insert(0, "_row", row_number)
table.astype(str).replace({"nan": "", "None": "", "NaT": ""}).to_pickle(os.path.join(OUTPUT_DIR, "dataset.pkl"))

# %% Printed report
print("\n" + "=" * 78)
print(f"ANOMALY REPORT  |  {metrics['dataset']['file']}  |  {len(raw):,} rows  |  as of {metrics['as_of_date']}")
print("=" * 78)
print(f"{len(findings)} findings  ({', '.join(f'{k}: {v}' for k, v in metrics['anomalies']['by_severity'].items())})")
print(findings["check"].value_counts().to_string())
pd.set_option("display.max_colwidth", 110)
pd.set_option("display.width", 200)
print("\nTop findings:")
print(findings.head(15)[["finding_id", "severity_hint", "check", "row", "record_id", "detail"]].to_string(index=False))
print(f"\nSaved {OUTPUT_DIR}/anomalies.csv, summary_metrics.json, dataset.pkl")
