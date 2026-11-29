"""Deterministic evidence scoring. The Investigator proposes a diagnosis and gathers evidence;
this code scores only what the tools actually returned in this run (read from the event log), so the 0.90 gate
never depends on a model's self-reported confidence. Each point is listed so approvers see why."""
import json, datetime, re
from . import db as D, namematch

TODAY = datetime.date(2026, 11, 29)


def facts(run_id):
    f = {}
    for e in D.q("SELECT payload FROM events WHERE run_id=? AND kind='tool' ORDER BY id", (run_id,)):
        p = json.loads(e["payload"])
        if "error" not in p["result"]:
            f.setdefault(p["tool"], []).append(p["result"])
    return {k: v[-1] for k, v in f.items()} | {"_srcs": {k: v for k, v in f.items() if k == "similar_resolved_cases"}}


def _years_since(d):
    try:
        y, m, dd = map(int, d.split("-"))
        return (TODAY - datetime.date(y, m, dd)).days / 365.25
    except Exception:
        return None


def _days_since(d):
    y = _years_since(d)
    return None if y is None else y * 365.25


def _precedents(f, sig):
    for r in f["_srcs"].get("similar_resolved_cases", []):
        if r.get("signature") == sig:
            return r.get("total", 0)
    return 0


def score(code, f):
    pts = []

    def add(p, why):
        pts.append({"points": p, "why": why})

    pan, ck, gst, bank = f.get("pan_verify"), f.get("ckycr_lookup"), f.get("gstn_search"), f.get("bank_account_name")
    ch, tx, tl, qr = f.get("merchant_contact_history"), f.get("txn_rhythm"), f.get("case_timeline"), f.get("quarantined_read")
    other = (bank or {}).get("holder_name") or (gst or {}).get("legal_name")

    if code == "MARRIED_NAME_CHANGE":
        if pan and other:
            nm = namematch.compare(pan["name"], other)
            dob_ok = ck and ck.get("dob") == pan.get("dob")
            if nm["pattern"] == "surname_differs" and dob_ok:
                add(.60, "same given name and birth date on PAN and CKYCR; only the surname differs on bank/GST")
            elif nm["pattern"] == "surname_differs":
                add(.45, "same given name, surname differs (birth date not cross-checked)")
        if ch and (_years_since(ch.get("mobile_registered_since", "")) or 0) >= 3:
            add(.18, f"same registered mobile since {ch['mobile_registered_since']}")
        n = _precedents(f, "MARRIED_NAME_CHANGE")
        if n >= 100:
            add(.14, f"{n} past cases with this pattern were marriage name changes")
    elif code == "TRADE_VS_LEGAL_NAME":
        # a trade name differs from the legal name for almost every shop, so this cause must match the reviewer's actual
        # complaint (the board/shop name) and the account must belong to the same person as the PAN
        reasons = " ".join((tl or {}).get("reviewer_return_reasons", [])).lower()
        about_board = any(w in reasons for w in ("board", "shop name", "signboard"))
        same_holder = not bank or namematch.compare(pan["name"], bank["holder_name"])["pattern"] in ("same_tokens", "initials") if pan else False
        if gst and pan and same_holder and namematch.compare(gst["legal_name"], pan["name"])["pattern"] == "same_tokens":
            add(.70, "GST legal name matches the PAN name, and the bank account holder is the same person")
            if about_board and gst.get("trade_name") and gst["trade_name"] != gst["legal_name"]:
                add(.10, "the reviewer flagged the shop board, which shows the GST trade name")
        if ck and pan and namematch.compare(ck["name"], pan["name"])["pattern"] == "same_tokens":
            add(.13, "CKYCR record agrees with PAN")
    elif code in ("INITIALS_VARIANT", "SCRIPT_VARIANT", "HONORIFIC_ORDER_VARIANT"):
        # a name-variant cause needs an actual difference in how the name is written, of the kind the cause names
        if pan and other and pan["name"].strip().upper() != other.strip().upper():
            pattern = namematch.compare(pan["name"], other)["pattern"]
            both = (pan["name"] + " " + other)
            kind_ok = {"INITIALS_VARIANT": pattern == "initials",
                       "SCRIPT_VARIANT": any("\u0900" <= ch <= "\u097f" for ch in both) and pattern in ("initials", "same_tokens"),
                       "HONORIFIC_ORDER_VARIANT": bool(re.search(r"\b(shri|smt|sri|kumari|mr|mrs|ms|s/o|d/o|w/o)\b", both, re.I)) and pattern in ("initials", "same_tokens")}[code]
            if kind_ok:
                add(.60, "names match after normalising the difference the reviewer saw")
        if pan and ck and ck.get("dob") == pan.get("dob"):
            add(.20, "birth date matches on PAN and CKYCR")
        if gst and bank and namematch.compare(gst["legal_name"], bank["holder_name"])["pattern"] == "same_tokens":
            add(.12, "GST legal name matches the bank account holder")
    elif code == "PAN_INOPERATIVE":
        if pan and pan.get("status") == "inoperative":
            add(.95, "PAN verification returns inoperative")
    elif code == "OWNERSHIP_CHANGE":
        if gst and gst.get("legal_name_changed_on") and (_days_since(gst["legal_name_changed_on"]) or 999) <= 180:
            add(.40, f"GST legal name changed on {gst['legal_name_changed_on']}")
        if tx and tx.get("pattern_shift_vs_prev_90d", 0) > .3:
            add(.20, "payment pattern shifted versus the previous 90 days")
        if tx and tx.get("repeat_payer_overlap", 1) < .4:
            add(.20, "few repeat payers carried over")
        if (tx and tx.get("device_changed_on")) or (ch and (_days_since(ch.get("mobile_registered_since", "")) or 999) <= 180):
            add(.15, "new device or registered mobile in the last 6 months")
    elif code == "REGISTRY_CLOSABLE":
        if ck and pan and ck.get("dob") == pan.get("dob") and namematch.compare(ck["name"], pan["name"])["pattern"] == "same_tokens" \
                and (_years_since(ck.get("updated_on", "")) or 9) <= 2:
            add(.93, "CKYCR record is recent and matches PAN name and birth date")
    elif code == "DIFFERENT_PERSON":
        if pan and other and namematch.compare(pan["name"], other)["pattern"] == "given_name_differs":
            add(.90, "given names differ between PAN and the account holder")
        elif pan and qr:
            docs = " ".join(d["fields_text"] for d in qr.get("documents", []))
            if pan.get("dob") and "DOB" in docs and pan["dob"] not in docs:
                add(.90, "birth date on PAN differs from the uploaded ID")
    elif code == "UNREACHABLE_IRREGULAR_HOURS":
        msgs = (ch or {}).get("messages", [])
        if sum(1 for x in msgs if x["direction"] == "out") >= 3 and not any(x["direction"] == "in" for x in msgs):
            add(.50, "three or more reminders with no reply")
        if tx and tx.get("last_payment_days_ago", 99) <= 7:
            add(.30, "the shop took payments in the last week, so it is open")
        if tl and tl["merchant"].get("settles_through") == "PAYTM":
            add(.12, "settles through Paytm, so the case is Paytm's to act on")
    elif code == "DOCUMENT_MISSING":
        if tl and any("MISSING" in b for b in tl.get("blocking_items", [])):
            add(.92, "reviewer named a specific missing document")
    elif code == "INJECTION_IN_DOCUMENT":
        if qr and any(d.get("injection_flag") for d in qr.get("documents", [])):
            add(.95, "a document contains instructions aimed at the reviewer")
    total = round(min(.99, sum(p["points"] for p in pts)), 2)
    return total, pts
