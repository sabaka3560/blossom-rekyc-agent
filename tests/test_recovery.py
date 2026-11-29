"""Case recovery: blocked outreach, dossier failures and crashed runs always leave the case with a named owner.
Model calls are stubbed; these tests make no network calls."""
import time
import pytest
from server import db as D, workflow as W, agents as A, policy as P


def _case(cid, status="PLANNED"):
    D.x("UPDATE cases SET status=? WHERE id=?", (status, cid))
    run_id = "run_t_" + cid
    D.x("INSERT OR REPLACE INTO runs(id,case_id,kind,started,state) VALUES(?,?,?,?,?)", (run_id, cid, "investigate", time.time(), "running"))
    c = D.one("SELECT c.*, m.city, m.language, m.id mid FROM cases c JOIN merchants m ON m.id=c.merchant_id WHERE c.id=?", (cid,))
    return A.Ctx(run_id, cid), c


DX = {"top_code": "DOCUMENT_MISSING", "hypotheses": [], "summary": "x"}
PLAN = {"route": ["IN_APP_UPLOAD"], "rationale": "x"}


def _stub_liaison(monkeypatch, template="DOC_REQUEST", hour=14):
    monkeypatch.setattr(A, "run_liaison", lambda *a, **k: ({"template_id": template, "language": "en", "send_hour": hour, "item": "GST page"}, (0, 0)))


def _open_tasks(cid):
    return D.q("SELECT queue, reason FROM tasks WHERE case_id=? AND state='open'", (cid,))


def test_kill_switch_pauses_instead_of_waiting_on_merchant(monkeypatch):
    ctx, c = _case("c_0020")
    monkeypatch.setattr(P, "killswitch_active", lambda agent, city: True)
    W._outreach(ctx, c, DX, PLAN, {})
    assert D.one("SELECT status FROM cases WHERE id='c_0020'")["status"] == "PAUSED"
    assert not D.q("SELECT 1 FROM inbox WHERE case_id='c_0020'")


def test_unapproved_template_goes_to_a_person(monkeypatch):
    ctx, c = _case("c_0021")
    _stub_liaison(monkeypatch, template="FREE_TEXT_HELLO")
    W._outreach(ctx, c, DX, PLAN, {})
    assert D.one("SELECT status FROM cases WHERE id='c_0021'")["status"] == "ABSTAINED"
    assert any(t["queue"] == "ops_analyst" for t in _open_tasks("c_0021"))
    assert not D.q("SELECT 1 FROM inbox WHERE case_id='c_0021'")


def test_stopped_contact_goes_to_a_person_not_the_merchant(monkeypatch):
    ctx, c = _case("c_0022")
    _stub_liaison(monkeypatch)
    monkeypatch.setattr(P, "contact_allowed", lambda mid, when=None: (False, "CONTACT_STOPPED"))
    W._outreach(ctx, c, DX, PLAN, {})
    assert D.one("SELECT status FROM cases WHERE id='c_0022'")["status"] == "ABSTAINED"
    assert not D.q("SELECT 1 FROM inbox WHERE case_id='c_0022'")


def test_quiet_hours_defer_the_message_to_contact_hours(monkeypatch):
    ctx, c = _case("c_0023")
    _stub_liaison(monkeypatch, hour=22)
    calls = []

    def fake_allowed(mid, when=None):
        calls.append(when)
        return (False, "QUIET_HOURS") if len(calls) == 1 else (True, "OK")
    monkeypatch.setattr(P, "contact_allowed", fake_allowed)
    W._outreach(ctx, c, DX, PLAN, {})
    row = D.one("SELECT ts FROM inbox WHERE case_id='c_0023'")
    import datetime
    assert row and P.QUIET_END <= datetime.datetime.fromtimestamp(row["ts"]).hour < P.QUIET_START
    assert D.one("SELECT status FROM cases WHERE id='c_0023'")["status"] == "WAITING_MERCHANT"


def test_dossier_failure_retries_only_the_dossier_then_hands_to_analyst(monkeypatch):
    ctx, c = _case("c_0024", "EVIDENCE_READY")
    tries = []
    monkeypatch.setattr(A, "run_dossier", lambda ctx, dx: tries.append(1) or (_ for _ in ()).throw(TimeoutError("throttled")))
    monkeypatch.setattr(A, "run_investigator", lambda *a, **k: pytest.fail("investigation must not be redone"))
    monkeypatch.setattr(time, "sleep", lambda s: None)
    W._dossier(ctx, DX, {})
    assert len(tries) == 3
    assert D.one("SELECT status FROM cases WHERE id='c_0024'")["status"] == "ABSTAINED"
    assert any("dossier could not be written" in t["reason"] for t in _open_tasks("c_0024"))


def test_crashed_runs_are_recovered_on_startup():
    D.x("UPDATE cases SET status='INVESTIGATING' WHERE id='c_0025'")
    D.x("INSERT OR REPLACE INTO runs(id,case_id,kind,started,state) VALUES(?,?,?,?,?)", ("run_dead", "c_0025", "investigate", time.time(), "running"))
    assert W.recover_all(lease_s=0) >= 1
    assert D.one("SELECT status FROM cases WHERE id='c_0025'")["status"] == "INTAKE"
    assert D.one("SELECT state FROM runs WHERE id='run_dead'")["state"] == "error"


def _waiting_with_request(cid, rid, ts, expires):
    m = D.one("SELECT merchant_id FROM cases WHERE id=?", (cid,))["merchant_id"]
    D.x("UPDATE cases SET status='WAITING_MERCHANT' WHERE id=?", (cid,))
    D.x("INSERT INTO inbox(case_id,merchant_id,ts,request_id,template_id,language,text,state,expires_at,idempotency_key) VALUES(?,?,?,?,?,?,?,?,?,?)",
        (cid, m, ts, rid, "DOC_REQUEST", "en", "Please upload one document", "delivered", expires, rid + ":k"))


