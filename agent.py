# %% [markdown]
# # AI agent layer
# A hand-written tool-calling loop (no LangChain, no framework), so every request, tool call
# and result is visible. It works with any LLM provider in llm.py: free (no key), free-key
# providers, paid providers, local Ollama, or any OpenAI-compatible server.
#
# The detector has already found the anomalies. The agent reads its output through tools, can
# look up the actual rows and column profiles, and then:
#   1. explains what the anomalies mean for this dataset and re-rates severity
#   2. decides which team needs an alert and drafts it      -> send_email tool
#   3. hands back a structured briefing                      -> submit_report tool
#
# Guardrails live in code, not only in the prompt: send_email refuses anything below the
# severity threshold, unknown teams, a second email to the same team, and findings that team
# doesn't own. If no model is reachable, an offline template does the same job without an LLM.

# %% Settings (env vars, or values the Streamlit app passes in for one visitor's run)
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(globals().get("__file__", "agent.py"))))  # so llm/notify import from anywhere

if os.path.exists(".env"):  # minimal .env support: KEY=VALUE lines
    with open(".env", encoding="utf-8") as fh:
        for line in fh:
            if "=" in line and not line.lstrip().startswith("#"):
                key, value = line.strip().split("=", 1)
                os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def setting(name, default=None):
    return globals().get("SETTINGS", {}).get(name) or os.environ.get(name) or default


from llm import PROVIDERS, chat, friendly_error, is_ready

PROVIDER = setting("LLM_PROVIDER", "Free (no key)")
if PROVIDER not in PROVIDERS:
    PROVIDER = "Free (no key)"
MODEL = setting("LLM_MODEL") or (PROVIDERS[PROVIDER]["models"] or ["default"])[0]
API_KEY = setting("LLM_API_KEY")            # optional: falls back to the provider's own env var / secret
BASE_URL = setting("LLM_BASE_URL")
AGENT_MODE = setting("AGENT_MODE", "auto")  # auto | llm | offline
OUTPUT_DIR = setting("OUTPUT_DIR", "output")
ROUTING_PATH = setting("ROUTING_PATH", os.path.join(os.path.dirname(os.path.abspath(globals().get("__file__", "agent.py"))), "config", "routing.json"))
OUTBOX_DIR = setting("OUTBOX_DIR", "outbox")
MAX_TURNS = 16
ON_EVENT = globals().get("ON_EVENT")  # the Streamlit app injects a callback for live progress

# %% Load the detector's output
import json

import pandas as pd

findings = pd.read_csv(os.path.join(OUTPUT_DIR, "anomalies.csv"))
with open(os.path.join(OUTPUT_DIR, "summary_metrics.json"), encoding="utf-8") as fh:
    metrics = json.load(fh)
with open(ROUTING_PATH, encoding="utf-8") as fh:
    routing = json.load(fh)
dataset = pd.read_pickle(os.path.join(OUTPUT_DIR, "dataset.pkl"))

check_to_team = {check: team for team, cfg in routing["teams"].items() for check in cfg["owns"]}
findings["owner_team"] = findings["check"].map(check_to_team).fillna("data_quality")
known_ids = set(findings["finding_id"])

ready, not_ready_reason = is_ready(PROVIDER, API_KEY, BASE_URL)
use_llm = AGENT_MODE == "llm" or (AGENT_MODE == "auto" and ready)
engine = f"{PROVIDER} / {MODEL}" if use_llm else "offline template (no AI model)"
print(f"Agent engine: {engine}  |  {len(findings)} findings loaded")

# %% Event log (printed, saved in the report, and streamed to the UI)
import time

trace = []
started = time.time()


def log_event(kind, title, data=None):
    event = {"t": round(time.time() - started, 2), "kind": kind, "title": title, "data": data}
    trace.append(event)
    print(f"[{event['t']:6.2f}s] {kind:<12} {title}")
    if ON_EVENT:
        ON_EVENT(event)


