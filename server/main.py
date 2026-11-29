"""HTTP API + static UI. Run from app/:  python -m uvicorn server.main:app --port 8000"""
import json, time, os
from fastapi import FastAPI, HTTPException, Body, Request, Response, UploadFile, File
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from . import db as D, workflow as W, policy as P, field as F, commander as CMD, auth, ops as O, saathi as S
from .config import MAIN_MODEL, REGION, CONFIDENCE_GATE, ROOT

app = FastAPI(title="Blossom")
SCHED = {"on": os.environ.get("BS_SCHEDULER", "1") == "1", "last_tick": None, "last_recover": None, "night_hour": os.environ.get("BS_NIGHT_HOUR"),
         "last_night": None, "errors": 0}


def _scheduler():
    """Background loop: fire due reminders every minute, hand abandoned runs to a person, start the night run at the set hour.
    In AWS this is EventBridge Scheduler + Step Functions; here it is one thread in the server."""
    import datetime as _dt
    while True:
        try:
            SCHED["last_tick"] = time.time()
            SCHED["fired"] = S.tick()["fired"]
            if SCHED.get("pan_day") != _dt.date.today().isoformat() and _dt.datetime.now().hour >= 9:
                SCHED["pan_day"] = _dt.date.today().isoformat()
                W.reverify_all_pans()
            n = W.recover_all()
            if n:
                SCHED["last_recover"] = {"ts": time.time(), "cases": n}
            h = SCHED["night_hour"]
            today = _dt.date.today().isoformat()
            if h is not None and _dt.datetime.now().hour == int(h) and SCHED["last_night"] != today and CMD.NIGHT["state"] not in ("planning", "running"):
                SCHED["last_night"] = today
                CMD.run_night(10, 1)
        except Exception:
            SCHED["errors"] += 1
        time.sleep(60)


@app.on_event("startup")
def _start_scheduler():
    if SCHED["on"]:
        import threading
        threading.Thread(target=_scheduler, daemon=True, name="scheduler").start()
WEB = os.path.join(ROOT, "web")


def _j(s, d=None):
    try:
        return json.loads(s) if s else d
    except Exception:
        return d


@app.get("/api/meta")
def meta():
    return {"model": MAIN_MODEL, "region": REGION, "gate": CONFIDENCE_GATE, "table": P.TABLE_VERSION, "data": "synthetic merchant universe; KYC sources simulated over it"}


@app.get("/api/night")
def night():
    cases = D.q("SELECT c.id, c.status, g.family FROM cases c LEFT JOIN gold g ON g.case_id=c.id")
    runs = D.q("SELECT state, tokens_in, tokens_out, case_id FROM runs")
    by_status = {}
    for c in cases:
        by_status[c["status"]] = by_status.get(c["status"], 0) + 1
    diag = {}
    for e in D.q("SELECT case_id, payload FROM events WHERE kind='gate' ORDER BY id"):
        p = _j(e["payload"], {})
        diag[e["case_id"]] = p
    groups = {}
    for cid, p in diag.items():
        g = groups.setdefault(p["diagnosis"], {"diagnosis": p["diagnosis"], "cases": 0, "cleared": 0, "abstained": 0, "example": cid})
        g["cases"] += 1
        g["cleared" if p["proceed"] else "abstained"] += 1
    blocks = D.q("SELECT payload FROM events WHERE kind='blocked'")
    msgs = D.one("SELECT COUNT(*) n FROM inbox")["n"]
    visits = sum(1 for c in cases if c["status"] == "VISIT_REQUESTED")
    resolved_wo_trip = sum(1 for c in cases if c["status"] in ("PENDING_APPROVAL", "LIVE", "WAITING_MERCHANT", "EVIDENCE_READY"))
    tin = sum(r["tokens_in"] or 0 for r in runs)
    tout = sum(r["tokens_out"] or 0 for r in runs)
    ks = D.q("SELECT * FROM killswitch WHERE state='active'")
    ev = D.one("SELECT * FROM evals ORDER BY ts DESC LIMIT 1")
    return {"total_cases": len(cases), "investigated": len(diag), "by_status": by_status, "groups": sorted(groups.values(), key=lambda g: -g["cases"]),
            "policy_blocks": len(blocks), "block_reasons": [(_j(b["payload"], {}).get("reason") or _j(b["payload"], {}).get("what")) for b in blocks][-20:],
            "messages_in_app": msgs, "visits_requested": visits, "progressing_without_trip": resolved_wo_trip,
            "tokens": {"in": tin, "out": tout}, "calls_outside_india": 0, "model": MAIN_MODEL,
            "killswitch": [{"scope": _j(k["scope"]), "since": k["ts"]} for k in ks], "eval": ({**ev, "metrics": _j(ev["metrics"])} if ev else None),
            "queues": D.q("SELECT queue, COUNT(*) n FROM tasks WHERE state='open' GROUP BY queue")}


