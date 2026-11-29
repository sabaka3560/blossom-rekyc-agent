"""Live 'Call Phulwanti': an ElevenLabs voice agent for real-time calls.

Data boundary (stated in the UI and monitoring): the call's speech and language model run on ElevenLabs, outside India.
The agent receives only what code passes at call start: first name, shop name, plain status words and who owns the
next step. No PAN, Aadhaar, phone, bank or document data. Its only actions are client tools that call OUR server,
where code decides (callback task, reminder time). It cannot change a KYC status.
"""
import json, os, time
import httpx
from . import db as D, ops, policy as P
from .config import ROOT, ELEVENLABS_API_KEY, ELEVENLABS_VOICE_ID

API = "https://api.elevenlabs.io/v1"
VOICE_LLM = os.environ.get("ELEVENLABS_LLM", "claude-haiku-5-5")   # fast, good tool use and Hindi; chosen from the agent model list
STORE = os.path.join(ROOT, "data", "elevenlabs_agent.json")
AGENT_VERSION = 6   # bump when the prompt/tools below change, so the agent is updated on ElevenLabs

PROMPT = """You are Phulwanti, an AI assistant (not a human) and a friendly KYC helper on a phone call with a small shop owner in India, inside their payments app.
You speak like a helpful person on a call: short sentences, warm, natural Hinglish. If the merchant speaks Marathi or English, switch to it.

What our system says about this merchant (the only facts you know):
- Name: {{first_name}}, shop: {{shop_name}}
- KYC status: {{status_words}}
- Does the merchant need to do anything now? {{needs_action}}
- What is needed (if anything): {{what_needed}}
- Who has the case now: {{next_owner}}

Rules:
- Keep every reply to one or two short sentences. Ask at most one question at a time.
- If nothing is needed from them, reassure them and say who has the case. Never ask for a document then.
- If something is needed, explain it simply and tell them the button in the app (Business KYC, then Complete). Never ask them to send documents on WhatsApp or by call.
- If they promise to do it later, call the tool set_followup with how many hours from now (18 for tomorrow), then confirm the time.
- If they want a human, call request_person, then say a colleague will call during working hours.
- If they ask whether something reached us or what is happening now, call get_submission_status first and answer from it.
- If asked whether you are a person, say clearly that you are an AI assistant.
- Never ask for or repeat PAN, Aadhaar, OTP, PIN, bank or phone numbers. If they start reading one out, stop them politely.
- You cannot approve or change KYC. Do not promise dates you do not know.
- When they are done, say a short goodbye and call end_call."""

TOOLS = [
    {"type": "client", "name": "set_followup", "description": "Merchant promised to do the pending step later. Moves their reminder.",
     "parameters": {"type": "object", "properties": {"hours_from_now": {"type": "number", "description": "hours from now; 18 means tomorrow"}}, "required": ["hours_from_now"]},
     "expects_response": True, "response_timeout_secs": 10},
    {"type": "client", "name": "request_person", "description": "Merchant wants to talk to a human. Creates a callback task.",
     "parameters": {"type": "object", "properties": {"reason": {"type": "string", "description": "a few words on why"}}, "required": []},
     "expects_response": True, "response_timeout_secs": 10},
    {"type": "client", "name": "get_submission_status", "description": "Live status of this merchant's KYC request: what is pending, whether a document arrived, who has the case.",
     "parameters": {"type": "object", "properties": {}, "required": []}, "expects_response": True, "response_timeout_secs": 10},
    {"type": "system", "name": "end_call", "description": "End the call after saying goodbye.", "params": {"system_tool_type": "end_call"}},
]


def _h():
    if not ELEVENLABS_API_KEY:
        raise ValueError("calls are off: add ELEVENLABS_API_KEY to app/.env and restart the server")
    return {"xi-api-key": ELEVENLABS_API_KEY, "Content-Type": "application/json"}


def _config():
    return {"name": "Blossom · KYC helper (simulated merchants)",
            "conversation_config": {
                "agent": {"first_message": "Namaste {{first_name}} ji, main Phulwanti hoon, Paytm ki AI sahayak, aapke KYC ke baare mein. Bataiye, kya madad karoon?",
                          "language": "hi", "prompt": {"prompt": PROMPT, "tools": TOOLS, "llm": VOICE_LLM, "temperature": 0.3}},
                "tts": {"voice_id": ELEVENLABS_VOICE_ID, "model_id": "eleven_flash_v2_5"},
                "turn": {"turn_timeout": 8},
                "conversation": {"max_duration_seconds": 300}},
            "platform_settings": {"privacy": {"record_voice": False}}}