# %% Tool implementations
SEVERITY_RANK = {"low": 0, "medium": 1, "high": 2, "critical": 3}
threshold = routing["severity_threshold"]
emails_sent = []
final_report = {}
FINDING_COLS = ["finding_id", "severity_hint", "check", "owner_team", "row", "record_id", "date", "segment", "column", "impact", "detail"]


def records(df):
    return json.loads(df.to_json(orient="records", date_format="iso"))


def tool_get_dataset_overview():
    overview = dict(metrics)
    overview["columns"] = [{k: v for k, v in c.items() if k != "top_values"} | {"top_values": dict(list(c.get("top_values", {}).items())[:3])}
                           for c in metrics["columns"]]
    return overview


def tool_list_anomalies(severity="all", check="all", limit=60):
    rows = findings
    if severity != "all":
        rows = rows[rows["severity_hint"] == severity]
    if check != "all":
        rows = rows[rows["check"] == check]
    out = rows[FINDING_COLS].head(max(1, min(int(limit), 200)))
    return {"total_matching": len(rows), "returned": len(out), "findings": records(out)}


def tool_get_rows(row_numbers):
    wanted = [int(r) for r in row_numbers][:20]
    rows = dataset[dataset["_row"].isin(wanted)]
    return {"note": "Row numbers match the spreadsheet (row 1 is the header).", "rows": records(rows)}


def tool_get_column_summary(column):
    match = [c for c in metrics["columns"] if c["column"] == column]
    if not match:
        raise ValueError(f"No column '{column}'. Columns: {[c['column'] for c in metrics['columns']]}")
    col = dict(match[0])
    col["sample_values"] = dataset[column].dropna().astype(str).sample(min(8, dataset[column].notna().sum()), random_state=0).tolist()
    col["findings_in_column"] = int((findings["column"] == column).sum())
    return col


def tool_get_routing_rules():
    return {"severity_threshold": threshold, "max_emails_per_run": routing["max_emails_per_run"],
            "teams": {k: {"name": v["name"], "owns_checks": v["owns"], "why": v["why"]} for k, v in routing["teams"].items()},
            "already_emailed": [e["team"] for e in emails_sent]}


def tool_send_email(team, subject, body, severity, finding_ids):
    if team not in routing["teams"]:
        raise ValueError(f"Unknown team '{team}'. Valid teams: {list(routing['teams'])}")
    if severity not in SEVERITY_RANK:
        raise ValueError(f"Severity must be one of {list(SEVERITY_RANK)}")
    if SEVERITY_RANK[severity] < SEVERITY_RANK[threshold]:
        raise ValueError(f"Blocked: severity '{severity}' is below the alert threshold '{threshold}'. Mention it in the report instead.")
    if any(e["team"] == team for e in emails_sent):
        raise ValueError(f"Blocked: {team} was already emailed in this run. Put everything for one team in one email.")
    if len(emails_sent) >= routing["max_emails_per_run"]:
        raise ValueError("Blocked: email limit for this run reached.")
    unknown = [f for f in finding_ids if f not in known_ids]
    if not finding_ids or unknown:
        raise ValueError(f"Cite existing finding IDs. Unknown: {unknown}" if unknown else "Cite at least one finding ID.")
    owned = findings[findings["finding_id"].isin(finding_ids) & (findings["owner_team"] == team)]
    if owned.empty:
        raise ValueError(f"None of {finding_ids} belong to {team}; check get_routing_rules for ownership.")

    import notify

    notify.OUTBOX_DIR = OUTBOX_DIR
    cfg = routing["teams"][team]
    record = notify.send_email(to=[cfg["email"]], cc=routing["always_cc"], subject=subject, body=body,
                               severity=severity, sender=routing["from_address"],
                               metadata={"team": team, "team_name": cfg["name"], "finding_ids": finding_ids})
    record["team"] = team
    emails_sent.append(record)
    return {"status": "drafted", "to": record["to"], "delivered_via": record["delivered_via"]}


