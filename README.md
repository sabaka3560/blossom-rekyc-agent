<p align="center">
  <img src="docs/banner.png" alt="Blossom: KYC help for small shops" width="100%">
</p>

<h1 align="center">Blossom</h1>
<p align="center"><b>Diagnose before you dispatch.</b><br>
An agent suite that works out <i>why</i> a merchant's re-KYC file is stuck, before anyone is sent to the shop.</p>

<p align="center">
  <img alt="Track" src="https://img.shields.io/badge/Paytm%20Build%20for%20India-Track%203%20·%20Autonomous%20AI%20Teammates-00296b">
  <img alt="Python" src="https://img.shields.io/badge/Python-3.11%2B-3776ab">
  <img alt="FastAPI" src="https://img.shields.io/badge/FastAPI-backend-009688">
  <img alt="Bedrock" src="https://img.shields.io/badge/Amazon%20Bedrock-ap--south--1-ff9900">
  <img alt="Tests" src="https://img.shields.io/badge/tests-131%20passing-0f8a4a">
  <img alt="Data" src="https://img.shields.io/badge/data-synthetic%20·%20sources%20simulated-d6457f">
</p>

<p align="center">
  <a href="#-see-it">See it</a> ·
  <a href="#-the-problem">Problem</a> ·
  <a href="#-how-it-works">How it works</a> ·
  <a href="#-screens">Screens</a> ·
  <a href="#-safety-by-design">Safety</a> ·
  <a href="#-evidence">Evidence</a> ·
  <a href="#-run-it-locally">Run it</a> ·
  <a href="#-architecture">Architecture</a>
</p>

---

## ✿ See it

