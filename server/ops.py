"""Ownership, budgets and the business dashboard. Everything here is computed from the live database; nothing is stored twice."""
import json, time, statistics
from . import db as D
from .config import BUDGET_INR_PER_CASE, NIGHT_BUDGET_INR, PRICE_IN_PER_1K, PRICE_OUT_PER_1K

# who owes the next step, and how long they may sit on it before it counts as overdue (hours)
OWNER = {
    "INTAKE": ("Commander agent", "agent", 24), "INVESTIGATING": ("Investigator agent", "agent", 1), "PLANNED": ("Planner agent", "agent", 1),
    "ABSTAINED": ("Ops analyst", "analyst", 24), "WAITING_MERCHANT": ("Merchant", "merchant", 72), "VISIT_REQUESTED": ("Field executive", "fse", 48),
    "EVIDENCE_READY": ("Dossier agent", "agent", 1), "PENDING_APPROVAL": ("KYC approver", "approver", 24), "SUPERVISOR_REVIEW": ("Supervisor", "supervisor", 24),
    "RETURNED": ("Ops analyst", "analyst", 24), "PAUSED": ("Ops admin", "ops_admin", 4),
}
CLOSED = {"LIVE", "REJECTED", "CLOSED_OWNER_CHANGED", "CLOSED_NOT_ACTIONABLE"}


def cost(tin, tout):
    return round((tin or 0) / 1000 * PRICE_IN_PER_1K + (tout or 0) / 1000 * PRICE_OUT_PER_1K, 3)


def owner(status, updated_at, now=None):
    now = now or time.time()
    if status in CLOSED:
        return {"owner": "Nobody (closed)", "role": None, "hours": 0, "sla_h": None, "overdue": False}
    name, role, sla = OWNER.get(status, ("Ops admin", "ops_admin", 24))
    if not updated_at:   # never touched since it entered the backlog
        return {"owner": name, "role": role, "hours": None, "sla_h": sla, "overdue": False}
    h = round((now - updated_at) / 3600, 1)
    return {"owner": name, "role": role, "hours": h, "sla_h": sla, "overdue": h > sla}


def case_spend(cid):
    r = D.one("SELECT COALESCE(SUM(tokens_in),0) i, COALESCE(SUM(tokens_out),0) o FROM runs WHERE case_id=?", (cid,))
    return cost(r["i"], r["o"])


def night_spend(now=None):
    now = now or time.time()
    r = D.one("SELECT COALESCE(SUM(tokens_in),0) i, COALESCE(SUM(tokens_out),0) o FROM runs WHERE started>?", (now - 86400,))
    return cost(r["i"], r["o"])


def check_budget(cid):
    """Raise before starting a run that the budget does not allow. Code decides; no agent can spend past this."""
    spent, night = case_spend(cid), night_spend()
    if spent >= BUDGET_INR_PER_CASE:
        raise ValueError(f"this case has used its ₹{BUDGET_INR_PER_CASE:g} budget (₹{spent:.2f}); an analyst must take it from here")
    if night >= NIGHT_BUDGET_INR:
        raise ValueError(f"tonight's ₹{NIGHT_BUDGET_INR:g} agent budget is used up (₹{night:.2f}); runs resume tomorrow")


def budget_status():
    return {"per_case_inr": BUDGET_INR_PER_CASE, "night_inr": NIGHT_BUDGET_INR, "night_spent_inr": night_spend()}


def _j(s, d=None):
    try:
        return json.loads(s) if s else d
    except Exception:
        return d


