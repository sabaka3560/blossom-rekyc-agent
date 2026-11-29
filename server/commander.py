"""Commander agent: ranks tonight's uninvestigated cases. The model proposes an order with a reason per case;
code enforces the batch size and the per-city visit-slot cap, then the workflow runs cases in that order."""
import json, time, threading, uuid
from typing import List
from pydantic import BaseModel, Field
from strands import Agent
from . import db as D, agents as A, workflow as W

VISIT_SLOTS_PER_CITY = 2
NIGHT = {"state": "idle", "plan": [], "started": None, "id": None}


class Ranked(BaseModel):
    case_id: str
    reason: str = Field(description="one short line: deadline, value, resolvability")


class NightPlan(BaseModel):
    order: List[Ranked]


def plan(limit=10):
    rows = D.q("""SELECT c.id, c.case_type, c.due_in_days, c.days_stuck, c.return_count, c.return_reasons, m.value_band, m.city, m.soundbox
                  FROM cases c JOIN merchants m ON m.id=c.merchant_id WHERE c.status='INTAKE' ORDER BY c.id""")
    if not rows:
        return []
    t0 = time.time()
    agent = Agent(model=A.model(), callback_handler=None, system_prompt=(
        "You are the Backlog Commander for Paytm KYC operations. Rank tonight's stuck cases: soonest deadline first, higher merchant value first, "
        "cases likely closable from registries early (cheap wins), visit-heavy cases later. Return every case id given, once, with a short reason."))
    p = agent.structured_output(NightPlan, json.dumps(rows, ensure_ascii=False))
    ids = {r["id"]: r for r in rows}
    seen, order = set(), []
    for r in p.order:
        if r.case_id in ids and r.case_id not in seen:
            seen.add(r.case_id)
            order.append({"case_id": r.case_id, "reason": r.reason, "city": ids[r.case_id]["city"]})
    for cid in ids:                      # code guarantees completeness even if the model skipped some
        if cid not in seen:
            order.append({"case_id": cid, "reason": "added by code: missing from the model's ranking", "city": ids[cid]["city"]})
    tin, tout = A._usage(None, agent)
    D.event(None, None, "CMD", "night_plan", {"order": order[:limit], "tokens_out": tout, "secs": round(time.time() - t0, 1),
                                              "visit_slots_per_city": VISIT_SLOTS_PER_CITY})
    return order[:limit]


DEMO = {"state": "idle", "done": [], "report": None}


def prepare_demo():
    """One real agent run per root cause (still-new cases only), one at a time, then the run report email.
    Leaves a live example of every use case for the demo."""
    if DEMO["state"] == "running":
        return DEMO
    DEMO.update(state="running", done=[], report=None, started=time.time())

    def go():
        try:
            for fam in [r["family"] for r in D.q("SELECT DISTINCT family FROM gold ORDER BY CAST(SUBSTR(family,2) AS INTEGER)")]:
                c = D.one("SELECT g.case_id FROM gold g JOIN cases c ON c.id=g.case_id WHERE g.family=? AND c.status='INTAKE' ORDER BY g.case_id LIMIT 1", (fam,))
                if not c:
                    continue
                try:
                    W.start(c["case_id"])
                except ValueError as e:   # budget rule
                    DEMO["error"] = str(e)
                    break
                while c["case_id"] in W.RUNNING:
                    time.sleep(2)
                DEMO["done"].append({"family": fam, "case": c["case_id"]})
            from . import report
            DEMO["report"] = report.send("preparing the demo")
        except Exception as e:
            DEMO["error"] = str(e)[:200]
        DEMO["state"] = "done"
    threading.Thread(target=go, daemon=True).start()
    return DEMO


def run_night(limit=10, parallel=3):
    if NIGHT["state"] == "running":
        return NIGHT
    NIGHT.update(state="planning", plan=[], started=time.time(), id="night_" + uuid.uuid4().hex[:6])

    def go():
        try:
            order = plan(limit)
            NIGHT.update(state="running", plan=order)
            queue = [o["case_id"] for o in order]
            while queue or W.RUNNING:
                while queue and len(W.RUNNING) < parallel:
                    cid = queue.pop(0)
                    try:
                        W.start(cid)
                    except ValueError as e:   # budget rule from code: skip this case, stop if the night budget is gone
                        D.event(None, cid, "POLICY", "blocked", {"what": "budget", "reason": str(e)})
                        if "tonight" in str(e):
                            queue.clear()
                            NIGHT["error"] = str(e)
                time.sleep(2)
            NIGHT["state"] = "done"
            try:   # email the run report (Excel + spoken summary) when the batch finishes
                from . import report
                NIGHT["report"] = report.send("tonight's run")
            except Exception as e:
                NIGHT["report"] = {"error": str(e)[:200]}
        except Exception as e:
            NIGHT.update(state="error", error=f"{type(e).__name__}: {e}")
    threading.Thread(target=go, daemon=True).start()
    return NIGHT


def visit_slots_used(city):
    return D.one("SELECT COUNT(*) n FROM visits v JOIN merchants m ON m.id=v.merchant_id WHERE m.city=? AND v.state IN ('scheduled','checked_in')", (city,))["n"]
