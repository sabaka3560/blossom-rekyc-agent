"""Documents for every merchant: genuine copies pass, every demo flaw is caught, and the share flow works for any
shop that has been asked for a document. No network: the dossier model call is stubbed."""
import json, time
import pytest
from server import db as D, docs, workflow as W, agents as A

ALL_CASES = [r["id"] for r in D.q("SELECT id FROM cases ORDER BY id")]


SOLD = {r["case_id"] for r in D.q("SELECT case_id FROM gold WHERE family='F8'")}


@pytest.mark.parametrize("cid", ALL_CASES)
def test_every_genuine_document_passes_for_every_merchant(cid):
    for t in docs.available(cid):
        res = docs.check(cid, docs.fetch(cid, t))
        if cid in SOLD and t == "GST_CERTIFICATE":   # the genuine certificate names the new owner: that is the signal
            assert not res["passed"] and res.get("ownership_change") and not res["identity_mismatch"], (cid, res)
            continue
        assert res["passed"], (cid, t, [c for c in res["checks"] if not c["ok"]])


@pytest.mark.parametrize("doc_type,variant", [(t, v) for t, vs in docs.VARIANTS.items() for v in vs])
def test_every_demo_flaw_is_caught(doc_type, variant):
    cid = "c_DEMO_01"   # has every document type, including the marriage certificate
    res = docs.check(cid, docs.fetch(cid, doc_type, variant))
    assert not res["passed"], (doc_type, variant)


def test_full_aadhaar_number_is_never_kept():
    res = docs.check("c_0001", docs.fetch("c_0001", "AADHAAR_MASKED", "unmasked"))
    assert res["certificate"]["number"].startswith("XXXX XXXX ")


def test_name_change_documents_only_for_merchants_whose_name_changed():
    assert "MARRIAGE_CERTIFICATE" in docs.available("c_DEMO_01")
    assert "MARRIAGE_CERTIFICATE" not in docs.available("c_0001")


def _waiting(cid, monkeypatch):
    D.x("UPDATE cases SET status='WAITING_MERCHANT' WHERE id=?", (cid,))
    rid = "run_doc_" + cid
    D.x("INSERT OR REPLACE INTO runs(id,case_id,kind,started,state,result) VALUES(?,?,?,?,?,?)",
        (rid, cid, "investigate", time.time(), "done", json.dumps({"diagnosis": {"top_code": "X", "hypotheses": [], "summary": ""}})))
    monkeypatch.setattr(A, "run_dossier", lambda ctx, dx: ("Evidence checked by code.", (0, 0)))
    c = D.one("SELECT c.*, m.id mid FROM cases c JOIN merchants m ON m.id=c.merchant_id WHERE c.id=?", (cid,))
    return c, rid


@pytest.mark.parametrize("family", ["F2", "F12", "F13"])
def test_share_flow_works_for_every_merchant_asked_for_a_document(family, monkeypatch):
    for g in D.q("SELECT case_id FROM gold WHERE family=?", (family,)):
        cid = g["case_id"]
        c, rid = _waiting(cid, monkeypatch)
        want = docs.requested(cid)
        assert want, (cid, "no document is requested")
        out = W.share_document(cid, c, rid, want[0])
        assert out["status"] == "PENDING_APPROVAL", (cid, out)


def test_flawed_document_goes_to_a_person_and_fraud_when_identity_differs(monkeypatch):
    cid = D.q("SELECT case_id FROM gold WHERE family='F12'")[0]["case_id"]
    c, rid = _waiting(cid, monkeypatch)
    out = W.share_document(cid, c, rid, "GST_CERTIFICATE", "wrong_gstin")
    assert out["status"] == "ABSTAINED"
    queues = {t["queue"] for t in D.q("SELECT queue FROM tasks WHERE case_id=? AND state='open'", (cid,))}
    assert {"ops_analyst", "fraud"} <= queues


def test_wrong_document_for_the_request_is_refused_without_changing_the_case(monkeypatch):
    cid = D.q("SELECT case_id FROM gold WHERE family='F12'")[1]["case_id"]
    c, rid = _waiting(cid, monkeypatch)
    with pytest.raises(ValueError, match="doesn't answer the request"):
        W.share_document(cid, c, rid, "CANCELLED_CHEQUE")
    assert D.one("SELECT status FROM cases WHERE id=?", (cid,))["status"] == "WAITING_MERCHANT"