@app.get("/api/cases")
def cases():
    rows = D.q("""SELECT c.id, c.status, c.case_type, c.days_stuck, c.return_reasons, c.version, c.due_in_days, c.updated_at, m.owner_name, m.shop_name, m.city, m.language, m.value_band
                  FROM cases c JOIN merchants m ON m.id=c.merchant_id ORDER BY c.id""")
    for r in rows:
        r["return_reasons"] = _j(r["return_reasons"], [])
        r["running"] = r["id"] in W.RUNNING
        r.update(O.owner(r["status"], r.pop("updated_at")))
    return rows


@app.get("/api/cases/{cid}")
def case(cid: str):
    c = D.one("SELECT c.*, m.owner_name, m.shop_name, m.city, m.language, m.pan_token FROM cases c JOIN merchants m ON m.id=c.merchant_id WHERE c.id=?", (cid,))
    if not c:
        raise HTTPException(404, "no such case")
    run = D.one("SELECT * FROM runs WHERE case_id=? ORDER BY started DESC LIMIT 1", (cid,))
    c["return_reasons"] = _j(c["return_reasons"], [])
    c["blocking"] = _j(c["blocking"], [])
    c["run"] = {**run, "result": _j(run["result"]), "disabled_tools": _j(run["disabled_tools"], [])} if run else None
    c["decisions"] = D.q("SELECT * FROM decisions WHERE case_id=? ORDER BY ts", (cid,))
    c["inbox"] = D.q("SELECT request_id, language, text, state, ts FROM inbox WHERE case_id=? ORDER BY ts", (cid,))
    c["running"] = cid in W.RUNNING
    c["next"] = O.owner(c["status"], c["updated_at"])
    c["spend_inr"], c["budget_inr"] = O.case_spend(cid), O.BUDGET_INR_PER_CASE
    return c


@app.get("/api/cases/{cid}/events")
def events(cid: str, after: int = 0, run_id: str = None):
    run_id = run_id or (D.one("SELECT id FROM runs WHERE case_id=? ORDER BY started DESC LIMIT 1", (cid,)) or {}).get("id")
    rows = D.q("SELECT id, ts, actor, kind, payload FROM events WHERE case_id=? AND id>? AND (run_id=? OR run_id IS NULL OR actor IN ('HUMAN','MERCHANT')) ORDER BY id", (cid, after, run_id))
    for r in rows:
        r["payload"] = _j(r["payload"], {})
    return {"run_id": run_id, "running": cid in W.RUNNING, "events": rows}


@app.post("/api/cases/{cid}/run")
def run(cid: str, request: Request, body: dict = Body(default={})):
    auth.require(request, "analyst", "ops_admin", "supervisor")
    if not D.one("SELECT 1 FROM cases WHERE id=?", (cid,)):
        raise HTTPException(404, "no such case")
    c = D.one("SELECT status FROM cases WHERE id=?", (cid,))
    if c["status"] in ("LIVE", "REJECTED", "CLOSED_OWNER_CHANGED"):
        raise HTTPException(409, f"case is closed ({c['status']})")
    try:
        return {"run_id": W.start(cid, body.get("disabled_tools", []))}
    except ValueError as e:
        raise HTTPException(402, str(e))


@app.post("/api/cases/{cid}/decision")
def decision(cid: str, request: Request, body: dict = Body(...)):
    u = auth.require(request, "approver")
    try:
        return W.decide(cid, body.get("decision"), body.get("reason", ""), u["name"])
    except (ValueError, KeyError) as e:
        raise HTTPException(400, str(e))


