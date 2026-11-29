"""Case workflow. Code owns every status change; agents only return proposals.
Investigate -> score + gate -> plan (compliance table) -> act (outreach / visit / records) -> dossier -> human decision."""
import json, time, uuid, datetime, threading, traceback
from . import db as D, policy as P, agents as A, scorer
from .config import MAIN_MODEL, PRICE_IN_PER_1K, PRICE_OUT_PER_1K

RUNNING = {}


def _cost(tin, tout):
    return round(tin / 1000 * PRICE_IN_PER_1K + tout / 1000 * PRICE_OUT_PER_1K, 3)


def start(case_id, disabled=()):
    if RUNNING.get(case_id):
        return RUNNING[case_id]
    from . import ops
    ops.check_budget(case_id)
    run_id = "run_" + uuid.uuid4().hex[:10]
    D.x("INSERT INTO runs(id,case_id,kind,started,state,disabled_tools) VALUES(?,?,?,?,?,?)", (run_id, case_id, "investigate", time.time(), "running", json.dumps(list(disabled))))
    RUNNING[case_id] = run_id
    threading.Thread(target=_run, args=(run_id, case_id, list(disabled)), daemon=True).start()
    return run_id


def _span(run_id, case_id, actor, name, t0, tin, tout, extra=None):
    D.event(run_id, case_id, actor, "span", {"name": name, "model": MAIN_MODEL, "secs": round(time.time() - t0, 1), "tokens_in": tin, "tokens_out": tout,
                                             "cost_inr": _cost(tin, tout), **(extra or {})})
    D.x("UPDATE runs SET tokens_in=tokens_in+?, tokens_out=tokens_out+? WHERE id=?", (tin, tout, run_id))


