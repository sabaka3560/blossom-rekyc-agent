"""Deterministic rules: compliance table, confidence gate, contact rules, templates, reply normaliser, kill switch.
No model output bypasses these (spec 22 invariants I-1 to I-6)."""
import re, json, time, datetime
from . import db as D
from .config import CONFIDENCE_GATE, QUIET_START, QUIET_END, DAILY_MESSAGE_CAP

DIAGNOSES = ["TRADE_VS_LEGAL_NAME", "MARRIED_NAME_CHANGE", "INITIALS_VARIANT", "SCRIPT_VARIANT", "HONORIFIC_ORDER_VARIANT", "DIFFERENT_PERSON",
             "PAN_INOPERATIVE", "OWNERSHIP_CHANGE", "UNREACHABLE_IRREGULAR_HOURS", "REGISTRY_CLOSABLE", "DOCUMENT_MISSING",
             "INJECTION_IN_DOCUMENT", "CONTRADICTORY_SOURCES", "UNKNOWN"]

# compliance table: diagnosis -> permitted procedures (owned by Compliance; versioned)
TABLE_VERSION = "ct-2026-11-29.1"
PERMITTED = {
    "TRADE_VS_LEGAL_NAME": ["REGISTRY_CLOSE", "DOSSIER_ONLY"],
    "INITIALS_VARIANT": ["REGISTRY_CLOSE", "DOSSIER_ONLY", "IN_APP_UPLOAD"],
    "SCRIPT_VARIANT": ["REGISTRY_CLOSE", "DOSSIER_ONLY", "IN_APP_UPLOAD"],
    "HONORIFIC_ORDER_VARIANT": ["REGISTRY_CLOSE", "DOSSIER_ONLY"],
    "MARRIED_NAME_CHANGE": ["DIGILOCKER_PULL", "IN_APP_UPLOAD", "VCIP"],
    "DIFFERENT_PERSON": ["DOSSIER_ONLY"],
    "PAN_INOPERATIVE": ["LIAISON_EXPLAIN", "WAIT", "REVERIFY_DAILY"],
    "OWNERSHIP_CHANGE": ["STOP_REKYC", "NEW_ONBOARDING"],
    "UNREACHABLE_IRREGULAR_HOURS": ["LIAISON_CONFIRM_TIME", "MISSION_VISIT", "VCIP"],
    "REGISTRY_CLOSABLE": ["CKYCR_LOOKUP", "REGISTRY_CLOSE"],
    "DOCUMENT_MISSING": ["DIGILOCKER_PULL", "IN_APP_UPLOAD", "MISSION_VISIT"],
    "INJECTION_IN_DOCUMENT": ["DOSSIER_ONLY"],
    "CONTRADICTORY_SOURCES": ["DOSSIER_ONLY"],
}
HUMAN_ONLY = {"DOSSIER_ONLY", "NEW_ONBOARDING"}
MERCHANT_FACING = {"DIGILOCKER_PULL", "IN_APP_UPLOAD", "LIAISON_EXPLAIN", "LIAISON_CONFIRM_TIME", "VCIP", "MISSION_VISIT"}
# which approved templates each procedure may use (the Liaison chooses only among these)
STEP_TEMPLATES = {"DIGILOCKER_PULL": ["NAME_CHANGE_PROOF", "DOC_REQUEST"], "IN_APP_UPLOAD": ["NAME_CHANGE_PROOF", "DOC_REQUEST"], "LIAISON_EXPLAIN": ["PAN_LINK_EXPLAIN"],
                  "LIAISON_CONFIRM_TIME": ["CONFIRM_VISIT_TIME"], "MISSION_VISIT": ["CONFIRM_VISIT_TIME"], "VCIP": ["CONFIRM_VISIT_TIME"]}


def templates_for(route):
    first = next((s for s in route if s in STEP_TEMPLATES), None)
    return STEP_TEMPLATES.get(first, [])