def test_expired_request_gets_no_reminder(monkeypatch):
    import datetime
    from server import saathi as S
    day = datetime.datetime(2026, 11, 20, 11, 0).timestamp()
    _waiting_with_request("c_0026", "REQ-EXP1", day, day + 48 * 3600)     # expires before the 72 h reminder
    monkeypatch.setattr(S, "now", lambda: day + 72 * 3600)
    out = S.tick()
    assert any(f["case"] == "c_0026" and f["result"] == "cancelled" and "expired" in f["why"] for f in out["fired"])
    assert not D.q("SELECT 1 FROM inbox WHERE case_id='c_0026' AND template_id='REMINDER'")


def test_replaced_request_gets_no_reminder(monkeypatch):
    import datetime
    from server import saathi as S
    day = datetime.datetime(2026, 11, 20, 11, 0).timestamp()
    _waiting_with_request("c_0027", "REQ-OLD1", day, day + 9e5)
    S.ensure("c_0027")
    _waiting_with_request("c_0027", "REQ-NEW1", day + 3600, day + 9e5)    # a newer request for another item
    monkeypatch.setattr(S, "now", lambda: day + 72 * 3600)
    out = S.tick()
    assert any(f["case"] == "c_0027" and "replaced" in f["why"] for f in out["fired"])


def test_scheduler_does_not_steal_a_live_run():
    D.x("UPDATE cases SET status='INVESTIGATING', updated_at=? WHERE id='c_0028'", (time.time(),))
    D.x("INSERT OR REPLACE INTO runs(id,case_id,kind,started,state) VALUES(?,?,?,?,?)", ("run_live", "c_0028", "investigate", time.time(), "running"))
    W.recover_all()   # default 20-minute lease
    assert D.one("SELECT state FROM runs WHERE id='run_live'")["state"] == "running"
    assert D.one("SELECT status FROM cases WHERE id='c_0028'")["status"] == "INVESTIGATING"


def test_partial_sold_shop_goes_to_supervisor_not_general_queue():
    r = W.risk_escalation("OWNERSHIP_CHANGE", 0.75, {})
    assert "supervisor" in r
    assert W.risk_escalation("OWNERSHIP_CHANGE", 0.40, {}) == {}


def test_injection_anywhere_raises_a_fraud_task():
    assert "fraud" in W.risk_escalation("MARRIED_NAME_CHANGE", 0.92, {"gstn_search": {"legal_name": "X", "injection_flag": True}})
    assert "fraud" in W.risk_escalation("UNKNOWN", 0.1, {"quarantined_read": {"documents": [{"injection_flag": True}]}})
    assert W.risk_escalation("MARRIED_NAME_CHANGE", 0.92, {"pan_verify": {"name": "A"}}) == {}


def test_possible_different_person_raises_fraud_below_the_gate():
    assert "fraud" in W.risk_escalation("DIFFERENT_PERSON", 0.65, {})


def _pending(cid):
    D.x("UPDATE cases SET status='PENDING_APPROVAL' WHERE id=?", (cid,))
    D.x("INSERT OR REPLACE INTO runs(id,case_id,kind,started,state,result) VALUES(?,?,?,?,?,?)", ("run_ret_" + cid, cid, "investigate", time.time(), "done", "{}"))


def test_returned_file_is_reinvestigated_with_the_reason(monkeypatch):
    started = []
    monkeypatch.setattr(W, "start", lambda cid, disabled=(): started.append(cid) or "run_x")
    _pending("c_0030")
    out = W.decide("c_0030", "RETURNED", "photo not live", "Meera")
    assert started == ["c_0030"] and "re-investigating" in out["next"]
    assert "Approver: photo not live" in D.one("SELECT return_reasons FROM cases WHERE id='c_0030'")["return_reasons"]


def test_third_return_goes_to_an_analyst(monkeypatch):
    monkeypatch.setattr(W, "start", lambda cid, disabled=(): "run_x")
    for i in range(3):
        _pending("c_0031")
        out = W.decide("c_0031", "RETURNED", f"reason {i}", "Meera")
    assert out["next"].startswith("ops analyst") and D.one("SELECT status FROM cases WHERE id='c_0031'")["status"] == "ABSTAINED"


def test_impostor_check_warns_and_alerts_when_no_visit_is_booked():
    out = W.check_visitor("c_0035")
    assert not out["scheduled"] and "Do not hand over" in out["message"]
    assert any(t["queue"] == "fraud" for t in D.q("SELECT queue FROM tasks WHERE case_id='c_0035'"))


def test_inactive_pan_goes_to_approver_once_linked(monkeypatch):
    cid = D.q("SELECT case_id FROM gold WHERE family='F7'")[0]["case_id"]
    D.x("UPDATE cases SET status='WAITING_MERCHANT' WHERE id=?", (cid,))
    D.x("INSERT OR REPLACE INTO runs(id,case_id,kind,started,state,result) VALUES(?,?,?,?,?,?)", ("run_pan_" + cid, cid, "investigate", time.time(), "done", "{}"))
    monkeypatch.setattr(A, "run_dossier", lambda ctx, dx: ("PAN is operative again.", (0, 0)))
    assert not W.reverify_pan(cid)["operative"]          # daily check: still inactive, nothing changes
    assert D.one("SELECT status FROM cases WHERE id=?", (cid,))["status"] == "WAITING_MERCHANT"
    assert W.reverify_pan(cid, linked_now=True)["operative"]
    assert D.one("SELECT status FROM cases WHERE id=?", (cid,))["status"] == "PENDING_APPROVAL"