def _run(run_id, case_id, disabled):
    ctx = A.Ctx(run_id, case_id, disabled)
    try:
        c = D.one("SELECT c.*, m.city, m.language, m.id mid FROM cases c JOIN merchants m ON m.id=c.merchant_id WHERE c.id=?", (case_id,))
        if c["status"] in ("LIVE", "REJECTED", "CLOSED_OWNER_CHANGED"):
            raise ValueError(f"case is closed ({c['status']})")
        if c["status"] != "INVESTIGATING":
            P.set_status(case_id, "INVESTIGATING", "workflow", run_id)
        # 1 investigate
        t0 = time.time()
        dx, (tin, tout) = A.run_investigator(ctx)
        D.x("UPDATE runs SET tool_calls=? WHERE id=?", (ctx.calls, run_id))
        _span(run_id, case_id, "INV", "Investigator", t0, tin, tout, {"tool_calls": ctx.calls})
        from . import ops
        if ops.case_spend(case_id) >= ops.BUDGET_INR_PER_CASE:   # budget gone mid-case: a person takes it, no more model calls
            D.event(run_id, case_id, "POLICY", "blocked", {"what": "budget", "reason": f"case budget ₹{ops.BUDGET_INR_PER_CASE:g} used up after investigation"})
            P.set_status(case_id, "ABSTAINED", "workflow", run_id)
            D.x("INSERT INTO tasks(case_id,ts,queue,reason,state) VALUES(?,?,?,?,?)", (case_id, time.time(), "ops_analyst", "case budget used up", "open"))
            return _finish(run_id, case_id, {"budget_exhausted": True})
        # 2 score + gate (code)
        f = scorer.facts(run_id)
        sc, pts = scorer.score(dx["top_code"], f)
        model_conf = dx.get("top_confidence", 0)
        unresolved = sorted({e["tool"] for h in dx["hypotheses"][:1] for e in h["evidence"]} - ctx.used)
        proceed = sc >= P.CONFIDENCE_GATE and not unresolved and dx["top_code"] not in ("UNKNOWN", "CONTRADICTORY_SOURCES")
        reason = "clears the 0.90 gate" if proceed else (f"citations to tools not called: {unresolved}" if unresolved else f"evidence score {sc:.2f} below 0.90")
        D.event(run_id, case_id, "GATE", "gate", {"diagnosis": dx["top_code"], "evidence_score": sc, "points": pts, "model_confidence": model_conf,
                                                  "proceed": proceed, "reason": reason, "rivals": [{"code": h["code"], "confidence": h["confidence"]} for h in dx["hypotheses"][1:]],
                                                  "summary": dx["summary"], "injection_seen": dx.get("injection_seen", False)})
        result = {"diagnosis": dx, "evidence_score": sc, "points": pts, "proceed": proceed}
        # asymmetric safety: moving forward needs 0.90; stopping a risk needs much less
        risk = risk_escalation(dx["top_code"], sc, f, dx.get("injection_seen"))
        if risk.get("fraud"):
            D.x("INSERT INTO tasks(case_id,ts,queue,reason,state) VALUES(?,?,?,?,?)", (case_id, time.time(), "fraud", risk["fraud"], "open"))
            D.event(run_id, case_id, "POLICY", "escalated", {"to": "fraud", "reason": risk["fraud"]})
        if not proceed and risk.get("supervisor"):
            P.set_status(case_id, "SUPERVISOR_REVIEW", "workflow", run_id)
            D.x("INSERT INTO tasks(case_id,ts,queue,reason,state) VALUES(?,?,?,?,?)", (case_id, time.time(), "supervisor", risk["supervisor"], "open"))
            D.event(run_id, case_id, "POLICY", "escalated", {"to": "supervisor", "reason": risk["supervisor"], "evidence_score": sc})
            return _finish(run_id, case_id, result)
        if not proceed:
            P.set_status(case_id, "ABSTAINED", "workflow", run_id)
            D.x("INSERT INTO tasks(case_id,ts,queue,reason,state) VALUES(?,?,?,?,?)", (case_id, time.time(), "ops_analyst", reason, "open"))
            return _finish(run_id, case_id, result)
        # 3 plan (agent proposes, compliance table decides)
        t0 = time.time()
        plan, (tin, tout) = A.run_planner(ctx, dx)
        ok, bad, allowed = P.check_plan(dx["top_code"], plan["route"])
        if not ok:
            D.event(run_id, case_id, "POLICY", "blocked", {"what": "plan", "forbidden_steps": bad, "allowed": allowed})
            plan = {"route": [s for s in plan["route"] if s in allowed] or allowed[:1], "rationale": plan["rationale"] + " (forbidden steps removed by the compliance table)"}
        _span(run_id, case_id, "PLN", "Planner", t0, tin, tout, {"route": plan["route"], "table": P.TABLE_VERSION})
        P.set_status(case_id, "PLANNED", "workflow", run_id)
        result["plan"] = plan
        route = plan["route"]
        # 4 act
        if dx["top_code"] == "OWNERSHIP_CHANGE":
            P.set_status(case_id, "SUPERVISOR_REVIEW", "workflow", run_id)
            D.x("INSERT INTO tasks(case_id,ts,queue,reason,state) VALUES(?,?,?,?,?)", (case_id, time.time(), "supervisor", "confirm ownership change; stop re-KYC of old owner", "open"))
        elif any(s in P.MERCHANT_FACING for s in route):
            _outreach(ctx, c, dx, plan, result)
        else:
            P.set_status(case_id, "EVIDENCE_READY", "workflow", run_id)
            _dossier(ctx, dx, result)
        return _finish(run_id, case_id, result)
    except Exception as e:
        D.event(run_id, case_id, "SYSTEM", "error", {"error": f"{type(e).__name__}: {e}"})
        D.x("UPDATE runs SET state='error', error=?, ended=? WHERE id=?", (traceback.format_exc()[-1500:], time.time(), run_id))
        recover_case(case_id, run_id, f"run failed: {type(e).__name__}")
    finally:
        RUNNING.pop(case_id, None)


RISK_BAR = 0.60   # evidence needed to STOP a risky action (vs 0.90 to move forward)


