"""Runtime configuration. Models are India-only Bedrock routes, tested on 29 Nov 2026 (app/scripts/hi_test.py, tool_test.py)."""
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# app/.env holds local secrets (never committed, never shown in the UI): KEY=value per line
_envf = os.path.join(ROOT, ".env")
if os.path.exists(_envf):
    for _l in open(_envf, encoding="utf8"):
        if "=" in _l and not _l.lstrip().startswith("#"):
            _k, _v = _l.split("=", 1)
            os.environ.setdefault(_k.strip(), _v.strip().strip('"').strip("'"))
DB_PATH = os.environ.get("BS_DB", os.path.join(ROOT, "data", "beat_saathi.db"))
REGION = os.environ.get("BS_REGION", "ap-south-1")
MAIN_MODEL = os.environ.get("BS_MODEL", "in.moonshotai.kimi-k3")
FAST_MODEL = os.environ.get("BS_FAST_MODEL", "in.moonshotai.kimi-k3")  # Haiku 4.5 needs the Anthropic use-case form first
ALLOWED_PREFIX = "in."                                                   # never global.* or apac.*
CONFIDENCE_GATE = 0.90
MAX_TOOL_CALLS = 12
MAX_OUTPUT_TOKENS = 6000
QUIET_START, QUIET_END = 21, 8           # no merchant contact 21:00-08:00 local
DAILY_MESSAGE_CAP = 2
SEED = 20261129
# rough on-demand prices used only for the cost column (INR per 1K tokens); replace with your account's rates
PRICE_IN_PER_1K, PRICE_OUT_PER_1K = 0.05, 0.20
# spending caps enforced in code (server/ops.py): per case across all its runs, and per rolling 24 h
BUDGET_INR_PER_CASE = float(os.environ.get("BS_BUDGET_CASE", 3.0))
NIGHT_BUDGET_INR = float(os.environ.get("BS_BUDGET_NIGHT", 75.0))
REMINDER_AFTER_H = float(os.environ.get("BS_REMINDER_H", 72))   # illustrative recheck time from research note 3, not a validated cadence
# ElevenLabs: speech only (STT + TTS). Voice stays off until a key is present; there is no fake voice.
ELEVENLABS_API_KEY = os.environ.get("ELEVENLABS_API_KEY", "")
ELEVENLABS_VOICE_ID = os.environ.get("ELEVENLABS_VOICE_ID", "21m00Tcm4TlvDq8ikWAM")
ELEVENLABS_TTS_MODEL = os.environ.get("ELEVENLABS_TTS_MODEL", "eleven_multilingual_v2")
ELEVENLABS_STT_MODEL = os.environ.get("ELEVENLABS_STT_MODEL", "scribe_v1")

assert MAIN_MODEL.startswith(ALLOWED_PREFIX) and FAST_MODEL.startswith(ALLOWED_PREFIX), "India-only model routes required"