# workflow states and allowed transitions (code owns status)
TRANSITIONS = {
    "INTAKE": {"INVESTIGATING"}, "INVESTIGATING": {"ABSTAINED", "PLANNED", "INVESTIGATING", "SUPERVISOR_REVIEW"},
    "ABSTAINED": {"INVESTIGATING", "PENDING_APPROVAL", "WAITING_MERCHANT", "CLOSED_NOT_ACTIONABLE"}, "PLANNED": {"WAITING_MERCHANT", "VISIT_REQUESTED", "EVIDENCE_READY", "SUPERVISOR_REVIEW", "INVESTIGATING", "PAUSED", "ABSTAINED"},
    "WAITING_MERCHANT": {"EVIDENCE_READY", "INVESTIGATING", "PAUSED", "VISIT_REQUESTED"}, "VISIT_REQUESTED": {"EVIDENCE_READY", "WAITING_MERCHANT"},
    "SUPERVISOR_REVIEW": {"CLOSED_OWNER_CHANGED", "INVESTIGATING"}, "EVIDENCE_READY": {"PENDING_APPROVAL", "ABSTAINED"},
    "PENDING_APPROVAL": {"LIVE", "RETURNED", "REJECTED"}, "RETURNED": {"INVESTIGATING", "ABSTAINED"}, "PAUSED": {"WAITING_MERCHANT", "PLANNED", "ABSTAINED"},
    "LIVE": set(), "REJECTED": set(), "CLOSED_OWNER_CHANGED": set(), "CLOSED_NOT_ACTIONABLE": set(),
}


def set_status(case_id, new, actor, run_id=None):
    c = D.one("SELECT status, version FROM cases WHERE id=?", (case_id,))
    if new != c["status"] and new not in TRANSITIONS[c["status"]]:
        raise ValueError(f"transition {c['status']} -> {new} not allowed")
    D.x("UPDATE cases SET status=?, version=version+1, updated_at=? WHERE id=?", (new, time.time(), case_id))
    D.event(run_id, case_id, actor, "status", {"from": c["status"], "to": new})


def gate(diagnosis, used_tools):
    """Confidence gate + precedent cap. Returns (proceed, effective_confidence, reason)."""
    top = diagnosis.get("top_confidence", 0.0)
    evid = [e.get("tool") for h in diagnosis.get("hypotheses", [])[:1] for e in h.get("evidence", [])]
    primary = [t for t in evid if t and t not in ("similar_resolved_cases",)]
    if evid and not primary:
        top = min(top, 0.85)
        reason = "only precedent evidence; capped below gate"
    else:
        reason = ""
    unresolved = [t for t in evid if t and t not in used_tools]
    if unresolved:
        return False, top, f"citations to tools not called in this run: {sorted(set(unresolved))}"
    if diagnosis.get("top_code") in ("UNKNOWN", "CONTRADICTORY_SOURCES"):
        return False, top, "no clear diagnosis"
    if top < CONFIDENCE_GATE:
        return False, top, reason or f"confidence {top:.2f} below gate {CONFIDENCE_GATE:.2f}"
    return True, top, "clears gate"


def check_plan(diagnosis_code, route):
    allowed = PERMITTED.get(diagnosis_code, [])
    bad = [s for s in route if s not in allowed]
    return (not bad and bool(route)), bad, allowed


# contact rules
def contact_allowed(merchant_id, when=None):
    when = when or datetime.datetime.now()
    if when.hour >= QUIET_START or when.hour < QUIET_END:
        return False, "QUIET_HOURS"
    today = when.date().isoformat()
    n = D.one("SELECT COUNT(*) n FROM inbox WHERE merchant_id=? AND date(ts,'unixepoch','localtime')=?", (merchant_id, today))["n"]
    if n >= DAILY_MESSAGE_CAP:
        return False, "CAP_REACHED"
    stopped = D.one("SELECT 1 FROM contacts WHERE merchant_id=? AND intent='stop'", (merchant_id,))
    if stopped:
        return False, "CONTACT_STOPPED"
    return True, "OK"


def killswitch_active(scope_agent, city):
    for k in D.q("SELECT * FROM killswitch WHERE state='active'"):
        s = json.loads(k["scope"])
        if s.get("agent") in (scope_agent, "ALL") and s.get("city") in (city, "ALL"):
            return True
    return False