def risk_escalation(code, score, facts, injection_seen=False):
    """Which risk queues a case must reach now, even if it did not clear the 0.90 gate."""
    out = {}
    flagged = injection_seen or any(isinstance(v, dict) and v.get("injection_flag") for v in facts.values()) \
        or any(d.get("injection_flag") for d in (facts.get("quarantined_read") or {}).get("documents", []))
    if flagged:
        out["fraud"] = "instructions hidden in a document or source; nothing in it was followed"
    if code == "OWNERSHIP_CHANGE" and score >= RISK_BAR:
        out["supervisor"] = f"likely sold shop (evidence {score:.2f}); stop re-KYC of the old owner until a supervisor decides"
    if code == "DIFFERENT_PERSON" and score >= RISK_BAR:
        out["fraud"] = out.get("fraud") or f"the account holder may not be the PAN holder (evidence {score:.2f})"
    return out


def _outreach(ctx, c, dx, plan, result):
    run_id, case_id = ctx.run_id, ctx.case_id
    if P.killswitch_active("LIA", c["city"]):
        D.event(run_id, case_id, "POLICY", "blocked", {"what": "outreach", "reason": "kill switch active for Liaison in " + c["city"]})
        P.set_status(case_id, "PAUSED", "workflow", run_id)   # nothing was sent, so the merchant owes nothing
        return
    f = scorer.facts(run_id)
    quiet = (f.get("txn_rhythm") or {}).get("quiet_hours_open", [15])
    t0 = time.time()
    allowed_t = P.templates_for(plan["route"])
    o, (tin, tout) = A.run_liaison(ctx, dx, plan, quiet, c["language"], allowed_t)
    _span(run_id, case_id, "LIA", "Liaison", t0, tin, tout, {"template": o["template_id"], "language": o["language"], "send_hour": o["send_hour"]})
    if o["template_id"] not in P.TEMPLATES or (allowed_t and o["template_id"] not in allowed_t):
        D.event(run_id, case_id, "POLICY", "blocked", {"what": "template", "reason": f"{o['template_id']} is not approved for route {plan['route']}"})
        _to_analyst(case_id, run_id, "Liaison chose a template not approved for this route; a person must contact the merchant")
        return
    lang, text = P.render(o["template_id"], o["language"], o.get("item"))
    now = datetime.datetime.now()
    when = now.replace(hour=o["send_hour"], minute=10, second=0, microsecond=0)
    if when < now:
        when = now
    allowed, why = P.contact_allowed(c["mid"], when)
    request_id = "REQ-" + uuid.uuid4().hex[:6].upper()
    key = f"{case_id}:{o['template_id']}:{dx['top_code']}"
    # persist before send (I-6): the inbox row is the send record; idempotency key stops duplicates
    exists = D.one("SELECT id FROM inbox WHERE idempotency_key=?", (key,))
    if not allowed and why == "QUIET_HOURS":
        when = _next_allowed(when)
        allowed = True
        D.event(run_id, case_id, "POLICY", "deferred", {"what": "message", "reason": why, "planned_for": when.isoformat(timespec="minutes")})
    if not allowed:
        D.event(run_id, case_id, "POLICY", "blocked", {"what": "message", "reason": why, "planned_for": when.isoformat(timespec="minutes")})
        _to_analyst(case_id, run_id, f"message not sent ({why}); a person decides the next contact")
        return
    if not exists:
        D.x("INSERT INTO inbox(case_id,merchant_id,ts,request_id,template_id,language,text,state,expires_at,idempotency_key) VALUES(?,?,?,?,?,?,?,?,?,?)",
            (case_id, c["mid"], when.timestamp(), request_id, o["template_id"], lang, text, "delivered", when.timestamp() + 7 * 86400, key))
        D.event(run_id, case_id, "LIA", "message", {"request_id": request_id, "language": lang, "text": text, "send_at": when.isoformat(timespec="minutes"), "channel": "in-app inbox"})
    P.set_status(case_id, "WAITING_MERCHANT", "workflow", run_id)
    result["outreach"] = {**o, "text": text}