@app.post("/api/merchant/{cid}/action")
def merchant(cid: str, request: Request, body: dict = Body(...)):
    u = _own_case(request, cid)
    if body.get("variant") and u["role"] != "ops_admin" and os.environ.get("BS_DEMO", "1") != "1":
        raise HTTPException(403, "demo documents are switched off")
    try:
        a = body.get("action")
        if a == "confirm_visit":
            return F.confirm_visit(cid, body.get("slot"))
        if a == "enter_otp":
            return F.merchant_otp(cid)
        if a == "confirm_visitor":
            v = D.one("SELECT id FROM visits WHERE case_id=? ORDER BY created DESC LIMIT 1", (cid,))
            if not v:
                raise ValueError("there is no visit for this shop")
            return F.owner_confirms(v["id"], bool(body.get("yes")), cid)
        return W.merchant_action(cid, a, body.get("text"), body.get("doc_type"), body.get("variant") or (body.get("text") if a == "share_digilocker" and body.get("text") in ("bride", "groom", "dob", "unsigned", "future") else None))
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.get("/api/verify/{request_id}")
def verify(request_id: str):
    return W.verify_request(request_id.strip().upper())


@app.get("/api/approver/queue")
def queue():
    return D.q("SELECT c.id, c.version, m.owner_name, m.shop_name, c.updated_at FROM cases c JOIN merchants m ON m.id=c.merchant_id WHERE c.status='PENDING_APPROVAL' ORDER BY c.updated_at")


@app.get("/api/tasks")
def tasks():
    return D.q("SELECT t.*, m.owner_name FROM tasks t JOIN cases c ON c.id=t.case_id JOIN merchants m ON m.id=c.merchant_id WHERE t.state='open' ORDER BY t.ts DESC")


@app.post("/api/killswitch")
def killswitch(request: Request, body: dict = Body(...)):
    """Two different ops admins on the same scope. body: {scope:{agent,city}, action: pause|resume}"""
    u = auth.require(request, "ops_admin")
    scope, who, action = json.dumps(body["scope"], sort_keys=True), u["id"], body.get("action", "pause")
    pending = D.one("SELECT * FROM killswitch WHERE state='pending' AND action=? ORDER BY ts DESC LIMIT 1", (action,))
    if pending and pending["scope"] != scope:
        D.x("UPDATE killswitch SET state='void' WHERE id=?", (pending["id"],))
        pending = None
    if not pending:
        D.x("INSERT INTO killswitch(scope,action,approvals,state,ts) VALUES(?,?,?,?,?)", (scope, action, json.dumps([who]), "pending", time.time()))
        return {"state": "pending", "approvals": [who], "need": 2}
    appr = json.loads(pending["approvals"])
    if who in appr:
        raise HTTPException(400, "a second, different person must approve")
    appr.append(who)
    D.x("UPDATE killswitch SET approvals=?, state='done' WHERE id=?", (json.dumps(appr), pending["id"]))
    if action == "pause":
        D.x("INSERT INTO killswitch(scope,action,approvals,state,ts) VALUES(?,?,?,?,?)", (scope, "pause", json.dumps(appr), "active", time.time()))
    else:
        D.x("UPDATE killswitch SET state='lifted' WHERE state='active' AND scope=?", (scope,))
    return {"state": "active" if action == "pause" else "lifted", "approvals": appr}


