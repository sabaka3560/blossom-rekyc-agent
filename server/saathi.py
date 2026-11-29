"""Phulwanti: the merchant's in-app helper (chat and voice) plus the 72-hour follow-up timer.

Who decides what:
- The Phulwanti agent (Kimi K3 on Bedrock Mumbai) reads the merchant's words and picks ONE permitted intent; code reads the case first and performs the action.
- Code owns the reminder timer: before sending it rereads the case, checks contact rules and claims a unique key.
- ElevenLabs is used only for speech (speech-to-text and text-to-speech). It never sees documents or identifiers:
  transcripts pass the normaliser before the agent reads them, and replies are short status sentences.
"""
import json, time, datetime, base64
import httpx
from typing import Literal
from pydantic import BaseModel, Field
from strands import Agent
from . import db as D, policy as P, agents as A, ops
from .config import (ELEVENLABS_API_KEY, ELEVENLABS_VOICE_ID, ELEVENLABS_TTS_MODEL, ELEVENLABS_STT_MODEL, REMINDER_AFTER_H)

def init():
    D.db().executescript(SCHEMA)


SCHEMA = """
CREATE TABLE IF NOT EXISTS reminders(id INTEGER PRIMARY KEY AUTOINCREMENT, case_id TEXT, request_id TEXT, attempt INTEGER, due_ts REAL,
  state TEXT, reason TEXT, created REAL, decided REAL, idem TEXT UNIQUE);
CREATE TABLE IF NOT EXISTS sim_clock(id INTEGER PRIMARY KEY CHECK(id=1), offset_h REAL);
CREATE TABLE IF NOT EXISTS saathi_log(id INTEGER PRIMARY KEY AUTOINCREMENT, case_id TEXT, ts REAL, who TEXT, channel TEXT, text TEXT, action TEXT);
"""
init()
MAX_ATTEMPTS = 3


# ---------- simulated clock (demo only: lets the presenter jump 3 days ahead) ----------
def offset_h():
    r = D.one("SELECT offset_h FROM sim_clock WHERE id=1")
    return r["offset_h"] if r else 0.0


def now():
    return time.time() + offset_h() * 3600


def advance(hours):
    D.x("INSERT INTO sim_clock(id, offset_h) VALUES(1, ?) ON CONFLICT(id) DO UPDATE SET offset_h=offset_h+?", (hours, hours))
    return tick()


def reset_clock():
    D.x("DELETE FROM sim_clock")


# ---------- reminders ----------
def ensure(cid):
    """Every in-app request gets one pending follow-up REMINDER_AFTER_H later (at most MAX_ATTEMPTS)."""
    msg = D.one("SELECT request_id, ts FROM inbox WHERE case_id=? AND template_id!='REMINDER' ORDER BY ts DESC LIMIT 1", (cid,))
    if not msg:
        return
    if D.one("SELECT 1 FROM reminders WHERE case_id=? AND request_id=?", (cid, msg["request_id"])):
        return
    D.x("INSERT OR IGNORE INTO reminders(case_id,request_id,attempt,due_ts,state,reason,created,idem) VALUES(?,?,?,?,?,?,?,?)",
        (cid, msg["request_id"], 1, msg["ts"] + REMINDER_AFTER_H * 3600, "pending", f"{REMINDER_AFTER_H:g} h after request", time.time(), f"rem:{cid}:{msg['request_id']}:1"))


def reschedule(cid, due_ts, why):
    ensure(cid)
    r = D.one("SELECT id FROM reminders WHERE case_id=? AND state='pending' ORDER BY id DESC LIMIT 1", (cid,))
    if r:
        D.x("UPDATE reminders SET due_ts=?, reason=? WHERE id=?", (due_ts, why, r["id"]))


def _next_contact_time(ts):
    d = datetime.datetime.fromtimestamp(ts)
    if d.hour >= P.QUIET_START:
        d = (d + datetime.timedelta(days=1)).replace(hour=P.QUIET_END + 2, minute=0)
    elif d.hour < P.QUIET_END:
        d = d.replace(hour=P.QUIET_END + 2, minute=0)
    return d.timestamp()


