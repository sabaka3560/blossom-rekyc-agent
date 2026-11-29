"""Run report: an Excel workbook of every case + a spoken summary (ElevenLabs), emailed through Amazon SES (ap-south-1).
Sent automatically when a night run finishes, and on demand from the dashboard. All data in it is synthetic."""
import io, json, os, time, datetime, base64
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.mime.application import MIMEApplication
from email.mime.audio import MIMEAudio
from . import db as D, ops
from .config import REGION

REPORT_TO = os.environ.get("REPORT_EMAIL", "")
REPORT_FROM = os.environ.get("REPORT_FROM", REPORT_TO)
OUT_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "reports")


def _j(s, d=None):
    try:
        return json.loads(s) if s else d
    except Exception:
        return d


def collect():
    """Everything the report says, read from the live database."""
    rows = []
    for c in D.q("""SELECT c.id, c.status, c.updated_at, c.return_reasons, m.owner_name, m.shop_name, m.city, m.language FROM cases c
                    JOIN merchants m ON m.id=c.merchant_id ORDER BY c.id"""):
        ev = {e["kind"]: _j(e["payload"], {}) for e in D.q("SELECT kind, payload FROM events WHERE case_id=? ORDER BY id", (c["id"],))}
        route = next((_j(e["payload"], {}).get("route") for e in D.q("SELECT payload FROM events WHERE case_id=? AND kind='span' AND payload LIKE '%\"route\"%' ORDER BY id DESC LIMIT 1", (c["id"],))), None)
        dec = D.one("SELECT decision, actor, reason FROM decisions WHERE case_id=? ORDER BY ts DESC LIMIT 1", (c["id"],))
        g, o = ev.get("gate"), ops.owner(c["status"], c["updated_at"])
        dc = ev.get("document_check")
        rows.append({"Case": c["id"], "Merchant": c["owner_name"], "Shop": c["shop_name"], "City": c["city"], "Language": c["language"],
                     "Returned because": "; ".join(_j(c["return_reasons"], [])), "Diagnosis": (g or {}).get("diagnosis", "").replace("_", " ").lower(),
                     "Evidence score": round((g or {}).get("evidence_score", 0) * 100) if g else None, "Cleared 90% gate": ("yes" if g.get("proceed") else "no") if g else "",
                     "Route": " → ".join(x.replace("_", " ").lower() for x in route) if route else "", "Message sent": "yes" if "message" in ev else "",
                     "Document check": (f"{dc.get('document')}: {'pass' if dc.get('passed') else 'failed'}" if dc else ""),
                     "Status": c["status"].replace("_", " ").lower(), "Next step owed by": o["owner"],
                     "Decision": f"{dec['decision'].lower()} by {dec['actor']}" + (f" ({dec['reason']})" if dec and dec["reason"] else "") if dec else "",
                     "Agent cost (₹)": ops.case_spend(c["id"])})
    d = ops.dashboard()
    blocked = D.q("SELECT case_id, payload, ts FROM events WHERE kind='blocked' ORDER BY id DESC LIMIT 200")
    agents = {}
    for r in D.q("SELECT actor, COUNT(*) n FROM events WHERE actor IN ('CMD','INV','PLN','LIA','MIS','DOS') GROUP BY actor"):
        agents[r["actor"]] = r["n"]
    return {"rows": rows, "kpi": d["kpi"], "budget": d["budget"], "blocked": blocked, "agents": agents}


def workbook(data):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment
    wb = Workbook()
    head = PatternFill("solid", fgColor="1F3A8A")
    hf = Font(color="FFFFFF", bold=True)
    k = data["kpi"]
    ws = wb.active
    ws.title = "Summary"
    ws.append(["Blossom run report (synthetic data)", datetime.datetime.now().strftime("%d %b %Y %H:%M")])
    ws["A1"].font = Font(bold=True, size=14)
    for label, val in [("Stuck KYC cases", k["cases"]), ("Investigated by Blossom", k["investigated"]), ("Cleared the 90% evidence gate", k["cleared_gate"]),
                       ("Ready for approver or live", k["with_approver_or_live"]), ("Live", k["live"]), ("Moving with no field trip", k["no_field_trip"]),
                       ("Field visits booked by owners", k["field_visits"]), ("With a person now", k["with_people"]), ("Overdue with an owner", k["overdue"]),
                       ("Approved / returned", f"{k['approvals']} / {k['returns']}"), ("Agent spend (₹)", k["spend_inr"]),
                       ("Spend in last 24 h (₹) / cap", f"{data['budget']['night_spent_inr']:.2f} / {data['budget']['night_inr']:g}")]:
        ws.append([label, val])
    ws.column_dimensions["A"].width, ws.column_dimensions["B"].width = 34, 22
    cs = wb.create_sheet("Cases")
    cols = list(data["rows"][0].keys()) if data["rows"] else []
    cs.append(cols)
    for r in data["rows"]:
        cs.append([r[c] for c in cols])
    for cell in cs[1]:
        cell.fill, cell.font, cell.alignment = head, hf, Alignment(vertical="center")
    for i, c in enumerate(cols, 1):
        cs.column_dimensions[cs.cell(1, i).column_letter].width = max(12, min(42, len(c) + 6))
    cs.freeze_panes = "B2"
    cs.auto_filter.ref = cs.dimensions
    ag = wb.create_sheet("Agents")
    ag.append(["Agent", "Actions recorded"])
    names = {"CMD": "Commander", "INV": "Investigator", "PLN": "Planner", "LIA": "Liaison", "MIS": "Mission", "DOS": "Dossier"}
    for code, n in names.items():
        ag.append([n, data["agents"].get(code, 0)])
    for cell in ag[1]:
        cell.fill, cell.font = head, hf
    ag.column_dimensions["A"].width = 18
    sf = wb.create_sheet("Safety")
    sf.append(["When", "Case", "What was blocked", "Rule"])
    for b in data["blocked"]:
        p = _j(b["payload"], {})
        sf.append([datetime.datetime.fromtimestamp(b["ts"]).strftime("%d %b %H:%M"), b["case_id"], p.get("what", ""), p.get("reason") or ", ".join(p.get("forbidden_steps", []))])
    for cell in sf[1]:
        cell.fill, cell.font = head, hf
    sf.column_dimensions["C"].width, sf.column_dimensions["D"].width = 26, 70
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def spoken(data, why):
    k = data["kpi"]
    return (f"Hi! This is Phulwanti, with Blossom's summary of the work, after {why}. "
            f"Blossom has looked at {k['investigated']} of {k['cases']} stuck KYC files. "
            f"{k['cleared_gate']} cleared the evidence gate, and {k['with_people']} are with a person who will decide. "
            f"{k['with_approver_or_live']} are ready for the approver or already live, and {k['no_field_trip']} are moving without any field trip. "
            f"Agent spend so far is {round(k['spend_inr'])} rupees. "
            f"The full details are in the Excel sheet attached. Have a good day!")