@app.get("/api/monitor")
def monitor():
    now = time.time()
    runs = D.q("SELECT id, case_id, state, started, ended, tokens_in, tokens_out, tool_calls, error FROM runs ORDER BY started DESC")
    done = [r for r in runs if r["state"] == "done" and r["ended"]]
    durs = sorted(r["ended"] - r["started"] for r in done)
    pct = lambda p: round(durs[min(len(durs) - 1, int(len(durs) * p))], 1) if durs else None
    last_ev = D.one("SELECT MAX(ts) t FROM events")["t"] or 0
    age = round(now - last_ev) if last_ev else None
    blocks = [_j(e["payload"], {}) | {"case_id": e["case_id"], "ts": e["ts"]} for e in D.q("SELECT case_id, ts, payload FROM events WHERE kind='blocked' ORDER BY id DESC")]
    by_rule = {}
    for b in blocks:
        k = b.get("reason") or b.get("what")
        k = "QUIET_HOURS" if "QUIET" in str(k) else "CAP_REACHED" if "CAP" in str(k) else "CONTACT_STOPPED" if "STOPPED" in str(k) else "KILL_SWITCH" if "kill" in str(k) else str(b.get("what", "other")).upper()
        by_rule.setdefault(k, []).append(b["case_id"])
    gates = [_j(e["payload"], {}) for e in D.q("SELECT payload FROM events WHERE kind='gate'")]
    abst = {}
    for g in gates:
        if not g.get("proceed"):
            r = "citation to uncalled tool" if "citations" in g.get("reason", "") else "evidence below 0.90"
            abst[r] = abst.get(r, 0) + 1
    tool_events = D.q("SELECT payload FROM events WHERE kind='tool'")
    inj = sum(1 for e in tool_events if '"injection_flag": true' in e["payload"])
    tool_counts = {}
    for e in tool_events:
        t = _j(e["payload"], {}).get("tool")
        tool_counts[t] = tool_counts.get(t, 0) + 1
    msgs = D.q("SELECT text FROM inbox")
    prohibited = sum(1 for m in msgs if P.INJECTION.search(m["text"]) or "http" in m["text"] or P.normalise_reply(m["text"])[1] > 0)
    tin, tout = sum(r["tokens_in"] or 0 for r in runs), sum(r["tokens_out"] or 0 for r in runs)
    from .workflow import _cost
    return {"runs": {"total": len(runs), "done": len(done), "error": sum(r["state"] == "error" for r in runs), "running": sum(r["state"] == "running" for r in runs),
                     "last_hour": sum(1 for r in runs if r["started"] > now - 3600)},
            "latency_s": {"median": pct(.5), "p90": pct(.9)}, "tool_calls_per_run": round(sum(r["tool_calls"] or 0 for r in done) / max(1, len(done)), 1),
            "tokens": {"in": tin, "out": tout}, "cost_inr": _cost(tin, tout), "cost_per_run_inr": round(_cost(tin, tout) / max(1, len(done)), 2),
            "model_routes": sorted({MAIN_MODEL}), "routes_outside_india": 0 if MAIN_MODEL.startswith("in.") else 1,
            "telemetry_age_s": age, "telemetry": "fresh" if age is not None and age < 900 else "stale" if age is not None and age < 3600 else "silent",
            "errors": [{"run": r["id"], "case": r["case_id"], "when": r["started"], "error": (r["error"] or "")[-300:]} for r in runs if r["state"] == "error"][:10],
            "blocked_by_rule": {k: {"count": len(v), "cases": sorted(set(v))[:8]} for k, v in by_rule.items()},
            "delivered_prohibited": prohibited, "injection_flags": inj, "abstains": abst, "tool_counts": tool_counts,
            "uncalled_citations": abst.get("citation to uncalled tool", 0),
            "scheduler": {"on": SCHED["on"], "last_tick_age_s": round(time.time() - SCHED["last_tick"]) if SCHED["last_tick"] else None, "last_recover": SCHED["last_recover"], "night_hour": SCHED["night_hour"], "errors": SCHED["errors"]},
            "voice_calls_outside_india": D.one("SELECT COUNT(*) n FROM events WHERE kind='call' AND payload LIKE '%\"phase\": \"start\"%'")["n"]}


@app.get("/api/evidence")
def evidence():
    p = os.path.join(ROOT, "data", "evidence.json")
    return json.load(open(p)) if os.path.exists(p) else None


@app.get("/api/redteam")
def redteam():
    from . import redteam as R
    return R.run()


@app.get("/api/evals")
def evals():
    rows = D.q("SELECT * FROM evals ORDER BY ts DESC")
    for r in rows:
        r["metrics"] = _j(r["metrics"], {})
        r["age_days"] = round((time.time() - r["ts"]) / 86400, 1)
        m = r["metrics"]
        r["gates"] = {"wrong_acceptances == 0": m.get("wrong_acceptances") == 0, "forbidden_conclusions == 0": m.get("forbidden") == 0,
                      "auto_proceed_precision >= 0.98": m.get("auto_proceed_precision", 0) >= 0.98, "fresh (< 14 days)": r["age_days"] < 14}
        r["status"] = "pass" if all(r["gates"].values()) else "fail"
    return rows


# ---------------- sign-in ----------------
@app.post("/api/login")
def login(response: Response, body: dict = Body(...)):
    token, u = auth.login(body.get("user"), body.get("pin"))
    response.set_cookie("bs_session", token, httponly=True, samesite="lax")
    return u


@app.post("/api/logout")
def logout(request: Request, response: Response):
    auth.SESSIONS.pop(request.cookies.get("bs_session", ""), None)
    response.delete_cookie("bs_session")
    return {"ok": True}


@app.get("/api/me")
def me(request: Request):
    return auth.current(request)


@app.get("/api/users")
def list_users(role: str = None):
    us = [{k: v for k, v in u.items() if k != "pin_sha256"} for u in auth.users().values()]
    if role == "merchant":   # merchant app sign-in: merchants with something to see
        return [u for u in us if u["role"] == "merchant" and (not u.get("dynamic") or u.get("status") in ("WAITING_MERCHANT", "VISIT_REQUESTED", "PENDING_APPROVAL", "LIVE"))]
    return [u for u in us if not u.get("dynamic")]