def tool_submit_report(**report):
    required = ["headline", "overall_severity", "executive_summary", "key_findings"]
    missing = [k for k in required if not report.get(k)]
    if missing:
        raise ValueError(f"Missing fields: {missing}")
    cited = {f for k in report["key_findings"] for f in k.get("finding_ids", [])}
    unknown = sorted(cited - known_ids)
    if unknown:
        raise ValueError(f"Report cites finding IDs that don't exist: {unknown}")
    report.setdefault("metric_highlights", [])
    report.setdefault("data_quality_note", "")
    report.setdefault("alerts_summary", "")
    final_report.update(report)
    return {"status": "report accepted"}


TOOL_FUNCTIONS = {
    "get_dataset_overview": tool_get_dataset_overview,
    "list_anomalies": tool_list_anomalies,
    "get_rows": tool_get_rows,
    "get_column_summary": tool_get_column_summary,
    "get_routing_rules": tool_get_routing_rules,
    "send_email": tool_send_email,
    "submit_report": tool_submit_report,
}


def call_tool(name, args):
    """Run one tool, log it, and return (result_json, is_error)."""
    log_event("tool_call", name, args)
    try:
        if name not in TOOL_FUNCTIONS:
            raise ValueError(f"Unknown tool '{name}'. Tools: {list(TOOL_FUNCTIONS)}")
        result, is_error = TOOL_FUNCTIONS[name](**args), False
    except Exception as exc:  # the model sees the error and can correct itself
        result, is_error = {"error": str(exc)}, True
    log_event("tool_error" if is_error else "tool_result", name, result)
    return json.dumps(result, default=str)[:30000], is_error


# %% Tool schemas (plain JSON schema: every provider understands it)
SEVERITIES = ["low", "medium", "high", "critical"]
TEAMS = list(routing["teams"])


def obj(properties, required=None):
    return {"type": "object", "properties": properties, "required": list(properties) if required is None else required}


TOOLS = [
    {"name": "get_dataset_overview", "parameters": obj({}),
     "description": "Profile of the whole dataset: file, size, detected structure (ID/date/measure/segment columns), every column's "
                    "type, missing %, range or top values, monthly trend, last 30 vs prior 30 days, segment mix and anomaly totals."},
    {"name": "list_anomalies",
     "description": "Findings from the statistical/rule-based detector. Each has an ID, the detector's severity hint, the check "
                    "that fired, the owning team, the spreadsheet row, and a plain-English detail line.",
     "parameters": obj({
         "severity": {"type": "string", "enum": ["high", "medium", "low", "all"]},
         "check": {"type": "string", "description": "A check name such as value_outlier, or 'all'."},
         "limit": {"type": "integer", "description": "Max rows to return (1-200)."},
     })},
    {"name": "get_rows", "description": "Look up full original rows by spreadsheet row number (max 20) to see the context of a finding.",
     "parameters": obj({"row_numbers": {"type": "array", "items": {"type": "integer"}}})},
    {"name": "get_column_summary", "description": "Profile and sample values of one column.",
     "parameters": obj({"column": {"type": "string"}})},
    {"name": "get_routing_rules", "parameters": obj({}),
     "description": "Which team owns which kind of anomaly, the minimum severity that justifies an email, and who was already emailed."},
    {"name": "send_email",
     "description": "Draft one alert email for a team (a person sends it later). Rejected if severity is below the threshold, the team was already "
                    "emailed this run, or none of the cited findings belong to that team.",
     "parameters": obj({
         "team": {"type": "string", "enum": TEAMS},
         "subject": {"type": "string"},
         "body": {"type": "string", "description": "Plain text. Short paragraphs; '- ' for bullet points."},
         "severity": {"type": "string", "enum": SEVERITIES},
         "finding_ids": {"type": "array", "items": {"type": "string"}},
     })},
    {"name": "submit_report",
     "description": "Finish the run by handing back the briefing shown on the dashboard. Call this exactly once, last.",
     "parameters": obj({
         "headline": {"type": "string", "description": "One line, under 15 words."},
         "overall_severity": {"type": "string", "enum": SEVERITIES},
         "dataset_description": {"type": "string", "description": "1-2 sentences: what this dataset appears to be about."},
         "executive_summary": {"type": "string", "description": "3-5 sentences for a non-technical reader."},
         "metric_highlights": {"type": "array", "items": {"type": "string"}, "description": "3-5 bullets on trends, mix and data shape."},
         "key_findings": {"type": "array", "items": obj({
             "title": {"type": "string"},
             "severity": {"type": "string", "enum": SEVERITIES},
             "finding_ids": {"type": "array", "items": {"type": "string"}},
             "business_impact": {"type": "string"},
             "recommended_action": {"type": "string"},
             "owner_team": {"type": "string", "enum": TEAMS},
         })},
         "data_quality_note": {"type": "string"},
         "alerts_summary": {"type": "string", "description": "Which teams got a drafted alert and why, or why none did."},
     }, required=["headline", "overall_severity", "executive_summary", "key_findings"])},
]