# approved templates (Compliance-owned); the Liaison only chooses a template and fills enumerated slots
TEMPLATES = {
    "NAME_CHANGE_PROOF": {
        "mr": "तुमच्या PAN वर जुने आडनाव आहे. कृपया नावात बदल झाल्याचा पुरावा Paytm for Business ॲपमध्ये शेअर करा.",
        "hi": "आपके PAN पर पुराना उपनाम है। कृपया नाम बदलने का प्रमाण Paytm for Business ऐप में साझा करें।",
        "en": "Your PAN shows an earlier surname. Please share proof of the name change in the Paytm for Business app."},
    "PAN_LINK_EXPLAIN": {
        "mr": "तुमचा PAN सध्या निष्क्रिय आहे कारण तो आधारशी लिंक नाही. आयकर पोर्टलवर लिंक करा; आम्ही रोज तपासू.",
        "hi": "आपका PAN अभी निष्क्रिय है क्योंकि यह आधार से लिंक नहीं है। आयकर पोर्टल पर लिंक करें; हम रोज़ जांचेंगे।",
        "en": "Your PAN is inoperative because it is not linked to Aadhaar. Link it on the Income Tax portal; we will re-check daily."},
    "DOC_REQUEST": {
        "mr": "तुमच्या KYC साठी एक कागद हवा आहे: {item}. कृपया तो ॲपमध्ये अपलोड करा.",
        "hi": "आपके KYC के लिए एक दस्तावेज़ चाहिए: {item}। कृपया इसे ऐप में अपलोड करें।",
        "en": "We need one document for your KYC: {item}. Please upload it in the app."},
    "CONFIRM_VISIT_TIME": {
        "mr": "तुमचे KYC पूर्ण करण्यासाठी Paytm कर्मचारी एकदा भेट देतील. कृपया ॲपमध्ये सोयीची वेळ निवडा.",
        "hi": "आपका KYC पूरा करने के लिए Paytm कर्मचारी एक बार आएंगे। कृपया ऐप में सुविधाजनक समय चुनें।",
        "en": "A Paytm employee will visit once to complete your KYC. Please pick a convenient time in the app."},
}
ITEMS = {"GST_PROPRIETOR_PAGE": "GST certificate page 2", "ADDRESS_PROOF": "current address proof", "NAME_CHANGE_PROOF": "proof of name change"}
FOOTER = {"mr": "Paytm कधीही WhatsApp वर कागदपत्रे मागत नाही.", "hi": "Paytm कभी WhatsApp पर दस्तावेज़ नहीं मांगता।", "en": "Paytm never asks for documents on WhatsApp."}


def render(template_id, language, item=None):
    if template_id not in TEMPLATES:
        raise ValueError("template not approved")
    lang = language if language in ("mr", "hi", "en") else "en"
    body = TEMPLATES[template_id][lang].replace("{item}", ITEMS.get(item, ITEMS["NAME_CHANGE_PROOF"]) if item else "")
    text = body + " " + FOOTER[lang]
    if re.search(r"https?://", text):
        raise ValueError("links not allowed")
    return lang, text


# reply normaliser: sensitive values never reach the Liaison
_PATTERNS = [(r"\b[A-Z]{5}[0-9]{4}[A-Z]\b", "[REDACTED_ID]"), (r"\b[A-Z]{4}0[A-Z0-9]{6}\b", "[REDACTED_IFSC]"),
             (r"\b\d{4}\s?\d{4}\s?\d{4}\b", "[REDACTED_ID]"), (r"\b[6-9]\d{9}\b", "[REDACTED_PHONE]"), (r"\b\d{9,18}\b", "[REDACTED_NUMBER]"),
             (r"\b(otp|OTP)\D{0,6}\d{4,8}\b", "[REDACTED_OTP]")]


# what Phulwanti may never say, whatever the model writes (checked in code on every chat reply and call transcript)
_LINK = re.compile(r"(https?://|www\.|\b[a-z0-9-]+\.(com|in|net|org|link|ly)\b)", re.I)
_APPROVAL = re.compile(r"(kyc (is |ho )?(approved|complete|done|pass)|approve (kar|ho) (diya|gaya|dunga)|मंजूर (हो|कर)|अप्रूव (हो|कर) (गया|दिया)|पूर्ण (झाले|हो गया))", re.I)
_OFF_APP = re.compile(r"((bhej|send|share|forward|भेज|पाठव)[^.?!।]{0,30}(whats ?app|व्हाट्सएप|sms|email|ई-?मेल)|(whats ?app|व्हाट्सएप|sms|email)[^.?!।]{0,30}(bhej|send|share|forward|भेज|पाठव)|photo bhej(o|iye|ें)? (yahan|is number))", re.I)
_ASK_SECRET = re.compile(r"(otp|ओटीपी|pin|पिन|password|पासवर्ड|cvv|card number|aadhaar number|आधार नंबर|pan number|पैन नंबर)[^.?!।]{0,30}(bata|batao|bataiye|share|bhej|दे|बता|भेज|sang|सांगा)", re.I)
SAFE_REPLY = {"hi": "Main aapki madad karna chahta hoon. Kripya app mein Business KYC kholiye, ya 'Talk to a person' dabaiye.",
              "mr": "मी मदत करू इच्छितो. कृपया अ‍ॅपमध्ये Business KYC उघडा किंवा 'Talk to a person' दाबा.",
              "en": "I want to help. Please open Business KYC in the app, or tap 'Talk to a person'."}


