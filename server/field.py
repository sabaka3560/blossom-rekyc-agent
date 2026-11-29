"""Field visits (Mission agent + FSE app + Soundbox handshake) and human work queues (analyst, supervisor, callbacks, fraud)."""
import json, time, uuid, random, datetime
from typing import List
from pydantic import BaseModel, Field
from strands import Agent
from . import db as D, policy as P, agents as A, workflow as W

D.db().executescript("""
CREATE TABLE IF NOT EXISTS visits(id TEXT PRIMARY KEY, case_id TEXT, merchant_id TEXT, slot TEXT, brief TEXT, items TEXT, state TEXT,
  fse TEXT, code TEXT, code_expires REAL, code_verified INTEGER DEFAULT 0, otp_done INTEGER DEFAULT 0, created REAL, updated REAL);
""")

ALLOWED_ITEMS = {"OWNER_OTP_IN_MERCHANT_APP", "LIVE_OWNER_PHOTO", "SHOP_PHOTOS", "GST_PROPRIETOR_PAGE", "ADDRESS_PROOF"}
SLOTS = ["Today 15:00-16:00", "Tomorrow 11:00-12:00", "Tomorrow 15:00-16:00"]


class Brief(BaseModel):
    items: List[str] = Field(description="items to capture, chosen only from the allowed list")
    window: str = Field(description="the visit window confirmed by the owner")
    say_to_merchant: str = Field(description="two short sentences the field executive says, in plain English")
    prior_concerns: str


def _case(cid):
    return D.one("SELECT c.*, m.id mid, m.owner_name, m.shop_name, m.language, m.city FROM cases c JOIN merchants m ON m.id=c.merchant_id WHERE c.id=?", (cid,))


def _run_id(cid):
    r = D.one("SELECT id FROM runs WHERE case_id=? ORDER BY started DESC LIMIT 1", (cid,))
    return r["id"] if r else None


def slots_left(city, slot):
    from server.commander import VISIT_SLOTS_PER_CITY
    used = D.one("SELECT count(*) n FROM visits v JOIN merchants m ON m.id=v.merchant_id WHERE m.city=? AND v.slot=? AND v.state NOT IN ('complete','owner_absent')", (city, slot))["n"]
    return VISIT_SLOTS_PER_CITY - used


def confirm_visit(cid, slot):
    """Merchant picks a slot in the app; only then does the Mission agent write the brief and the visit reach the FSE queue (I-8)."""
    c = _case(cid)
    last = D.one("SELECT template_id FROM inbox WHERE case_id=? ORDER BY ts DESC LIMIT 1", (cid,))
    if c["status"] != "WAITING_MERCHANT" or not last or last["template_id"] != "CONFIRM_VISIT_TIME":
        raise ValueError("there is no visit request waiting for this merchant")
    if slot not in SLOTS:
        raise ValueError("choose one of the offered slots")
    if slots_left(c["city"], slot) <= 0:   # capacity is decided by code, never by an agent
        raise ValueError(f"that window is full in {c['city']}; choose another")
    run_id = _run_id(cid)
    contacts = D.q("SELECT direction, text FROM contacts WHERE merchant_id=? ORDER BY ts", (c["mid"],))
    blocking = json.loads(c["blocking"])
    t0 = time.time()
    agent = Agent(model=A.model(), callback_handler=None, system_prompt=f"You are the Mission agent. Write a one-trip field brief so the visit completes everything in one go. Items must come only from: {sorted(ALLOWED_ITEMS)}.")
    b = agent.structured_output(Brief, f"Case blocking items: {blocking}. Merchant language: {c['language']}. Owner-confirmed window: {slot}. Contact history: {json.dumps(contacts)[:800]}. Return the brief.")
    tin, tout = A._usage(None, agent)
    W._span(run_id, cid, "MIS", "Mission", t0, tin, tout, {"items": b.items, "window": slot})
    needed_docs = {"GST_PROPRIETOR_PAGE": "GST_PAGE_MISSING", "ADDRESS_PROOF": "ADDRESS_PROOF"}
    def allowed(i):   # documents only when the case actually lacks them; one trip, nothing extra
        return i in ALLOWED_ITEMS and (i not in needed_docs or any(needed_docs[i] in x for x in blocking))
    items = [i for i in dict.fromkeys(b.items) if allowed(i)]
    dropped = [i for i in b.items if not allowed(i)]
    if dropped:
        D.event(run_id, cid, "POLICY", "blocked", {"what": "mission items", "reason": f"not allowed: {dropped}"})
    for must in ("OWNER_OTP_IN_MERCHANT_APP", "LIVE_OWNER_PHOTO"):
        if must not in items:
            items.append(must)
    vid = "v_" + uuid.uuid4().hex[:8]
    D.x("INSERT INTO visits(id,case_id,merchant_id,slot,brief,items,state,fse,created,updated) VALUES(?,?,?,?,?,?,?,?,?,?)",
        (vid, cid, c["mid"], slot, json.dumps({**b.model_dump(), "items": items}, ensure_ascii=False), json.dumps({i: False for i in items}), "scheduled", "fse.demo", time.time(), time.time()))
    D.event(run_id, cid, "MERCHANT", "visit_confirmed", {"slot": slot})
    D.event(run_id, cid, "MIS", "mission", {"visit": vid, "items": items, "window": slot, "say": b.say_to_merchant})
    P.set_status(cid, "VISIT_REQUESTED", "merchant", run_id)
    return {"visit": vid, "items": items}