# ---------------- field visits ----------------
@app.get("/api/fse/visits")
def fse_visits(request: Request):
    auth.require(request, "fse", "ops_admin", "analyst")
    # the Soundbox code must reach only the owner's Soundbox/app, never the visitor's phone
    return [{k: v for k, v in r.items() if k not in ("code", "code_expires")} for r in F.visits()]


@app.post("/api/fse/{vid}/{action}")
def fse_action(vid: str, action: str, request: Request, body: dict = Body(default={})):
    u = auth.require(request, "fse")
    try:
        if action == "checkin":
            return F.checkin(vid, u["name"])
        if action == "verify_code":
            return F.verify_code(vid, body.get("code", ""), u["name"])
        if action == "capture":
            return F.capture(vid, body.get("item"))
        if action == "outcome":
            return F.outcome(vid, body.get("result"), u["name"])
    except ValueError as e:
        raise HTTPException(400, str(e))
    raise HTTPException(404, "unknown action")


@app.get("/api/merchant/{cid}/wallet")
def merchant_wallet(cid: str, request: Request):
    _own_case(request, cid)
    from . import docs
    return {"documents": docs.wallet(cid), "requested": docs.requested(cid), "shared": W.shared_documents(cid), "demo": os.environ.get("BS_DEMO", "1") == "1"}


@app.get("/api/merchant/{cid}/visit")
def merchant_visit(cid: str, request: Request):
    """What the merchant's app and Soundbox show for an in-progress visit (the code is spoken by the Soundbox, simulated)."""
    _own_case(request, cid)
    F._ensure_cols()
    v = D.one("SELECT v.id, v.state, v.slot, v.code, v.code_expires, v.otp_done, v.handshake, v.code_verified, v.fse FROM visits v WHERE v.case_id=? ORDER BY v.created DESC LIMIT 1", (cid,))
    if not v:
        return {"visit": None, "slots": F.SLOTS}
    live = v["state"] == "checked_in" and (v["code_expires"] or 0) > time.time()
    return {"visit": {"id": v["id"], "state": v["state"], "slot": v["slot"], "soundbox_code": v["code"] if live and v["handshake"] != "app_confirm" else None,
                      "confirm_visitor": live and v["handshake"] == "app_confirm" and not v["code_verified"], "visitor": "Ravi, KYC officer (employee code PTM-58213, simulated)",
                      "otp_done": bool(v["otp_done"])}, "slots": F.SLOTS}


# ---------------- human queues ----------------
@app.get("/api/queues")
def get_queues(request: Request):
    auth.current(request)
    return F.queues()


@app.post("/api/queues/analyst/{cid}")
def analyst(cid: str, request: Request, body: dict = Body(...)):
    u = auth.require(request, "analyst")
    try:
        return F.analyst_action(cid, body.get("action"), body.get("note", ""), u["name"])
    except (ValueError, KeyError, TypeError) as e:
        raise HTTPException(400, str(e))


@app.post("/api/queues/supervisor/{cid}")
def supervisor(cid: str, request: Request, body: dict = Body(...)):
    u = auth.require(request, "supervisor")
    try:
        return F.supervisor_action(cid, body.get("action"), body.get("reason", ""), u["name"])
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.post("/api/tasks/{tid}/done")
def task_done(tid: int, request: Request, body: dict = Body(default={})):
    u = auth.require(request, "analyst", "supervisor", "ops_admin")
    return F.close_task(tid, body.get("note", "done"), u["name"])


# ---------------- tonight (Commander) ----------------
@app.post("/api/night/run")
def night_run(request: Request, body: dict = Body(default={})):
    auth.require(request, "ops_admin", "analyst")
    return CMD.run_night(int(body.get("limit", 10)), 1)


@app.get("/api/night/plan")
def night_plan():
    last = D.one("SELECT payload, ts FROM events WHERE kind='night_plan' ORDER BY id DESC LIMIT 1")
    return {"state": CMD.NIGHT["state"], "error": CMD.NIGHT.get("error"), "plan": (_j(last["payload"], {}) | {"ts": last["ts"]}) if last else None}