SYSTEM_PROMPT = f"""You are a senior data analyst. Someone uploaded a dataset; it could be about anything (sales, \
sensors, finance, HR, healthcare, web traffic...). A statistical and rule-based detector has already scanned every \
row. Your job is to understand the dataset and turn the detector's output into decisions people can act on.

How to work:
- Start with get_dataset_overview to learn what the data is about from its column names, types and values.
- Read the findings with list_anomalies. Look up a few real rows with get_rows when context helps.
- Treat findings as facts and severity_hint as a starting point. Re-rate severity by impact on whoever uses this data:
  critical = the data is materially wrong or a feed is broken; high = a real error someone should fix soon; \
medium = worth a look, plausibly explainable; low = noise.
- Group related findings into incidents. Say plainly when a flag is probably legitimate.
- Every number you state must come from a tool result. Cite finding IDs.
- Alert a team only when it owns at least one finding you rate {threshold} or above. One email per team, written for \
that team: what happened, why it matters, the finding IDs, what to check first. No email for teams with nothing urgent.
- Finish by calling submit_report exactly once."""

period = metrics.get("period") or {}
KICKOFF = (f"The detector finished scanning '{metrics['dataset']['file']}' ({metrics['dataset']['rows']:,} rows, "
           f"{metrics['dataset']['columns']} columns"
           + (f", {period['start']} to {period['end']}" if period else "")
           + f"). It produced {len(findings)} findings. Review them, alert the right teams, and submit your briefing.")
# Hand the model the essentials up front so a capable model can finish in 1-3 replies
# (matters on free tiers that allow only a few requests per minute). Tools remain for drilling down.
KICKOFF += (
    "\n\nTo save you some calls, here is what the first tools would return.\n"
    f"get_dataset_overview:\n{json.dumps(tool_get_dataset_overview(), default=str)[:12000]}\n\n"
    f"list_anomalies (first 60):\n{json.dumps(tool_list_anomalies('all', 'all', 60), default=str)[:14000]}\n\n"
    f"get_routing_rules:\n{json.dumps(tool_get_routing_rules())}\n\n"
    "If that is enough, you can send the emails and submit_report right away (several tool calls in one reply is fine)."
)

# %% Tool-calling loop (provider-agnostic)
usage = {"input_tokens": 0, "output_tokens": 0, "requests": 0}
error = None


