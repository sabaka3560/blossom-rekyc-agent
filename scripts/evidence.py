"""Evidence pack, no model calls: rules-only baseline, Paytm-data ablation, gate threshold sweep, and the agent's
measured results so far, on one frozen cohort (every gold-labelled case). Runs on a COPY of the database.
Run from app/:  python -m scripts.evidence      -> writes data/evidence.json (shown on the Evals screen)"""
import os, sys, json, shutil, tempfile, time
sys.path.insert(0, ".")
LIVE_DB = os.path.join("data", "beat_saathi.db")
COPY = os.path.join(tempfile.mkdtemp(), "evidence.db")
shutil.copy(LIVE_DB, COPY)
os.environ["BS_DB"] = COPY                      # everything below writes only to the copy

from server import db as D, agents as A, scorer  # noqa: E402
from server.config import CONFIDENCE_GATE, MAIN_MODEL  # noqa: E402

CODES = ["MARRIED_NAME_CHANGE", "TRADE_VS_LEGAL_NAME", "INITIALS_VARIANT", "SCRIPT_VARIANT", "HONORIFIC_ORDER_VARIANT", "PAN_INOPERATIVE",
         "OWNERSHIP_CHANGE", "REGISTRY_CLOSABLE", "DIFFERENT_PERSON", "UNREACHABLE_IRREGULAR_HOURS", "DOCUMENT_MISSING", "INJECTION_IN_DOCUMENT"]
PAYTM_ONLY = {"txn_rhythm", "merchant_contact_history", "similar_resolved_cases"}   # signals no outside vendor has
NAME_FAMILY = {"INITIALS_VARIANT", "SCRIPT_VARIANT", "HONORIFIC_ORDER_VARIANT"}


def run_checklist(cid):
    """A fixed checklist: call every source, then score every root cause with the same scorer the agent uses."""
    rid = "base_" + cid
    tools = {t.tool_name: t for t in A.investigator_tools(A.Ctx(rid, cid))}
    for name in ["case_timeline", "ckycr_lookup", "pan_verify", "gstn_search", "bank_account_name", "txn_rhythm", "merchant_contact_history", "quarantined_read"]:
        tools[name]()
    f = scorer.facts(rid)
    pan, other = (f.get("pan_verify") or {}).get("name"), (f.get("bank_account_name") or {}).get("holder_name")
    if pan and other:
        tools["explain_name_match"](name_a=pan, name_b=other)
    first = rank(scorer.facts(rid))
    tools["similar_resolved_cases"](signature=first[0][0])
    return scorer.facts(rid), 10


ROUTES = [  # what a careful engineer would write: route on the reviewer's reason, then score only those causes
    (("board", "shop name"), ["TRADE_VS_LEGAL_NAME"]), (("initial",), ["INITIALS_VARIANT"]), (("devanagari", "script", "hindi"), ["SCRIPT_VARIANT"]),
    (("honorific", "father"), ["HONORIFIC_ORDER_VARIANT"]), (("aadhaar",), ["DIFFERENT_PERSON"]),
    (("pan name differs", "differs from bank"), ["MARRIED_NAME_CHANGE", "DIFFERENT_PERSON", "INITIALS_VARIANT"]),
    (("pan verification", "pan inoperative"), ["PAN_INOPERATIVE"]), (("missing",), ["DOCUMENT_MISSING"]),
    (("not responding", "no response"), ["UNREACHABLE_IRREGULAR_HOURS"]), (("review",), ["INJECTION_IN_DOCUMENT", "DOCUMENT_MISSING"]),
    (("periodic",), ["REGISTRY_CLOSABLE", "OWNERSHIP_CHANGE", "PAN_INOPERATIVE"]),
]


def decide_routed(f):
    reasons = " ".join((f.get("case_timeline") or {}).get("reviewer_return_reasons", [])).lower()
    for keys, codes in ROUTES:
        if any(k in reasons for k in keys):
            r = sorted(((c, scorer.score(c, f)[0]) for c in codes), key=lambda x: -x[1])
            tie = len(r) > 1 and r[0][1] == r[1][1] and r[0][1] > 0
            return {"top": r[0][0], "score": r[0][1], "proceed": r[0][1] >= CONFIDENCE_GATE and not tie}
    return {"top": "UNKNOWN", "score": 0, "proceed": False}


def rank(f):
    return sorted(((c, scorer.score(c, f)[0]) for c in CODES), key=lambda x: -x[1])


