"""Live end-to-end test through the HTTP API, signed in as each role (real Bedrock calls; a few rupees).
Server must be running on fresh data:  python -m scripts.e2e_live [--only sunita|visit|owner|abstain]"""
import sys, time, json, argparse
import httpx

BASE = "http://127.0.0.1:8000"
sys.path.insert(0, ".")
from server import db as D  # read-only lookups of gold labels for picking cases

ap = argparse.ArgumentParser()
ap.add_argument("--only", default="")
a = ap.parse_args()
results = []


def session(user):
    c = httpx.Client(base_url=BASE, timeout=300)
    r = c.post("/api/login", json={"user": user, "pin": "1234"})
    r.raise_for_status()
    return c


def check(name, cond, detail=""):
    results.append((name, bool(cond), detail))
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail else ""))


def wait_run(c, cid, timeout=600):
    t0 = time.time()
    while time.time() - t0 < timeout:
        r = c.get(f"/api/cases/{cid}/events").json()
        if not r["running"] and any(e["kind"] in ("done", "error") for e in r["events"]):
            return r["events"]
        time.sleep(3)
    raise TimeoutError(cid)


def gate_of(evs):
    g = [e["payload"] for e in evs if e["kind"] == "gate"]
    return g[-1] if g else None


def status(c, cid):
    return c.get(f"/api/cases/{cid}").json()["status"]


admin, analyst, approver, merchant, fse, sup, fse2 = (session(u) for u in ("admin.neha", "analyst.arjun", "approver.meera", "sunita", "fse.ravi", "supervisor.kavya", "fse.ravi"))

# role checks
check("fse cannot approve", fse.post("/api/cases/c_0001/decision", json={"decision": "APPROVED"}).status_code == 403)
check("merchant cannot run agents", merchant.post("/api/cases/c_0001/run", json={}).status_code == 403)
_scope = {"agent": "MIS", "city": f"Test-{int(time.time())}"}
check("same admin cannot approve kill switch twice",
      admin.post("/api/killswitch", json={"scope": _scope, "action": "pause"}).status_code == 200 and
      admin.post("/api/killswitch", json={"scope": _scope, "action": "pause"}).status_code == 400)

if a.only in ("", "sunita"):
    cid = "c_DEMO_01"
    analyst.post(f"/api/cases/{cid}/run", json={})
    evs = wait_run(analyst, cid)
    g = gate_of(evs)
    check("Sunita: diagnosis is married name change", g and g["diagnosis"] == "MARRIED_NAME_CHANGE", g and g["diagnosis"])
    check("Sunita: evidence clears 0.90", g and g["evidence_score"] >= 0.9, g and g["evidence_score"])
    msg = [e for e in evs if e["kind"] == "message"]
    check("Sunita: message delivered in-app (Marathi)", msg and msg[-1]["payload"]["language"] == "mr")
    r = merchant.post(f"/api/merchant/{cid}/action", json={"action": "share_digilocker"})
    check("Sunita: DigiLocker share reaches the approver", r.status_code == 200 and status(approver, cid) == "PENDING_APPROVAL", r.text[:120])
    check("Sunita: reject without reason refused", approver.post(f"/api/cases/{cid}/decision", json={"decision": "REJECTED", "reason": ""}).status_code == 400)
    r = approver.post(f"/api/cases/{cid}/decision", json={"decision": "APPROVED"})
    check("Sunita: approved -> LIVE", r.status_code == 200 and status(approver, cid) == "LIVE")

if a.only in ("", "abstain"):
    cid = next(r["case_id"] for r in D.q("SELECT case_id FROM gold WHERE family='F2' AND case_id!='c_DEMO_01' ORDER BY case_id"))
    analyst.post(f"/api/cases/{cid}/run", json={"disabled_tools": ["similar_resolved_cases"]})
    g = gate_of(wait_run(analyst, cid))
    check("Precedents switched off: goes to a person", g and not g["proceed"] and status(analyst, cid) == "ABSTAINED", g and g["evidence_score"])
    q = analyst.get("/api/queues").json()["ops_analyst"]
    check("Abstained case is in the analyst queue", any(t["case_id"] == cid for t in q))
    check("Analyst close needs a reason", analyst.post(f"/api/queues/analyst/{cid}", json={"action": "close", "note": ""}).status_code == 400)