def call_model(system, messages, tools, max_tokens=8000):
    """One request, with waits on free-tier rate limits. Returns (response, error_text)."""
    import re

    for attempt in range(4):
        try:
            resp = chat(PROVIDER, MODEL, system, messages, tools, api_key=API_KEY, base_url=BASE_URL, max_tokens=max_tokens)
            usage["requests"] += 1
            usage["input_tokens"] += resp["usage"]["input"]
            usage["output_tokens"] += resp["usage"]["output"]
            return resp, None
        except Exception as exc:
            wait = re.search(r"[Rr]etry after (\d+)", str(exc))
            limited = "429" in str(exc) or "402" in str(exc) or "RateLimit" in type(exc).__name__
            if limited and attempt < 3:
                secs = min(int(wait.group(1)) + 2 if wait else 20, 70)
                log_event("message", f"Free-tier rate limit: waiting {secs}s", str(exc)[:200])
                time.sleep(secs)
                continue
            return None, friendly_error(PROVIDER, exc)


lite = use_llm and PROVIDERS[PROVIDER].get("lite", False)

if use_llm and not lite:
    messages = [{"role": "user", "content": KICKOFF}]
    log_event("start", f"{PROVIDER} - {MODEL}", {"kickoff": KICKOFF})
    nudged = 0

    for turn in range(MAX_TURNS):
        response, error = call_model(SYSTEM_PROMPT, messages, TOOLS)
        if response is None:
            break
        if response["text"].strip():
            log_event("message", "Agent note", response["text"])
        messages.append({"role": "assistant", "content": response["text"], "tool_calls": response["tool_calls"]})

        if response["tool_calls"]:
            for c in response["tool_calls"]:
                content, _ = call_tool(c["name"], c["args"])
                messages.append({"role": "tool", "tool_call_id": c["id"], "name": c["name"], "content": content})
            if final_report:
                break
            continue

        if final_report:
            break
        nudged += 1
        if nudged > 3:
            error = "The model stopped calling tools before submitting a report."
            break
        messages.append({"role": "user", "content": "Please continue using the tools, and finish by calling submit_report."})
    else:
        error = f"Stopped after {MAX_TURNS} turns without a report."

    if error:
        log_event("tool_error", "AI run failed, falling back to the offline template", {"error": error})
elif AGENT_MODE != "offline" and not_ready_reason:
    log_event("message", "No AI model available", not_ready_reason)

# %% Lite mode: one compact request, JSON back, code does the actions
# For free endpoints that only accept short prompts and few requests. The model still decides the
# severities, wording and which teams to alert; the same guarded tools carry them out.
if lite:
    log_event("start", f"{PROVIDER} - {MODEL} (lite one-shot mode)", None)
    examples = []
    for check, grp in findings.groupby("check", sort=False):
        ex = "; ".join(f"{r.finding_id}: {str(r.detail)[:110]}" for r in grp.head(3).itertuples())
        examples.append(f"- {check} x{len(grp)} [{grp['severity_hint'].iloc[0]}, team {grp['owner_team'].iloc[0]}] ids {','.join(grp['finding_id'].head(12))} | {ex}")
    ds, st_ = metrics["dataset"], metrics["detected_structure"]
    cols = ", ".join(f"{c['column']}({c['role']})" for c in metrics["columns"][:25])
    digest = (f"Dataset {ds['file']}: {ds['rows']:,} rows, {ds['columns']} cols, {ds['missing_cells_pct']}% empty cells. Columns: {cols}.\n"
              f"Structure: {json.dumps({k: v for k, v in st_.items() if k != 'roles'})}. Period: {json.dumps(period)}.\n"
              f"Trend: {json.dumps(metrics.get('monthly_trend', [])[-4:])[:700]}\n"
              f"Findings ({len(findings)}) by check:\n" + "\n".join(examples))[:9000]
    teams = "; ".join(f"{k}: owns {', '.join(v['owns'])}" for k, v in routing["teams"].items())
    lite_system = "You are a senior data analyst. Reply with one JSON object only, no prose."
    lite_prompt = (digest + f"\n\nTeams: {teams}. Email only teams owning findings you rate {threshold} or critical; one email per team.\n"
                   "Keep it SHORT (whole reply under 900 words): at most 5 key_findings, one sentence per text field, email bodies under 70 words. "
                   'Return JSON: {"emails": [{"team": str, "severity": str, "subject": str, "body": str, "finding_ids": [str]}], '
                   '"headline": str, "overall_severity": "low|medium|high|critical", "dataset_description": str, '
                   '"executive_summary": str, "key_findings": [{"title": str, "severity": str, "finding_ids": [str], '
                   '"business_impact": str, "recommended_action": str, "owner_team": str}], "metric_highlights": [str], '
                   '"data_quality_note": str, "alerts_summary": str}')
    response, error = call_model(lite_system, [{"role": "user", "content": lite_prompt}], [], max_tokens=6000)
    if response:
        import re

        text = response["text"]
        match = re.search(r"\{.*\}", text, re.S)
        try:
            plan = json.loads(match.group(0)) if match else None
        except json.JSONDecodeError:
            plan = None
        if not isinstance(plan, dict):
            error = "The free model did not return valid JSON."
            log_event("message", "Raw model reply", text[:3000])
        else:
            log_event("message", "Agent plan", {k: v for k, v in plan.items() if k != "emails"})
            for em in plan.pop("emails", []) or []:
                em = {k: em.get(k) for k in ["team", "subject", "body", "severity", "finding_ids"]}
                em["finding_ids"] = [f for f in (em["finding_ids"] or []) if f in known_ids]
                call_tool("send_email", em)  # guardrails may reject it; that's logged like any tool error
            for k in plan.get("key_findings", []) or []:
                k["finding_ids"] = [f for f in k.get("finding_ids", []) if f in known_ids]
            _, bad = call_tool("submit_report", plan)
            if bad:
                error = "The free model's report was incomplete."
    if error:
        log_event("tool_error", "AI run failed, falling back to the offline template", {"error": error})

