# Build progress

Whoever builds (Claude Code, Codex or Antigravity): follow `app/BUILD_PLAN.md`, and tick a step with `- [x]` the moment its "done when" check passes. The handoff hook reads this list. No cloud deployment.

- [x] A · Scaffold: FastAPI backend in app/server, static UI in app/web, served at http://127.0.0.1:8000
- [x] B · Data: seeded synthetic universe with planted causes and hidden gold labels (164 merchants, 44 cases, 1,987 precedents)
- [x] C · Night run screen from live database counts, kill switch with two approvers
- [x] D · Live Investigator on Bedrock (Kimi K3), evidence scoring and 0.90 gate, Planner, Liaison, Dossier, streamed to #case (c_DEMO_01 scored 0.92)
- [x] E · Approver queue and dossier; reject or return needs a reason
- [x] F · Merchant app: Marathi request, DigiLocker share, request verification, talk to a person, stop, reply normaliser
- [x] WP1 · Test harness + unit tests for the deterministic core (pytest, no network, under 30 s)
- [x] WP2 · Monitoring screen #monitor: engineering health + safety and policy, stale-telemetry alarm
- [x] WP3 · Eval board #evals from the night run, gates from gates.yaml
- [x] WP4 · Field executive app #fse + Mission agent; owner confirmation before a visit; complete / owner absent / incomplete
- [x] WP5 · Ops analyst and supervisor queues #queues with their actions
- [x] WP6 · Commander agent ranks tonight's cases; visit-slot cap enforced in code
- [x] WP7 · Sign-in with roles; role checks on every API action
- [x] WP8 · Soundbox handshake + proof-from-payments evidence line
- [x] WP9 · UI usability pass (BUILD_PLAN section 4)
- [ ] WP10 · End-to-end tests, two rehearsals, backup screen recording  (live e2e: 4 flows, all pass via scripts/e2e_live.py; rehearsals + recording are for the presenter)
- [x] WP11 · Business dashboard (#dashboard), light CRM layout with sidebar, data & budgets screen (#data)
- [x] WP12 · Budgets enforced in code (₹3 per case, ₹75 per 24 h), next-step owner + overdue on every case, cached tokens counted in cost
- [x] WP13 · Separate phone apps: merchant app at /m (super-app home layout), field app at /f; Soundbox code never reaches the field app
- [x] WP14 · Saathi helper (chat live; voice via ElevenLabs once a key is in app/.env) + 72-hour reminder timer with simulated clock
- [x] WP15 · Call Saathi: live ElevenLabs voice agent (Claude Haiku 5.5 on ElevenLabs, outside India, status words only); call screen; transcript lands in chat; tools run through our server
- [ ] WP16 · Optional second workflow: Soundbox replacement (research note 4)
- [x] P0-1 · Case recovery: blocked outreach never makes the merchant owner (kill switch -> PAUSED, rules/template -> analyst, quiet hours -> deferred); dossier retries only itself; crashed runs -> named owner (tests/test_recovery.py)
- [x] P0-2 · Background scheduler in the server (reminders every minute, abandoned runs after a 20-min lease, optional night run via BS_NIGHT_HOUR; BS_SCHEDULER=0 to disable on a second server); reminders cancelled when their request expired or was replaced
- [x] P0-3 · Saathi output guard in code (links, ID numbers, approval claims, off-app channels, asking for OTP/PIN) on chat replies and call transcripts; call discloses it is an AI; live get_submission_status tool
- [x] P0-4 · Injection defence: NFKC + hidden characters stripped, Hindi/Marathi/Hinglish patterns, strict scan on every tool result; red team 24/24 seeds stopped (server/redteam.py, /api/redteam)
- [x] P0-5 · Visit proof matches the shop: Soundbox shops hear a code; QR-only shops confirm the named visitor in their app; field app never gets a code
- [x] P0-6 · Asymmetric safety: sold-shop evidence >= 0.60 -> supervisor; injection or possible different person -> fraud queue
- [x] P1 · Evidence pack (scripts/evidence.py, no model calls): rules baselines, Paytm-data ablation, gate sweep, planner route check; scorer made cause-specific (trade name and name-variant rules)
- [x] Marriage-certificate check (server/certs.py): 6 code checks link the PAN name to the married name; failures go to an analyst (+ fraud if names or birth date differ); shown to the approver and in the trace; admin demo buttons for forged certificates
- [ ] Restart live servers onto this code (after the mentor demo), then one clean in-process eval run and the live e2e test
- [ ] Copy/deck: "Diagnose before you dispatch", Q2 FY27 numbers, claims with denominators
- [x] Renamed to Blossom (agent suite) with Phulwanti as the merchant voice; flower-eyed avatar (web/avatar.js); icons aligned
- [x] Agent presence on the dashboard (/api/activity), Agent traces screen (/api/traces), Paytm-consistent theme (web/theme.css)
- [x] Run report: Excel + ElevenLabs audio emailed via SES after each night run and from the dashboard (server/report.py); SES identity verified
- [x] Prepare demo (one live case per root cause, then report) at /api/admin/demo-prep
- [x] Deployed to EC2 Mumbai with HTTPS: https://blossom.tanmaybohra.com (backup https://3-109-35-208.sslip.io, Elastic IP 3.109.35.208) (instance i-00e3f7697739f33ae; PIN = DEPLOY_PIN in app/.env); redeploy via scratchpad redeploy.py pattern (S3 zip + SSM restart, data kept)
- [ ] Final deck polish against "The Last Boring Slide" reference; rehearsal and backup recording
- [x] Blossom 3D flower mascot in the merchant helper and call screens, with five pink petals around a peach face, full rotation, call expressions, and three transparent PNG exports in `web/blossom/`