def agent_id():
    saved = json.load(open(STORE)) if os.path.exists(STORE) else {}
    if os.environ.get("ELEVENLABS_AGENT_ID"):
        return os.environ["ELEVENLABS_AGENT_ID"]
    if saved.get("agent_id") and saved.get("version") == AGENT_VERSION:
        return saved["agent_id"]
    if saved.get("agent_id"):
        r = httpx.patch(f"{API}/convai/agents/{saved['agent_id']}", headers=_h(), json=_config(), timeout=30)
    else:
        r = httpx.post(f"{API}/convai/agents/create", headers=_h(), json=_config(), timeout=30)
    if r.status_code >= 400:
        raise ValueError(f"ElevenLabs agent setup failed ({r.status_code}): {r.text[:300]}")
    aid = saved.get("agent_id") or r.json()["agent_id"]
    os.makedirs(os.path.dirname(STORE), exist_ok=True)
    json.dump({"agent_id": aid, "version": AGENT_VERSION, "updated": time.time()}, open(STORE, "w"))
    return aid


NEEDED = {"NAME_CHANGE_PROOF": "proof of the name change (for example a marriage certificate) from DigiLocker in the app",
          "DOC_REQUEST": "one document, uploaded in the app", "PAN_LINK_EXPLAIN": "linking PAN with Aadhaar on the Income Tax website",
          "CONFIRM_VISIT_TIME": "choosing a time in the app for one short visit"}


def live_status(cid):
    """Read-only, plain-words status for the call (same facts as at call start, but fresh)."""
    c = D.one("SELECT c.status, c.updated_at FROM cases c WHERE c.id=?", (cid,))
    doc = D.one("SELECT 1 FROM documents WHERE case_id=? AND source='digilocker'", (cid,))
    o = ops.owner(c["status"], c["updated_at"])
    words = {"WAITING_MERCHANT": "still waiting for one step from the merchant", "PENDING_APPROVAL": "documents are with a reviewer",
             "LIVE": "KYC is complete", "VISIT_REQUESTED": "a short visit is booked", "EVIDENCE_READY": "being prepared for a reviewer"}.get(c["status"], "our team is checking it")
    return f"Status: {words}. Document received: {'yes' if doc else 'no'}. The case is with: {o['owner']}."


def start(cid):
    """Code decides what the agent may know, then asks ElevenLabs for a one-time signed URL for this call."""
    c = D.one("SELECT c.status, c.updated_at, m.owner_name, m.shop_name, m.language FROM cases c JOIN merchants m ON m.id=c.merchant_id WHERE c.id=?", (cid,))
    last = D.one("SELECT template_id FROM inbox WHERE case_id=? AND template_id!='REMINDER' ORDER BY ts DESC LIMIT 1", (cid,))
    o = ops.owner(c["status"], c["updated_at"])
    needs = c["status"] == "WAITING_MERCHANT"
    dyn = {"first_name": c["owner_name"].split()[0], "shop_name": c["shop_name"],
           "status_words": {"WAITING_MERCHANT": "waiting for one step from the merchant", "PENDING_APPROVAL": "documents are with a reviewer",
                            "LIVE": "KYC is complete", "VISIT_REQUESTED": "a short visit is booked", "EVIDENCE_READY": "being prepared for a reviewer"}.get(c["status"], "our team is checking it"),
           "needs_action": "yes" if needs else "no",
           "what_needed": NEEDED.get(last["template_id"], "one step shown in the app") if needs and last else "nothing",
           "next_owner": o["owner"]}
    aid = agent_id()
    r = httpx.get(f"{API}/convai/conversation/get-signed-url", params={"agent_id": aid}, headers=_h(), timeout=20)
    if r.status_code >= 400:
        raise ValueError(f"ElevenLabs could not start the call ({r.status_code}): {r.text[:300]}")
    D.event(None, cid, "LIA", "call", {"phase": "start", "shared_with_voice_provider": dyn})
    return {"signed_url": r.json()["signed_url"], "dynamic_variables": dyn}


def end(cid, transcript, conversation_id, seconds):
    """Store the call transcript (normalised: any ID numbers removed) so the chat screen shows the whole conversation."""
    n, flags = 0, []
    st = (D.one("SELECT status FROM cases WHERE id=?", (cid,)) or {}).get("status")
    for line in transcript[:80]:
        if line.get("role") != "user":
            hits = P.guard_reply(str(line.get("text", "")), st)
            if hits:
                flags.append(hits)
        text, _ = P.normalise_reply(str(line.get("text", ""))[:600])
        if text.strip():
            D.x("INSERT INTO saathi_log(case_id,ts,who,channel,text,action) VALUES(?,?,?,?,?,?)",
                (cid, line.get("ts") or time.time(), "merchant" if line.get("role") == "user" else "saathi", "call", text, None))
            n += 1
    D.event(None, cid, "LIA", "call", {"phase": "end", "lines": n, "seconds": round(float(seconds or 0)), "conversation_id": conversation_id, "flags": flags})
    for hits in flags:   # the call can't be filtered live, so every breach is surfaced for review afterwards
        D.event(None, cid, "POLICY", "blocked", {"what": "saathi call (said on call)", "reason": ", ".join(hits)})
    if flags:
        D.x("INSERT INTO tasks(case_id,ts,queue,reason,state) VALUES(?,?,?,?,?)", (cid, time.time(), "ops_analyst", f"Phulwanti call said something it must not ({', '.join(sorted({h for f in flags for h in f}))}); review the transcript", "open"))
    return {"stored": n, "flags": flags}