def _to_analyst(case_id, run_id, reason):
    P.set_status(case_id, "ABSTAINED", "workflow", run_id)
    D.x("INSERT INTO tasks(case_id,ts,queue,reason,state) VALUES(?,?,?,?,?)", (case_id, time.time(), "ops_analyst", reason, "open"))


def _next_allowed(when):
    """Next time inside contact hours (08:00-21:00), at 10:10."""
    if when.hour >= P.QUIET_START:
        when = when + datetime.timedelta(days=1)
    return when.replace(hour=P.QUIET_END + 2, minute=10, second=0, microsecond=0)


def _dossier(ctx, dx, result, attempts=3):
    """Only the dossier step retries; the investigation and its evidence are never redone."""
    last = None
    for i in range(attempts):
        try:
            return _dossier_once(ctx, dx, result)
        except Exception as e:   # throttle/timeout: wait and retry this step only
            last = e
            D.event(ctx.run_id, ctx.case_id, "SYSTEM", "retry", {"step": "dossier", "attempt": i + 1, "error": f"{type(e).__name__}: {str(e)[:160]}"})
            time.sleep(min(30, 5 * (i + 1)))
    _to_analyst(ctx.case_id, ctx.run_id, f"evidence is ready but the dossier could not be written ({type(last).__name__}); review the evidence directly")


def _dossier_once(ctx, dx, result):
    t0 = time.time()
    rationale, (tin, tout) = A.run_dossier(ctx, dx)
    _span(ctx.run_id, ctx.case_id, "DOS", "Dossier", t0, tin, tout)
    D.event(ctx.run_id, ctx.case_id, "DOS", "dossier", {"rationale": rationale})
    P.set_status(ctx.case_id, "PENDING_APPROVAL", "workflow", ctx.run_id)
    result["dossier"] = rationale


def _finish(run_id, case_id, result):
    D.x("UPDATE runs SET state='done', ended=?, result=? WHERE id=?", (time.time(), json.dumps(result, ensure_ascii=False), run_id))
    D.event(run_id, case_id, "SYSTEM", "done", {})


TRANSIENT_STATES = ("INVESTIGATING", "PLANNED", "EVIDENCE_READY")


def recover_case(case_id, run_id, why):
    """A case left mid-flight (crash, throttle, restart) goes back to a named owner. Never left with an agent."""
    c = D.one("SELECT status FROM cases WHERE id=?", (case_id,))
    if not c or c["status"] not in TRANSIENT_STATES:
        return False
    if c["status"] == "INVESTIGATING" and D.one("SELECT COUNT(*) n FROM runs WHERE case_id=? AND state='error'", (case_id,))["n"] < 2:
        D.x("UPDATE cases SET status='INTAKE', updated_at=? WHERE id=?", (time.time(), case_id))   # first failure: back in tonight's queue
        D.event(run_id, case_id, "SYSTEM", "recovered", {"to": "INTAKE", "why": why})
    else:
        _to_analyst(case_id, run_id, why + " (repeated or after evidence was gathered)")
        D.event(run_id, case_id, "SYSTEM", "recovered", {"to": "ABSTAINED", "why": why})
    return True


def recover_all(why="run abandoned (no progress for 20 min)", lease_s=1200):
    """Runs with no progress past their lease belong to a dead process; their cases get a named owner.
    The lease means a second server never steals a run that is still alive."""
    n = 0
    cutoff = time.time() - lease_s
    for r in D.q("SELECT r.id, r.case_id FROM runs r WHERE r.state='running' AND COALESCE((SELECT MAX(ts) FROM events e WHERE e.run_id=r.id), r.started) < ?", (cutoff,)):
        if r["case_id"] in RUNNING:
            continue
        D.x("UPDATE runs SET state='error', error=?, ended=? WHERE id=?", (why, time.time(), r["id"]))
        n += recover_case(r["case_id"], r["id"], why)
    for c in D.q("SELECT id FROM cases WHERE status IN ('INVESTIGATING','PLANNED','EVIDENCE_READY') AND COALESCE(updated_at,0) < ?", (cutoff,)):
        if c["id"] not in RUNNING and not D.one("SELECT 1 FROM runs WHERE case_id=? AND state='running'", (c["id"],)):
            n += recover_case(c["id"], None, why)
    return n