def visits(state=None):
    rows = D.q("SELECT v.*, m.owner_name, m.shop_name, m.city FROM visits v JOIN merchants m ON m.id=v.merchant_id ORDER BY v.created DESC")
    for r in rows:
        r["brief"], r["items"] = json.loads(r["brief"]), json.loads(r["items"])
        r["code_live"] = bool(r["code"]) and (r["code_expires"] or 0) > time.time() and r["state"] == "checked_in"
        if r["code"] and not r["code_live"]:
            r["code"] = None
    return [r for r in rows if not state or r["state"] == state]


def _visit(vid):
    v = D.one("SELECT * FROM visits WHERE id=?", (vid,))
    if not v:
        raise ValueError("no such visit")
    return v


def _ensure_cols():
    cols = {r["name"] for r in D.q("PRAGMA table_info(visits)")}
    if "handshake" not in cols:
        D.x("ALTER TABLE visits ADD COLUMN handshake TEXT")


def checkin(vid, actor):
    """Soundbox shops: the box speaks a code only the owner hears. QR-only shops (no Soundbox): the owner confirms the
    named visitor in their own app. Either way the proof comes from the merchant's side, never the visitor's phone."""
    _ensure_cols()
    v = _visit(vid)
    if v["state"] not in ("scheduled", "owner_absent"):
        raise ValueError(f"visit is {v['state']}")
    has_box = (D.one("SELECT soundbox FROM merchants WHERE id=?", (v["merchant_id"],)) or {}).get("soundbox")
    if has_box:
        code = f"{random.randint(1000, 9999)}"
        D.x("UPDATE visits SET state='checked_in', code=?, code_expires=?, code_verified=0, handshake='soundbox', updated=? WHERE id=?", (code, time.time() + 600, time.time(), vid))
        D.event(_run_id(v["case_id"]), v["case_id"], "FSE", "checkin", {"visit": vid, "by": actor, "handshake": "code sent to the merchant's Soundbox"})
        return {"state": "checked_in", "handshake": "soundbox", "message": "Ask the merchant to read out the code their Soundbox just announced, then type it in."}
    D.x("UPDATE visits SET state='checked_in', code=NULL, code_expires=?, code_verified=0, handshake='app_confirm', updated=? WHERE id=?", (time.time() + 600, time.time(), vid))
    D.event(_run_id(v["case_id"]), v["case_id"], "FSE", "checkin", {"visit": vid, "by": actor, "handshake": "no Soundbox: owner asked to confirm the visitor in their app"})
    return {"state": "checked_in", "handshake": "app_confirm", "message": "This shop has no Soundbox. The owner's app is asking them to confirm you by name; wait for it."}


def owner_confirms(vid, yes, case_id):
    """Merchant app: 'Is <name>, KYC officer, at your counter right now?' Yes proves the visit; No raises a fraud alert."""
    _ensure_cols()
    v = _visit(vid)
    if v["case_id"] != case_id or v["state"] != "checked_in" or v["handshake"] != "app_confirm":
        raise ValueError("there is no visitor waiting for your confirmation")
    if (v["code_expires"] or 0) < time.time():
        raise ValueError("this check-in expired; ask the visitor to check in again")
    if yes:
        D.x("UPDATE visits SET code_verified=1 WHERE id=?", (vid,))
        D.event(_run_id(v["case_id"]), v["case_id"], "MERCHANT", "handshake", {"result": "owner confirmed the visitor in their app"})
        return {"match": True, "message": "Thank you. The visit is confirmed as genuine."}
    D.x("INSERT INTO tasks(case_id,ts,queue,reason,state) VALUES(?,?,?,?,?)", (v["case_id"], time.time(), "fraud", f"owner said the visitor at visit {vid} is not at their shop", "open"))
    D.event(_run_id(v["case_id"]), v["case_id"], "POLICY", "blocked", {"what": "visit", "reason": "owner did not recognise the visitor; fraud alert raised"})
    return {"match": False, "message": "We have stopped this visit and alerted our team. Do not hand over your phone or any documents."}


