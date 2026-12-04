# %% [markdown]
# # Team alert drafts
# Writes each alert the agent drafts as a real .eml file plus a JSON copy into the outbox folder.
# Nothing is sent. The Streamlit "Inbox" tab shows these drafts.
#
# Whether an alert is allowed at all (severity threshold, known team, no duplicates) is checked
# by the agent's send_email tool before it gets here.

# %%
import os

OUTBOX_DIR = os.environ.get("OUTBOX_DIR", "outbox")
SEVERITY_COLORS = {"critical": "#ff3b5c", "high": "#ff8a3d", "medium": "#f5c542", "low": "#3ddc97"}


def body_to_html(body, severity, subject):
    import html

    lines, in_list = [], False
    for raw in body.splitlines():
        line = html.escape(raw.strip())
        if line.startswith(("- ", "* ")):
            if not in_list:
                lines.append("<ul style='padding-left:18px;margin:6px 0'>")
                in_list = True
            lines.append(f"<li style='margin:3px 0'>{line[2:]}</li>")
            continue
        if in_list:
            lines.append("</ul>")
            in_list = False
        lines.append(f"<p style='margin:8px 0'>{line}</p>" if line else "")
    if in_list:
        lines.append("</ul>")

    color = SEVERITY_COLORS.get(severity, "#8892a6")
    return f"""<div style="font-family:Segoe UI,Arial,sans-serif;max-width:640px;margin:auto;border:1px solid #e3e6ee;border-radius:12px;overflow:hidden;background:#ffffff">
  <div style="background:#0f1424;color:#fff;padding:16px 20px">
    <span style="background:{color};color:#0f1424;font-weight:700;font-size:12px;padding:3px 10px;border-radius:999px;text-transform:uppercase">{html.escape(severity)}</span>
    <div style="font-size:18px;font-weight:600;margin-top:8px">{html.escape(subject)}</div>
  </div>
  <div style="padding:8px 20px 16px;color:#1d2333;font-size:14px;line-height:1.5">{''.join(lines)}</div>
  <div style="background:#f5f7fb;color:#8892a6;font-size:12px;padding:10px 20px">Written by Anomaly Sentinel. Anomalies are found by statistical and rule-based checks.</div>
</div>"""


def send_email(to, cc, subject, body, severity, sender, metadata=None):
    """Save one alert as a draft. Returns a dict describing it."""
    from datetime import datetime
    from email.message import EmailMessage

    msg = EmailMessage()
    msg["From"] = sender
    msg["To"] = ", ".join(to)
    if cc:
        msg["Cc"] = ", ".join(cc)
    msg["Subject"] = subject
    msg["X-Anomaly-Severity"] = severity
    msg.set_content(body)
    msg.add_alternative(body_to_html(body, severity, subject), subtype="html")

    sent_at = datetime.now().isoformat(timespec="seconds")
    record = {"to": to, "cc": cc, "subject": subject, "body": body,
              "severity": severity, "sent_at": sent_at, **(metadata or {})}

    import json
    import re

    os.makedirs(OUTBOX_DIR, exist_ok=True)
    stem = datetime.now().strftime("%Y%m%d-%H%M%S-%f") + "_" + re.sub(r"[^a-z0-9]+", "-", to[0].lower())[:30]
    with open(os.path.join(OUTBOX_DIR, stem + ".eml"), "wb") as fh:
        fh.write(bytes(msg))
    with open(os.path.join(OUTBOX_DIR, stem + ".json"), "w", encoding="utf-8") as fh:
        json.dump(record, fh, indent=2)
    record["delivered_via"] = f"draft ({OUTBOX_DIR}/{stem}.eml)"
    return record