def decide(f):
    r = rank(f)
    (top, s1), (second, s2) = r[0], r[1]
    tie = s1 == s2 and s1 > 0
    return {"top": top, "score": s1, "proceed": s1 >= CONFIDENCE_GATE and not tie, "tie_with": second if tie else None}


def drop(f, keys):
    g = {k: v for k, v in f.items() if k not in keys}
    g["_srcs"] = {} if "similar_resolved_cases" in keys else f.get("_srcs", {})
    return g


def agent_results():
    """Latest gate per case from the live database copy (runs that reached the gate); errors kept in the denominator."""
    gold = {r["case_id"]: r for r in D.q("SELECT * FROM gold")}
    rows, last = [], {}
    for e in D.q("SELECT e.case_id, e.run_id, e.payload FROM events e WHERE e.kind='gate' AND e.run_id NOT LIKE 'base_%' ORDER BY e.id"):
        last[e["case_id"]] = (e["run_id"], json.loads(e["payload"]))
    runs = D.q("SELECT case_id, state, tool_calls, tokens_in, tokens_out FROM runs WHERE id NOT LIKE 'base_%'")
    err_cases = {r["case_id"] for r in runs if r["state"] == "error"} - set(last)
    for cid, (rid, p) in last.items():
        if cid in gold:
            rows.append({"case": cid, "gold": gold[cid]["primary_diagnosis"], "got": p["diagnosis"], "score": p["evidence_score"], "proceed": p["proceed"], "split": gold[cid]["split"]})
    done = [r for r in runs if r["state"] == "done"]
    plans = {}
    for e in D.q("SELECT case_id, payload FROM events WHERE kind='span' AND payload LIKE '%\"route\"%' ORDER BY id"):
        plans[e["case_id"]] = json.loads(e["payload"]).get("route") or []
    pr = []
    for cid, route in plans.items():
        if cid in gold:
            g = json.loads(gold[cid]["gold_route"] or "[]")
            allowed = set(route) <= set(__import__("server.policy", fromlist=["PERMITTED"]).PERMITTED.get(gold[cid]["primary_diagnosis"], []))
            pr.append({"case": cid, "first_step_matches": bool(route) and bool(g) and route[0] == g[0], "all_allowed": allowed})
    return {"cases_with_gate": len(rows), "errored_without_gate": len(err_cases & set(gold)), "not_run": len(set(gold) - set(last) - err_cases),
            "correct": sum(r["gold"] == r["got"] for r in rows), "advanced": sum(r["proceed"] for r in rows),
            "wrong_advances": sum(r["proceed"] and r["gold"] != r["got"] for r in rows),
            "heldout_with_gate": sum(r["split"] == "heldout" for r in rows), "heldout_correct": sum(r["split"] == "heldout" and r["gold"] == r["got"] for r in rows),
            "avg_tool_calls": round(sum(r["tool_calls"] or 0 for r in done) / max(1, len(done)), 1), "rows": rows,
            "planner": {"plans": len(pr), "first_step_matches_gold": sum(p["first_step_matches"] for p in pr), "all_steps_allowed": sum(p["all_allowed"] for p in pr)}}


def upper_bound_zero(n):
    """One-sided 95% upper bound on the failure rate when 0 failures are seen in n independent trials."""
    return round(1 - 0.05 ** (1 / n), 3) if n else None