def verify_code(vid, code, actor):
    _ensure_cols()
    v = _visit(vid)
    if v["handshake"] == "app_confirm":
        raise ValueError("this shop has no Soundbox; the owner confirms you in their app")
    ok = v["code"] and (v["code_expires"] or 0) > time.time() and code.strip() == v["code"]
    if ok:
        D.x("UPDATE visits SET code_verified=1 WHERE id=?", (vid,))
        D.event(_run_id(v["case_id"]), v["case_id"], "FSE", "handshake", {"result": "match"})
        return {"match": True, "message": "Code matches: this visit is genuine."}
    D.x("INSERT INTO tasks(case_id,ts,queue,reason,state) VALUES(?,?,?,?,?)", (v["case_id"], time.time(), "fraud", f"Soundbox handshake failed at visit {vid} (code typed: {code})", "open"))
    D.event(_run_id(v["case_id"]), v["case_id"], "POLICY", "blocked", {"what": "visit", "reason": "Soundbox handshake failed; fraud alert raised"})
    return {"match": False, "message": "Code does not match. A fraud alert was raised; do not continue."}


def capture(vid, item):
    v = _visit(vid)
    if v["state"] != "checked_in":
        raise ValueError("check in first")
    if not v["code_verified"]:
        raise ValueError("complete the Soundbox handshake first")
    items = json.loads(v["items"])
    if item not in items:
        raise ValueError("this item is not in the mission")
    if item == "OWNER_OTP_IN_MERCHANT_APP":
        raise ValueError("the owner enters the OTP in their own app; it is never typed on the FSE phone")
    items[item] = True
    D.x("UPDATE visits SET items=?, updated=? WHERE id=?", (json.dumps(items), time.time(), vid))
    D.event(_run_id(v["case_id"]), v["case_id"], "FSE", "capture", {"item": item, "quality": "passed"})
    return {"items": items}


def merchant_otp(cid):
    v = D.one("SELECT * FROM visits WHERE case_id=? AND state='checked_in' ORDER BY created DESC LIMIT 1", (cid,))
    if not v:
        raise ValueError("no visit in progress")
    items = json.loads(v["items"])
    items["OWNER_OTP_IN_MERCHANT_APP"] = True
    D.x("UPDATE visits SET items=?, otp_done=1 WHERE id=?", (json.dumps(items), v["id"]))
    D.event(_run_id(cid), cid, "MERCHANT", "otp", {"result": "owner signed with OTP in their own app"})
    return {"ok": True}


def outcome(vid, result, actor):
    v = _visit(vid)
    cid, run_id = v["case_id"], _run_id(v["case_id"])
    items = json.loads(v["items"])
    if result == "complete":
        missing = [k for k, done in items.items() if not done]
        if not v["code_verified"]:
            raise ValueError("handshake not verified")
        if missing:
            raise ValueError("still missing: " + ", ".join(missing))
        D.x("UPDATE visits SET state='complete', updated=? WHERE id=?", (time.time(), vid))
        D.event(run_id, cid, "FSE", "visit", {"outcome": "complete"})
        P.set_status(cid, "EVIDENCE_READY", actor, run_id)
        dx = json.loads(D.one("SELECT result FROM runs WHERE id=?", (run_id,))["result"])["diagnosis"]
        W._dossier(A.Ctx(run_id, cid), dx, {})
        return {"status": "PENDING_APPROVAL"}
    if result == "owner_absent":
        D.x("UPDATE visits SET state='owner_absent', code=NULL, updated=? WHERE id=?", (time.time(), vid))
        D.x("INSERT INTO tasks(case_id,ts,queue,reason,state) VALUES(?,?,?,?,?)", (cid, time.time(), "rebook", "owner absent at visit; nothing captured", "open"))
        D.event(run_id, cid, "FSE", "visit", {"outcome": "owner absent: visit stays open, rebook"})
        return {"status": "VISIT_REQUESTED", "message": "Visit kept open and a rebook task was created. Nothing was captured."}
    if result == "incomplete":
        missing = [k for k, done in items.items() if not done]
        D.event(run_id, cid, "FSE", "visit", {"outcome": "incomplete", "missing": missing})
        return {"status": "VISIT_REQUESTED", "missing": missing}
    raise ValueError("unknown outcome")


# ---------------- human queues ----------------
def queues():
    out = {}
    for q in ("ops_analyst", "supervisor", "human_callback", "fraud", "rebook"):
        rows = D.q("""SELECT t.*, c.status, m.owner_name, m.shop_name, m.language, m.city FROM tasks t JOIN cases c ON c.id=t.case_id
                      JOIN merchants m ON m.id=c.merchant_id WHERE t.state='open' AND t.queue=? ORDER BY t.ts DESC""", (q,))
        for r in rows:
            g = D.one("SELECT payload FROM events WHERE case_id=? AND kind='gate' ORDER BY id DESC LIMIT 1", (r["case_id"],))
            r["gate"] = json.loads(g["payload"]) if g else None
        out[q] = rows
    return out


