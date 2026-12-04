# %% [markdown]
# # Score the detector against the sample dataset's answer key
# Recall: share of planted anomalies that at least one check caught.
# Precision: share of flagged records / segment-days that were actually planted.

# %% Load answer key and findings
import pandas as pd

truth = pd.read_csv("data/injected_anomalies.csv")
found = pd.read_csv("output/anomalies.csv")

# Row findings are keyed by the record ID, time-series findings by "Segment|YYYY-MM-DD"
ts_key = found["segment"].astype(str) + "|" + found["date"].astype(str)
found["key"] = found["record_id"].where(found["record_id"].notna(), ts_key.where(found["check"].str.startswith("volume_")))
found = found[found["key"].notna()]
checks_by_key = found.groupby("key")["check"].apply(lambda s: ", ".join(sorted(set(s))))

# %% Recall by anomaly type
truth["caught"] = truth["key"].isin(checks_by_key.index)
truth["caught_by"] = truth["key"].map(checks_by_key).fillna("-")
recall = truth.groupby("anomaly_type").agg(planted=("key", "count"), caught=("caught", "sum"))
recall["recall"] = (recall["caught"] / recall["planted"]).map("{:.0%}".format)
print("Recall by anomaly type")
print(recall.to_string())
print(f"\nOverall recall: {truth['caught'].mean():.0%} ({truth['caught'].sum()}/{len(truth)})")
missed = truth[~truth["caught"]]
if len(missed):
    print("\nMissed:")
    print(missed[["key", "anomaly_type", "note"]].to_string(index=False))

# %% Precision and false positives
flagged = set(checks_by_key.index)
hits = flagged & set(truth["key"])
print(f"\nPrecision: {len(hits) / max(len(flagged), 1):.0%} ({len(hits)}/{len(flagged)} flagged records/segment-days were planted)")
extra = found[~found["key"].isin(truth["key"])]
if len(extra):
    print("\nFlagged but not planted:")
    print(extra[["check", "row", "key", "detail"]].to_string(index=False))