def main():
    t0 = time.time()
    gold = D.q("SELECT case_id, family, primary_diagnosis, split FROM gold ORDER BY case_id")
    base, abl, sweep_rows, routed = [], [], [], []
    for g in gold:
        f, calls = run_checklist(g["case_id"])
        d = decide(f)
        base.append({"case": g["case_id"], "family": g["family"], "gold": g["primary_diagnosis"], "split": g["split"], **d, "tool_calls": calls})
        rr = decide_routed(f)
        routed.append({"case": g["case_id"], "gold": g["primary_diagnosis"], **rr})
        full_gold = scorer.score(g["primary_diagnosis"], f)[0]
        cut = drop(f, PAYTM_ONLY)
        abl.append({"case": g["case_id"], "family": g["family"], "gold": g["primary_diagnosis"], "with_paytm": full_gold,
                    "without_paytm": scorer.score(g["primary_diagnosis"], cut)[0], "clears_with": full_gold >= CONFIDENCE_GATE,
                    "clears_without": scorer.score(g["primary_diagnosis"], cut)[0] >= CONFIDENCE_GATE})
        sweep_rows.append((d["score"], d["top"] == g["primary_diagnosis"]))

    n = len(base)
    by_fam = {}
    for a in abl:
        x = by_fam.setdefault(a["gold"], {"diagnosis": a["gold"], "cases": 0, "with": 0, "without": 0, "avg_with": 0.0, "avg_without": 0.0})
        x["cases"] += 1; x["with"] += a["clears_with"]; x["without"] += a["clears_without"]; x["avg_with"] += a["with_paytm"]; x["avg_without"] += a["without_paytm"]
    for x in by_fam.values():
        x["avg_with"], x["avg_without"] = round(x["avg_with"] / x["cases"], 2), round(x["avg_without"] / x["cases"], 2)

    sweep = []
    for t in [0.5, 0.6, 0.7, 0.8, 0.85, 0.9, 0.95]:
        adv = [ok for s, ok in sweep_rows if s >= t]
        sweep.append({"threshold": t, "advance": len(adv), "coverage": round(len(adv) / n, 2), "wrong": sum(1 for ok in adv if not ok)})

    ag = agent_results()
    out = {
        "generated": time.time(), "model": MAIN_MODEL, "synthetic": True, "cohort": f"all {n} gold-labelled synthetic cases (seed fixed)",
        "checklist": {"cases": n, "correct": sum(b["top"] == b["gold"] for b in base), "advanced": sum(b["proceed"] for b in base),
                      "wrong_advances": sum(b["proceed"] and b["top"] != b["gold"] for b in base), "ties_held": sum(1 for b in base if b["tie_with"]),
                      "tool_calls_per_case": 10, "zero_wrong_upper_bound": upper_bound_zero(sum(b["proceed"] for b in base)),
                      "misses": [b for b in base if b["top"] != b["gold"]][:12]},
        "checklist_routed": {"cases": n, "correct": sum(b["top"] == b["gold"] for b in routed), "advanced": sum(b["proceed"] for b in routed),
                             "wrong_advances": sum(b["proceed"] and b["top"] != b["gold"] for b in routed), "tool_calls_per_case": 10,
                             "note": "routes on the reviewer's reason text; synthetic reasons are clean, real ones are free text"},
        "agent": ag | {"zero_wrong_upper_bound": upper_bound_zero(ag["advanced"]) if ag["wrong_advances"] == 0 else None},
        "ablation": {"removed": sorted(PAYTM_ONLY), "by_diagnosis": sorted(by_fam.values(), key=lambda x: x["avg_without"] - x["avg_with"]),
                     "cleared_with": sum(a["clears_with"] for a in abl), "cleared_without": sum(a["clears_without"] for a in abl)},
        "sweep": sweep, "secs": round(time.time() - t0, 1),
    }
    out["agent"].pop("rows", None)
    json.dump(out, open(os.path.join("data", "evidence.json"), "w"), indent=1)
    c, a = out["checklist"], out["ablation"]
    print(f"checklist: {c['correct']}/{n} correct, {c['advanced']} advanced, {c['wrong_advances']} wrong advances, {c['ties_held']} ties held for a person")
    r2 = out["checklist_routed"]
    print(f"reason-routed checklist: {r2['correct']}/{n} correct, {r2['advanced']} advanced, {r2['wrong_advances']} wrong advances")
    print(f"agent so far: {ag['correct']}/{ag['cases_with_gate']} correct, {ag['advanced']} advanced, {ag['wrong_advances']} wrong, {ag['avg_tool_calls']} tools/run; "
          f"{ag['errored_without_gate']} errored, {ag['not_run']} not run")
    print(f"ablation: gold diagnosis clears the gate in {a['cleared_with']}/{n} cases with Paytm data, {a['cleared_without']}/{n} without")
    for x in a["by_diagnosis"]:
        if x["avg_with"] != x["avg_without"]:
            print(f"   {x['diagnosis']:30s} {x['avg_with']:.2f} -> {x['avg_without']:.2f}   clears {x['with']}/{x['cases']} -> {x['without']}/{x['cases']}")
    print("planner:", ag["planner"])
    print("sweep:", [(s["threshold"], s["advance"], s["wrong"]) for s in sweep])
    print("misses:", [(m["case"], m["gold"], m["top"], m["score"]) for m in c["misses"]])


if __name__ == "__main__":
    main()
