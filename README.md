<div align="center">

# 🛰️ Anomaly Sentinel

### Drop in any spreadsheet. Statistics find the anomalies. An AI model of your choice explains them. The right team gets an email.

![Python](https://img.shields.io/badge/Python-3.10+-3776AB?logo=python&logoColor=white)
![Streamlit](https://img.shields.io/badge/Streamlit-dashboard-FF4B4B?logo=streamlit&logoColor=white)
![scikit-learn](https://img.shields.io/badge/scikit--learn-Isolation%20Forest-F7931E?logo=scikitlearn&logoColor=white)
![LLM](https://img.shields.io/badge/LLM-any%20provider-8B5CF6)
![No LangChain](https://img.shields.io/badge/agent-hand--written%20tool%20loop-22D3EE)
![Free](https://img.shields.io/badge/runs%20free-no%20API%20key%20needed-3DDC97)

![Overview](docs/screenshots/01_overview.png)

</div>

---

## What it does

Anomaly Sentinel is an **AI anomaly detection agent for any tabular dataset**. Upload a CSV, XLS or XLSX file about anything (sales, sensors, finance, HR, healthcare, web traffic). The app:

1. **Reads the whole file** and works out what each column is (ID, date, number, category, free text). No required columns, no fixed schema, no size limit beyond your machine's memory.
2. **Finds anomalies with statistics and machine learning**, not with the LLM: missing and unreadable values, duplicates, impossible negatives, future dates, one-off typos, extreme values, rows whose columns contradict each other, unusual combinations (Isolation Forest), and sudden spikes or silent days in time-series data.
3. **Hands the findings to an AI agent** that reads the dataset profile, looks up real rows, explains what matters in plain language, re-rates severity, and drafts alert emails for the teams that own each problem.
4. **Drafts the team alerts** through a tool-calling loop with guardrails written in code, and emails the report to the address you enter.

> **Design principle:** LLMs are bad at scanning 18,000 rows for outliers and can invent numbers. Statistics are exact and repeatable. So the detector finds the anomalies and the AI model only explains them and decides who to tell.

---

## Use any AI model, free or paid

You choose the "brain" in the sidebar. Nothing gets downloaded: the app sends a request over the internet to the provider you pick and gets text back. The one exception is Ollama, which runs models on your own computer.

| Engine | Cost | Key needed? | Example models |
|---|---|---|---|
| **Free (no key)** · Pollinations.ai community endpoint | Free | **No** (works out of the box) | `openai` |
| **Google Gemini** | Free tier | Free key from [AI Studio](https://aistudio.google.com/apikey) | `gemini-2.5-flash`, `gemini-2.5-pro` |
| **Groq** | Free tier | Free key from [console.groq.com](https://console.groq.com/keys) | `llama-3.3-70b-versatile`, `openai/gpt-oss-120b` |
| **OpenRouter** | `:free` models cost nothing | Free key from [openrouter.ai](https://openrouter.ai/keys) | `deepseek/deepseek-chat-v3.1:free`, `openai/gpt-5` |
| **Mistral** | Free tier | Free key | `mistral-small-latest`, `mistral-large-latest` |
| **Ollama (local)** | Free, runs on your PC | No | `llama3.1`, `qwen2.5` |
| **OpenAI** | Paid | Yes | `gpt-5`, `gpt-5-mini` |
| **Anthropic** | Paid | Yes | `claude-opus-5-5`, `claude-sonnet-5-5` |
| **DeepSeek** | Low-cost | Yes | `deepseek-chat` |
| **Custom** | Any | Optional | anything served behind an OpenAI-compatible URL (Together, Fireworks, LM Studio, vLLM, Azure...) |

- **Free users** pick *Free (no key)* and press **Run AI agent**. That endpoint only accepts short prompts and about one reply per minute, so the agent switches to a compact one-shot "lite" mode. Free-key providers (Gemini, Groq, OpenRouter) run the full multi-step agent.
- **Pro users** paste their own key to use the most capable models. Keys are kept only in the session and never saved.
- **Hosting it for others?** Put free-tier keys (for example `GEMINI_API_KEY`, `GROQ_API_KEY`) in `.streamlit/secrets.toml` or environment variables. Visitors can then use those models without a key of their own; the sidebar marks them with ✓.
- **No model at all?** The *Offline* mode uses a deterministic template, so the whole pipeline still works with no internet connection.

<p align="center"><img src="docs/screenshots/10_model_picker.png" width="85%" alt="Model picker"></p>

---

## Screenshots

| | |
|---|---|
| **Trend explorer and segment pulse**: actual vs expected daily activity, flagged days marked | **Column explorer**: any column's distribution with flagged rows highlighted |
| ![Trend](docs/screenshots/02_trend_explorer.png) | ![Columns](docs/screenshots/03_columns.png) |
| **Anomalies**: by severity, by check and detection layer, searchable table, CSV export | **AI briefing**: written by the model you chose, with cited finding IDs |
| ![Anomalies](docs/screenshots/04_anomalies.png) | ![Briefing](docs/screenshots/05_ai_briefing.png) |
| **Agent trace**: every model request, tool call, result and blocked action | **Inbox**: the team alerts the agent drafted |
| ![Trace](docs/screenshots/06_agent_trace.png) | ![Inbox](docs/screenshots/07_inbox.png) |
| **Accuracy**: recall and precision against the sample's answer key | **How it works**: architecture and supported engines |
| ![Accuracy](docs/screenshots/08_accuracy.png) | ![How](docs/screenshots/09_how_it_works.png) |

---

## Architecture

![Architecture](docs/architecture.svg)

| Layer | File | What happens |
|---|---|---|
| Ingestion | `detect_anomalies.py` | Reads CSV (delimiter sniffed) or Excel (largest sheet, or the one you pick). Infers each column's role from its values. |
| Detection | `detect_anomalies.py` | 10 deterministic checks in 4 layers (below). Writes `anomalies.csv`, `summary_metrics.json`, `dataset.pkl`. |
| LLM adapter | `llm.py` | One `chat()` function, two wire formats: OpenAI-compatible (most providers) and Anthropic native. Add a provider by adding a dictionary entry. |
| Agent | `agent.py` | Hand-written tool loop (no LangChain). 7 tools. Guardrails in code. Falls back to the offline template if the model fails. |
| Action | `notify.py` | Saves the drafted team alerts as `.eml` files for the Inbox tab. |
| Routing | `config/routing.json` | Which team owns which check, severity threshold, email limits. |
| UI | `app.py` | Streamlit dashboard. Each visitor gets a private working folder, so several people can use one hosted copy. |

### Detection checks

| Layer | Check | How |
|---|---|---|
| Rules | `missing_value`, `unreadable_value` | blanks in columns that are otherwise complete; text in number or date columns |
| Rules | `duplicate_row`, `duplicate_id` | exact copies; the same ID appearing twice |
| Rules | `negative_value`, `future_date` | negatives in columns that are ≥ 0 in 99% of rows; dates after today |
| Rules | `rare_category` | category values seen once or twice (likely typos or unknown codes) |
| Statistics | `value_outlier` | robust z-score (median / MAD, IQR fallback), signed log scale for skewed columns |
| Statistics | `broken_relationship` | for strongly related column pairs (Spearman ≥ 0.8), rows far off the fitted pattern, e.g. revenue that doesn't match price × units |
| Machine learning | `multivariate_outlier` | Isolation Forest on scaled columns plus the pair-residual signals |
| Time series | `volume_spike`, `volume_drop` | daily rows and totals per segment vs a weekday-adjusted 28-day rolling median |

### Agent tools

`get_dataset_overview` · `list_anomalies` · `get_rows` · `get_column_summary` · `get_routing_rules` · `send_email` · `submit_report`

**Guardrails live in code, not only in the prompt:** `send_email` refuses alerts below the severity threshold, unknown teams, a second email to the same team, uncited or made-up finding IDs, and findings that team doesn't own. Rejected attempts show up in the Agent Trace, and the model can correct itself.

---

## Accuracy on the sample dataset

The included generator builds an 18,389-row retail workbook and plants **27 anomalies of 12 kinds**, with an answer key. The detector is generic: it doesn't know the data is about sales, and it never reads the key.

| Metric | Result |
|---|---|
| Recall (planted anomalies caught) | **89%** (24 / 27) |
| Precision (flags that were planted) | **86%** |

The misses are deliberately subtle (a price ×3.5 that stays in range, and two rows where every value is normal on its own). The extra flags are real extreme days in the random data. Run `py evaluate_detection.py` to reproduce these numbers.

It also works on unrelated data. On a 1,500-row CSV of people with no dates and no IDs, it caught a 640 kg weight, a 17 cm height, a negative age, and the typos `Lahroe` and blood type `0`.

---

## Quick start

**Requirements:** Python 3.10 or newer.

```powershell
py -m pip install -r requirements.txt
```

```powershell
py -m streamlit run app.py
```

The dashboard opens at http://localhost:8501. Press **Run detection** to scan the sample dataset (or your own upload), then **Run AI agent**. The free engine needs no key.

On Windows you can also just double-click **`run_app.bat`**.

### Use your own credentials

This project comes with **no accounts, passwords or API keys**. Everyone who uses it brings their own:

| What | Needed for | Where to get it |
|---|---|---|
| AI provider key | Optional. The *Free (no key)* engine works without one | See [the AI table](#use-any-ai-model-free-or-paid), then paste it in the sidebar |
| An email address | Optional. Where the report should go | Type it in the sidebar |

**To email the report**, type an address under **3 · Email the report** and run the AI agent. The report is sent automatically, one email per run, with no email password or mail server to set up. Leave the box empty to send nothing.

- **First time only:** the address gets an *Activate Form* link from [FormSubmit](https://formsubmit.co), the free service that delivers the email. Click it, then press **Send the report** in the app.
- **Privacy:** the report's summary and findings pass through FormSubmit, so leave the box empty for confidential data.

Never commit API keys to GitHub; `.env` is already in `.gitignore`.

The team alerts in the **Inbox** tab are drafts addressed to the placeholder teams in `config/routing.json`. The dashboard doesn't send them.

### Run the pieces by hand (notebook-style scripts)

```powershell
py generate_sample_data.py      # rebuild the demo workbook + answer key
py detect_anomalies.py          # scan data/sales_data.xlsx -> output/
py evaluate_detection.py        # recall / precision vs the answer key
py agent.py                     # AI briefing + drafted alerts
```

Scan your own file: `$env:DATA_PATH="C:\path\to\file.csv"; py detect_anomalies.py`

### Configuration (optional)

Copy `.env.example` to `.env` and fill in only what you need:

```ini
LLM_PROVIDER=Google Gemini
GEMINI_API_KEY=your-free-key
```

To host it (for example on Streamlit Community Cloud), put the AI keys in `.streamlit/secrets.toml`.

---

## Project structure

```
anomaly-sentinel/
├── app.py                    Streamlit dashboard
├── detect_anomalies.py       generic detector (any CSV / Excel)
├── agent.py                  AI agent: hand-written tool loop + offline fallback
├── llm.py                    multi-provider LLM adapter (free, paid, local, custom)
├── notify.py                 saves the drafted team alerts
├── evaluate_detection.py     scores the detector against the answer key
├── generate_sample_data.py   demo dataset with planted anomalies
├── config/routing.json       team ownership + alert policy
├── data/                     sample workbook + answer key
├── docs/                     architecture diagram + screenshots
├── requirements.txt
├── .env.example
└── run_app.bat               Windows one-click launcher
```

---

## Tech stack

**Python** · **pandas** · **NumPy** · **scikit-learn** (Isolation Forest) · **Streamlit** · **Plotly** · **OpenAI SDK** (for every OpenAI-compatible provider) · **Anthropic SDK**

The scripts are flat and procedural, with `# %%` cells, so each file also opens as a notebook in VS Code or Jupyter.