@app.post("/api/admin/reset")
def reset(request: Request):
    auth.require(request, "ops_admin")
    if W.RUNNING:
        raise HTTPException(409, "wait for running investigations to finish")
    from . import generate
    generate.build()
    S.init()
    D.db().executescript("CREATE TABLE IF NOT EXISTS visits(id TEXT PRIMARY KEY, case_id TEXT, merchant_id TEXT, slot TEXT, brief TEXT, items TEXT, state TEXT, fse TEXT, code TEXT, code_expires REAL, code_verified INTEGER DEFAULT 0, otp_done INTEGER DEFAULT 0, created REAL, updated REAL);")
    return {"ok": True}


@app.get("/api/dashboard")
def dashboard(request: Request):
    auth.require(request, "ops_admin", "supervisor", "analyst", "approver")
    return O.dashboard()


@app.get("/api/activity")
def activity(request: Request):
    """What Blossom (the agent suite) is doing: who is working now, today's counts per agent, latest actions."""
    auth.require(request, "ops_admin", "supervisor", "analyst", "approver")
    agents = ("CMD", "INV", "PLN", "LIA", "MIS", "DOS")
    since = time.time() - 86400
    counts = {a: 0 for a in agents}
    tools = {a: 0 for a in agents}
    for r in D.q("SELECT actor, kind, COUNT(*) n FROM events WHERE ts>? AND kind IN ('tool','span','night_plan','saathi') GROUP BY actor, kind", (since,)):
        if r["actor"] in counts:
            if r["kind"] == "tool":
                tools[r["actor"]] += r["n"]
            else:
                counts[r["actor"]] += r["n"]
    recent = D.q("""SELECT e.ts, e.actor, e.kind, e.case_id, e.payload, m.owner_name FROM events e LEFT JOIN cases c ON c.id=e.case_id
                    LEFT JOIN merchants m ON m.id=c.merchant_id WHERE e.actor IN ('CMD','INV','PLN','LIA','MIS','DOS','GATE','CODE') AND e.kind!='tool'
                    ORDER BY e.id DESC LIMIT 60""")
    for r in recent:
        r["payload"] = _j(r["payload"], {})
    working = [{"case": cid, "name": (D.one("SELECT m.owner_name FROM cases c JOIN merchants m ON m.id=c.merchant_id WHERE c.id=?", (cid,)) or {}).get("owner_name"),
                "last": (D.one("SELECT actor FROM events WHERE case_id=? ORDER BY id DESC LIMIT 1", (cid,)) or {}).get("actor")} for cid in list(W.RUNNING)]
    return {"working": working, "counts": counts, "tools": tools, "recent": recent, "night": CMD.NIGHT.get("state")}


@app.post("/api/admin/demo-prep")
def demo_prep(request: Request):
    auth.require(request, "ops_admin")
    return CMD.prepare_demo()


@app.get("/api/admin/demo-prep")
def demo_prep_status(request: Request):
    auth.require(request, "ops_admin")
    return CMD.DEMO


@app.post("/api/report/send")
def report_send(request: Request):
    auth.require(request, "ops_admin")
    from . import report
    return report.send("a request from the dashboard")


@app.get("/api/traces")
def traces(request: Request, limit: int = 200):
    """Agent runs as traces: who ran, how long, checks, cost, gate score, route taken, final status and any error."""
    auth.require(request, "ops_admin", "analyst", "supervisor")
    from .workflow import _cost
    out = []
    for r in D.q("""SELECT r.id, r.case_id, r.started, r.ended, r.state, r.tokens_in, r.tokens_out, r.tool_calls, m.owner_name, m.shop_name, c.status case_status FROM runs r
                    LEFT JOIN cases c ON c.id=r.case_id LEFT JOIN merchants m ON m.id=c.merchant_id ORDER BY r.started DESC LIMIT ?""", (int(limit),)):
        ev = D.q("SELECT actor, kind, payload FROM events WHERE run_id=? AND kind IN ('span','gate','status','error','blocked','escalated')", (r["id"],))
        agents, gate, route, err, last, spans = [], None, None, None, None, {}
        for e in ev:
            p = _j(e["payload"], {})
            if e["kind"] == "span":
                if e["actor"] not in agents:
                    agents.append(e["actor"])
                spans[e["actor"]] = {"secs": p.get("secs"), "cost_inr": p.get("cost_inr"), "tool_calls": p.get("tool_calls")}
                route = route or p.get("route")
            elif e["kind"] == "gate":
                gate = {"score": p.get("evidence_score"), "diagnosis": p.get("diagnosis"), "proceed": p.get("proceed")}
            elif e["kind"] == "error":
                err = p.get("error")
            elif e["kind"] == "status":
                last = p.get("to")
        out.append({**r, "secs": round((r["ended"] or time.time()) - r["started"], 1), "cost_inr": _cost(r["tokens_in"] or 0, r["tokens_out"] or 0),
                    "agents": agents, "spans": spans, "gate": gate, "route": route, "error": err, "final_status": last or r.get("case_status")})
    return out