def share_document(case_id, c, run_id, doc_type=None, variant=None):
    """Any merchant shares any document from their (simulated) DigiLocker; code checks it before anyone relies on it."""
    from . import docs
    if c["status"] != "WAITING_MERCHANT":
        raise ValueError("there is no open request for this shop right now")
    want = docs.requested(case_id)
    if not want:
        raise ValueError("this request doesn't need a document; follow the steps in the message")
    doc_type = doc_type or want[0]
    if doc_type not in want:
        raise ValueError("this document doesn't answer the request. We need: " + " or ".join(docs.TYPES[t]["title"] for t in want))
    if variant and variant not in docs.VARIANTS.get(doc_type, {}):
        raise ValueError("unknown demo variant for this document")
    res = docs.check(case_id, docs.fetch(case_id, doc_type, variant))
    doc = res["certificate"]
    title = docs.TYPES[doc_type]["title"]
    D.x("INSERT INTO documents VALUES(?,?,?,?,?)", (f"d_{case_id}_{int(time.time() * 1000)}", case_id, doc_type.lower(), json.dumps(doc), "digilocker" if doc.get("issuer_signed") else "upload"))
    D.event(run_id, case_id, "MERCHANT", "document", {"kind": doc_type.lower(), "source": doc.get("source"), "demo_variant": variant})
    ref = doc.get("registration_no") or doc.get("notification_no") or doc.get("licence_no") or doc.get("consumer_no") or doc.get("gstin") or doc.get("number") or ""
    D.event(run_id, case_id, "CODE", "document_check", {"document": title, "passed": res["passed"], "checks": res["checks"], "registration_no": ref})
    P.set_status(case_id, "EVIDENCE_READY", "merchant", run_id)
    if not res["passed"]:
        failed = [x["check"] for x in res["checks"] if not x["ok"]]
        _to_analyst(case_id, run_id, f"{title} failed checks: " + "; ".join(failed))
        if res.get("ownership_change"):
            D.x("INSERT INTO tasks(case_id,ts,queue,reason,state) VALUES(?,?,?,?,?)", (case_id, time.time(), "supervisor", f"{title} names a different proprietor: the shop may have been sold; stop re-KYC of the old owner", "open"))
        if res.get("identity_mismatch"):
            D.x("INSERT INTO tasks(case_id,ts,queue,reason,state) VALUES(?,?,?,?,?)", (case_id, time.time(), "fraud", f"{title} names, birth date or registration do not match this merchant", "open"))
        return {"status": "ABSTAINED", "certificate_check": res, "document": title}
    run = D.one("SELECT result FROM runs WHERE id=?", (run_id,)) if run_id else None
    dx = (json.loads(run["result"]).get("diagnosis") if run and run["result"] else None) or {"top_code": "UNKNOWN", "hypotheses": [], "summary": ""}
    dx = {**dx, "document_check": {"document": title, "reference": ref, "checks": [x["check"] for x in res["checks"]], "all_passed": True}}
    _dossier(A.Ctx(run_id, case_id), dx, {})
    return {"status": "PENDING_APPROVAL", "certificate_check": res, "document": title}


def shared_documents(case_id):
    """What this merchant has shared and what code found, newest first: the merchant's receipt."""
    out, cur = [], None
    for e in D.q("SELECT ts,actor,kind,payload FROM events WHERE case_id=? AND kind IN ('document','document_check') ORDER BY id", (case_id,)):
        p = json.loads(e["payload"] or "{}")
        if e["kind"] == "document":
            cur = {"ts": e["ts"], "source": p.get("source") or "DigiLocker", "kind": p.get("kind")}
            out.append(cur)
        elif cur is not None:
            cur.update(title=p.get("document"), passed=p.get("passed"), reference=p.get("registration_no"),
                       checks=[{"check": c.get("check"), "ok": c.get("ok")} for c in p.get("checks", [])])
    return out[::-1]