# %% Offline mode: same tools, deterministic decisions and wording (no LLM)
# Also used as a fallback when the AI run fails, so the dashboard always gets a briefing.
if not final_report:
    log_event("start", "Offline template agent (no AI model)", {"kickoff": KICKOFF})
    m = json.loads(call_tool("get_dataset_overview", {})[0])
    rows = pd.DataFrame(json.loads(call_tool("list_anomalies", {"severity": "all", "check": "all", "limit": 200})[0])["findings"],
                        columns=FINDING_COLS)
    call_tool("get_routing_rules", {})

    high = rows[rows["severity_hint"] == "high"]
    broken_feed = rows[rows["check"] == "volume_drop"]
    overall = "critical" if len(broken_feed) else ("high" if len(high) else ("medium" if len(rows) else "low"))
    labels = {
        "missing_value": "Missing values", "unreadable_value": "Values that can't be read", "duplicate_row": "Duplicate rows",
        "duplicate_id": "Repeated IDs", "negative_value": "Negative values where none are expected",
        "future_date": "Dates in the future", "rare_category": "One-off category values (possible typos)",
        "value_outlier": "Extreme values", "broken_relationship": "Columns that disagree with each other",
        "multivariate_outlier": "Unusual combinations of values", "volume_spike": "Sudden activity spikes",
        "volume_drop": "Silent or low-activity days (possible feed gap)",
    }

    key_findings = []
    for check, grp in rows.groupby("check", sort=False):
        sev = "critical" if check == "volume_drop" else grp["severity_hint"].iloc[0]
        team = grp["owner_team"].iloc[0]
        key_findings.append({
            "title": labels.get(check, check.replace("_", " ").capitalize()), "severity": sev,
            "finding_ids": grp["finding_id"].tolist(),
            "business_impact": f"{len(grp)} finding(s). Example: {grp['detail'].iloc[0]}",
            "recommended_action": f"Review {', '.join(grp['finding_id'].head(5))} with {routing['teams'][team]['name']}.",
            "owner_team": team,
        })
    key_findings.sort(key=lambda k: -SEVERITY_RANK[k["severity"]])

    ds = m["dataset"]
    for team, grp in high.groupby("owner_team"):
        if any(e["team"] == team for e in emails_sent):
            continue
        sev = "critical" if (grp["check"] == "volume_drop").any() else "high"
        lines = [f"Hi {routing['teams'][team]['name']},", "",
                 f"An automated scan of {ds['file']} ({ds['rows']:,} rows) found {len(grp)} high-severity item(s) for your team:", ""]
        lines += [f"- {r.finding_id} ({r.check}): {r.detail}" for r in grp.head(8).itertuples()]
        lines += ["", "Please confirm whether these are expected and correct the source data where needed.", "",
                  "(Offline template: written without an AI model.)"]
        call_tool("send_email", {"team": team, "subject": f"[{sev.upper()}] {len(grp)} data anomalies need review in {ds['file']}",
                                 "body": "\n".join(lines), "severity": sev, "finding_ids": grp["finding_id"].tolist()})

    struct = m["detected_structure"]
    highlights = [f"{ds['rows']:,} rows x {ds['columns']} columns, {ds['missing_cells_pct']}% of cells empty"]
    if struct.get("main_measure"):
        highlights.append(f"Main numeric column detected: {struct['main_measure']}")
    if m.get("last_30_vs_prior_30_days"):
        l30 = m["last_30_vs_prior_30_days"]
        if l30.get("change_pct") is not None:
            highlights.append(f"Last 30 days vs prior 30: {l30['change_pct']:+.1f}% {l30['metric']}")
    if m.get("by_segment"):
        top = m["by_segment"][0]
        highlights.append(f"Largest {struct.get('segment')} group: {top['segment']} ({top['share_pct']}%)")

    call_tool("submit_report", {
        "headline": f"{len(rows)} anomalies found, {len(high)} high severity" if len(rows) else "No anomalies found",
        "overall_severity": overall,
        "dataset_description": f"{ds['file']}: {ds['rows']:,} rows with columns such as "
                               f"{', '.join(c['column'] for c in m['columns'][:5])}.",
        "executive_summary": (f"The detector scanned all {ds['rows']:,} rows and raised {len(rows)} findings, {len(high)} of them high severity. "
                              + (f"{len(broken_feed)} day(s) had little or no activity, which may mean missing data. " if len(broken_feed) else "")
                              + "Each finding below lists the row or day involved and why it was flagged."),
        "metric_highlights": highlights,
        "key_findings": key_findings,
        "data_quality_note": f"{ds['duplicate_rows']} duplicate rows; {ds['missing_cells_pct']}% empty cells.",
        "alerts_summary": (f"Drafted alerts for {', '.join(e['team_name'] for e in emails_sent)}." if emails_sent else "No team had high-severity findings."),
    })

# %% Save and print the result
from datetime import datetime

result = {
    "mode": "llm" if (use_llm and not error) else "offline",
    "provider": PROVIDER if use_llm else None,
    "model": MODEL if use_llm else None,
    "generated_at": datetime.now().isoformat(timespec="seconds"),
    "report": final_report,
    "emails": emails_sent,
    "usage": usage,
    "error": error,
    "trace": trace,
}
os.makedirs(OUTPUT_DIR, exist_ok=True)
with open(os.path.join(OUTPUT_DIR, "agent_report.json"), "w", encoding="utf-8") as fh:
    json.dump(result, fh, indent=2, default=str)
log_event("done", "Run finished" if not error else f"Finished with offline fallback ({error})", {"emails": len(emails_sent)})

print("\n" + "=" * 78)
print(f"[{final_report['overall_severity'].upper()}] {final_report['headline']}")
print("=" * 78)
print(final_report["executive_summary"])
for k in final_report["key_findings"]:
    print(f"\n- [{k['severity']}] {k['title']} ({', '.join(k['finding_ids'][:6])})\n  -> {k['recommended_action']}")
print(f"\nAlerts: {final_report.get('alerts_summary')}")
print(f"\nSaved {OUTPUT_DIR}/agent_report.json")
