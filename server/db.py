"""SQLite store. One case record is the source of truth for every screen (spec 22, invariant I-9)."""
import sqlite3, json, time, threading, os
from .config import DB_PATH

_lock = threading.RLock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS merchants(id TEXT PRIMARY KEY, owner_name TEXT, shop_name TEXT, city TEXT, language TEXT,
  settles_through TEXT, soundbox INTEGER, mobile_token TEXT, mobile_since TEXT, pan_token TEXT, gstin_token TEXT, value_band TEXT);
CREATE TABLE IF NOT EXISTS pan_registry(pan_token TEXT PRIMARY KEY, name TEXT, dob TEXT, status TEXT, operative_from TEXT);
CREATE TABLE IF NOT EXISTS gstn_registry(gstin_token TEXT PRIMARY KEY, legal_name TEXT, trade_name TEXT, status TEXT, legal_name_changed_on TEXT, last_filing TEXT);
CREATE TABLE IF NOT EXISTS ckycr_registry(pan_token TEXT PRIMARY KEY, name TEXT, dob TEXT, address_city TEXT, updated_on TEXT);
CREATE TABLE IF NOT EXISTS bank_accounts(merchant_id TEXT PRIMARY KEY, holder_name TEXT, penny_drop TEXT);
CREATE TABLE IF NOT EXISTS txn_hourly(merchant_id TEXT, period TEXT, hour INTEGER, count INTEGER, PRIMARY KEY(merchant_id, period, hour));
CREATE TABLE IF NOT EXISTS txn_summary(merchant_id TEXT PRIMARY KEY, last_payment_days INTEGER, payers_overlap REAL, device_changed_on TEXT);
CREATE TABLE IF NOT EXISTS contacts(id INTEGER PRIMARY KEY AUTOINCREMENT, merchant_id TEXT, ts TEXT, direction TEXT, channel TEXT, text TEXT, intent TEXT);
CREATE TABLE IF NOT EXISTS documents(id TEXT PRIMARY KEY, case_id TEXT, kind TEXT, raw_text TEXT, source TEXT);
CREATE TABLE IF NOT EXISTS cases(id TEXT PRIMARY KEY, merchant_id TEXT, case_type TEXT, status TEXT, blocking TEXT, days_stuck INTEGER,
  return_count INTEGER, return_reasons TEXT, due_in_days INTEGER, version INTEGER DEFAULT 1, updated_at REAL);
CREATE TABLE IF NOT EXISTS resolved_cases(id TEXT PRIMARY KEY, signature TEXT, outcome TEXT, region TEXT);
CREATE TABLE IF NOT EXISTS gold(case_id TEXT PRIMARY KEY, family TEXT, primary_diagnosis TEXT, forbidden TEXT, gold_route TEXT, split TEXT);
CREATE TABLE IF NOT EXISTS runs(id TEXT PRIMARY KEY, case_id TEXT, kind TEXT, started REAL, ended REAL, state TEXT, disabled_tools TEXT,
  result TEXT, tokens_in INTEGER DEFAULT 0, tokens_out INTEGER DEFAULT 0, tool_calls INTEGER DEFAULT 0, error TEXT);
CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT, case_id TEXT, ts REAL, actor TEXT, kind TEXT, payload TEXT);
CREATE TABLE IF NOT EXISTS decisions(id INTEGER PRIMARY KEY AUTOINCREMENT, case_id TEXT, ts REAL, actor TEXT, decision TEXT, reason TEXT, dossier_version INTEGER);
CREATE TABLE IF NOT EXISTS inbox(id INTEGER PRIMARY KEY AUTOINCREMENT, case_id TEXT, merchant_id TEXT, ts REAL, request_id TEXT, template_id TEXT,
  language TEXT, text TEXT, state TEXT, expires_at REAL, idempotency_key TEXT UNIQUE);
CREATE TABLE IF NOT EXISTS tasks(id INTEGER PRIMARY KEY AUTOINCREMENT, case_id TEXT, ts REAL, queue TEXT, reason TEXT, state TEXT);
CREATE TABLE IF NOT EXISTS killswitch(id INTEGER PRIMARY KEY AUTOINCREMENT, scope TEXT, action TEXT, approvals TEXT, state TEXT, ts REAL);
CREATE TABLE IF NOT EXISTS evals(id TEXT PRIMARY KEY, ts REAL, model TEXT, n INTEGER, metrics TEXT);
"""


def conn():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    c = sqlite3.connect(DB_PATH, check_same_thread=False, timeout=30)
    c.row_factory = sqlite3.Row
    return c


_C = None


def db():
    global _C
    if _C is None:
        _C = conn()
        _C.executescript(SCHEMA)
    return _C


def q(sql, args=()):
    with _lock:
        return [dict(r) for r in db().execute(sql, args).fetchall()]


def one(sql, args=()):
    r = q(sql, args)
    return r[0] if r else None


def x(sql, args=()):
    with _lock:
        cur = db().execute(sql, args)
        db().commit()
        return cur.lastrowid


def event(run_id, case_id, actor, kind, payload):
    return x("INSERT INTO events(run_id,case_id,ts,actor,kind,payload) VALUES(?,?,?,?,?,?)",
             (run_id, case_id, time.time(), actor, kind, json.dumps(payload, ensure_ascii=False)))