- **2-minute narrated demo:** [`web/blossom/demo.mp4`](web/blossom/demo.mp4). The merchant shares a certificate in her app, a field executive does one verified visit, and an approver signs.
- **Run the whole thing on your laptop** in about two minutes: see [Run it locally](#-run-it-locally).

> The hosted demo used during judging has been taken down. Everything runs locally with the same code.

<p align="center"><img src="docs/screenshots/01-landing.png" alt="Blossom landing page: Diagnose before you dispatch, with three stamped KYC files" width="92%"></p>

---

## ✿ The problem

Online re-KYC works for most merchants. Blossom is for the files where it didn't:

| The merchant… | What the file says | The real reason | What it actually needs |
|---|---|---|---|
| Rajesh, Jain General Store | Returned: name mismatch | Board shows the **trade name**; PAN, GST and bank agree | Nothing. Close from records |
| Sunita, Kulkarni Medicals | Returned: PAN name differs | **Married name**; PAN still has her maiden name | One tap: share her marriage certificate |
| Sneha, Yadav Sweets | Returned: no response | Still trading, just never replies | One verified visit |
| A shop that was sold | Returned: name mismatch | **Different owner** behind the same board | A supervisor, then onboarding, not re-KYC |

Today all four usually get the same fix: send someone to the shop, often more than once. RBI's payment-aggregator rules require merchant re-verification, in-person checks must be done by the company's own employees, and the industry estimates **30–35% of small offline merchants may miss re-KYC** ([Free Press Journal, Sep 2026](https://www.freepressjournal.in/business/payment-aggregators-seek-rbi-extension-for-merchant-re-kyc-deadline)).

**Online is the front door. Blossom is for the files stuck in the doorway.**

---

## ✿ How it works

<p align="center"><img src="docs/blossom.png" alt="Blossom mascot" width="120"></p>

Blossom is a team of six flower agents. **Agents read and propose. Code decides what is allowed. A Paytm employee signs every KYC decision.**

```mermaid
flowchart LR
  CMD["🌸 Commander<br/>ranks the backlog"] --> INV["🌸 Investigator<br/>read-only tools"]
  INV -->|reads| SRC[("PAN · CKYCR · GST · Bank<br/>Payments · DigiLocker<br/>(simulated)")]
  INV --> GATE{"Evidence gate<br/>code · score ≥ 0.90"}
  GATE -->|fails| AN["Analyst"]
  GATE -->|passes| PLN["🌸 Planner<br/>cheapest allowed route"]
  PLN -->|records close| DOS["🌸 Dossier<br/>evidence for approver"]
  PLN -->|in-app ask| LIA["🌸 Liaison<br/>approved template"]
  PLN -->|visit| MIS["🌸 Mission<br/>one-trip brief"]
  LIA --> MER["Merchant app<br/>+ Phulwanti"]
  MIS --> FSE["Field app"]
  MER --> DOS
  FSE --> DOS
  DOS --> APP["Approver<br/>a person decides"]
```

| Agent | Job | Can it act? |
|---|---|---|
| **Commander** | Ranks tonight's files and budgets each case | No: plans only |
| **Investigator** | Checks PAN, CKYCR, GST, bank, Paytm payments | Read-only tools |
| **Planner** | Picks the cheapest route compliance allows | Chooses from an allow-list |
| **Liaison** | Picks an approved template, language and send time | Never writes free text |
| **Mission** | Writes a one-trip visit brief | No |
| **Dossier** | Writes the evidence summary for the approver | No new facts |

**Phulwanti** is Blossom's voice for merchants: call or chat in Hindi, Marathi or English. She answers from the live case status, says she is an AI, and never asks for OTPs or documents.

### The three routes

1. **Close from records:** sources agree, so there's no message and no trip; the Dossier goes straight to the approver.
2. **One tap in the app:** the merchant gets one specific ask in their language and shares a document from DigiLocker. Code checks it (a marriage certificate gets 6 checks) and the merchant gets a receipt.
3. **One verified visit:** the owner books the slot, the employee checks in, the owner confirms them in their own app (or by a Soundbox code), and signs with an OTP that never touches the visitor's phone.

---

## ✿ Screens

### Landing page
| | |
|---|---|
| <img src="docs/screenshots/02-agents.png" alt="Blossom runs the team"> | <img src="docs/screenshots/03-diagram.png" alt="Agent connection diagram"> |
| Blossom leads six flower agents | Every handoff, from sources to approver |
| <img src="docs/screenshots/04-phulwanti.png" alt="Try Phulwanti in one minute"> | <img src="docs/screenshots/01-landing.png" alt="Hero"> |
| Try Phulwanti in one minute | Three stamped outcomes |

### Ops console
| | |
|---|---|
| <img src="docs/screenshots/05-dashboard.png" alt="KYC backlog dashboard"> | <img src="docs/screenshots/06-dashboard-status.png" alt="Where every case is now"> |
| **Dashboard:** agent suite status, grouped live feed, four KPIs | Where every case is now, who owes the next step, budget |
| <img src="docs/screenshots/10-case-trace.png" alt="Case trace"> | <img src="docs/screenshots/11-queues.png" alt="People's queues"> |
| **Case trace:** journey stepper, evidence score, sources | **Queues:** what the agents handed to a person, and why |
| <img src="docs/screenshots/12-approver.png" alt="Approver"> | <img src="docs/screenshots/09-gate.png" alt="Evidence gate"> |
| **Approver:** every claim beside its source | **Evidence gate:** points computed by code |

### Agent monitor
| | |
|---|---|
| <img src="docs/screenshots/07-monitor.png" alt="Agent monitor"> | <img src="docs/screenshots/08-monitor-detail.png" alt="Tool call with full result"> |
| Fleet KPIs, agent health, filters | Expand any agent to see each tool call and its full result |

### Merchant app, Phulwanti and field app
| | | | |
|---|---|---|---|
| <img src="docs/screenshots/13-merchant-home.png" alt="Merchant app home"> | <img src="docs/screenshots/14-merchant-receipt.png" alt="Document receipt"> | <img src="docs/screenshots/16-phulwanti.png" alt="Phulwanti"> | <img src="docs/screenshots/15-phulwanti-chat.png" alt="Phulwanti chat"> |
| Merchant home with the Phulwanti pointer | Receipt: source, time, all 6 checks | Call or chat with Phulwanti | Answers in Hindi from live status |
| <img src="docs/screenshots/17-field-brief.png" alt="Field app brief"> | | | |
| Field app: one-trip brief | | | |

---

## ✿ Safety by design

- **No agent can change a case status.** A state machine in code owns every transition; agents only call read-only tools.
- **Evidence gate in code.** Points come only from tool results; the model's own confidence is ignored. Below 0.90 the case goes to a person.
- **Risk escalates one way.** A different person, a forged document or "No, I don't see them" at a visit goes to fraud, never forward.
- **Prompt-injection defence.** Text is normalised, hidden characters are stripped, multilingual instructions are flagged, documents are read by a tool-less reader, and replies go through an output guard. **24 of 24** red-team attacks were stopped.
- **Contact rules.** Approved templates only, in-app inbox only, quiet hours, two messages a day, and a two-person kill switch.
- **Budgets enforced in code.** ₹3 per case and ₹75 per rolling 24 hours. Over the cap, the case goes to an analyst and the night run stops.
- **India-hosted.** Agents run on Amazon Bedrock in Mumbai (ap-south-1). Only the optional ElevenLabs voice call leaves India, carrying status words only.
- **Recoverable.** A scheduler recovers stuck runs with leases, sends reminders and re-checks PANs.
- **Observable.** Every run is traced: agents, tool calls, handoffs, tokens, rupees. After each run, ops is emailed an Excel report with a spoken ElevenLabs summary (Amazon SES).

---

## ✿ Evidence

All numbers are on **synthetic, gold-labelled cases** unless marked otherwise. Accuracy on real Paytm files has **not** been measured; the proposed next step is a read-only replay of 300 real returned files.

| What | Result |
|---|---|
| Wrong files moved forward | **0** of 44 |
| Rules alone, clean reviewer reasons | 44 / 44 routed correctly. So code stays in charge |
| Sold-shop evidence without Paytm's own data | **0.95 → 0.40** (the moat) |
| Gate sweep | Zero wrong advances at 0.85 and 0.90 |
| Red-team attacks stopped | **24 / 24** |
| Cost per investigation | ≈ ₹1.5 on live runs (cap ₹3) |
| Tests | 131 passing |

---

## ✿ Run it locally

**Needs:** Python 3.11+, AWS credentials for `ap-south-1` with Bedrock access to `in.moonshotai.kimi-k3`. ElevenLabs and SES are optional.

```bash
git clone https://github.com/sabaka3560/blossom-rekyc-agent.git
cd blossom-rekyc-agent
pip install -r requirements.txt
cp .env.example .env                      # fill in what you have
python -m server.generate                 # 164 synthetic merchants, 44 stuck cases
python -m uvicorn server.main:app --port 8000
```

Then open:

| URL | What | Sign in (demo PIN `1234`) |
|---|---|---|
| http://127.0.0.1:8000 | Landing page | — |
| http://127.0.0.1:8000/console | Ops console and agent monitor | Neha (ops admin), Meera (approver), Arjun, Kavya |
| http://127.0.0.1:8000/m | Merchant app (best at phone width) | Any shop |
| http://127.0.0.1:8000/f | Field app | Ravi |

Tip: use a different browser (or `localhost` vs `127.0.0.1`) for each role so sign-ins don't clash.

**A 3-minute walkthrough**
1. Sign in to `/console` as **Neha**, open **Cases & night run** and press **Run** on *Sunita Kulkarni*.
2. Watch the **case trace** fill and the **agent monitor** record each agent and tool call.
3. Open `/m` as Sunita, tap **Complete**, then **Fetch from DigiLocker & share** and see the receipt.
4. Tap **Talk to Phulwanti** and ask *"Mera KYC kab tak hoga?"*.
5. Back in the console as **Meera**, open the approver queue and **Approve**.

```bash
python -m pytest -q tests                 # 131 tests, no network needed
python scripts/hi_test.py                 # check Bedrock access
python -m scripts.evidence                # rules baselines, ablation, gate sweep
```

### Configuration (`.env`)

| Variable | Purpose | Default |
|---|---|---|
| `BS_REGION` | AWS region for Bedrock | `ap-south-1` |
| `BS_MODEL` / `BS_FAST_MODEL` | Main / fast model ids | `in.moonshotai.kimi-k3` |
| `BS_DEMO_PIN` | PIN for every demo sign-in | `1234` |
| `BS_BUDGET_CASE` / `BS_BUDGET_NIGHT` | Spend caps in rupees | `3` / `75` |
| `BS_SCHEDULER` | Background recovery and reminders (`0` to disable) | on |
| `BS_NIGHT_HOUR` | Optional hour for the nightly batch | off |
| `BS_DEMO` | Allow demo-only flawed documents | `1` |
| `ELEVENLABS_API_KEY`, `ELEVENLABS_AGENT_ID`, `ELEVENLABS_VOICE_ID` | Phulwanti voice and spoken report | optional |
| `REPORT_EMAIL`, `REPORT_FROM` | Where the post-run Excel and audio report is emailed (SES) | optional |

---

## ✿ Architecture

```
┌──────────── web/ (vanilla JS, no build step) ─────────────┐
│ landing.html   console (index.html + app.js, dashboard.js, │
│                trace.js, traces.js, agentpanel.js)         │
│ m.html/m.js    merchant app + Phulwanti (ElevenLabs)       │
│ f.html/f.js    field executive app                         │
└───────────────────────────┬────────────────────────────────┘
                            │ JSON over HTTPS, role-checked cookies
┌───────────────────────────┴──── server/ (FastAPI) ─────────┐
│ main.py        routes, roles, scheduler thread             │
│ workflow.py    state machine, recovery, routes, documents  │
│ agents.py      Strands agents on Bedrock (paced, retried)  │
│ scorer.py      deterministic evidence gate (0.90)          │
│ policy.py      transitions, templates, injection + output  │
│                guards, contact rules, kill switch          │
│ docs.py/certs.py  DigiLocker-style documents + checks      │
│ field.py       visits, Soundbox / in-app handshake, OTP    │
│ saathi.py, voiceagent.py  Phulwanti chat, voice, reminders │
│ report.py      Excel + ElevenLabs audio, emailed via SES   │
│ commander.py   night batch, demo preparation               │
│ db.py          SQLite case store + append-only event log   │
└────────────────────────────────────────────────────────────┘
```

| Layer | Built with |
|---|---|
| Agents | Strands Agents SDK, Amazon Bedrock (Moonshot Kimi K3), ap-south-1 |
| Backend | Python, FastAPI, SQLite (target: Aurora / DynamoDB) |
| Voice | ElevenLabs Conversational AI (Claude Haiku 5.5 as its LLM), TTS, STT |
| Reports | openpyxl, Amazon SES v2 |
| Frontend | Vanilla JS / HTML / CSS, WebGL 3D mascot |
| Deployed on (for judging) | EC2, S3, SSM Parameter Store, IAM, Caddy HTTPS, Cloudflare DNS |

### Project layout
```
server/    FastAPI app, agents, workflow, policy, scorer, documents, voice, reports
web/       landing page, ops console, merchant app, field app, mascot assets
tests/     131 tests: core workflow, recovery, documents, red team
scripts/   live end-to-end run, evaluation, evidence pack, Bedrock checks
docs/      banner, mascot and screenshots used in this README
```

---

## ✿ What's real and what's simulated

| Real | Simulated (and labelled in the UI) |
|---|---|
| Agent reasoning on Bedrock, live | Merchants (generated, seeded, no real people) |
| Tool calls, evidence, the event log, traces | PAN, CKYCR, GSTN, penny drop, DigiLocker, Soundbox |
| Evidence gate, compliance table, budgets, kill switch | Merchant messages go to an in-app inbox only |
| Case store, state machine, approver decisions | |
| Phulwanti voice and chat (ElevenLabs) | |

No recorded or scripted fallbacks: if Bedrock is unreachable, a run fails visibly with the error.

---

## ✿ Roadmap

1. **Read-only replay** of 300 real, de-identified returned files, scored blind. Continue only if at least 25% close with no merchant contact and none are wrongly accepted.
2. **8-week pilot** with a control group; autonomy earned one root cause at a time.
3. **Production:** real source integrations, Aurora/DynamoDB, AgentCore Observability to CloudWatch, India-hosted speech for voice.

---

<p align="center">
  <img src="docs/blossom.png" width="64" alt=""><br>
  Built for <b>Paytm Build for India 2026 · Track 3</b> by Tanmay Sunil Bohra.<br>
  <sub>An independent hackathon project, not an official Paytm product. All merchant data is synthetic.</sub>
</p>
