"""Document wallet and document checks for every merchant (simulated DigiLocker built from each merchant's own records).

Every merchant gets the documents a real small shop would hold: PAN, masked Aadhaar, GST certificate with the
proprietor page, an electricity bill, a shop licence, a cancelled cheque, and, where the name changed, a marriage
certificate or gazette notification. Each document type has its own checks in code. Demo variants (a forged or
flawed copy) exist so anyone can try what happens when a document is wrong; they are labelled demo everywhere."""
import datetime, hashlib, json, re
from . import db as D, namematch, certs

TODAY = datetime.date(2026, 11, 29)
DISCOM = {"Pune": "MSEDCL", "Mumbai": "BEST Undertaking", "Lucknow": "UPPCL", "Kanpur": "KESCo", "Hyderabad": "TGSPDCL",
          "Ahmedabad": "Torrent Power", "Chennai": "TANGEDCO", "Jaipur": "JVVNL"}

TYPES = {
    "MARRIAGE_CERTIFICATE": {"title": "Marriage certificate", "proves": "name change after marriage"},
    "GAZETTE_NAME_CHANGE": {"title": "Gazette name-change notification", "proves": "name change"},
    "GST_CERTIFICATE": {"title": "GST registration certificate (with proprietor page)", "proves": "business and proprietor"},
    "ELECTRICITY_BILL": {"title": "Electricity bill", "proves": "current address"},
    "SHOP_LICENCE": {"title": "Shop & establishment licence", "proves": "business address"},
    "AADHAAR_MASKED": {"title": "Aadhaar (masked)", "proves": "identity"},
    "CANCELLED_CHEQUE": {"title": "Cancelled cheque", "proves": "bank account holder"},
}
# which documents can answer which request (the request comes from the case's blocking items or the last message)
FULFILS = {"NAME_CHANGE_PROOF": ["MARRIAGE_CERTIFICATE", "GAZETTE_NAME_CHANGE"], "NAME_MISMATCH": ["MARRIAGE_CERTIFICATE", "GAZETTE_NAME_CHANGE"],
           "GST_PAGE_MISSING": ["GST_CERTIFICATE"], "ADDRESS_PROOF": ["ELECTRICITY_BILL", "SHOP_LICENCE"],
           "ADDRESS_PROOF_CHECK": ["ELECTRICITY_BILL", "SHOP_LICENCE"]}
# demo flaws per type: variant -> what is wrong (labelled "demo" in the apps)
VARIANTS = {
    "MARRIAGE_CERTIFICATE": {"bride": "different bride", "groom": "husband's surname differs", "dob": "wrong birth date", "unsigned": "photo, not issuer-signed", "future": "date in the future"},
    "GAZETTE_NAME_CHANGE": {"name_mismatch": "old name differs from PAN", "unsigned": "photo, not issuer-signed", "future": "date in the future"},
    "GST_CERTIFICATE": {"wrong_gstin": "another shop's GSTIN", "name_mismatch": "different proprietor", "no_page2": "proprietor page missing", "cancelled": "registration cancelled"},
    "ELECTRICITY_BILL": {"old": "bill older than 2 months", "name_mismatch": "someone else's name", "wrong_city": "address in another city", "unsigned": "blurry photo"},
    "SHOP_LICENCE": {"expired": "licence expired", "name_mismatch": "different owner", "wrong_city": "address in another city"},
    "AADHAAR_MASKED": {"unmasked": "full Aadhaar number visible", "dob": "wrong birth date", "name_mismatch": "different person"},
    "CANCELLED_CHEQUE": {"name_mismatch": "different account holder"},
}
IDENTITY_FLAWS = {"bride", "dob", "name_mismatch", "wrong_gstin"}   # a mismatch of who the person is also alerts fraud


def _rec(cid):
    return D.one("""SELECT c.id, c.blocking, m.id mid, m.city, m.owner_name, m.shop_name, m.gstin_token, p.name pan_name, p.dob pan_dob, k.dob ckycr_dob,
                    b.holder_name bank_name, g.legal_name gst_legal, g.trade_name, g.status gst_status
                    FROM cases c JOIN merchants m ON m.id=c.merchant_id JOIN pan_registry p ON p.pan_token=m.pan_token
                    LEFT JOIN ckycr_registry k ON k.pan_token=m.pan_token LEFT JOIN bank_accounts b ON b.merchant_id=m.id
                    LEFT JOIN gstn_registry g ON g.gstin_token=m.gstin_token WHERE c.id=?""", (cid,))


def _h(cid, salt=""):
    return int(hashlib.sha256((cid + salt).encode()).hexdigest(), 16)


def _name_changed(r):
    cur = (r["bank_name"] or r["gst_legal"] or "").upper().split()
    return bool(cur) and r["pan_name"].upper().split()[0] == cur[0] and r["pan_name"].upper().split()[-1] != cur[-1]


def available(cid):
    r = _rec(cid)
    types = ["AADHAAR_MASKED", "GST_CERTIFICATE", "ELECTRICITY_BILL", "SHOP_LICENCE", "CANCELLED_CHEQUE"]
    if _name_changed(r):
        types = ["MARRIAGE_CERTIFICATE", "GAZETTE_NAME_CHANGE"] + types
    return types