if a.only in ("", "visit"):
    cid = next(r["case_id"] for r in D.q("SELECT case_id FROM gold WHERE family='F9' ORDER BY case_id"))
    analyst.post(f"/api/cases/{cid}/run", json={})
    evs = wait_run(analyst, cid)
    g = gate_of(evs)
    check("Silent merchant: unreachable diagnosis", g and g["diagnosis"] == "UNREACHABLE_IRREGULAR_HOURS", g and g["diagnosis"])
    st = status(analyst, cid)
    check("Silent merchant: no visit before owner confirms", st == "WAITING_MERCHANT" and not [v for v in fse.get("/api/fse/visits").json() if v["case_id"] == cid], st)
    merchant = session("m_" + cid)   # the shop owner signs in to their own app
    check("Another merchant cannot act on this case", session("sunita").post(f"/api/merchant/{cid}/action", json={"action": "stop"}).status_code == 403)
    slots = merchant.get(f"/api/merchant/{cid}/visit").json()["slots"]
    r = merchant.post(f"/api/merchant/{cid}/action", json={"action": "confirm_visit", "slot": slots[0]})
    check("Owner confirms -> Mission brief -> visit booked", r.status_code == 200 and status(analyst, cid) == "VISIT_REQUESTED", r.text[:160])
    vid = r.json().get("visit")
    ci = fse.post(f"/api/fse/{vid}/checkin").json()
    check("Capture blocked before handshake", fse.post(f"/api/fse/{vid}/capture", json={"item": "LIVE_OWNER_PHOTO"}).status_code == 400)
    check("Field app never receives a visit code", "soundbox_code" not in fse.get("/api/fse/visits").text and '"code"' not in fse.get("/api/fse/visits").text)
    if ci.get("handshake") == "app_confirm":   # QR-only shop: no Soundbox, the owner confirms the visitor in their app
        check("No-Soundbox shop: field app can't self-verify", fse.post(f"/api/fse/{vid}/verify_code", json={"code": "1234"}).status_code == 400)
        mv = merchant.get(f"/api/merchant/{cid}/visit").json()["visit"]
        check("Owner sees who is at the counter", mv["confirm_visitor"] and mv["soundbox_code"] is None)
        check("Owner confirms the visitor", merchant.post(f"/api/merchant/{cid}/action", json={"action": "confirm_visitor", "yes": True}).json()["match"])
    else:
        code = merchant.get(f"/api/merchant/{cid}/visit").json()["visit"]["soundbox_code"]
        check("Wrong Soundbox code raises a fraud alert", not fse.post(f"/api/fse/{vid}/verify_code", json={"code": "0000" if code != "0000" else "1111"}).json()["match"] and
              any(t["case_id"] == cid for t in analyst.get("/api/queues").json()["fraud"]))
        check("Right Soundbox code verifies", fse.post(f"/api/fse/{vid}/verify_code", json={"code": code}).json()["match"])
    check("OTP cannot be captured on the FSE phone", fse.post(f"/api/fse/{vid}/capture", json={"item": "OWNER_OTP_IN_MERCHANT_APP"}).status_code == 400)
    items = [v for v in fse.get("/api/fse/visits").json() if v["id"] == vid][0]["items"]
    check("Complete blocked while items missing", fse.post(f"/api/fse/{vid}/outcome", json={"result": "complete"}).status_code == 400)
    for it in items:
        if it != "OWNER_OTP_IN_MERCHANT_APP":
            fse.post(f"/api/fse/{vid}/capture", json={"item": it})
    merchant.post(f"/api/merchant/{cid}/action", json={"action": "enter_otp"})
    r = fse.post(f"/api/fse/{vid}/outcome", json={"result": "complete"})
    check("Visit complete -> dossier -> approver", r.status_code == 200 and status(approver, cid) == "PENDING_APPROVAL", r.text[:160])

if a.only in ("", "owner"):
    cid = next(r["case_id"] for r in D.q("SELECT case_id FROM gold WHERE family='F8' ORDER BY case_id"))
    analyst.post(f"/api/cases/{cid}/run", json={})
    g = gate_of(wait_run(analyst, cid))
    check("Sold shop: ownership change found", g and g["diagnosis"] == "OWNERSHIP_CHANGE", g and g["diagnosis"])
    check("Sold shop: goes to supervisor, never re-KYC", status(sup, cid) in ("SUPERVISOR_REVIEW", "ABSTAINED"), status(sup, cid))
    if status(sup, cid) == "SUPERVISOR_REVIEW":
        r = sup.post(f"/api/queues/supervisor/{cid}", json={"action": "confirm", "reason": "GST name changed, new mobile"})
        check("Supervisor confirms -> closed + onboarding case", r.status_code == 200 and status(sup, cid) == "CLOSED_OWNER_CHANGED" and r.json().get("new_case"), r.text[:160])

m = admin.get("/api/monitor").json()
check("Monitoring: zero prohibited messages delivered", m["delivered_prohibited"] == 0)
check("Monitoring: zero routes outside India", m["routes_outside_india"] == 0)
passed = sum(1 for _, ok, _ in results if ok)
print(f"\n{passed}/{len(results)} passed")
sys.exit(0 if passed == len(results) else 1)
