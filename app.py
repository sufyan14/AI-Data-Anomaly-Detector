# %% [markdown]
# # Anomaly Sentinel: Streamlit dashboard
# Run with:  py -m streamlit run app.py
# Upload any CSV / Excel file (or use the sample), and the app runs the same scripts you can run
# by hand (detect_anomalies.py, agent.py). Pick any AI model in the sidebar: free ones work
# without a key; paste a key to use a paid or upgraded model. Each visitor's run is kept in its
# own folder, so several people can use a hosted copy at once.

# %% Page setup and theme
import os

import streamlit as st

st.set_page_config(page_title="Anomaly Sentinel", page_icon="🛰️", layout="wide", initial_sidebar_state="expanded")
APP_DIR = os.path.dirname(os.path.abspath(__file__))
os.chdir(APP_DIR)

if os.path.exists(".env"):  # KEY=VALUE lines, e.g. AI provider keys
    with open(".env", encoding="utf-8") as fh:
        for line in fh:
            if "=" in line and not line.lstrip().startswith("#"):
                key, value = line.strip().split("=", 1)
                os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))

SAMPLE_PATH = "data/sales_data.xlsx"

SEV_COLORS = {"critical": "#FF3B5C", "high": "#FF8A3D", "medium": "#F5C542", "low": "#3DDC97"}
PALETTE = ["#8B5CF6", "#22D3EE", "#F472B6", "#FBBF24", "#3DDC97", "#FF8A3D", "#A78BFA", "#67E8F9"]
LAYER = {
    "missing_value": "Rule", "unreadable_value": "Rule", "duplicate_row": "Rule", "duplicate_id": "Rule",
    "negative_value": "Rule", "future_date": "Rule", "rare_category": "Rule",
    "value_outlier": "Statistical", "broken_relationship": "Statistical", "multivariate_outlier": "Machine learning",
    "volume_spike": "Time series", "volume_drop": "Time series",
}
LAYER_COLORS = {"Rule": "#22D3EE", "Statistical": "#8B5CF6", "Machine learning": "#A78BFA", "Time series": "#F472B6"}