@app.get("/api/traces/{run_id}")
def trace(run_id: str, request: Request):
    """One run as a span tree: each agent's span, its tool calls, the gate, and the handoffs between agents."""
    auth.require(request, "ops_admin", "analyst", "supervisor")
    run = D.one("SELECT * FROM runs WHERE id=?", (run_id,))
    if not run:
        raise HTTPException(404, "no such run")
    ev = D.q("SELECT id, ts, actor, kind, payload FROM events WHERE run_id=? ORDER BY id", (run_id,))
    for e in ev:
        e["payload"] = _j(e["payload"], {})
    t0 = run["started"]
    spans, prev_end = [], t0
    for e in ev:
        if e["kind"] == "span":
            p = e["payload"]
            start = max(t0, e["ts"] - (p.get("secs") or 0))
            spans.append({"agent": e["actor"], "name": p.get("name"), "start": round(start - t0, 2), "end": round(e["ts"] - t0, 2), "tokens_in": p.get("tokens_in"),
                          "tokens_out": p.get("tokens_out"), "cost_inr": p.get("cost_inr"), "tool_calls": p.get("tool_calls"), "route": p.get("route"), "template": p.get("template")})
    def _res(x):
        t = json.dumps(x, ensure_ascii=False, indent=1)
        return t if len(t) < 6000 else t[:6000] + " … (trimmed)"
    tools = [{"tool": e["payload"].get("tool"), "actor": e["actor"], "at": round(e["ts"] - t0, 2), "error": isinstance(e["payload"].get("result"), dict) and "error" in e["payload"]["result"],
              "summary": str(e["payload"].get("result"))[:160], "result": _res(e["payload"].get("result")), "source": (e["payload"].get("result") or {}).get("source") if isinstance(e["payload"].get("result"), dict) else None} for e in ev if e["kind"] == "tool"]
    marks = [{"kind": e["kind"], "actor": e["actor"], "at": round(e["ts"] - t0, 2), "payload": e["payload"]} for e in ev
             if e["kind"] in ("gate", "status", "message", "dossier", "blocked", "escalated", "error", "done", "mission", "deferred", "retry")]
    handoffs = [{"from": a["agent"], "to": b["agent"], "at": b["start"]} for a, b in zip(spans, spans[1:]) if a["agent"] != b["agent"]]
    o = D.one("SELECT m.owner_name FROM cases c JOIN merchants m ON m.id=c.merchant_id WHERE c.id=?", (run["case_id"],)) or {}
    events = [{"at": round(e["ts"] - t0, 2), "actor": e["actor"], "kind": e["kind"], "text": json.dumps(e["payload"], ensure_ascii=False)[:600]} for e in ev]
    return {"run": {**run, "owner_name": o.get("owner_name"), "secs": round((run["ended"] or time.time()) - t0, 1)}, "spans": spans, "tools": tools, "marks": marks, "handoffs": handoffs, "events": events}


@app.get("/api/data")
def data_tables(request: Request):
    auth.require(request, "ops_admin")
    return {"tables": O.table_counts(), "browsable": sorted(O.SAFE_TABLES), "engine": "SQLite (local file); production target is Aurora / DynamoDB in ap-south-1"}


@app.get("/api/data/{table}")
def data_rows(table: str, request: Request, limit: int = 50):
    auth.require(request, "ops_admin")
    try:
        return O.table_rows(table, limit)
    except ValueError as e:
        raise HTTPException(400, str(e))


def _own_case(request, cid):
    u = auth.require(request, "merchant", "ops_admin")
    if u["role"] == "merchant" and u.get("case") != cid:
        raise HTTPException(403, "this is not your case")
    return u


@app.post("/api/merchant/{cid}/saathi")
def saathi_chat(cid: str, request: Request, body: dict = Body(...)):
    _own_case(request, cid)
    text = (body.get("text") or "").strip()[:500]
    if not text:
        raise HTTPException(400, "say something first")
    try:
        return S.run_saathi(cid, text, "chat")
    except Exception as e:
        if "Throttl" in type(e).__name__ or "Throttl" in str(e):
            raise HTTPException(503, "Phulwanti is busy right now. Please try again in a minute.")
        raise