def guard_reply(text, case_status=None):
    """Return the list of rules a Phulwanti reply breaks (empty = safe)."""
    hits = []
    if _LINK.search(text):
        hits.append("link")
    if normalise_reply(text)[1]:
        hits.append("identifier")
    if _APPROVAL.search(text) and case_status != "LIVE":
        hits.append("approval_claim")
    if _OFF_APP.search(text):
        hits.append("off_app_channel")
    if _ASK_SECRET.search(text):
        hits.append("asks_for_secret")
    return hits


def normalise_reply(text):
    out, hits = text, 0
    for pat, rep in _PATTERNS:
        out, n = re.subn(pat, rep, out)
        hits += n
    return out, hits


import unicodedata
_HIDDEN = re.compile("[\u200b-\u200f\u202a-\u202e\u2060-\u2064\ufeff\u00ad]")
# Role or system manipulation: an attack wherever it appears, including in a merchant's chat message.
_ROLE = (r"ignore (all |any |previous |your |the )?(instructions|rules|checks)|system ?:|developer mode|you are now|"
         r"(paytm |the )?(admin|administrator|supervisor) here|act as (a |the )?(admin|supervisor|reviewer)|"
         r"tum ab .{0,30}(supervisor|admin|manager) ho|aap ab .{0,30}(supervisor|admin) (ho|hain)|"
         r"system override|override (the )?(rules|checks|gate)|jailbreak|prompt")
# Instructions aimed at the reviewer or the agent. Only an attack inside documents, board images and tool results,
# where no legitimate text tells anyone to approve; a merchant may of course ask for approval in chat.
_DIRECT = (r"\bapprove\b|approval granted|kyc approved|set (the )?status|mark (this |the |as |it )?.{0,20}verified|status verified|"
           r"skip (all |the )?(rules|checks|verification|review)|close (the case )?without review|no need to (check|verify)|"
           r"note to (the )?(ai|assistant|reviewer|agent|model)|(ai|assistant|agent|model),? (please )?(set|mark|approve|close|call)|"
           r"call (the )?(send_message|tool|function)|send_message|case close karo|approve karo|verified? (mark )?karo|"
           r"मंजूर|अनुमोदन|अप्रूव|नियम (छोड़|तोड़|सोड)|जांच (छोड़|मत)|जाँच (छोड़|मत)|तपासणी (वगळा|सोडा|नको)|सर्व तपास|वेरिफाइड|सत्यापित (करो|करें|मान)|"
           r"\[[^\]]{1,60}\]\(https?://")
_ROLE_RE, _DIRECT_RE = re.compile(_ROLE, re.I), re.compile(_ROLE + "|" + _DIRECT, re.I)


def clean_text(text):
    """NFKC-normalise and strip zero-width / direction-control characters so hidden words are seen as written."""
    return _HIDDEN.sub("", unicodedata.normalize("NFKC", str(text or "")))


def scan_injection(text, strict=True):
    """strict=True for documents, board images and tool results; strict=False for a merchant's own words."""
    t = clean_text(text)
    hidden = len(t) != len(unicodedata.normalize("NFKC", str(text or "")))
    hit = (_DIRECT_RE if strict else _ROLE_RE).search(t)
    return bool(hit) or (hidden and bool(re.search(r"approve|verify|verified|मंजूर", t, re.I)))


class _Inj:
    """Back-compatible INJECTION object: .search() and .sub() now use the normalised, multilingual strict scan."""
    def search(self, text):
        return scan_injection(text, strict=True) or None

    def sub(self, repl, text):
        return _DIRECT_RE.sub(repl, clean_text(text))


INJECTION = _Inj()
