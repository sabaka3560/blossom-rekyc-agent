# Blossom app

Live agents on Amazon Bedrock (Mumbai, India-only routes) working real stuck-KYC cases in a synthetic merchant universe.

## Run it

```bash
cd app
pip install -r requirements.txt
python -m server.generate                          # builds data/beat_saathi.db (164 merchants, 44 stuck cases)
python -m uvicorn server.main:app --port 8000      # open http://127.0.0.1:8000
python -m scripts.eval_run                         # optional: live night run over every case + eval vs hidden labels
```

AWS credentials must be configured for `ap-south-1` with access to `in.moonshotai.kimi-k3` (check with `python scripts/hi_test.py`).

## What is real and what is simulated

| Real | Simulated (and labelled) |
| --- | --- |
| Agent reasoning: Strands agents calling Kimi K3 on Bedrock, live | Merchant records (generated, seeded, no real people) |
| Tool calls, evidence, citations, the event log | KYC sources (CKYCR, PAN, GSTN, penny drop, DigiLocker) answer from the synthetic registries |
| Evidence scoring, the 0.90 gate, the compliance table, quiet hours, caps, kill switch | WhatsApp and voice: messages go to the in-app inbox only |
| Case store and state machine (SQLite), approver decisions, merchant actions | |
| Reply normaliser, injection flagging, request verification | |

There are no recorded or scripted fallbacks: if Bedrock is unreachable, a run fails visibly with the error.

## Layout

- `server/config.py` models, region, gate, limits
- `server/generate.py` synthetic universe with planted causes and hidden gold labels
- `server/agents.py` Investigator (10 read-only tools), Planner, Liaison, Dossier
- `server/scorer.py` deterministic evidence scoring used by the gate
- `server/policy.py` compliance table, state machine, contact rules, templates, normaliser, kill switch
- `server/workflow.py` investigate → gate → plan → act → dossier → human decision
- `server/main.py` HTTP API + static UI
- `web/` Night run, Case trace (live), Approver, Merchant app
- `scripts/` model checks and the eval runner

## Phone apps and voice (added 29 Nov)

- Ops console: http://127.0.0.1:8000 (dashboard, cases, queues, approver, monitoring, evals, data & budgets).
- Merchant app: http://127.0.0.1:8000/m · field executive app: http://127.0.0.1:8000/f. Open them on phones.
- To reach them from a phone on the same Wi-Fi, start the server with `python -m uvicorn server.main:app --host 0.0.0.0 --port 8000` and open `http://<laptop-ip>:8000/m`. The "Merchant view" page shows the address.
- Voice (Talk to Phulwanti) uses ElevenLabs for speech only. Put `ELEVENLABS_API_KEY=...` in `app/.env` and restart. Browsers allow the microphone only on https or localhost, so voice on a phone needs an https address.