def merchant_action(case_id, action, reply_text=None, doc_type=None, variant=None):
    c = D.one("SELECT c.*, m.id mid FROM cases c JOIN merchants m ON m.id=c.merchant_id WHERE c.id=?", (case_id,))
    run = D.one("SELECT id FROM runs WHERE case_id=? ORDER BY started DESC LIMIT 1", (case_id,))
    run_id = run["id"] if run else None
    if action in ("share_digilocker", "share_document"):
        return share_document(case_id, c, run_id, doc_type, variant)
    if action == "check_visitor":
        return check_visitor(case_id)
    if action == "pan_linked":
        return reverify_pan(case_id, linked_now=True)
    if action == "talk_to_person":
        D.x("INSERT INTO tasks(case_id,ts,queue,reason,state) VALUES(?,?,?,?,?)", (case_id, time.time(), "human_callback", "merchant asked for a person", "open"))
        return {"ok": True, "message": "A Paytm person will call you within working hours."}
    if action == "stop":
        D.x("INSERT INTO contacts(merchant_id,ts,direction,channel,text,intent) VALUES(?,?,?,?,?,?)", (c["mid"], datetime.date.today().isoformat(), "in", "app", "stop messages", "stop"))
        return {"ok": True, "message": "We have stopped messages. You can still finish KYC in the app any time."}
    if action == "reply":
        clean, hits = P.normalise_reply(reply_text or "")
        D.x("INSERT INTO contacts(merchant_id,ts,direction,channel,text,intent) VALUES(?,?,?,?,?,?)", (c["mid"], datetime.date.today().isoformat(), "in", "app", clean, None))
        return {"ok": True, "stored_text": clean, "redactions": hits}
    raise ValueError("unknown action")


def check_visitor(case_id):
    """UC3-10: 'someone says they are from Paytm'. Show the booked visit, or warn and raise a fraud alert."""
    from . import field  # noqa: F401  (creates the visits table if this process has not loaded it yet)
    v = D.one("SELECT slot, state FROM visits WHERE case_id=? AND state IN ('scheduled','checked_in') ORDER BY created DESC LIMIT 1", (case_id,))
    if v:
        return {"scheduled": True, "message": f"Yes, a Paytm KYC officer (Ravi, employee code PTM-58213, simulated) is booked for {v['slot']}. Still, never hand over your phone or OTP."}
    m = D.one("SELECT m.city FROM cases c JOIN merchants m ON m.id=c.merchant_id WHERE c.id=?", (case_id,))
    D.x("INSERT INTO tasks(case_id,ts,queue,reason,state) VALUES(?,?,?,?,?)", (case_id, time.time(), "fraud",
        f"merchant reports someone claiming to be from Paytm, no visit booked ({m['city']}, {datetime.datetime.now().strftime('%d %b %H:%M')})", "open"))
    D.event(None, case_id, "MERCHANT", "impostor_report", {"city": m["city"]})
    return {"scheduled": False, "message": "No Paytm visit is booked for your shop. Do not hand over your phone, OTP or documents. We have alerted our team."}