def dashboard():
    now = time.time()
    cases = D.q("""SELECT c.id, c.status, c.days_stuck, c.due_in_days, c.updated_at, m.city, m.language, m.value_band, m.owner_name
                   FROM cases c JOIN merchants m ON m.id=c.merchant_id""")
    runs = D.q("SELECT case_id, state, started, ended, tokens_in, tokens_out FROM runs")
    gates = {}
    for e in D.q("SELECT case_id, payload FROM events WHERE kind='gate' ORDER BY id"):
        gates[e["case_id"]] = _j(e["payload"], {})
    visited = {r["case_id"] for r in D.q("SELECT DISTINCT case_id FROM visits")}
    decisions = D.q("SELECT decision, ts FROM decisions")
    total_cost = sum(cost(r["tokens_in"], r["tokens_out"]) for r in runs)
    live = [c for c in cases if c["status"] == "LIVE"]
    ready = [c for c in cases if c["status"] in ("PENDING_APPROVAL", "LIVE")]
    no_trip = [c for c in cases if c["status"] in ("WAITING_MERCHANT", "EVIDENCE_READY", "PENDING_APPROVAL", "LIVE") and c["id"] not in visited]
    with_people = [c for c in cases if OWNER.get(c["status"], ("", "agent", 0))[1] not in ("agent",) and c["status"] not in CLOSED]
    owners = [owner(c["status"], c["updated_at"], now) | {"case": c["id"]} for c in cases]
    done_runs = [r for r in runs if r["state"] == "done" and r["ended"]]

    def group(key):
        out = {}
        for c in cases:
            g = out.setdefault(c[key] or "—", {"key": c[key] or "—", "cases": 0, "investigated": 0, "cleared": 0, "with_people": 0, "ready": 0})
            g["cases"] += 1
            if c["id"] in gates:
                g["investigated"] += 1
                g["cleared"] += bool(gates[c["id"]].get("proceed"))
            g["with_people"] += c in with_people
            g["ready"] += c in ready
        return sorted(out.values(), key=lambda g: -g["cases"])

    # funnel: how far each case has got
    stage = {"INTAKE": 0, "INVESTIGATING": 1, "ABSTAINED": 1, "PLANNED": 2, "SUPERVISOR_REVIEW": 2, "WAITING_MERCHANT": 3, "VISIT_REQUESTED": 3,
             "EVIDENCE_READY": 4, "PENDING_APPROVAL": 4, "RETURNED": 4, "LIVE": 5, "REJECTED": 5, "CLOSED_OWNER_CHANGED": 5, "CLOSED_NOT_ACTIONABLE": 5}
    names = ["Stuck", "Investigation started", "Route planned", "Merchant or visit", "Evidence with approver", "Decided"]
    funnel = [{"stage": n, "cases": sum(1 for c in cases if stage.get(c["status"], 0) >= i)} for i, n in enumerate(names)]

    # activity by hour from the event log (last 24 h)
    hours = [now - (23 - i) * 3600 for i in range(24)]
    act = {"runs": [0] * 24, "messages": [0] * 24, "decisions": [0] * 24, "visits": [0] * 24}
    for e in D.q("SELECT ts, kind FROM events WHERE ts>? AND kind IN ('done','message','decision','visit','mission')", (now - 86400,)):
        i = min(23, int((e["ts"] - (now - 86400)) // 3600))
        k = {"done": "runs", "message": "messages", "decision": "decisions", "visit": "visits", "mission": "visits"}[e["kind"]]
        act[k][i] += 1

    aging = [{"bucket": b, "cases": n} for b, n in (
        ("0–7 days", sum(1 for c in cases if c["days_stuck"] <= 7 and c["status"] not in CLOSED)),
        ("8–14 days", sum(1 for c in cases if 7 < c["days_stuck"] <= 14 and c["status"] not in CLOSED)),
        ("15–30 days", sum(1 for c in cases if 14 < c["days_stuck"] <= 30 and c["status"] not in CLOSED)),
        ("over 30 days", sum(1 for c in cases if c["days_stuck"] > 30 and c["status"] not in CLOSED)))]

    by_owner = {}
    for o in owners:
        if o["role"] is None:
            continue
        g = by_owner.setdefault(o["owner"], {"owner": o["owner"], "cases": 0, "overdue": 0, "oldest_h": 0})
        g["cases"] += 1
        g["overdue"] += o["overdue"]
        g["oldest_h"] = max(g["oldest_h"], o["hours"] or 0)

    diag = {}
    for g in gates.values():
        d = diag.setdefault(g["diagnosis"], {"diagnosis": g["diagnosis"], "cases": 0, "cleared": 0})
        d["cases"] += 1
        d["cleared"] += bool(g.get("proceed"))

    due_soon = sorted([c for c in cases if c["status"] not in CLOSED], key=lambda c: c["due_in_days"])[:8]
    run_costs = [round(cost(r["tokens_in"], r["tokens_out"]), 2) for r in sorted(done_runs, key=lambda r: r["started"])][-30:]
    return {
        "as_of": now, "simulated": True,
        "kpi": {"cases": len(cases), "investigated": len(gates), "cleared_gate": sum(1 for g in gates.values() if g.get("proceed")),
                "with_approver_or_live": len(ready), "live": len(live), "no_field_trip": len(no_trip), "field_visits": len(visited),
                "with_people": len(with_people), "overdue": sum(o["overdue"] for o in owners),
                "gate_pass_rate": round(sum(1 for g in gates.values() if g.get("proceed")) / max(1, len(gates)), 3),
                "spend_inr": round(total_cost, 2), "cost_per_ready_case_inr": round(total_cost / max(1, len(ready)), 2),
                "median_run_min": round(statistics.median([(r["ended"] - r["started"]) / 60 for r in done_runs]), 1) if done_runs else None,
                "median_days_stuck": statistics.median([c["days_stuck"] for c in cases]) if cases else None,
                "approvals": sum(1 for d in decisions if d["decision"] == "APPROVED"), "returns": sum(1 for d in decisions if d["decision"] in ("RETURNED", "REJECTED"))},
        "budget": budget_status(),
        "funnel": funnel, "activity": {"hours": hours, **act}, "aging": aging,
        "by_owner": sorted(by_owner.values(), key=lambda g: -g["cases"]),
        "by_city": group("city"), "by_language": group("language"), "by_value": group("value_band"),
        "diagnoses": sorted(diag.values(), key=lambda d: -d["cases"]),
        "due_soon": [{"case": c["id"], "name": c["owner_name"], "city": c["city"], "due_in_days": c["due_in_days"], "status": c["status"],
                      **owner(c["status"], c["updated_at"], now)} for c in due_soon],
        "run_costs": run_costs,
    }


def table_counts():
    names = [r["name"] for r in D.q("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
    return [{"table": n, "rows": D.one(f"SELECT COUNT(*) n FROM {n}")["n"]} for n in names]


SAFE_TABLES = {"merchants", "cases", "runs", "events", "decisions", "inbox", "tasks", "visits", "killswitch", "evals", "contacts", "documents",
               "pan_registry", "gstn_registry", "ckycr_registry", "bank_accounts", "txn_summary", "resolved_cases"}  # gold labels stay hidden


def table_rows(name, limit=50):
    if name not in SAFE_TABLES:
        raise ValueError("that table is not browsable")
    order = "ORDER BY rowid DESC"
    return D.q(f"SELECT * FROM {name} {order} LIMIT ?", (int(limit),))