def requested(cid):
    """What the merchant has been asked for: from the last request message, else the case's blocking items."""
    r = _rec(cid)
    last = D.one("SELECT template_id FROM inbox WHERE case_id=? AND template_id!='REMINDER' ORDER BY ts DESC LIMIT 1", (cid,))
    keys = []
    if last and last["template_id"] == "NAME_CHANGE_PROOF":
        keys.append("NAME_CHANGE_PROOF")
    keys += [b for b in json.loads(r["blocking"] or "[]") if b in FULFILS]
    want = []
    for k in keys:
        want += [t for t in FULFILS[k] if t not in want]
    return [t for t in want if t in available(cid)]


def wallet(cid):
    want = requested(cid)
    return [{"type": t, **TYPES[t], "fits_request": t in want, "demo_variants": VARIANTS.get(t, {})} for t in available(cid)]


def fetch(cid, doc_type, variant=None):
    """The document as DigiLocker would return it (simulated issuer), optionally in a demo-flawed version."""
    if doc_type == "MARRIAGE_CERTIFICATE":
        return certs.fetch_from_digilocker(cid, tamper=variant)
    r, h = _rec(cid), _h(cid, doc_type)
    cur = r["bank_name"] or r["gst_legal"] or r["owner_name"].upper()
    signed = variant != "unsigned"
    src = "DigiLocker (simulated issuer)" if signed else "photo uploaded in app"
    if doc_type == "GAZETTE_NAME_CHANGE":
        dob = datetime.date.fromisoformat(r["pan_dob"])
        pub = (TODAY + datetime.timedelta(days=20)) if variant == "future" else dob.replace(year=dob.year + 23 + h % 6)
        return {"type": doc_type, "issuer": "Department of Publication, Government of India (simulated)", "issuer_signed": signed, "source": src,
                "notification_no": f"GAZ/{pub.year}/{h % 90000 + 10000}", "old_name": ("REKHA " + r["pan_name"].split()[-1]) if variant == "name_mismatch" else r["pan_name"],
                "new_name": cur, "published_on": pub.isoformat()}
    if doc_type == "GST_CERTIFICATE":
        return {"type": doc_type, "issuer": "GSTN (simulated)", "issuer_signed": signed, "source": src,
                "gstin": ("GST_TOKEN_9999" if variant == "wrong_gstin" else r["gstin_token"]), "legal_name": r["gst_legal"], "trade_name": r["trade_name"],
                "proprietor": ("MOHAN LAL VERMA" if variant == "name_mismatch" else r["gst_legal"]), "has_proprietor_page": variant != "no_page2",
                "status": "Cancelled" if variant == "cancelled" else (r["gst_status"] or "Active"), "city": r["city"]}
    if doc_type == "ELECTRICITY_BILL":
        days = 95 if variant == "old" else 12 + h % 30
        return {"type": doc_type, "issuer": DISCOM.get(r["city"], "State electricity board") + " (simulated)", "issuer_signed": signed, "source": src,
                "consumer_no": f"{h % 10**10:010d}", "name": "PRAKASH MEHTA" if variant == "name_mismatch" else cur,
                "city": "Nagpur" if variant == "wrong_city" else r["city"], "bill_date": (TODAY - datetime.timedelta(days=days)).isoformat()}
    if doc_type == "SHOP_LICENCE":
        valid = (TODAY - datetime.timedelta(days=40)) if variant == "expired" else TODAY.replace(year=TODAY.year + 1 + h % 3)
        return {"type": doc_type, "issuer": f"Municipal Corporation, {r['city']} (simulated)", "issuer_signed": True, "source": "DigiLocker (simulated issuer)",
                "licence_no": f"SE/{r['city'][:3].upper()}/{h % 900000 + 100000}", "business_name": r["trade_name"] or r["shop_name"].upper(),
                "owner": "SURESH YADAV" if variant == "name_mismatch" else cur, "city": "Indore" if variant == "wrong_city" else r["city"], "valid_until": valid.isoformat()}
    if doc_type == "AADHAAR_MASKED":
        dob = datetime.date.fromisoformat(r["pan_dob"])
        return {"type": doc_type, "issuer": "UIDAI (simulated)", "issuer_signed": True, "source": "DigiLocker eAadhaar (simulated)",
                "number": f"{h % 10**12:012d}" if variant == "unmasked" else f"XXXX XXXX {h % 10000:04d}",
                "name": ("ARJUN " + cur.split()[-1]) if variant == "name_mismatch" else cur,
                "dob": dob.replace(year=dob.year + 2).isoformat() if variant == "dob" else r["pan_dob"]}
    if doc_type == "CANCELLED_CHEQUE":
        return {"type": doc_type, "issuer": "Bank (simulated)", "issuer_signed": True, "source": "uploaded in app",
                "account_holder": "VIJAY KUMAR SINGH" if variant == "name_mismatch" else (r["bank_name"] or cur), "ifsc_masked": "XXXX0001234"}
    raise ValueError("unknown document type")