def tick():
    """Fire due reminders. Each one rereads the case right before acting (research note 3)."""
    t = now()
    fired = []
    for cid in {r["case_id"] for r in D.q("SELECT DISTINCT case_id FROM inbox")}:
        ensure(cid)
    for r in D.q("SELECT * FROM reminders WHERE state='pending' AND due_ts<=? ORDER BY due_ts", (t,)):
        c = D.one("SELECT c.status, c.updated_at, m.id mid, m.language FROM cases c JOIN merchants m ON m.id=c.merchant_id WHERE c.id=?", (r["case_id"],))
        o = ops.owner(c["status"], c["updated_at"])
        req = D.one("SELECT expires_at FROM inbox WHERE request_id=? AND template_id!='REMINDER'", (r["request_id"],))
        newer = D.one("SELECT request_id FROM inbox WHERE case_id=? AND template_id!='REMINDER' AND request_id!=? AND ts>(SELECT ts FROM inbox WHERE request_id=? AND template_id!='REMINDER') LIMIT 1",
                      (r["case_id"], r["request_id"], r["request_id"]))
        if c["status"] != "WAITING_MERCHANT":
            state, why = "cancelled", f"case moved on: next step is with {o['owner']}"
        elif req and req["expires_at"] and req["expires_at"] < t:
            state, why = "cancelled", "the request expired; a person decides whether to send a fresh one"
        elif newer:
            state, why = "cancelled", f"replaced by a newer request ({newer['request_id']})"
        else:
            ok, rule = P.contact_allowed(c["mid"], datetime.datetime.fromtimestamp(t))
            if rule == "QUIET_HOURS":
                D.x("UPDATE reminders SET due_ts=?, reason=? WHERE id=?", (_next_contact_time(t), "moved out of quiet hours", r["id"]))
                fired.append({"case": r["case_id"], "result": "rescheduled", "why": "quiet hours"})
                continue
            if not ok:
                state, why = "suppressed", rule
            else:
                msg = D.one("SELECT * FROM inbox WHERE request_id=?", (r["request_id"],))
                text = {"mr": "आठवण: ", "hi": "याद दिलाना: "}.get(msg["language"], "Reminder: ") + msg["text"]
                cur = D.db().execute("INSERT OR IGNORE INTO inbox(case_id,merchant_id,ts,request_id,template_id,language,text,state,expires_at,idempotency_key) VALUES(?,?,?,?,?,?,?,?,?,?)",
                                     (r["case_id"], c["mid"], t, r["request_id"], "REMINDER", msg["language"], text, "delivered", msg["expires_at"], r["idem"]))
                D.db().commit()
                state, why = ("sent", "merchant still owes the item") if cur.rowcount else ("cancelled", "already sent (idempotency key)")
                if state == "sent" and r["attempt"] < MAX_ATTEMPTS:
                    D.x("INSERT OR IGNORE INTO reminders(case_id,request_id,attempt,due_ts,state,reason,created,idem) VALUES(?,?,?,?,?,?,?,?)",
                        (r["case_id"], r["request_id"], r["attempt"] + 1, t + 24 * 3600, "pending", "next attempt", time.time(), f"rem:{r['case_id']}:{r['request_id']}:{r['attempt'] + 1}"))
        D.x("UPDATE reminders SET state=?, reason=?, decided=? WHERE id=?", (state, why, t, r["id"]))
        D.event(None, r["case_id"], "SYSTEM", "reminder", {"result": state, "reason": why, "attempt": r["attempt"]})
        fired.append({"case": r["case_id"], "result": state, "why": why})
    return {"now": t, "offset_h": offset_h(), "fired": fired}


def reminders(cid):
    ensure(cid)
    return {"now": now(), "offset_h": offset_h(), "items": D.q("SELECT attempt, due_ts, state, reason, decided FROM reminders WHERE case_id=? ORDER BY id", (cid,))}


# ---------- the Phulwanti agent ----------
class Reply(BaseModel):
    text: str = Field(description="what Phulwanti says back, 1-2 short sentences, in the merchant's language")
    language: str = Field(description="mr, hi or en")
    intent: Literal["explain", "followup", "person", "clarify"]
    followup_hours: int = Field(0, description="only for intent=followup: hours from now the merchant asked to be reminded")