def send(why="a run", to=None):
    """Build the workbook and audio, save copies, and email both. Returns what happened."""
    from . import saathi as S
    to = to or REPORT_TO
    data = collect()
    xlsx = workbook(data)
    text = spoken(data, why)
    os.makedirs(OUT_DIR, exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M")
    xpath = os.path.join(OUT_DIR, f"blossom-report-{stamp}.xlsx")
    open(xpath, "wb").write(xlsx)
    audio, audio_err = None, None
    try:
        audio = base64.b64decode(S.tts(text))
        open(os.path.join(OUT_DIR, f"blossom-summary-{stamp}.mp3"), "wb").write(audio)
    except Exception as e:   # voice is optional; the report still goes out
        audio_err = str(e)[:160]
    out = {"saved": xpath, "audio": bool(audio), "audio_error": audio_err, "emailed": False, "to": to or None}
    if not to:
        out["email_error"] = "no REPORT_EMAIL set in app/.env"
        return out
    k = data["kpi"]
    msg = MIMEMultipart("mixed")
    msg["Subject"] = f"Blossom report: {k['investigated']} files investigated, {k['with_approver_or_live']} ready ({why})"
    msg["From"], msg["To"] = REPORT_FROM or to, to
    body = MIMEMultipart("alternative")
    html = (f"<div style='font-family:Arial,sans-serif;color:#141a26'><h2 style='margin:0 0 6px'>Blossom · summary of the work</h2>"
            f"<p style='color:#5b6476;margin:0 0 14px'>After {why} · {datetime.datetime.now().strftime('%d %b %Y, %H:%M')} · synthetic data</p>"
            f"<table cellpadding='6' style='border-collapse:collapse;font-size:14px'>"
            + "".join(f"<tr><td style='border-bottom:1px solid #eee'>{a}</td><td style='border-bottom:1px solid #eee'><b>{b}</b></td></tr>" for a, b in [
                ("Files investigated", f"{k['investigated']} of {k['cases']}"), ("Cleared the 90% gate", k["cleared_gate"]), ("Ready for approver or live", k["with_approver_or_live"]),
                ("Moving with no field trip", k["no_field_trip"]), ("With a person now", k["with_people"]), ("Agent spend", f"₹{k['spend_inr']}")])
            + "</table><p>The attached Excel lists every case: diagnosis, evidence score, route, message, document check, decision and owner."
            + (" The audio file is a short spoken summary." if audio else "") + "</p></div>")
    body.attach(MIMEText(text, "plain", "utf-8"))
    body.attach(MIMEText(html, "html", "utf-8"))
    msg.attach(body)
    att = MIMEApplication(xlsx, _subtype="vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    att.add_header("Content-Disposition", "attachment", filename=f"blossom-report-{stamp}.xlsx")
    msg.attach(att)
    if audio:
        au = MIMEAudio(audio, _subtype="mpeg")
        au.add_header("Content-Disposition", "attachment", filename=f"blossom-summary-{stamp}.mp3")
        msg.attach(au)
    try:
        import boto3
        r = boto3.client("sesv2", region_name=REGION).send_email(FromEmailAddress=msg["From"], Destination={"ToAddresses": [to]},
                                                                Content={"Raw": {"Data": msg.as_bytes()}})
        out.update(emailed=True, message_id=r.get("MessageId"))
        D.event(None, None, "SYSTEM", "report", {"why": why, "to_domain": to.split("@")[-1], "audio": bool(audio)})
    except Exception as e:
        out["email_error"] = f"{type(e).__name__}: {str(e)[:200]}"
    return out
