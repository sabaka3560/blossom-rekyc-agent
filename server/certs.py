"""Marriage-certificate check for married-name cases. The certificate comes from DigiLocker (simulated issuer); every
check is code, so the approver sees exactly which facts link the old name to the new one.

What a marriage certificate establishes: the bride's name before marriage, the groom's name, the date and the registrar.
It links the PAN name (before marriage) to the bank/GST name (after marriage) only if all of these hold."""
import datetime, hashlib, json, re
from . import db as D, namematch

GROOMS = ["ANIL", "RAJESH", "SANJAY", "VIKAS", "AMIT", "SURESH", "PRASHANT", "MAHESH", "NITIN", "SACHIN"]
TODAY = datetime.date(2026, 11, 29)


def _records(cid):
    return D.one("""SELECT c.id, m.city, m.owner_name, p.name pan_name, p.dob pan_dob, k.dob ckycr_dob, b.holder_name bank_name, g.legal_name gst_name
                    FROM cases c JOIN merchants m ON m.id=c.merchant_id JOIN pan_registry p ON p.pan_token=m.pan_token
                    LEFT JOIN ckycr_registry k ON k.pan_token=m.pan_token LEFT JOIN bank_accounts b ON b.merchant_id=m.id
                    LEFT JOIN gstn_registry g ON g.gstin_token=m.gstin_token WHERE c.id=?""", (cid,))


def fetch_from_digilocker(cid, tamper=None):
    """Simulated DigiLocker pull of the merchant's marriage certificate (issuer-signed). Deterministic per case.
    `tamper` exists only for tests and the red team: 'bride', 'groom', 'dob', 'unsigned', 'future'."""
    r = _records(cid)
    h = int(hashlib.sha256(cid.encode()).hexdigest(), 16)
    dob = datetime.date.fromisoformat(r["pan_dob"])
    married_on = dob.replace(year=dob.year + 22 + h % 8)
    new_surname = (r["bank_name"] or r["gst_name"] or r["owner_name"]).split()[-1].upper()
    cert = {"type": "MARRIAGE_CERTIFICATE", "issuer": f"Registrar of Marriages, {r['city']} (simulated)", "issuer_signed": True,
            "registration_no": f"MR/{r['city'][:3].upper()}/{married_on.year}/{h % 90000 + 10000}",
            "bride_name": r["pan_name"], "bride_dob": r["pan_dob"], "groom_name": f"{GROOMS[h % len(GROOMS)]} {new_surname}",
            "date_of_marriage": married_on.isoformat(), "source": "DigiLocker (simulated issuer)"}
    if tamper == "bride":
        cert["bride_name"] = "MEENA " + r["pan_name"].split()[-1]
    elif tamper == "groom":
        cert["groom_name"] = f"{GROOMS[h % len(GROOMS)]} SHARMA"
    elif tamper == "dob":
        cert["bride_dob"] = dob.replace(year=dob.year + 3).isoformat()
    elif tamper == "unsigned":
        cert["issuer_signed"], cert["source"] = False, "photo uploaded in app"
    elif tamper == "future":
        cert["date_of_marriage"] = (TODAY + datetime.timedelta(days=30)).isoformat()
    return cert


def _norm(n):
    return re.sub(r"\s+", " ", (n or "").upper().replace(".", " ")).strip()


def check(cert, cid):
    """Six checks, all code. Returns {passed, checks:[{check, ok, detail}]}."""
    r = _records(cid)
    new_name = r["bank_name"] or r["gst_name"] or ""
    bride, groom, new = _norm(cert["bride_name"]), _norm(cert["groom_name"]), _norm(new_name)
    checks = []

    def add(name, ok, detail):
        checks.append({"check": name, "ok": bool(ok), "detail": detail})

    add("Issued by a marriage registrar", cert.get("issuer_signed") and "Registrar" in cert.get("issuer", ""),
        f"{cert.get('issuer')} · {'issuer-signed via DigiLocker' if cert.get('issuer_signed') else 'not signed: a photo, needs a person to check'}")
    m_old = namematch.compare(bride, _norm(r["pan_name"]))["pattern"]
    add("Bride's name matches the PAN name (name before marriage)", m_old in ("same_tokens", "initials"), f"certificate {bride} · PAN {_norm(r['pan_name'])}")
    add("Same given name as today's bank name", bride.split()[0] == new.split()[0] if bride and new else False, f"{bride.split()[0] if bride else '-'} · {new.split()[0] if new else '-'}")
    add("New surname comes from the husband", groom.split()[-1] == new.split()[-1] if groom and new else False, f"husband {groom} · bank/GST {new}")
    add("Bride's birth date matches PAN and CKYCR", cert.get("bride_dob") == r["pan_dob"] and (not r["ckycr_dob"] or r["ckycr_dob"] == r["pan_dob"]),
        f"certificate {cert.get('bride_dob')} · PAN {r['pan_dob']} · CKYCR {r['ckycr_dob'] or '-'}")
    try:
        dom, dob = datetime.date.fromisoformat(cert["date_of_marriage"]), datetime.date.fromisoformat(r["pan_dob"])
        age = (dom - dob).days / 365.25
        add("Marriage date is plausible", 18 <= age and dom <= TODAY, f"married {dom.isoformat()} at age {age:.0f}" + ("" if dom <= TODAY else " (date is in the future)"))
    except Exception:
        add("Marriage date is plausible", False, "date missing or unreadable")
    return {"passed": all(c["ok"] for c in checks), "checks": checks, "certificate": cert}