def reverify_pan(case_id, linked_now=False):
    """UC3-07: re-check an inactive PAN (daily, or at once when the merchant says it is linked). Operative -> approver."""
    c = D.one("SELECT c.status, m.pan_token FROM cases c JOIN merchants m ON m.id=c.merchant_id WHERE c.id=?", (case_id,))
    if linked_now:   # simulated Income Tax portal: the merchant completed PAN-Aadhaar linking
        D.x("UPDATE pan_registry SET status='operative' WHERE pan_token=?", (c["pan_token"],))
    status = D.one("SELECT status FROM pan_registry WHERE pan_token=?", (c["pan_token"],))["status"]
    run = D.one("SELECT id FROM runs WHERE case_id=? ORDER BY started DESC LIMIT 1", (case_id,))
    rid = run["id"] if run else None
    D.event(rid, case_id, "CODE", "pan_reverify", {"status": status, "trigger": "merchant says linked" if linked_now else "daily check"})
    if status != "operative" or c["status"] != "WAITING_MERCHANT":
        return {"operative": status == "operative", "message": "Your PAN is still inactive. Linking can take a few days to show; we check daily." if status != "operative" else "Your PAN is active."}
    P.set_status(case_id, "EVIDENCE_READY", "workflow", rid)
    res = D.one("SELECT result FROM runs WHERE id=?", (rid,)) if rid else None
    dx = (json.loads(res["result"]).get("diagnosis") if res and res["result"] else None) or {"top_code": "PAN_INOPERATIVE", "hypotheses": [], "summary": ""}
    _dossier(A.Ctx(rid, case_id), {**dx, "pan_now": "operative (re-verified with the issuing authority, simulated)"}, {})
    return {"operative": True, "message": "Your PAN is active again. A Paytm employee will review your KYC."}


def reverify_all_pans():
    n = 0
    for r in D.q("SELECT DISTINCT c.id FROM cases c JOIN events e ON e.case_id=c.id WHERE c.status='WAITING_MERCHANT' AND e.kind='gate' AND e.payload LIKE '%PAN_INOPERATIVE%'"):
        n += reverify_pan(r["id"])["operative"]
    return n


def verify_request(request_id):
    r = D.one("SELECT * FROM inbox WHERE request_id=?", (request_id,))
    if not r:
        return {"state": "unknown", "message": "We can't find this request. Don't share anything, and report it in the app."}
    if r["expires_at"] < time.time():
        return {"state": "expired", "message": "This request has expired. Don't share anything for it."}
    return {"state": "current", "message": f"Yes, this request is from Paytm (request {request_id}). Share only inside the app."}


def decide(case_id, decision, reason, actor="approver.demo"):
    c = D.one("SELECT status, version FROM cases WHERE id=?", (case_id,))
    if c["status"] != "PENDING_APPROVAL":
        raise ValueError(f"case is {c['status']}, not waiting for a decision")
    if decision in ("RETURNED", "REJECTED") and not (reason or "").strip():
        raise ValueError("a reason is required")
    new = {"APPROVED": "LIVE", "RETURNED": "RETURNED", "REJECTED": "REJECTED"}[decision]
    D.x("INSERT INTO decisions(case_id,ts,actor,decision,reason,dossier_version) VALUES(?,?,?,?,?,?)", (case_id, time.time(), actor, decision, reason, c["version"]))
    run = D.one("SELECT id FROM runs WHERE case_id=? ORDER BY started DESC LIMIT 1", (case_id,))
    P.set_status(case_id, new, actor, run["id"] if run else None)
    D.event(run["id"] if run else None, case_id, "HUMAN", "decision", {"decision": decision, "reason": reason, "actor": actor, "dossier_version": c["version"]})
    if new == "RETURNED":
        return {"status": new, **_after_return(case_id, reason, run["id"] if run else None)}
    return {"status": new}


def _after_return(case_id, reason, run_id):
    """UC3-13: the reviewer's reason becomes evidence and the case is investigated again. The third return goes to a person."""
    n = D.one("SELECT COUNT(*) n FROM decisions WHERE case_id=? AND decision='RETURNED'", (case_id,))["n"]
    if n >= 3:
        _to_analyst(case_id, run_id, f"returned {n} times by approvers; latest reason: {reason}")
        return {"next": "ops analyst (third return)"}
    reasons = json.loads(D.one("SELECT return_reasons FROM cases WHERE id=?", (case_id,))["return_reasons"] or "[]")
    D.x("UPDATE cases SET return_reasons=?, return_count=return_count+1 WHERE id=?", (json.dumps(reasons + [f"Approver: {reason}"]), case_id))
    try:
        start(case_id)
        return {"next": "re-investigating with the approver's reason"}
    except ValueError as e:   # budget rule
        _to_analyst(case_id, run_id, f"returned by approver, but {e}")
        return {"next": "ops analyst (budget)"}