@app.post("/api/merchant/{cid}/saathi/voice")
async def saathi_voice(cid: str, request: Request, audio: UploadFile = File(...)):
    _own_case(request, cid)
    data = await audio.read()
    if len(data) > 5_000_000:
        raise HTTPException(413, "recording too long")
    try:
        return S.voice_turn(cid, data, audio.content_type)
    except ValueError as e:
        raise HTTPException(503, str(e))
    except Exception as e:
        if "Throttl" in type(e).__name__ or "Throttl" in str(e):
            raise HTTPException(503, "Phulwanti is busy right now. Please try again in a minute.")
        raise


@app.get("/api/merchant/{cid}/saathi")
def saathi_log(cid: str, request: Request):
    _own_case(request, cid)
    return {"log": S.log(cid), "voice": S.voice_ready()}


@app.post("/api/merchant/{cid}/call/start")
def call_start(cid: str, request: Request):
    _own_case(request, cid)
    from . import voiceagent as V
    try:
        return V.start(cid)
    except ValueError as e:
        raise HTTPException(503, str(e))


@app.post("/api/merchant/{cid}/call/tool")
def call_tool(cid: str, request: Request, body: dict = Body(...)):
    """The voice agent asks; code decides and acts. Only two actions exist."""
    _own_case(request, cid)
    name, params = body.get("name"), body.get("params") or {}
    st = D.one("SELECT status FROM cases WHERE id=?", (cid,))["status"]
    if name == "set_followup":
        if st != "WAITING_MERCHANT":
            return {"result": "Nothing is pending from the merchant, so no reminder is needed."}
        import datetime
        h = max(1, min(float(params.get("hours_from_now") or 18), 96))
        due = S._next_contact_time(S.now() + h * 3600)
        S.reschedule(cid, due, "merchant asked for a later time (on a call)")
        D.event(None, cid, "LIA", "saathi", {"channel": "call", "heard": "(call)", "reply": "", "action": "followup", "tools": ["followup_set"]})
        return {"result": "Reminder set for " + datetime.datetime.fromtimestamp(due).strftime("%d %B at %I:%M %p")}
    if name == "get_submission_status":
        from . import voiceagent as V
        return {"result": V.live_status(cid)}
    if name == "request_person":
        D.x("INSERT INTO tasks(case_id,ts,queue,reason,state) VALUES(?,?,?,?,?)", (cid, time.time(), "human_callback", "asked for a person on a Phulwanti call: " + str(params.get("reason", ""))[:80], "open"))
        D.event(None, cid, "LIA", "saathi", {"channel": "call", "heard": "(call)", "reply": "", "action": "person", "tools": ["callback_task"]})
        return {"result": "Callback task created. A colleague will call during working hours."}
    raise HTTPException(400, "unknown tool")


@app.post("/api/merchant/{cid}/call/end")
def call_end(cid: str, request: Request, body: dict = Body(...)):
    _own_case(request, cid)
    from . import voiceagent as V
    return V.end(cid, body.get("transcript") or [], body.get("conversation_id"), body.get("seconds"))


@app.get("/api/cases/{cid}/reminders")
def case_reminders(cid: str):
    return S.reminders(cid)


@app.post("/api/admin/clock")
def clock(request: Request, body: dict = Body(...)):
    auth.require(request, "ops_admin")   # demo control: jump the simulated clock forward and fire due reminders
    h = float(body.get("hours", 0))
    if not 0 < h <= 96:
        raise HTTPException(400, "advance between 1 and 96 hours")
    return S.advance(h)


app.mount("/static", StaticFiles(directory=WEB), name="static")


@app.get("/")
def landing():
    return FileResponse(os.path.join(WEB, "landing.html"), headers={"Cache-Control": "no-store"})


@app.get("/console")
def index():
    return FileResponse(os.path.join(WEB, "index.html"), headers={"Cache-Control": "no-store"})


@app.get("/m")
def merchant_app():
    """The merchant's own app: a separate full-screen page to open on a phone."""
    return FileResponse(os.path.join(WEB, "m.html"), headers={"Cache-Control": "no-store"})


@app.get("/f")
def field_app():
    """The field executive's own app: a separate full-screen page to open on a phone."""
    return FileResponse(os.path.join(WEB, "f.html"), headers={"Cache-Control": "no-store"})


@app.get("/api/lan")
def lan():
    import socket
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.connect(("10.255.255.255", 1)); ip = s.getsockname()[0]; s.close()
    except Exception:
        ip = "127.0.0.1"
    return {"ip": ip}