def _same(a, b):
    return namematch.compare((a or "").upper(), (b or "").upper())["pattern"] in ("same_tokens", "initials")


def check(cid, doc):
    """Checks for one document, all code. Returns {passed, checks, identity_mismatch}."""
    t, r = doc["type"], _rec(cid)
    if t == "MARRIAGE_CERTIFICATE":
        res = certs.check(doc, cid)
        res["identity_mismatch"] = any(not c["ok"] and ("Bride" in c["check"] or "birth date" in c["check"]) for c in res["checks"])
        return res
    cur = r["bank_name"] or r["gst_legal"] or r["owner_name"]
    checks = []

    def add(name, ok, detail):
        checks.append({"check": name, "ok": bool(ok), "detail": detail})
    add("Issued and signed by the issuer", doc.get("issuer_signed"), f"{doc.get('issuer')} · {doc.get('source')}")
    ident = False
    if t == "GAZETTE_NAME_CHANGE":
        add("Old name matches the PAN name", _same(doc["old_name"], r["pan_name"]), f"gazette {doc['old_name']} · PAN {r['pan_name']}")
        add("New name matches the bank/GST name", _same(doc["new_name"], cur), f"gazette {doc['new_name']} · bank {cur}")
        add("Publication date is plausible", doc["published_on"] <= TODAY.isoformat(), f"published {doc['published_on']}")
        ident = not _same(doc["old_name"], r["pan_name"])
    elif t == "GST_CERTIFICATE":
        add("GSTIN is this shop's", doc["gstin"] == r["gstin_token"], f"certificate {doc['gstin']} · records {r['gstin_token']}")
        add("Proprietor matches PAN holder", _same(doc["proprietor"], r["pan_name"]) or _same(doc["proprietor"], cur), f"proprietor {doc['proprietor']} · PAN {r['pan_name']}")
        add("Proprietor page included", doc["has_proprietor_page"], "page 2 with proprietor details" if doc["has_proprietor_page"] else "page 2 missing")
        add("Registration is active", doc["status"] == "Active", f"status {doc['status']}")
        prop_ok = _same(doc["proprietor"], r["pan_name"]) or _same(doc["proprietor"], cur)
        # a genuine certificate naming someone else as proprietor means the shop changed hands, not a forgery
        sold = doc["gstin"] == r["gstin_token"] and not prop_ok and _same(doc["proprietor"], r["gst_legal"]) and doc.get("issuer_signed")
        ident = (doc["gstin"] != r["gstin_token"] or not prop_ok) and not sold
        if sold:
            return {"passed": False, "checks": checks, "identity_mismatch": False, "ownership_change": True, "certificate": doc}
    elif t == "ELECTRICITY_BILL":
        age = (TODAY - datetime.date.fromisoformat(doc["bill_date"])).days
        add("Name matches the merchant", _same(doc["name"], cur) or _same(doc["name"], r["pan_name"]), f"bill {doc['name']} · merchant {cur}")
        add("Bill is not older than two months", age <= 62, f"bill date {doc['bill_date']} ({age} days old)")
        add("Address is in the shop's city", doc["city"] == r["city"], f"bill {doc['city']} · shop {r['city']}")
        ident = not (_same(doc["name"], cur) or _same(doc["name"], r["pan_name"]))
    elif t == "SHOP_LICENCE":
        add("Owner matches the merchant", _same(doc["owner"], cur) or _same(doc["owner"], r["pan_name"]), f"licence {doc['owner']} · merchant {cur}")
        add("Licence is valid today", doc["valid_until"] >= TODAY.isoformat(), f"valid until {doc['valid_until']}")
        add("Address is in the shop's city", doc["city"] == r["city"], f"licence {doc['city']} · shop {r['city']}")
        ident = not (_same(doc["owner"], cur) or _same(doc["owner"], r["pan_name"]))
    elif t == "AADHAAR_MASKED":
        masked = bool(re.fullmatch(r"XXXX XXXX \d{4}", doc["number"]))
        add("Aadhaar number is masked (only last 4 digits)", masked, "masked" if masked else "full number visible: not stored, merchant asked to share the masked copy")
        name_ok = _same(doc["name"], r["pan_name"]) or _same(doc["name"], cur)   # handles initials, Devanagari, honorifics
        add("Name matches the PAN holder", name_ok, f"Aadhaar {doc['name']} · PAN {r['pan_name']}")
        add("Birth date matches PAN", doc["dob"] == r["pan_dob"], f"Aadhaar {doc['dob']} · PAN {r['pan_dob']}")
        ident = not name_ok or doc["dob"] != r["pan_dob"]
        if not masked:
            doc["number"] = "XXXX XXXX " + doc["number"][-4:]   # never keep a full Aadhaar number
    elif t == "CANCELLED_CHEQUE":
        add("Account holder matches the penny-drop name", _same(doc["account_holder"], r["bank_name"] or cur), f"cheque {doc['account_holder']} · bank {r['bank_name']}")
        ident = not _same(doc["account_holder"], r["bank_name"] or cur)
    return {"passed": all(c["ok"] for c in checks), "checks": checks, "identity_mismatch": ident, "certificate": doc}