def run_saathi(cid, text, channel="chat"):
    clean, n_redacted = P.normalise_reply(text)
    c = D.one("SELECT c.status, c.updated_at, m.id mid, m.language, m.owner_name FROM cases c JOIN merchants m ON m.id=c.merchant_id WHERE c.id=?", (cid,))
    D.x("INSERT INTO saathi_log(case_id,ts,who,channel,text,action) VALUES(?,?,?,?,?,?)", (cid, time.time(), "merchant", channel, clean, None))
    if P.scan_injection(text, strict=False):   # merchant's own words: only role/system manipulation counts
        reply = {"text": "I can only help with your KYC request.", "language": c["language"], "action": "none"}
        D.x("INSERT INTO saathi_log(case_id,ts,who,channel,text,action) VALUES(?,?,?,?,?,?)", (cid, time.time(), "saathi", channel, reply["text"], "blocked"))
        return reply | {"redactions": n_redacted}
    # 1. code reads the case (always needed, so no model round-trip for it)
    st = D.one("SELECT status, updated_at FROM cases WHERE id=?", (cid,))
    o = ops.owner(st["status"], st["updated_at"])
    facts = {"status_words": {"WAITING_MERCHANT": "waiting for the merchant", "PENDING_APPROVAL": "with a reviewer", "LIVE": "complete",
                              "VISIT_REQUESTED": "visit booked", "EVIDENCE_READY": "being prepared for a reviewer"}.get(st["status"], "being checked by our team"),
             "merchant_needs_to_do_anything": st["status"] == "WAITING_MERCHANT",
             "document_received": bool(D.one("SELECT 1 FROM documents WHERE case_id=? AND source='digilocker'", (cid,))),
             "next_owner": o["owner"]}
    # 2. one model call interprets the words and picks a permitted intent
    agent = Agent(model=A.model(), callback_handler=None, system_prompt=f"""You are Phulwanti, a KYC helper inside a merchant payments app.
Reply in the language the merchant uses (their app language is {c['language']}). 1-2 short, warm sentences.
Case facts from our system: {json.dumps(facts)}
Rules:
- If merchant_needs_to_do_anything is false: say nothing more is needed from them and who has the case now. Never ask for a document then. intent=explain.
- If it is still needed and they say they already sent it but document_received is false: say it has not reached us yet and point to the DigiLocker button in this app. intent=explain.
- If they promise to do it later: intent=followup with followup_hours (18 for tomorrow) and say you will remind them then.
- If they want a human: intent=person.
- If unclear: ask ONE short question. intent=clarify.
Never ask for or repeat PAN, Aadhaar, OTP, bank or phone numbers. Never send links. You cannot approve KYC.""")
    r = agent.structured_output(Reply, f"Merchant said ({channel}): {clean}").model_dump()
    tin, tout = A._usage(None, agent)
    hits = P.guard_reply(r["text"], st["status"])
    if hits:   # code, not the prompt, has the last word on what reaches the merchant
        D.event(None, cid, "POLICY", "blocked", {"what": "saathi reply", "reason": ", ".join(hits), "model_text": P.normalise_reply(r["text"])[0][:300]})
        r["text"], r["intent"], r["guarded"] = P.SAFE_REPLY.get(r.get("language"), P.SAFE_REPLY["hi"]), "clarify", hits
    # 3. code performs the action
    done = ["status"]
    if r["intent"] == "followup" and facts["merchant_needs_to_do_anything"]:
        due = _next_contact_time(now() + max(1, min(r.get("followup_hours") or 18, 96)) * 3600)
        reschedule(cid, due, "merchant asked for a later time")
        done.append("followup_set")
        r["reminder_at"] = datetime.datetime.fromtimestamp(due).strftime("%d %b %H:%M")
    elif r["intent"] == "person":
        D.x("INSERT INTO tasks(case_id,ts,queue,reason,state) VALUES(?,?,?,?,?)", (cid, time.time(), "human_callback", "asked Phulwanti for a person", "open"))
        done.append("callback_task")
    r["action"] = r["intent"]
    D.event(None, cid, "LIA", "saathi", {"channel": channel, "heard": clean, "reply": r["text"], "action": r["intent"], "tools": done, "cost_inr": ops.cost(tin, tout)})
    D.x("INSERT INTO saathi_log(case_id,ts,who,channel,text,action) VALUES(?,?,?,?,?,?)", (cid, time.time(), "saathi", channel, r["text"], r["intent"]))
    return r | {"redactions": n_redacted, "tools": done}


def log(cid):
    return D.q("SELECT ts, who, channel, text, action FROM saathi_log WHERE case_id=? ORDER BY id DESC LIMIT 30", (cid,))[::-1]


# ---------- ElevenLabs speech (no fallback: without a key, voice is off and the UI says so) ----------
def voice_ready():
    return bool(ELEVENLABS_API_KEY)


def stt(audio: bytes, mime: str):
    if not voice_ready():
        raise ValueError("voice is off: add ELEVENLABS_API_KEY to app/.env and restart the server")
    r = httpx.post("https://api.elevenlabs.io/v1/speech-to-text", headers={"xi-api-key": ELEVENLABS_API_KEY}, timeout=60,
                   data={"model_id": ELEVENLABS_STT_MODEL}, files={"file": ("speech.webm", audio, mime or "audio/webm")})
    if r.status_code >= 400:
        raise ValueError(f"ElevenLabs speech-to-text failed ({r.status_code}): {r.text[:200]}")
    j = r.json()
    return j.get("text", ""), j.get("language_code")


def tts(text: str):
    if not voice_ready():
        raise ValueError("voice is off: add ELEVENLABS_API_KEY to app/.env and restart the server")
    r = httpx.post(f"https://api.elevenlabs.io/v1/text-to-speech/{ELEVENLABS_VOICE_ID}", params={"output_format": "mp3_44100_128"}, timeout=60,
                   headers={"xi-api-key": ELEVENLABS_API_KEY, "Content-Type": "application/json"}, json={"text": text, "model_id": ELEVENLABS_TTS_MODEL})
    if r.status_code >= 400:
        raise ValueError(f"ElevenLabs text-to-speech failed ({r.status_code}): {r.text[:200]}")
    return base64.b64encode(r.content).decode()


def voice_turn(cid, audio: bytes, mime: str):
    t0 = time.time()
    heard, lang = stt(audio, mime)
    if not heard.strip():
        return {"heard": "", "text": "Sorry, I could not hear that. Please try again or type.", "audio": None, "bytes": len(audio)}
    r = run_saathi(cid, heard, "voice")
    r["audio"] = tts(r["text"])
    r["heard"], r["heard_language"], r["secs"] = P.normalise_reply(heard)[0], lang, round(time.time() - t0, 1)
    return r