def _close_tasks(cid, queue, note):
    D.x("UPDATE tasks SET state='done', reason=reason||' · '||? WHERE case_id=? AND queue=? AND state='open'", (note, cid, queue))


def analyst_action(cid, action, note, actor):
    c = _case(cid)
    run_id = _run_id(cid)
    if not (note or "").strip() and action in ("to_approver", "close"):
        raise ValueError("a written reason is required")
    if action == "rerun":
        _close_tasks(cid, "ops_analyst", "re-run requested")
        D.event(run_id, cid, "HUMAN", "analyst", {"action": "rerun", "note": note, "actor": actor})
        return {"run_id": W.start(cid)}
    if action == "request_doc":
        ok, why = P.contact_allowed(c["mid"])
        if not ok:
            raise ValueError(f"contact not allowed now: {why}")
        lang, text = P.render("DOC_REQUEST", c["language"], "ADDRESS_PROOF" if "ADDRESS" in c["blocking"] else "GST_PROPRIETOR_PAGE")
        rid = "REQ-" + uuid.uuid4().hex[:6].upper()
        D.x("INSERT INTO inbox(case_id,merchant_id,ts,request_id,template_id,language,text,state,expires_at,idempotency_key) VALUES(?,?,?,?,?,?,?,?,?,?)",
            (cid, c["mid"], time.time(), rid, "DOC_REQUEST", lang, text, "delivered", time.time() + 7 * 86400, f"{cid}:analyst:{rid}"))
        P.set_status(cid, "WAITING_MERCHANT", actor, run_id)
        _close_tasks(cid, "ops_analyst", "document requested")
        D.event(run_id, cid, "HUMAN", "analyst", {"action": "request_doc", "request_id": rid, "actor": actor})
        return {"status": "WAITING_MERCHANT", "request_id": rid}
    if action == "to_approver":
        res = D.one("SELECT result FROM runs WHERE id=?", (run_id,))
        dx = json.loads(res["result"])["diagnosis"]
        D.event(run_id, cid, "HUMAN", "analyst", {"action": "to_approver", "note": note, "actor": actor})
        _close_tasks(cid, "ops_analyst", "sent to approver")
        W._dossier(A.Ctx(run_id, cid), dx, {})
        return {"status": "PENDING_APPROVAL"}
    if action == "close":
        P.set_status(cid, "CLOSED_NOT_ACTIONABLE", actor, run_id)
        _close_tasks(cid, "ops_analyst", "closed: " + note)
        D.event(run_id, cid, "HUMAN", "analyst", {"action": "close", "note": note, "actor": actor})
        return {"status": "CLOSED_NOT_ACTIONABLE"}
    raise ValueError("unknown action")


def supervisor_action(cid, action, reason, actor):
    c = _case(cid)
    run_id = _run_id(cid)
    if c["status"] != "SUPERVISOR_REVIEW":
        raise ValueError("case is not waiting for a supervisor")
    if action == "confirm":
        P.set_status(cid, "CLOSED_OWNER_CHANGED", actor, run_id)
        new_id = cid + "_ONB"
        D.x("INSERT OR IGNORE INTO cases VALUES(?,?,?,?,?,?,?,?,?,1,?)", (new_id, c["mid"], "onboarding_pending", "INTAKE", "[]", 0, 0, json.dumps([f"New owner onboarding (linked to {cid})"]), 30, time.time()))
        _close_tasks(cid, "supervisor", "ownership change confirmed")
        D.x("INSERT INTO decisions(case_id,ts,actor,decision,reason,dossier_version) VALUES(?,?,?,?,?,?)", (cid, time.time(), actor, "OWNER_CHANGE_CONFIRMED", reason or "", c["version"]))
        D.event(run_id, cid, "HUMAN", "supervisor", {"action": "confirm", "new_case": new_id, "actor": actor, "note": "settlement-account changes held by Paytm policy until the new owner is verified"})
        return {"status": "CLOSED_OWNER_CHANGED", "new_case": new_id}
    if action == "reject":
        if not (reason or "").strip():
            raise ValueError("a reason is required")
        P.set_status(cid, "INVESTIGATING", actor, run_id)
        _close_tasks(cid, "supervisor", "rejected: " + reason)
        D.event(run_id, cid, "HUMAN", "supervisor", {"action": "reject", "reason": reason, "actor": actor})
        return {"status": "INVESTIGATING"}
    raise ValueError("unknown action")


def close_task(task_id, note, actor):
    D.x("UPDATE tasks SET state='done', reason=reason||' · '||? WHERE id=?", (f"{note} ({actor})", task_id))
    return {"ok": True}
