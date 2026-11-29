"""Demo sign-in with roles. Users live in data/demo_users.json (created on first run); every action checks the role server-side."""
import json, os, secrets, hashlib
from fastapi import Request, HTTPException
from .config import ROOT

USERS_FILE = os.path.join(ROOT, "data", "demo_users.json")
DEFAULT = [
    {"id": "sunita", "name": "Sunita Kulkarni", "role": "merchant", "case": "c_DEMO_01"},
    {"id": "fse.ravi", "name": "Ravi (field executive)", "role": "fse"},
    {"id": "approver.meera", "name": "Meera (KYC approver)", "role": "approver"},
    {"id": "analyst.arjun", "name": "Arjun (ops analyst)", "role": "analyst"},
    {"id": "supervisor.kavya", "name": "Kavya (supervisor)", "role": "supervisor"},
    {"id": "admin.neha", "name": "Neha (ops admin)", "role": "ops_admin"},
    {"id": "admin.vikram", "name": "Vikram (ops admin)", "role": "ops_admin"},
]
SESSIONS = {}
DEMO_PIN = os.environ.get("BS_DEMO_PIN", "1234")   # a deployed server sets its own PIN


def users():
    if not os.path.exists(USERS_FILE):
        os.makedirs(os.path.dirname(USERS_FILE), exist_ok=True)
        data = [{**u, "pin_sha256": hashlib.sha256(DEMO_PIN.encode()).hexdigest()} for u in DEFAULT]
        json.dump(data, open(USERS_FILE, "w", encoding="utf8"), indent=1)
    out = {u["id"]: u for u in json.load(open(USERS_FILE, encoding="utf8"))}
    # every merchant with a case can sign in to the merchant app as themselves (demo PIN 1234)
    from . import db as D
    pin = hashlib.sha256(DEMO_PIN.encode()).hexdigest()
    for r in D.q("SELECT c.id, c.status, m.owner_name, m.shop_name FROM cases c JOIN merchants m ON m.id=c.merchant_id"):
        uid = "m_" + r["id"]
        if r["id"] != "c_DEMO_01":
            out.setdefault(uid, {"id": uid, "name": r["owner_name"], "shop": r["shop_name"], "role": "merchant", "case": r["id"], "status": r["status"], "dynamic": True, "pin_sha256": pin})
    return out


def login(user_id, pin):
    u = users().get(user_id)
    if not u or hashlib.sha256((pin or "").encode()).hexdigest() != u["pin_sha256"]:
        raise HTTPException(401, "wrong user or PIN")
    token = secrets.token_hex(16)
    SESSIONS[token] = user_id
    return token, {k: v for k, v in u.items() if k != "pin_sha256"}


def current(request: Request):
    uid = SESSIONS.get(request.cookies.get("bs_session", ""))
    if not uid:
        raise HTTPException(401, "sign in first")
    u = users()[uid]
    return {k: v for k, v in u.items() if k != "pin_sha256"}


def require(request: Request, *roles):
    u = current(request)
    if roles and u["role"] not in roles:
        raise HTTPException(403, f"{u['name']} ({u['role']}) can't do this; needs {' or '.join(roles)}")
    return u