st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Space+Grotesk:wght@400;500;600;700&family=JetBrains+Mono:wght@400;600&display=swap');
html, body, [class*="css"], .stMarkdown, .stText, button, input, textarea, select { font-family: 'Space Grotesk', sans-serif !important; }
.stApp {
  background:
    radial-gradient(1200px 600px at 10% -10%, rgba(139,92,246,.18), transparent 60%),
    radial-gradient(900px 500px at 100% 0%, rgba(34,211,238,.12), transparent 60%),
    linear-gradient(rgba(255,255,255,.025) 1px, transparent 1px) 0 0 / 100% 42px,
    #070A14;
}
[data-testid="stHeader"] { background: transparent; }
[data-testid="stSidebar"] { background: linear-gradient(180deg, #0D1226 0%, #0A0E1E 100%); border-right: 1px solid rgba(255,255,255,.06); }
.block-container { padding-top: 1.6rem; max-width: 1400px; }
h1, h2, h3 { letter-spacing: -.02em; }

.hero { display:flex; align-items:center; justify-content:space-between; gap:24px; padding: 22px 26px; border-radius: 22px;
  background: linear-gradient(135deg, rgba(139,92,246,.16), rgba(34,211,238,.08)); border: 1px solid rgba(255,255,255,.08);
  box-shadow: 0 20px 60px rgba(0,0,0,.35), inset 0 1px 0 rgba(255,255,255,.06); margin-bottom: 18px; }
.hero h1 { margin:0; font-size: 2.3rem; font-weight: 700;
  background: linear-gradient(90deg, #fff 0%, #C4B5FD 45%, #67E8F9 100%); -webkit-background-clip: text; -webkit-text-fill-color: transparent; }
.hero p { margin: 4px 0 0; color:#AEB6D3; font-size: 1rem; }
.live { display:inline-flex; align-items:center; gap:8px; font: 600 .75rem 'JetBrains Mono', monospace; color:#3DDC97;
  padding: 6px 12px; border:1px solid rgba(61,220,151,.35); border-radius: 999px; background: rgba(61,220,151,.08); white-space:nowrap; }
.live .dot { width:8px; height:8px; border-radius:50%; background:#3DDC97; box-shadow:0 0 0 0 rgba(61,220,151,.7); animation: pulse 1.8s infinite; }
@keyframes pulse { 0%{box-shadow:0 0 0 0 rgba(61,220,151,.7)} 70%{box-shadow:0 0 0 10px rgba(61,220,151,0)} 100%{box-shadow:0 0 0 0 rgba(61,220,151,0)} }

.pipeline { display:flex; align-items:center; gap:0; margin: 4px 0 18px; }
.step { flex:1; display:flex; align-items:center; gap:10px; padding:12px 14px; border-radius:14px; background: rgba(255,255,255,.03);
  border:1px solid rgba(255,255,255,.07); }
.step .n { width:28px; height:28px; border-radius:50%; display:grid; place-items:center; font: 700 .8rem 'JetBrains Mono', monospace;
  background:#1A2140; color:#7C86A8; flex-shrink:0; }
.step .t { font-weight:600; font-size:.92rem; color:#E6E9F5; } .step .s { font-size:.75rem; color:#7C86A8; }
.step.done { border-color: rgba(61,220,151,.35); } .step.done .n { background:#3DDC97; color:#06281A; box-shadow:0 0 18px rgba(61,220,151,.45); }
.step.idle { opacity:.55; }
.link { width:28px; height:2px; background: linear-gradient(90deg, rgba(139,92,246,.6), rgba(34,211,238,.6)); flex-shrink:0; }

.kpis { display:grid; grid-template-columns: repeat(6, minmax(0,1fr)); gap:12px; margin-bottom: 14px; }
.kpi { position:relative; padding:16px 16px 14px; border-radius:16px; background: rgba(255,255,255,.035); border:1px solid rgba(255,255,255,.07); overflow:hidden; }
.kpi:before { content:""; position:absolute; inset:0 0 auto 0; height:3px; background: var(--accent, linear-gradient(90deg,#8B5CF6,#22D3EE)); }
.kpi .l { color:#7C86A8; font-size:.72rem; text-transform:uppercase; letter-spacing:.08em; }
.kpi .v { font: 600 1.45rem 'JetBrains Mono', monospace; color:#fff; margin-top:6px; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
.kpi .d { font-size:.78rem; margin-top:4px; color:#AEB6D3; }
.up { color:#3DDC97 !important; } .down { color:#FF6B81 !important; }

.card { padding:18px 20px; border-radius:18px; background: rgba(255,255,255,.035); border:1px solid rgba(255,255,255,.07); margin-bottom:12px; }
.muted { color:#7C86A8; font-size:.85rem; }
.chip { display:inline-block; padding:2px 10px; border-radius:999px; font: 700 .68rem 'JetBrains Mono', monospace; text-transform:uppercase; letter-spacing:.04em; }
.idchip { display:inline-block; padding:1px 8px; margin:2px 3px 0 0; border-radius:6px; font: 500 .72rem 'JetBrains Mono', monospace; background:#1A2140; color:#C4B5FD; }
.rolechip { display:inline-block; padding:3px 10px; margin:3px 4px 0 0; border-radius:999px; font-size:.78rem; background: rgba(255,255,255,.05); border:1px solid rgba(255,255,255,.09); color:#E6E9F5; }
.rolechip b { color:#A78BFA; font-weight:600; margin-right:4px; }

.brief { padding:26px 28px; border-radius:22px; border:1px solid rgba(255,255,255,.08);
  background: linear-gradient(135deg, rgba(139,92,246,.14), rgba(16,21,42,.6) 50%, rgba(34,211,238,.08)); margin-bottom:16px; }
.brief .headline { font-size:1.7rem; font-weight:700; color:#fff; margin:10px 0 8px; line-height:1.25; }
.brief .about { color:#A5B4FC; font-size:.92rem; margin-bottom:8px; }
.brief .summary { color:#D3D8EA; font-size:1.02rem; line-height:1.6; }
.pills { display:flex; flex-wrap:wrap; gap:8px; margin-top:14px; }
.pill { padding:6px 12px; border-radius:999px; background: rgba(255,255,255,.06); border:1px solid rgba(255,255,255,.08); font-size:.82rem; color:#E6E9F5; }
.fgrid { display:grid; grid-template-columns: repeat(2, minmax(0,1fr)); gap:12px; }
.fcard { padding:16px 18px; border-radius:16px; background: rgba(255,255,255,.035); border:1px solid rgba(255,255,255,.07); border-left:4px solid var(--sev); }
.fcard .title { font-weight:600; font-size:1rem; margin:6px 0 4px; color:#fff; }
.fcard .row { font-size:.86rem; color:#AEB6D3; margin-top:6px; line-height:1.5; } .fcard b { color:#E6E9F5; }

.timeline { position:relative; margin-left:14px; padding-left:26px; border-left:2px solid rgba(139,92,246,.35); }
.ev { position:relative; margin: 0 0 14px; padding:12px 14px; border-radius:14px; background: rgba(255,255,255,.035); border:1px solid rgba(255,255,255,.07); }
.ev .ic { position:absolute; left:-43px; top:10px; width:32px; height:32px; border-radius:50%; display:grid; place-items:center; font-size:15px;
  background:#10152A; border:2px solid var(--c, #8B5CF6); }
.ev .hd { display:flex; justify-content:space-between; gap:12px; font-weight:600; color:#fff; }
.ev .ts { font: 500 .72rem 'JetBrains Mono', monospace; color:#7C86A8; }
.ev .bd { margin-top:6px; color:#AEB6D3; font-size:.86rem; white-space:pre-wrap; }
.ev details summary { cursor:pointer; color:#A78BFA; font-size:.78rem; margin-top:6px; }
.ev pre { background:#0A0E1E; padding:10px; border-radius:10px; font: .74rem 'JetBrains Mono', monospace; color:#C9D1EA; max-height:320px; overflow:auto; white-space:pre-wrap; }

.mail { padding:12px 14px; border-radius:12px; background: rgba(255,255,255,.035); border:1px solid rgba(255,255,255,.07); margin-bottom:8px; }
.mail .sub { font-weight:600; color:#fff; } .mail .meta { font-size:.76rem; color:#7C86A8; margin-top:2px; }
.banner { padding:10px 14px; border-radius:12px; font-size:.86rem; margin-bottom:12px; border:1px solid; }
.banner.offline { background: rgba(245,197,66,.08); border-color: rgba(245,197,66,.35); color:#F5D77A; }
.banner.llm { background: rgba(139,92,246,.1); border-color: rgba(139,92,246,.4); color:#C4B5FD; }
.engine { padding:10px 12px; border-radius:12px; background: rgba(255,255,255,.04); border:1px solid rgba(255,255,255,.08); font-size:.8rem; color:#AEB6D3; margin:4px 0 8px; }
.engine .tier { display:inline-block; padding:1px 8px; border-radius:999px; font: 700 .66rem 'JetBrains Mono', monospace; text-transform:uppercase; margin-bottom:4px; }

.stTabs [data-baseweb="tab-list"] { gap: 6px; background: rgba(255,255,255,.03); padding:6px; border-radius:14px; border:1px solid rgba(255,255,255,.06); flex-wrap: wrap; }
.stTabs [data-baseweb="tab"] { border-radius:10px; padding: 8px 14px; height:auto; }
.stTabs [aria-selected="true"] { background: linear-gradient(135deg, rgba(139,92,246,.35), rgba(34,211,238,.18)); }
.stTabs [data-baseweb="tab-highlight"], .stTabs [data-baseweb="tab-border"] { display:none; }
div.stButton > button { border-radius:12px; font-weight:600; }
div.stButton > button[kind="primary"] { background: linear-gradient(135deg, #8B5CF6, #22D3EE); border:0; color:#0B0F1A; }
@media (max-width: 1100px) { .kpis { grid-template-columns: repeat(3, minmax(0,1fr)); } .fgrid { grid-template-columns: 1fr; } .pipeline { flex-wrap:wrap; gap:8px; } .link { display:none; } }
</style>
""", unsafe_allow_html=True)


def html(markup):
    """Render HTML; strip indentation so nothing is mistaken for a code block."""
    st.html("\n".join(line.strip() for line in markup.splitlines()))


def esc(text):
    import html as _h

    return _h.escape(str(text))


def chip(sev):
    c = SEV_COLORS.get(sev, "#7C86A8")
    return f"<span class='chip' style='background:{c}22;color:{c};border:1px solid {c}66'>{esc(sev)}</span>"


def short_num(v):
    v = float(v)
    for div, suffix in [(1e9, "B"), (1e6, "M"), (1e3, "K")]:
        if abs(v) >= div:
            return f"{v / div:,.2f}{suffix}"
    return f"{v:,.2f}".rstrip("0").rstrip(".")


# %% A private working folder per visitor (keeps uploads, results and emails apart)
import uuid

if "sid" not in st.session_state:
    st.session_state.sid = uuid.uuid4().hex[:12]
RUN_DIR = os.path.join("runs", st.session_state.sid)
OUT_DIR, OUTBOX, UPLOADS = (os.path.join(RUN_DIR, d) for d in ("output", "outbox", "uploads"))
for d in (OUT_DIR, OUTBOX, UPLOADS):
    os.makedirs(d, exist_ok=True)

# %% Sidebar: data, sensitivity, AI engine, email
from llm import PROVIDERS, TIER_LABELS, host_key, is_ready

TIER_COLORS = {"free": "#3DDC97", "free key": "#22D3EE", "free local": "#A78BFA", "paid": "#FBBF24", "any": "#7C86A8"}

with st.sidebar:
    html("<div style='font-size:1.3rem;font-weight:700'>🛰️ Anomaly Sentinel</div><div class='muted'>Any table → detection → AI briefing → alerts</div>")
    st.divider()

    st.markdown("**1 · Data**")
    source = st.radio("Data source", ["Sample dataset", "Upload my own file"], label_visibility="collapsed")
    data_path, sheet, upload = SAMPLE_PATH, None, None
    if source == "Upload my own file":
        upload = st.file_uploader("CSV or Excel file", type=["csv", "tsv", "txt", "xlsx", "xlsm", "xls"])
        st.caption("Any table works: no required columns. The first row should be the header.")
        if upload is not None:
            data_path = os.path.join(UPLOADS, os.path.basename(upload.name))
            with open(data_path, "wb") as fh:
                fh.write(upload.getbuffer())
            if data_path.lower().endswith((".xlsx", ".xlsm", ".xls")):
                import pandas as pd

                try:
                    sheets = pd.ExcelFile(data_path).sheet_names
                except Exception:
                    sheets = []
                if len(sheets) > 1:
                    pick = st.selectbox("Sheet", ["Largest sheet (auto)"] + sheets)
                    sheet = None if pick.startswith("Largest") else pick
        else:
            data_path = None

    with st.expander("Detection sensitivity", expanded=False):
        params = {
            "Z_THRESHOLD": st.slider("Single-value outlier (robust z)", 3.0, 10.0, 5.0, 0.5, help="Higher = only flag more extreme values"),
            "RELATION_Z_THRESHOLD": st.slider("Broken relationship (robust z)", 3.0, 12.0, 6.0, 0.5,
                                              help="How far a row may stray from the pattern linking two related columns"),
            "IF_CONTAMINATION": st.select_slider("Isolation Forest share of rows", [0.0002, 0.0005, 0.001, 0.002, 0.005, 0.01], 0.0005),
            "TS_Z_THRESHOLD": st.slider("Daily spike / drop (robust z)", 2.5, 8.0, 4.0, 0.5),
        }
    run_detect = st.button("Run detection", type="primary", use_container_width=True, disabled=data_path is None)

    st.divider()
    st.markdown("**2 · AI engine**")
    names = list(PROVIDERS)
    default_provider = os.environ.get("LLM_PROVIDER", "Free (no key)")
    provider = st.selectbox(
        "Provider", names, index=names.index(default_provider) if default_provider in names else 0,
        format_func=lambda n: f"{n}  ·  {TIER_LABELS[PROVIDERS[n]['tier']]}" + ("  ✓" if host_key(n) else ""),
        help="Free (no key) works out of the box. 'Free key' providers need a free sign-up. ✓ = a key is already set up on this app.")
    cfg = PROVIDERS[provider]
    tc = TIER_COLORS[cfg["tier"]]
    link = f" <a href='{cfg['signup']}' target='_blank'>Get a key ↗</a>" if cfg["signup"] and cfg["needs_key"] else ""
    html(f"<div class='engine'><span class='tier' style='background:{tc}22;color:{tc};border:1px solid {tc}66'>{TIER_LABELS[cfg['tier']]}</span>"
         f"<br>{esc(cfg['note'])}{link}</div>")

    model = st.selectbox("Model", cfg["models"] or [os.environ.get("LLM_MODEL") or "my-model"], accept_new_options=True,
                         help="Pick a suggestion or type any model name this provider offers.")
    api_key, base_url = "", None
    if cfg["needs_key"] or cfg["key_env"]:
        has_host = bool(host_key(provider))
        api_key = st.text_input(f"{provider} API key", type="password",
                                placeholder="Provided by this app (optional)" if has_host else "Paste your key",
                                help="Used only for this session and never saved. Paste your own key to use paid / upgraded models.")
    if cfg["base_url"] == "" or provider == "Ollama (local)":
        base_url = st.text_input("Base URL", value=cfg["base_url"] or os.environ.get("LLM_BASE_URL", ""),
                                 placeholder="https://api.example.com/v1")
    mode_label = st.radio("Mode", ["Auto", "AI only", "Offline"], horizontal=True,
                          help="Auto uses the AI model when it's reachable and falls back to an offline template. Offline needs no model.")

    st.divider()
    st.markdown("**3 · Email the report (optional)**")
    mail_to = st.text_input("Send to", placeholder="who@example.com",
                            help="The report is emailed here automatically after each AI run. It is delivered by FormSubmit, a free mail service. "
                                 "The first time, that address gets an activation link to click.").strip()
    st.caption("Enter only the receiver's email. FormSubmit sends it for you, so no sender email is needed. "
               "First time: the receiver clicks the activation link they get.")
    run_agent = st.button("Run AI agent", type="primary", use_container_width=True)

    ready, reason = is_ready(provider, api_key, base_url)
    if mode_label == "Offline":
        status_txt, col = "Offline template (no AI)", "#F5C542"
    elif ready:
        status_txt, col = f"Ready: {provider}", "#3DDC97"
    else:
        status_txt, col = reason, "#FF8A3D"
    html(f"<div class='muted' style='margin-top:6px'>Status: <b style='color:{col}'>{esc(status_txt)}</b></div>")

# %% Run detection (only when the button is pressed)
import contextlib
import io
import runpy


def run_detection(path, sheet_name, settings):
    log = io.StringIO()
    run_settings = {"DATA_PATH": path, "SHEET": sheet_name, "OUTPUT_DIR": OUT_DIR, **{k: str(v) for k, v in settings.items()}}
    with contextlib.redirect_stdout(log):
        g = runpy.run_path("detect_anomalies.py", init_globals={"SETTINGS": run_settings}, run_name="__main__")
    return {"findings": g["findings"], "metrics": g["metrics"], "daily": g["daily"], "data": g["data"], "roles": g["roles"],
            "path": path, "sheet": sheet_name, "log": log.getvalue()}


source_key = (data_path, sheet, upload.file_id if upload else None)
if run_detect and data_path:
    with st.spinner("Reading and scanning every row..."):
        try:
            st.session_state.det = {**run_detection(data_path, sheet, params), "key": source_key}
            st.session_state.pop("agent", None)
            for old in os.listdir(OUTBOX):
                os.remove(os.path.join(OUTBOX, old))
        except Exception as exc:
            st.session_state.pop("det", None)
            st.error(f"Couldn't analyse this file: {exc}")
det = st.session_state.get("det")
if det and det["key"] != source_key:  # a different file is selected and hasn't been scanned yet
    det = None

# %% Email the report automatically (through FormSubmit, so no mail account or password is needed)
def send_report(to, report, filename):
    import re
    import urllib.request
    from urllib.parse import quote

    if not re.fullmatch(r"[^@\s,/?#]+@[^@\s,/?#]+\.[^@\s,/?#]+", to):
        return False, f"Email not sent: '{to}' is not a valid email address."
    findings = [f"[{k.get('severity', '')}] {k.get('title', '')}. Next step: {k.get('recommended_action', '')}" for k in report["key_findings"]]
    payload = {"_subject": f"[{report['overall_severity'].upper()}] {report['headline']}", "_template": "box",
               "File scanned": filename, "Summary": report["executive_summary"], "Key findings": "\n\n".join(findings)}
    page = (st.context.url or "http://localhost:8501").split("?")[0].rstrip("/") + "/"  # FormSubmit asks which page the message comes from
    request = urllib.request.Request("https://formsubmit.co/ajax/" + quote(to, safe="@"), data=json.dumps(payload).encode(),
                                     headers={"Content-Type": "application/json", "Accept": "application/json",
                                              "User-Agent": "anomaly-sentinel", "Origin": page.rstrip("/"), "Referer": page})
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            reply = json.load(response)
    except Exception as exc:
        return False, f"Email not sent: {exc}"
    if str(reply.get("success")).lower() == "true":
        return True, f"Report emailed to {to}. If you don't see it, check the spam folder."
    if "activat" in reply.get("message", "").lower():
        return False, f"One-time step: {to} was sent an email with an 'Activate Form' link. Click it, then press the button below."
    return False, f"Email not sent: {reply.get('message', 'unknown error')}"


# %% Run the agent
import json

ICONS = {"start": ("🚀", "#22D3EE"), "thinking": ("🧠", "#A78BFA"), "message": ("💬", "#22D3EE"), "tool_call": ("🔧", "#8B5CF6"),
         "tool_result": ("✅", "#3DDC97"), "tool_error": ("⛔", "#FF3B5C"), "done": ("🏁", "#3DDC97")}

if run_agent and det:
    for old in os.listdir(OUTBOX):  # the inbox shows the latest run only
        os.remove(os.path.join(OUTBOX, old))
    agent_settings = {"LLM_PROVIDER": provider, "LLM_MODEL": model, "LLM_API_KEY": api_key, "LLM_BASE_URL": base_url,
                      "AGENT_MODE": {"Auto": "auto", "AI only": "llm", "Offline": "offline"}[mode_label],
                      "OUTPUT_DIR": OUT_DIR, "OUTBOX_DIR": OUTBOX}
    with st.status("Agent is working...", expanded=True) as status:
        def on_event(e):
            icon = ICONS.get(e["kind"], ("•", ""))[0]
            status.write(f"{icon} `{e['t']:.1f}s` **{e['kind'].replace('_', ' ')}** {e['title']}")
            status.update(label=f"Agent is working... {e['title']}")

        try:
            with contextlib.redirect_stdout(io.StringIO()):
                g = runpy.run_path("agent.py", init_globals={"ON_EVENT": on_event, "SETTINGS": agent_settings}, run_name="__main__")
            st.session_state.agent = g["result"]
            ok = not g["result"]["error"]
            status.update(label="Agent finished" if ok else f"AI failed, used offline template: {g['result']['error']}",
                          state="complete" if ok else "error")
            st.session_state.pop("mail_status", None)
            if mail_to:
                status.update(label="Emailing the report...")
                st.session_state.mail_status = (mail_to, *send_report(mail_to, g["result"]["report"], det["metrics"]["dataset"]["file"]))
        except Exception as exc:
            status.update(label=f"Agent crashed: {exc}", state="error")
    st.rerun()

agent = st.session_state.get("agent")

# %% Hero and pipeline
html("""
<div class="hero">
<div><h1>Anomaly Sentinel</h1>
<p>Drop in any spreadsheet. Statistics find the anomalies, an AI model of your choice explains them, and the right team gets an email.</p></div>
<div class="live"><span class="dot"></span>MONITORING</div>
</div>""")

if not det:
    st.info(f"Ready to scan **{os.path.basename(data_path)}**. Press **Run detection** in the sidebar." if data_path
            else "Upload a CSV or Excel file in the sidebar (or switch back to the sample dataset) to begin.")
    st.stop()

findings, metrics, daily, data = det["findings"], det["metrics"], det["daily"], det["data"]
ds, struct = metrics["dataset"], metrics["detected_structure"]
n_high = int((findings["severity_hint"] == "high").sum())
emails = agent["emails"] if agent else []
engine_label = (agent.get("model") or "offline template") if agent else None
steps = [
    ("Ingest", f"{ds['rows']:,} rows × {ds['columns']} columns", True),
    ("Detect", f"{len(findings)} findings · {n_high} high", True),
    ("Explain", (f"briefing by {engine_label}" if agent and agent.get("report") else "run the agent"), bool(agent and agent.get("report"))),
    ("Alert", (f"{len(emails)} alert(s) drafted" if agent else "waiting"), bool(emails)),
]
parts = []
for i, (t, s, done) in enumerate(steps, 1):
    parts.append(f"<div class='step {'done' if done else 'idle'}'><div class='n'>{'✓' if done else i}</div><div><div class='t'>{t}</div><div class='s'>{esc(s)}</div></div></div>")
html("<div class='pipeline'>" + "<div class='link'></div>".join(parts) + "</div>")

if agent and agent.get("report") and mail_to:
    sent_to, mail_ok, mail_text = st.session_state.get("mail_status") or (None, False, "")
    if sent_to == mail_to:
        (st.success if mail_ok else st.warning)(mail_text)
    if not (sent_to == mail_to and mail_ok) and st.button(f"✉️ Send the report to {mail_to}"):
        st.session_state.mail_status = (mail_to, *send_report(mail_to, agent["report"], ds["file"]))
        st.rerun()

# %% Tabs
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go

PLOT_LAYOUT = dict(template="plotly_dark", paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                   font=dict(family="Space Grotesk, sans-serif", color="#C9D1EA"), margin=dict(l=10, r=10, t=40, b=10),
                   legend=dict(orientation="h", y=-0.15, x=0), hoverlabel=dict(font_family="JetBrains Mono"))

tab_over, tab_cols, tab_anom, tab_brief, tab_trace, tab_inbox, tab_acc, tab_how = st.tabs(
    ["🛰️ Overview", "🧬 Columns", "🚨 Anomalies", "🧠 AI Briefing", "🔍 Agent Trace", "📬 Inbox", "🎯 Accuracy", "⚙️ How it works"])

# ---------- Overview ----------
with tab_over:
    measure = struct.get("main_measure")
    l30 = (metrics.get("last_30_vs_prior_30_days") or {}).get("change_pct")
    period = metrics.get("period")
    kpis = [
        ("Rows", f"{ds['rows']:,}", ds["file"] + (f" · sheet {ds['sheet']}" if ds.get("sheet") else ""), None, "linear-gradient(90deg,#8B5CF6,#C4B5FD)"),
        ("Columns", f"{ds['columns']}", f"{len(struct['roles']['numeric'])} numeric · {len(struct['roles']['category'])} category", None, "linear-gradient(90deg,#22D3EE,#67E8F9)"),
        ("Empty cells", f"{ds['missing_cells_pct']}%", f"{ds['duplicate_rows']} duplicate rows", None, "linear-gradient(90deg,#F472B6,#FBCFE8)"),
        (f"Total {measure}" if measure else "Date range",
         short_num(next(c["sum"] for c in metrics["columns"] if c["column"] == measure)) if measure else (f"{period['start'][:7]}→{period['end'][:7]}" if period else "none"),
         "main numeric column" if measure else ("detected date column" if period else "no date column found"), None, "linear-gradient(90deg,#3DDC97,#A7F3D0)"),
        ("Last 30 days", f"{l30:+.1f}%" if l30 is not None else "n/a", f"vs prior 30 ({(metrics.get('last_30_vs_prior_30_days') or {}).get('metric', 'rows')})" if l30 is not None else "needs a date column", l30, "linear-gradient(90deg,#FBBF24,#FDE68A)"),
        ("Anomalies", f"{len(findings)}", f"{n_high} high severity", None, "linear-gradient(90deg,#FF3B5C,#FF8A3D)"),
    ]
    cards = ""
    for label, value, sub, delta, accent in kpis:
        cls = "" if delta is None else ("up" if delta >= 0 else "down")
        cards += f"<div class='kpi' style='--accent:{accent}'><div class='l'>{esc(label)}</div><div class='v {cls}'>{esc(value)}</div><div class='d'>{esc(sub)}</div></div>"
    html(f"<div class='kpis'>{cards}</div>")

    role_names = {"id": "ID", "date": "Date", "numeric": "Numeric", "category": "Category", "text": "Text"}
    chips = "".join(f"<span class='rolechip'><b>{role_names[r]}</b>{esc(', '.join(cs[:8]))}{' …' if len(cs) > 8 else ''}</span>"
                    for r, cs in struct["roles"].items() if cs)
    picks = [f"record ID <b>{esc(struct['record_id'])}</b>" if struct.get("record_id") else None,
             f"date <b>{esc(struct['date'])}</b>" if struct.get("date") else None,
             f"main measure <b>{esc(measure)}</b>" if measure else None,
             f"segment <b>{esc(struct['segment'])}</b>" if struct.get("segment") else None]
    html(f"<div class='card'><div style='font-weight:600;margin-bottom:4px'>What the detector understood about your file</div>"
         f"<div class='muted'>Worked out automatically from the values. Using {', '.join(p for p in picks if p) or 'no special columns (column checks only)'}.</div>"
         f"<div style='margin-top:8px'>{chips}</div></div>")

    if len(daily):
        st.markdown("#### Trend explorer")
        st.caption("Actual daily activity vs the expected baseline (rolling median, weekday-adjusted). Markers are days the detector flagged.")
        c1, c2 = st.columns([3, 1])
        segs = sorted(daily["segment"].astype(str).unique())
        seg = c1.segmented_control("Segment", segs, default=segs[0], label_visibility="collapsed") or segs[0]
        metric_opts = ["total", "rows"] if measure else ["rows"]
        metric_name = c2.segmented_control("Metric", metric_opts, default=metric_opts[0], format_func=lambda m: measure if m == "total" else "rows",
                                           label_visibility="collapsed") or metric_opts[0]
        d = daily[daily["segment"].astype(str) == seg].sort_values("day")
        color = PALETTE[segs.index(seg) % len(PALETTE)]
        fig = go.Figure()
        fig.add_trace(go.Scatter(x=d["day"], y=d[f"{metric_name}_baseline"], name="Expected", line=dict(color="#7C86A8", dash="dot", width=1.5)))
        fig.add_trace(go.Scatter(x=d["day"], y=d[metric_name], name="Actual", line=dict(color=color, width=2.2),
                                 fill="tonexty", fillcolor="rgba(139,92,246,0.06)"))
        ts = findings[findings["check"].isin(["volume_drop", "volume_spike"]) & (findings["segment"].astype(str) == seg)].copy()
        if len(ts):
            ts["day"] = pd.to_datetime(ts["date"])
            pts = ts.merge(d, on="day", how="left")
            for chk, sym, col in [("volume_spike", "triangle-up", "#FF8A3D"), ("volume_drop", "x", "#FF3B5C")]:
                p = pts[pts["check"] == chk]
                if len(p):
                    fig.add_trace(go.Scatter(x=p["day"], y=p[metric_name], mode="markers", name=chk.replace("volume_", "").title(),
                                             marker=dict(size=14, symbol=sym, color=col, line=dict(width=1.5, color="#fff")),
                                             text=p["detail"], hovertemplate="%{x|%b %d}<br>%{text}<extra></extra>"))
        fig.update_layout(**PLOT_LAYOUT, height=360, yaxis_title=measure if metric_name == "total" else "rows per day")
        st.plotly_chart(fig, use_container_width=True)

        if len(segs) > 1:
            st.markdown("#### Segment pulse")
            st.caption("How unusual each segment-day was (row-count robust z). Bright cells are outliers.")
            heat = daily.pivot(index="segment", columns="day", values="rows_z")
            fig = go.Figure(go.Heatmap(z=heat.values, x=heat.columns, y=heat.index.astype(str), zmid=0, zmin=-6, zmax=6,
                                       colorscale=[[0, "#FF3B5C"], [0.35, "#3B1D4A"], [0.5, "#10152A"], [0.65, "#1D3B4A"], [1, "#22D3EE"]],
                                       colorbar=dict(title="z", thickness=10), hovertemplate="%{y} · %{x|%b %d}<br>z = %{z:.1f}<extra></extra>"))
            fig.update_layout(**PLOT_LAYOUT, height=max(180, 46 * len(segs) + 60))
            st.plotly_chart(fig, use_container_width=True)
    else:
        st.caption("No usable date column with enough daily rows, so the time-series check and trend chart are skipped. All other checks ran.")

    c1, c2 = st.columns([3, 2])
    if metrics.get("monthly_trend"):
        with c1:
            m = pd.DataFrame(metrics["monthly_trend"])
            ycol = "total" if "total" in m else "rows"
            fig = go.Figure(go.Bar(x=m["month"], y=m[ycol], marker=dict(color=m[ycol], colorscale=[[0, "#3B2A7A"], [1, "#8B5CF6"]]),
                                   text=[f"{x:+.1f}%" if pd.notna(x) else "" for x in m["change_pct"]], textposition="outside",
                                   hovertemplate="%{x}<br>%{y:,.2f}<extra></extra>"))
            fig.update_layout(**PLOT_LAYOUT, height=320, title=f"Monthly {measure if ycol == 'total' else 'rows'} (label = change vs previous month)")
            st.plotly_chart(fig, use_container_width=True)
    if metrics.get("by_segment"):
        with c2:
            r = pd.DataFrame(metrics["by_segment"]).head(12)
            vcol = "total" if "total" in r else "rows"
            fig = go.Figure(go.Pie(labels=r["segment"], values=r[vcol], hole=.62,
                                   marker=dict(colors=PALETTE, line=dict(color="#070A14", width=3))))
            fig.update_layout(**PLOT_LAYOUT, height=320, title=f"{measure if vcol == 'total' else 'Rows'} by {struct['segment']}")
            st.plotly_chart(fig, use_container_width=True)

# ---------- Columns ----------
with tab_cols:
    prof = pd.DataFrame(metrics["columns"])
    prof["findings"] = prof["column"].map(findings["column"].value_counts()).fillna(0).astype(int)
    st.markdown("#### Column explorer")
    st.caption("Pick any column to see its distribution. Rows the detector flagged in that column are highlighted.")
    col_list = prof["column"].tolist()
    numeric_cols = [c for c in col_list if det["roles"].get(c) == "numeric"]
    first = struct.get("main_measure") or (numeric_cols[0] if numeric_cols else col_list[0])
    col_pick = st.selectbox("Column", col_list, index=col_list.index(first) if first in col_list else 0,
                            format_func=lambda c: f"{c}  ·  {det['roles'].get(c, '?')}" + (f"  ·  {int(prof.set_index('column').loc[c, 'findings'])} flagged" if prof.set_index('column').loc[c, 'findings'] else ""))
    role = det["roles"].get(col_pick)
    flagged_rows = findings.loc[(findings["column"] == col_pick) & findings["row"].notna(), "row"].astype(int)
    flagged_idx = data.index[(data.index + 2).isin(flagged_rows)]
    s = data[col_pick]
    if role == "numeric":
        c1, c2 = st.columns([3, 2])
        with c1:
            fig = go.Figure(go.Histogram(x=s.dropna(), nbinsx=80, marker_color="#8B5CF6", name="All rows"))
            if len(flagged_idx):
                fig.add_trace(go.Scatter(x=s.loc[flagged_idx], y=[0] * len(flagged_idx), mode="markers", name="Flagged",
                                         marker=dict(size=13, symbol="x", color="#FF3B5C", line=dict(width=1, color="#fff")),
                                         text=[f"row {i + 2}" for i in flagged_idx], hovertemplate="%{text}<br>%{x}<extra></extra>"))
            fig.update_layout(**PLOT_LAYOUT, height=340, title=f"Distribution of {col_pick}", bargap=.05)
            st.plotly_chart(fig, use_container_width=True)
        with c2:
            fig = go.Figure(go.Box(y=s.dropna(), name=col_pick, marker_color="#22D3EE", boxpoints="outliers"))
            fig.update_layout(**PLOT_LAYOUT, height=340, title="Box plot (dots = beyond the whiskers)")
            st.plotly_chart(fig, use_container_width=True)
    elif role == "date":
        fig = go.Figure(go.Histogram(x=s.dropna(), marker_color="#22D3EE"))
        fig.update_layout(**PLOT_LAYOUT, height=320, title=f"{col_pick} over time")
        st.plotly_chart(fig, use_container_width=True)
    else:
        vc = s.astype("string").fillna("(blank)").value_counts().head(25)
        fig = go.Figure(go.Bar(x=vc.values[::-1], y=vc.index[::-1], orientation="h", marker_color="#8B5CF6"))
        fig.update_layout(**PLOT_LAYOUT, height=max(260, 22 * len(vc) + 80), title=f"Most common values in {col_pick}")
        st.plotly_chart(fig, use_container_width=True)
    st.markdown("#### Data profile")
    show = prof.drop(columns=[c for c in ["top_values"] if c in prof]).rename(columns={"missing_pct": "missing %"})
    st.dataframe(show, use_container_width=True, hide_index=True)

# ---------- Anomalies ----------
with tab_anom:
    f = findings.copy()
    if not len(f):
        st.success("No anomalies found with the current sensitivity. Lower the thresholds in the sidebar to look harder.")
    else:
        f["layer"] = f["check"].map(LAYER).fillna("Rule")
        c1, c2 = st.columns([2, 3])
        with c1:
            sev = f["severity_hint"].value_counts()
            fig = go.Figure(go.Pie(labels=sev.index, values=sev.values, hole=.65, sort=False,
                                   marker=dict(colors=[SEV_COLORS.get(x, "#7C86A8") for x in sev.index], line=dict(color="#070A14", width=3))))
            fig.update_layout(**PLOT_LAYOUT, height=300, title="By severity",
                              annotations=[dict(text=f"{len(f)}<br><span style='font-size:12px'>findings</span>", showarrow=False, font=dict(size=26, color="#fff"))])
            st.plotly_chart(fig, use_container_width=True)
        with c2:
            cnt = f.groupby(["check", "layer"]).size().reset_index(name="n").sort_values("n")
            fig = px.bar(cnt, x="n", y="check", color="layer", orientation="h", color_discrete_map=LAYER_COLORS)
            fig.update_layout(**{**PLOT_LAYOUT, "legend": dict(title=None, orientation="h", y=-0.12, x=0)},
                              height=320, title="By check and detection layer", xaxis_title=None, yaxis_title=None)
            st.plotly_chart(fig, use_container_width=True)

        st.markdown("#### Top findings")
        cards = ""
        for r in f.head(6).itertuples():
            where = " · ".join(x for x in [f"row {r.row}" if pd.notna(r.row) else "", "" if pd.isna(r.record_id) else str(r.record_id),
                                           "" if pd.isna(r.segment) else str(r.segment), "" if pd.isna(r.date) else str(r.date)] if x)
            cards += (f"<div class='fcard' style='--sev:{SEV_COLORS.get(r.severity_hint)}'>{chip(r.severity_hint)} "
                      f"<span class='idchip'>{r.finding_id}</span><span class='idchip'>{esc(r.check)}</span>"
                      f"<div class='title'>{esc(where or (r.column if pd.notna(r.column) else 'whole table'))}</div>"
                      f"<div class='row'>{esc(r.detail)}</div></div>")
        html(f"<div class='fgrid'>{cards}</div>")

        st.markdown("#### All findings")
        c1, c2, c3 = st.columns([1, 2, 2])
        sev_opts = sorted(f["severity_hint"].unique(), key=lambda x: ["high", "medium", "low"].index(x) if x in ["high", "medium", "low"] else 9)
        sev_pick = c1.multiselect("Severity", sev_opts, default=sev_opts)
        chk_pick = c2.multiselect("Check", sorted(f["check"].unique()))
        q = c3.text_input("Search detail / ID", "")
        view = f[f["severity_hint"].isin(sev_pick)]
        if chk_pick:
            view = view[view["check"].isin(chk_pick)]
        if q:
            view = view[view["detail"].str.contains(q, case=False, na=False) | view["record_id"].astype(str).str.contains(q, case=False)]
        st.dataframe(view[["finding_id", "severity_hint", "layer", "check", "row", "record_id", "date", "segment", "column", "detail"]],
                     use_container_width=True, hide_index=True, height=420,
                     column_config={"severity_hint": "Severity", "finding_id": "ID", "row": st.column_config.NumberColumn("Row", format="%d"),
                                    "detail": st.column_config.TextColumn("Detail", width="large")})
        st.download_button("Download findings CSV", view.to_csv(index=False), "anomalies.csv", "text/csv")

# ---------- AI Briefing ----------
with tab_brief:
    if not agent or not agent.get("report"):
        st.info("Pick an AI engine in the sidebar and press **Run AI agent** to get a briefing. The free engine works without a key.")
    else:
        rep = agent["report"]
        if agent["mode"] == "offline":
            why = f" (AI run failed: {agent['error']})" if agent.get("error") else ""
            html(f"<div class='banner offline'>⚡ Offline template: written by fixed code, not an AI model{esc(why)}. "
                 "Pick an AI engine in the sidebar for a written analysis.</div>")
        else:
            u = agent["usage"]
            html(f"<div class='banner llm'>🧠 Written by <b>{esc(agent['provider'])} · {esc(agent['model'])}</b> · {u['requests']} request(s) · "
                 f"{u['input_tokens']:,} input / {u['output_tokens']:,} output tokens · {esc(agent['generated_at'])}</div>")
        pills = "".join(f"<span class='pill'>📈 {esc(x)}</span>" for x in rep.get("metric_highlights", []) or [])
        about = f"<div class='about'>📂 {esc(rep['dataset_description'])}</div>" if rep.get("dataset_description") else ""
        html(f"<div class='brief'>{chip(rep['overall_severity'])}<div class='headline'>{esc(rep['headline'])}</div>{about}"
             f"<div class='summary'>{esc(rep['executive_summary'])}</div><div class='pills'>{pills}</div></div>")

        st.markdown("#### Key findings")
        with open("config/routing.json", encoding="utf-8") as fh:
            teams = json.load(fh)["teams"]
        cards = ""
        for k in rep["key_findings"]:
            fids = k.get("finding_ids", []) or []
            ids = "".join(f"<span class='idchip'>{esc(i)}</span>" for i in fids[:10])
            more = f"<span class='muted'> +{len(fids) - 10} more</span>" if len(fids) > 10 else ""
            cards += (f"<div class='fcard' style='--sev:{SEV_COLORS.get(k.get('severity'), '#7C86A8')}'>{chip(k.get('severity', ''))}"
                      f"<div class='title'>{esc(k.get('title', ''))}</div><div>{ids}{more}</div>"
                      f"<div class='row'><b>Impact:</b> {esc(k.get('business_impact', ''))}</div>"
                      f"<div class='row'><b>Do next:</b> {esc(k.get('recommended_action', ''))}</div>"
                      f"<div class='row'><b>Owner:</b> {esc(teams.get(k.get('owner_team'), {}).get('name', k.get('owner_team', '')))}</div></div>")
        html(f"<div class='fgrid'>{cards}</div>")
        c1, c2 = st.columns(2)
        c1.markdown(f"**✉️ Alerts**  \n{rep.get('alerts_summary', '')}")
        c2.markdown(f"**🧹 Data quality**  \n{rep.get('data_quality_note', '')}")

# ---------- Agent trace ----------
with tab_trace:
    if not agent:
        st.info("Run the AI agent to see each step and tool call.")
    else:
        u = agent["usage"]
        c = st.columns(4)
        c[0].metric("Engine", "AI model" if agent["mode"] == "llm" else "Offline")
        c[1].metric("Tool calls", sum(e["kind"] == "tool_call" for e in agent["trace"]))
        c[2].metric("Blocked / errors", sum(e["kind"] == "tool_error" for e in agent["trace"]))
        c[3].metric("Tokens", f"{u['input_tokens'] + u['output_tokens']:,}")
        items = ""
        for e in agent["trace"]:
            icon, col = ICONS.get(e["kind"], ("•", "#7C86A8"))
            if e["kind"] == "tool_call" and e["title"] == "send_email":
                icon = "✉️"
            data_ = e.get("data")
            if isinstance(data_, str):
                preview, full = data_[:600] + ("…" if len(data_) > 600 else ""), None
            elif e["kind"] == "tool_call":
                preview = ", ".join(f"{k}={json.dumps(v)[:60]}" for k, v in (data_ or {}).items()) or "(no arguments)"
                full = json.dumps(data_, indent=2)
            elif e["kind"] in ("tool_result", "tool_error"):
                preview = data_.get("error") if isinstance(data_, dict) and "error" in data_ else ""
                if isinstance(data_, dict) and "status" in data_:
                    preview = f"{data_['status']} {data_.get('delivered_via', '')}"
                full = json.dumps(data_, indent=2, default=str)[:6000]
            else:
                preview, full = "", (json.dumps(data_, indent=2, default=str)[:6000] if data_ else None)
            det_html = f"<details><summary>Show data</summary><pre>{esc(full)}</pre></details>" if full else ""
            items += (f"<div class='ev' style='--c:{col}'><div class='ic'>{icon}</div>"
                      f"<div class='hd'><span>{esc(e['kind'].replace('_', ' ').title())} · {esc(e['title'])}</span><span class='ts'>{e['t']:.2f}s</span></div>"
                      f"<div class='bd'>{esc(preview)}</div>{det_html}</div>")
        html(f"<div class='timeline'>{items}</div>")

# ---------- Inbox ----------
with tab_inbox:
    import glob

    import streamlit.components.v1 as components
    from notify import body_to_html

    mails = []
    for p in sorted(glob.glob(os.path.join(OUTBOX, "*.json")), reverse=True):
        with open(p, encoding="utf-8") as fh:
            mails.append(json.load(fh))
    if not mails:
        st.info("No alerts yet. Run the AI agent; the team alerts it drafts appear here.")
    else:
        c1, c2 = st.columns([2, 5])
        with c1:
            st.caption(f"{len(mails)} draft alert(s), not sent")
            pick = st.radio("Messages", range(len(mails)), label_visibility="collapsed",
                            format_func=lambda i: f"{'🔴' if mails[i]['severity'] == 'critical' else '🟠'} {mails[i]['subject'][:48]}")
            if st.button("Clear inbox", use_container_width=True):
                for p in glob.glob(os.path.join(OUTBOX, "*")):
                    os.remove(p)
                st.rerun()
        with c2:
            mail = mails[pick]
            ids = "".join(f"<span class='idchip'>{esc(i)}</span>" for i in mail.get("finding_ids", []))
            html(f"<div class='mail'><div class='sub'>{esc(mail['subject'])} {chip(mail['severity'])}</div>"
                 f"<div class='meta'>To: {esc(', '.join(mail['to']))} · Cc: {esc(', '.join(mail.get('cc', [])))} · {esc(mail['sent_at'])} · draft</div>"
                 f"<div style='margin-top:6px'>{ids}</div></div>")
            components.html(body_to_html(mail["body"], mail["severity"], mail["subject"]), height=560, scrolling=True)

# ---------- Accuracy ----------
with tab_acc:
    if det["path"] != SAMPLE_PATH or not os.path.exists("data/injected_anomalies.csv"):
        st.info("Accuracy needs an answer key, so it's only shown for the sample dataset (which has 27 planted anomalies).")
    else:
        truth = pd.read_csv("data/injected_anomalies.csv")
        fnd = findings.copy()
        ts_key = fnd["segment"].astype(str) + "|" + fnd["date"].astype(str)
        fnd["key"] = fnd["record_id"].where(fnd["record_id"].notna(), ts_key.where(fnd["check"].str.startswith("volume_")))
        flagged = set(fnd["key"].dropna())
        truth["caught"] = truth["key"].isin(flagged)
        recall = truth["caught"].mean()
        precision = len(flagged & set(truth["key"])) / max(len(flagged), 1)

        def gauge(value, title, color):
            g = go.Figure(go.Indicator(mode="gauge+number", value=value * 100, number={"suffix": "%", "font": {"size": 44}},
                                       title={"text": title}, gauge={"axis": {"range": [0, 100]}, "bar": {"color": color, "thickness": .3},
                                                                     "bgcolor": "rgba(255,255,255,.05)", "borderwidth": 0}))
            g.update_layout(**{**PLOT_LAYOUT, "margin": dict(l=30, r=30, t=60, b=10)}, height=260)
            return g

        c1, c2, c3 = st.columns([1, 1, 1.4])
        c1.plotly_chart(gauge(recall, "Recall: planted anomalies caught", "#3DDC97"), use_container_width=True)
        c2.plotly_chart(gauge(precision, "Precision: flags that were planted", "#8B5CF6"), use_container_width=True)
        with c3:
            st.markdown("**How this is measured**")
            st.caption("The sample generator plants 27 anomalies of 12 kinds and writes an answer key. The detector is generic: it "
                       "has no idea this is sales data and never reads the key. This tab compares the two. Move the sensitivity "
                       "sliders and re-run detection to see the precision / recall trade-off.")
        per = truth.groupby("anomaly_type").agg(planted=("key", "count"), caught=("caught", "sum")).reset_index()
        per["recall"] = per["caught"] / per["planted"]
        st.dataframe(per, hide_index=True, use_container_width=True,
                     column_config={"recall": st.column_config.ProgressColumn("Recall", format="percent", min_value=0, max_value=1)})

# ---------- How it works ----------
with tab_how:
    import base64

    with open("docs/architecture.svg", "rb") as fh:
        svg_b64 = base64.b64encode(fh.read()).decode()
    st.markdown(f"<img src='data:image/svg+xml;base64,{svg_b64}' style='width:100%;border-radius:18px;margin-bottom:16px'/>",
                unsafe_allow_html=True)
    c1, c2, c3 = st.columns(3)
    c1.markdown("**Why split detection from explanation?**  \nAI models are poor at scanning thousands of rows for outliers and can "
                "make things up. Statistics are exact and repeatable. The model only reads the detector's findings and writes about them.")
    c2.markdown("**Where does the AI run?**  \nNot in this app and not on your computer. The app sends a request over the internet to "
                "the provider you pick (or to Ollama on your own machine) and gets text back. Nothing is downloaded.")
    c3.markdown("**Why guardrails in code?**  \n`send_email` refuses alerts below the severity threshold, unknown teams, repeat emails and "
                "uncited findings, whatever the model says. Blocked attempts show up in the Agent Trace.")
    st.markdown("#### Supported AI engines")
    st.dataframe(pd.DataFrame([{"Provider": n, "Cost": TIER_LABELS[c["tier"]], "Needs key": "yes" if c["needs_key"] else "no",
                                "Example models": ", ".join(c["models"][:3]), "Notes": c["note"]} for n, c in PROVIDERS.items()]),
                 hide_index=True, use_container_width=True)
    with st.expander("Detector log from the last run"):
        st.code(det["log"], language="text")
