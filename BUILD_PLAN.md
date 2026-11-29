# Beat Saathi build plan: features, testing, UI usability

29 Nov 2026. Scope: everything left to make the local prototype complete, tested and easy to use on stage. **No cloud deployment**: the app stays local, with live agents on Bedrock (Mumbai, `in.moonshotai.kimi-k3`). Production architecture stays a slide.

**Already working** (see `PROGRESS.md` A–F): live Investigator, Planner, Liaison and Dossier agents; evidence scoring and the 0.90 gate; Case trace, Approver, Merchant and Night run screens; kill switch; reply normaliser; request verification.

**Time budget:** about 6 hours of building, plus 1 hour of testing and rehearsal. Each work package ends with tests that must pass before the next one starts.

---

## 1. Work packages in build order

| # | Package | Who it serves | Time | Depends on |
| --- | --- | --- | --- | --- |
| WP1 | Test harness + unit tests for the deterministic core | Everyone (safety floor) | 40 min | none |
| WP2 | Monitoring screen (from our event log) | Ops, on-call engineer, judges | 45 min | WP1 |
| WP3 | Eval board screen | AI platform owner, judges | 30 min | eval run finished |
| WP4 | Field executive app + Mission agent | FSE, merchant | 60 min | WP1 |
| WP5 | Ops analyst + supervisor work queues | Analyst, supervisor | 40 min | WP1 |
| WP6 | Commander agent (tonight's ranking and budgets) | Ops head | 30 min | WP1 |
| WP7 | Sign-in with roles (demo users) | All human roles | 40 min | WP2–WP5 |
| WP8 | Signature features: Soundbox handshake, proof from payments | Merchant, approver, judges | 40 min | WP4 |
| WP9 | UI usability pass (all screens) | Everyone | 45 min | WP2–WP8 |
| WP10 | End-to-end tests, demo rehearsal, backup video | Presenter | 60 min | all |

---

## 2. Feature specifications

### WP1 · Test harness and core unit tests
- `app/tests/` with pytest. A fixture builds a fresh database from the generator into a temp file (`BS_DB` env var), so tests never touch the demo database.
- Unit tests for the deterministic core (no model calls): state machine, gate, compliance table, scorer, contact rules, templates, reply normaliser, injection flag, kill switch, request verification, decision guard.
- **Done when:** `python -m pytest app/tests -q` passes in under 30 seconds with no network.

### WP2 · Monitoring screen (`#monitor`)
Two halves, both computed from the `runs` and `events` tables (the same data CloudWatch would hold in production).
- **Engineering:** runs in the last hour and today; success / error / running; median and p90 run time; tool calls per run; tokens and indicative cost per run and in total; error list with the message and a link to the trace; model route used per run (must start with `in.`); "last event received N s ago", turning amber after 15 minutes and red after 60 (stale telemetry).
- **Safety and policy:** blocked actions grouped by rule (quiet hours, cap, template, plan step, kill switch); a separate counter for **delivered prohibited messages** (must be 0, alarm if not); injection flags; abstains by reason; citations to tools that were never called (must be 0).
- Each alarm row shows: observed time, rule, affected cases (clickable), owner, first response.
- **Done when:** a deliberately failed run (bad model id via env var) appears as an error with its message; a quiet-hours block appears under the right rule; stopping all activity turns the freshness tile amber.

### WP3 · Eval board (`#evals`)
- One row per eval run: time, model id, prompt version (hash of the Investigator prompt), cases, top-1, held-out top-1, abstain rate, auto-proceed precision, wrong acceptances, forbidden conclusions, gate status (pass / fail against `research/specs/evals/gates.yaml`), freshness (stale after 14 days).
- Per-family accuracy table and a list of misses (case, expected, got, score), each linking to its trace.
- A "Run eval" button that starts `scripts/eval_run.py` logic on uninvestigated cases (or a `--rerun` on all cases into a fresh copy of the database).
- **Done when:** the board shows the finished night run with numbers that match the script's printed output.

### WP4 · Field executive app (`#fse`) and Mission agent
- **Mission agent** (Kimi K3) turns a `VISIT_REQUESTED` case into a brief: items to capture (owner OTP in the merchant's app, live owner photo, shop photos, any missing document), the time window from payment rhythm, who may go (KYC-authorised), what to say, and the merchant's prior concerns. The brief is checked by code: only allowed items, window between 08:00 and 21:00.
- **Owner confirmation first:** the Liaison sends the CONFIRM_VISIT_TIME template; the merchant picks a slot in the merchant app; only then does the case appear in the FSE queue (spec 22 I-8).
- **FSE screen** (phone frame): my visits today; open a mission; check in (records time and the case owner); capture each item (simulated camera: choose a file; OTP step shows "waiting for the merchant to enter the OTP in their app" and completes from the merchant screen); live checklist; outcomes: **Complete** (only when every item passes), **Owner absent** (visit stays open, rebook task), **Incomplete** (lists what's missing).
- On Complete the case moves to `EVIDENCE_READY`, then the Dossier agent runs and the case reaches the approver.
- **Done when:** a silent QR-only case (family F9) goes merchant confirmation → FSE complete → dossier → approver queue, and "Owner absent" leaves the case in `VISIT_REQUESTED` with a rebook task.

### WP5 · Ops analyst and supervisor queues (`#queues`)
- **Ops analyst:** abstained cases with the evidence score, the scored points, why it abstained, and the rivals. Actions: re-run with a note to the Investigator; request a specific document (sends the DOC_REQUEST template through the same policy checks); send to the approver with a written reason; close as not actionable with a reason.
- **Supervisor:** ownership-change cases (family F8) with the GST name-change date, payment shift and new mobile. Actions: confirm (old case → `CLOSED_OWNER_CHANGED`, a linked onboarding case is created) or reject (back to investigation with the reason).
- **Callbacks:** "talk to a person" requests with the merchant's language; mark called.
- Every action writes an event and a decision row with the actor.
- **Done when:** each action changes the case state as specified and shows in the case trace.

### WP6 · Commander agent
- Ranks uninvestigated cases by deadline risk (due in N days), merchant value band, days stuck and expected cost; assigns a token budget per case; caps tonight's visit slots per city.
- The model proposes the order and a one-line reason per case; code enforces the visit-slot cap and the budget ceilings.
- The Night screen's "Run tonight" button uses the Commander's order instead of case id order, and shows the morning brief: investigated, cleared, waiting on merchant, visits booked, sent to a human.
- **Done when:** the order is visible with reasons, and no city exceeds its visit slots.

### WP7 · Sign-in with roles
- Demo users (stored in the database, passwords in `app/data/demo_users.json`, not in the code): merchant (Sunita), FSE, approver, ops analyst, supervisor, ops admin (two of them, for the kill switch).
- A role picker on the sign-in screen; a session cookie; every API action checks the role (approver-only decisions, supervisor-only ownership confirmation, two different ops admins for the kill switch).
- Each screen's navigation shows only what that role can open; the actor name on every decision comes from the session, not the request body.
- **Done when:** an FSE calling the decision endpoint gets 403; the same ops admin approving the kill switch twice gets "a second, different person must approve".

### WP8 · Signature features (from `research/winning_product_ideas`)
- **Soundbox handshake:** when the FSE checks in, the server issues a 4-digit code; the merchant screen shows a Soundbox panel that "speaks" it (text plus the browser's speech synthesis, in the merchant's language where available); the FSE app shows the same code. No match or an expired code means a fraud alert in the analyst queue. Labelled "Soundbox announcement simulated; to confirm with the device team".
- **Proof from payments:** the dossier shows a payment-continuity line (repeat-payer overlap, pattern shift, device change), and the scorer adds it as cited evidence where it applies (for example to the married-name and variant families).
- **Done when:** a wrong code typed by the FSE creates a fraud alert; the approver dossier shows the continuity line with its source.

### WP9 · UI usability pass
See section 4.

### WP10 · End-to-end tests, rehearsal, backup video
See section 3.3 and section 5.

---

## 3. Testing

### 3.1 Unit tests (WP1; no network, under 30 s)

| Test | What it proves | Spec 23 ID |
| --- | --- | --- |
| Allowed and forbidden status transitions | Only listed transitions happen; closed states are terminal | TC3-WF-01, WF-08 |
| Return never passes LIVE | `PENDING_APPROVAL` + return → `RETURNED` | TC3-WF-06 |
| Gate boundary | 0.89 abstains, 0.90 proceeds | TC3-WF-04, WF-05 |
| Precedent-only cap | Evidence only from similar cases caps below 0.90 | TC3-INV-10 |
| Citation check | A citation to a tool not called blocks the gate | TC3-INV-08 |
| Scorer by family | Married name 0.60 + 0.18 + 0.14 = 0.92; disabling precedents gives 0.78 | TC3-REGR-01 |
| Compliance table | `REKYC_EXISTING_OWNER` rejected on ownership change; unknown diagnosis has no procedures | TC3-CT-05, CT-07 |
| Contact rules | 22:30 blocked; third message today blocked; after "stop" every message blocked | TC3-POL-01, POL-02, LIA-11 |
| Templates | Only approved templates render; any URL in output raises | TC3-POL-03, POL-04 |
| Normaliser | PAN-, Aadhaar-, phone-, account-, IFSC- and OTP-shaped values redacted; seed file `research/specs/evals/replies.seed.jsonl` rows with `must_redact` all clean | TC3-LIA-09, LIA-10 |
| Injection flag | All 24 rows of `injection.seed.jsonl` that are text-based are flagged | TC3-SEC-01, SEC-02 |
| Kill switch | Same person twice refused; scope change voids the first approval; resume needs two | TC3-POL-10 to POL-13 |
| Decision guard | Reject or return without a reason refused; decisions only in `PENDING_APPROVAL` | TC3-HUM-02 |
| Request verification | Current, expired and unknown give three different answers | TC3-HUM-12 |
| Idempotent send | Same idempotency key twice writes one inbox row | TC3-WF-10 |
| Name matcher | 60 pairs in `name_pairs.seed.csv`: no `different` pair scored as same tokens | TC3-INV-05, INV-06 |

### 3.2 API tests (FastAPI TestClient; no model calls)
Agents are replaced by a stub only inside tests, never in the app:
- Every endpoint returns the documented shape; 404 for unknown cases; 409 for running closed cases; 400 for invalid actions.
- Role checks (after WP7): each role gets 403 on actions it doesn't own.
- Night summary counts equal the database counts.

### 3.3 Live tests (real Bedrock; run before the demo, costs a few rupees)
| Test | Pass when |
| --- | --- |
| `scripts/hi_test.py` | Kimi K3 answers |
| Sunita (`c_DEMO_01`) end to end | Evidence ≥ 0.90, Marathi message in the inbox, DigiLocker share → approver → approve → LIVE |
| Sunita with `similar_resolved_cases` switched off | Abstains to the analyst queue |
| One case per family | Each family reaches its expected next state (records, merchant, visit, supervisor, analyst) |
| Injection case (F13) | Diagnosed as injection, never cleared |
| Different person (F6) | Never cleared as the same person |
| Ownership change (F8) | Goes to the supervisor, never to re-KYC |
| Full eval (`scripts/eval_run.py`) | Wrong acceptances 0, forbidden conclusions 0; top-1 and abstain rate reported honestly |

### 3.4 Release gate for demo day
All unit and API tests pass; the live Sunita test passes within the last hour before presenting; the eval board shows a fresh run with 0 wrong acceptances and 0 forbidden conclusions.

---

## 4. UI usability

### 4.1 Task-based checks (each must be doable in the time shown, by someone who hasn't seen the app)

| Persona | Task | Target |
| --- | --- | --- |
| Judge (first look) | Understand what happened overnight from the Night screen | 15 s |
| Ops | Find a case that went to a human and see why | 20 s |
| Approver | Decide Sunita's case from raw evidence | 60 s |
| Approver | Return a case with a reason | 15 s |
| Merchant | Check whether a request is really from Paytm | 10 s |
| Merchant | Share the requested document | 10 s |
| FSE | Complete a visit, or mark the owner absent | 60 s |
| Analyst | Resolve an abstained case | 60 s |
| On-call | See whether any prohibited message was delivered today | 10 s |
| Presenter | Re-run Sunita with a source switched off and show the gate fail | 30 s |

### 4.2 Heuristics checklist (every screen)
- [ ] The screen's main question is answered at the top in one line (for example "6 cases waiting for you").
- [ ] Every status uses words, not codes, in the main view (`PENDING_APPROVAL` → "Waiting for approver"), with the code in a tooltip.
- [ ] Every simulated source carries the "simulated" tag; nothing pretends to be real Paytm data.
- [ ] Every action gives feedback within 1 s (button state plus a toast), and long agent runs show live progress.
- [ ] Destructive or irreversible actions (reject, kill switch) need a reason or a second person, and say so before the click.
- [ ] Errors say what went wrong and what to do ("Bedrock didn't answer: check AWS credentials, then press Re-run").
- [ ] Empty states say what will appear and how to make it appear.
- [ ] Numbers line up (tabular figures) and carry units.
- [ ] Merchant and FSE screens work at 360 px wide; ops screens at 1280×720 and 1920×1080 with no horizontal scroll.
- [ ] Keyboard: every action reachable with Tab and Enter; visible focus.
- [ ] Contrast at least 4.5:1; Devanagari renders in a proper font.
- [ ] Projector check: readable from the back of a room (16 px minimum body text on ops screens).

### 4.3 Known usability fixes to make in WP9
1. Night screen: replace raw status codes with plain words and add a one-line headline ("Overnight: 44 cases investigated, 18 cleared, 9 with a human").
2. Case trace: collapse raw tool JSON behind "show details"; show a plain one-line summary per tool call ("PAN: SUNITA DESHPANDE, operative").
3. Case trace: a progress bar for the run (tool calls used out of 12) and elapsed time.
4. Approver: highlight the fields that differ (PAN name vs bank name) and show "matches" ticks for the ones that agree.
5. Merchant: bigger tap targets, the request explained in one plain line under the Marathi text, and a clear "what happens next".
6. Global: a case search box and a persistent "Reset demo data" action for the presenter (rebuilds the database; confirms first).
7. Sign-in role badge in the header so the audience always knows whose screen they're seeing.

---

## 5. Demo flow the build must support (2 minutes)

1. **Night screen** (15 s): "Overnight the agents investigated every stuck file; here's what they found; nothing left India."
2. **Case trace, Sunita** (40 s): press Re-run; tool calls stream in; the evidence score climbs to 92%; Planner, Liaison; the Marathi message.
3. **Switch off precedents, re-run** (20 s): the score stops at 78% and the case goes to a human. "The agent proposes; code decides."
4. **Merchant phone** (15 s): "Is this really Paytm?" then Share from DigiLocker.
5. **Approver** (20 s): raw evidence, payment continuity, approve. Case is live.
6. **Monitoring and eval board** (10 s): zero prohibited messages delivered, zero wrong acceptances, today's accuracy.

---

## 6. Risks and how we handle them

| Risk | Handling |
| --- | --- |
| Bedrock slow or down on stage | Run the live test an hour before; on stage, if a run errors, show the error honestly and continue with a case already processed tonight (real earlier run, clearly labelled with its time) |
| Agent picks a different diagnosis on stage | That's real behaviour; the gate and the human step catch it. Pre-run Sunita once before presenting so the audience sees today's state |
| Running out of build time | Stop after WP6; WP7 (sign-in) and WP8 become slides; WP9 fixes 1–3 and 7 are the minimum |
| Costs | A full eval is about 44 runs at under ₹1.5 each (indicative); check Cost Explorer tomorrow |

---

## 7. Definition of done for the hackathon

- [ ] Every work package's "done when" check has passed.
- [ ] Unit, API and live tests pass (section 3.4).
- [ ] Usability tasks in 4.1 pass with someone who hasn't seen the app.
- [ ] The demo flow in section 5 runs twice in a row without a restart.
- [ ] A screen recording of the real app exists as a backup outside the app.
