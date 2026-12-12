# Task Plan: FreshCart purchase agent — one approval, one run

Durable roadmap for the Tipstat/Ozyn take-home. Any agent resuming this work: read this file, then findings.md, then progress.md.

## Goal

Submit by Mon 14 Dec 2026 23:59 IST: a working Playwright + LLM agent in `agent/` that passes the public evals (all must_pass + >=9/12) and the hidden set, plus every deliverable in PROBLEM_STATEMENT.md §5.

## Next Step

2026-12-13 (Session 3, Claude Code, Opus 5.5). EGM review of the design note is CONCLUDED (Stages 5–9, interactive, all rubrics; user concluded at the Stage 9 gate). Phase 2 complete.
- Graded note: `docs/designs/purchase_agent.md` (3 pages at 10.5 pt; 4 at 11–12 pt). It is authoritative. Companion: `docs/designs/purchase_agent_context.md` (problem, goals, alternatives, skipped, limits, results). `docs/designs/purchase_agent_full.md` is OLDER background, superseded where different; do not copy behaviour from it. Root `design_draft.md` / `design_context.md` are synced working copies.
- Review record: `docs/designs/review/` (zoom_out, comprehension, critic r1/r2, intermediate_zoom_out, implementation_readiness, goldfish_review_report.md = all resolutions).
- State diagram: `docs/diagrams/state_diagram.pdf`, generator `docs/diagrams/make_state_diagram.py` (edit hand-placed coordinates if the Mermaid block changes).
- HANDOFF 2026-12-13 (from Claude Code, Opus 5.5): the user wants ANOTHER AGENT to implement. Start here:
  0. Taking over: Antigravity (user's choice). The plan header names superpowers skills; if they are not available, follow the tasks step by step as written. planning-with-files hooks do not run there: update this Next Step and progress.md by hand after each task.
  1. Execute `docs/designs/purchase_agent_impl_plan.md` Tasks 0–9 in order (TDD; each task has files, signatures, failing tests, commands). Recommended: native execution (one agent does all tasks, one whole-branch review at the end); the tasks depend on each other's interfaces.
  2. User decisions already given (2026-12-13): Task 0 `git init` + baseline commit is APPROVED; commits per task are fine. `LLM_BASE_URL`, `LLM_MODEL`, `LLM_API_KEY` are in `~/.zshrc` (verified: base URL /models answers HTTP 200 with the key); run shells with `source ~/.zshrc` (non-interactive shells do not load it). Local model server: oMLX on 127.0.0.1:9000, must be running for Tasks 8–9. The user asked to allow pytest / `python -m evals.run` / `.venv/bin/python` / git without prompts: set that in your own tool's permission settings (not done here).
  3. Work unattended. STOP and ask the user only if (a) a fix would change a design decision in `docs/designs/purchase_agent.md` (money, approval or OTP rules), or (b) a must-pass eval still fails after a real debugging attempt. Log everything else in `progress.md`.
  4. Keep the Mac awake; full eval runs use the real model and take long.
- Harness facts that constrain the code (verified): FakeUser.request_otp crashes the grader (IndexError) if no SMS was sent yet → only raise NeedOtp after /verify or the /pay/otp redirect; agent_host fails a scenario on any exception escaping run(); FakeUser.ask never returns None ("Sorry, I have nothing to add."); 409/502/403 pages all at /pay → read the response status; never reload after a POST.
- User to-do: send the email drafted in notes/email_tipstat_model.md.

## How to resume in any tool (Claude Code, Antigravity, a local model)

1. Read, in order: this file → `findings.md` → `progress.md` (last entry first). Do not trust chat memory; trust these files.
2. Work from `## Next Step` above. Update it whenever the immediate action changes.
3. After each meaningful step, append to `progress.md` (date, tool/model, what was done, test results with the command run, what is still unverified).
4. Tick a checklist box only after verifying it. Keep each `### Phase N` with exactly one `**Status:**` line.
5. Outside Claude Code the planning-with-files hooks do not run: re-read this file yourself before each big decision.
6. EGM: see "EGM in other tools" in `findings.md`. Goldfish reviews need a fresh-context subagent tool; without one, skip them and log that in `progress.md`.
7. The folder is not a git repo. Before big edits, consider `git init` + a commit so another tool can see diffs.
8. Never read `shop/app.py` data from the agent, never call `/mock/*` from `agent/`, keep API keys in env vars.

## Current Phase

Phase 3

## Phases

### Phase 1: Requirements & Discovery

- [x] Read README, PROBLEM_STATEMENT, shop, chat, evals, tests (summary in findings.md)
- [x] Install tooling: EGM (already installed), planning-with-files (installed 2026-12-12; active from next session)
- [x] Resolve Key Questions with the user (EGM brainstorm Step 1) + technical grilling
- **Status:** complete

### Phase 2: Design (Elephant-Goldfish Model)

- [x] EGM brainstorm → `concepts_brief.md` (Goldfish multi-lens review, Opus, 7 lenses, 2026-12-12)
- [x] EGM draft → `docs/designs/purchase_agent.md` (4 pages) + `purchase_agent_full.md` + `purchase_agent_context.md`; Step 6 reconciled with user 2026-12-13
- [x] EGM review/resolve → `docs/designs/review/goldfish_review_report.md` (Stages 5–9 done and concluded by the user 2026-12-13)
- **Status:** complete

### Phase 3: Implementation

- [x] Implementation plan written: docs/designs/purchase_agent_impl_plan.md (2026-12-13); tasks below map to plan Tasks 1–9
- [ ] Contract types (TaskBrief / RunResult) + planner (LLM)
- [ ] Browser agent loop (Playwright, DOM/screenshot → LLM → action)
- [ ] Approval state machine + LLM reply classifier (yes/no/change/question/none)
- [ ] Guards: total re-check vs approved total and budget; never pay if may_pay=false
- [ ] Failure handling: price change, gateway error, OTP at payment, session expiry, no answer
- **Status:** in_progress

### Phase 4: Testing & Verification

- [ ] Unit tests for guards/state machine (failures A, B, C regression tests)
- [ ] `python -m evals.run` → eval_results.json, >=9/12 and all must_pass
- [ ] Paraphrased extra scenarios (hidden-set robustness)
- **Status:** pending

### Phase 5: Delivery

- [ ] Design note (2–4 pages) with schema, state diagram, Q1–Q5
- [ ] README runnable in <=5 commands; skipped-list; AI usage report
- [ ] Screen recording <5 min; email to praneeth@tipstat.com
- **Status:** pending

## Key Questions

Asked to the user on 2026-12-12 (EGM brainstorm Step 1, open-ended, no multiple choice). Still UNANSWERED:

1. Model & key: which LLM provider/model, is the key in an env var? (cost/latency across 12 scenarios × many steps × reruns, 10-min timeout each)
2. Browser agent generality: generic look-and-click agent vs. a small set of shop-level tools (search/add/checkout/pay) that still read the real page? Trade-off: realism vs. reliability / "not really using the browser" risk.
3. Planner + browser agent as two real LLM roles with a schema between them, or one agent with the contract only in the design note?
4. Agent library (Browser Use / Stagehand) or plain Playwright loop? (Elephant's bias: plain Playwright — the hard part is the approval state machine.)
5. Hours available and cut order if time runs short (design-note depth, recording, hidden-set paraphrase tests).
6. Author name for design docs (folder is not a git repo).

After answers: present the EGM readiness gate (anchored hypothesis, 2–3 sentences) → on confirm, spawn `egm:egm-synthesizer` in BRAINSTORM mode (process in ~/.claude/plugins/cache/egm/egm/0.1.1/skills/egm-brainstorm/SKILL.md) → write `concepts_brief.md`.

### Answers so far

- Q1 (2026-12-12): user proposed Grok's free API. Finding: no free tier exists (see findings.md "LLM provider research"). User then chose Groq (groq.com) free tier; zero spend is a hard constraint. Implication: token budget (≈8k TPM, ≈200k tokens/day, unverified) drives the design; keep the provider swappable via env vars (OpenAI-compatible base URL + model). Revised same day: Groq limits too tight; primary = local Qwen on oMLX (port 9000), pending a benchmark of Qwen3.8-27B-4bit vs Qwen4-35B-A3B. freellmapi rejected as primary (model switching, ToS, graders lack it). Benchmark done (findings.md): Q1 DECIDED = local Qwen4-35B-A3B on oMLX (primary), Qwen3.8-27B (fallback), via env vars LLM_BASE_URL / LLM_MODEL / LLM_API_KEY. Next: Q2.

- Q2 (2026-12-12): user: "provide appropriate guardrails; an agent can be made trustable with proper guardrails." Open follow-up: which guardrails are code-enforced vs prompt-only (prompt rules are what failed in A/B/C). Also raised: graders must run the agent with their own model; ask Tipstat how they supply a model.

- Q2 DECIDED (2026-12-12): the split. Model decides meaning (task kind, may_pay, items, budget, reply intent, requested change, answers to questions, which element to click). Code enforces money rules: no Pay action exposed to the model; pay only if may_pay AND a recorded "approve" for this exact integer total AND total <= budget; request_approval once per distinct total; None reply → stop; retry same total without re-asking; step/time limit. Prompt rules guide everything else. Rationale in findings.md "Prompt rules vs code rules".

- Q3 DECIDED (2026-12-12): Option A. Planner and browser agent are two separate parts in one process with a typed contract: TaskBrief in; browser agent pauses at checkout with an "approval needed" event (exact total, lines, delivery) and resumes in the same run with the planner's decision. The pause event must carry the page facts the planner needs to answer questions.

- Q4 DECIDED (2026-12-12): plain Playwright with our own loop: page → short text with numbered elements → model picks one of click / type / goto / done → execute → repeat. The Pay button is left out of the model's choices; pausing at checkout is ours to control. No Browser Use / Stagehand.

- Q5 DECIDED (2026-12-12): hours unknown; user will try. If time runs short, lower priority for recording (5), skipped list (6), AI usage report (7) — shrink them, never drop them (a missing item counts against us). Keep progress.md/findings.md detailed: they are the raw material for the AI usage report and the skipped list.

- Q6 DECIDED (2026-12-12): author name on design docs = Hirthik.

All 6 Key Questions answered. Anchored hypothesis (for the EGM readiness gate): A two-part Python agent on plain Playwright: a planner (local Qwen4 via an OpenAI-compatible endpoint) turns the chat message into a typed brief (task kind, items, budget, may_pay); a browser agent works FreshCart from short page text with numbered elements and pauses at checkout with the exact total, and the planner reads the user's reply (yes / no / change / question / none) and resumes the same run. The model decides meaning; code holds the money rules (no Pay action for the model, pay only on a recorded yes for that exact total within budget, one approval per distinct total).

## Technical decisions (grill-me, 2026-12-12)

1. Pause/resume: an explicit state machine. One run object with named states (shopping, waiting for OTP, waiting for approval, paying, done/stopped). The browser agent works until a checkpoint and returns an event; the planner handles it and calls the agent again. OTP requests also go through the planner (the user talks only to the planner).
2. Brief items: a structured list (search term + quantity per item), plus budget_inr and may_pay. The browser agent's goal is "make the cart match this list"; a change at approval = a new list.
3. Page view: prototype DONE (notes/prototypes/page_view/RESULTS.md): own page-to-text 10/10, accessibility snapshot 8/10 (fails 'two dozen eggs' both runs: loops instead of clicking Add to cart again). DECIDED: own page-to-text with numeric refs.
4. Checkout total: the model reports the total it sees; code checks that exact amount appears on the page as the total before asking for approval.
5. Pay button: the model points to it (action 'ready_to_pay(ref, total)'), code saves the ref and pauses; only after a recorded yes does code click it. Consequence: the Pay button must stay VISIBLE in the element list but marked not-clickable; code refuses any click on it. (Supersedes 'remove Pay from the list'.)
6. After a pay attempt: the model reads the result page, classifies what happened and decides the next best step (real-world issues can't all be predicted in code), with prompt guardrails for these cases. Code still gates money: a retry of Pay is allowed only if the page total equals the approved total; any new total goes back through budget check + a new approval; no pay without a recorded yes.
7. Question as approval reply: the planner answers it from the checkout facts (e.g. delivery ₹25), then calls request_approval again with the same total.
8. Change at approval: the model reconciles the cart itself (gets the new list + current cart). It edits the cart on the page if it can, or navigates to another page (search, cart) if needed, staying within the shop/task scope. Then back to checkout; the new total goes through budget check + a new approval.
9. Crash after yes: save run state to a small JSON file after key steps (brief, approved total, pay clicked?, order id, browser storage state). On restart: if Pay was clicked → never pay again, check the order/payment page; if not → re-check the total, pay without re-asking if unchanged, else re-approve. Note: a restart needs the saved cookies (Playwright storage_state) or a new sign-in/OTP.
10. Limits (CONFIRMED by user after re-ask): step budget per phase, DYNAMIC from the brief, computed by code (never by the model): to-checkout budget ≈ (fixed overhead ~8 + total units) × ~2.5 (prototype: 1 unit 9 steps, 2 units 10, 3 units 11); separate small budgets after each order change and for handling a pay result; stop if the same action repeats 3× on an unchanged page. On limit: stop cleanly, never pay, tell the user. Constants in one config spot, env-overridable, justified by prototype data in the design note.
11. Testing: both kinds. (a) Fast unit tests with a fake model + fake chat for the state machine and money rules (no pay without recorded yes, one approval per distinct total, yes → same run pays with no new sign-in = Failures A/B, None → stop, budget). (b) Real-model checks on paraphrased messages/replies (price-check wordings never get may_pay = Failure C; reply intents). Then the full eval run.
12. Layout (only hard rule: run() in agent/main.py, python -m agent.main works): agent/main.py, contract.py (brief + event types), planner.py, browser_agent.py, page_text.py (+ JS), run_state.py (state machine + saved state), money_rules.py (all code guards), llm.py (client from LLM_BASE_URL/LLM_MODEL/LLM_API_KEY), config.py (budgets/limits). Tests in tests/.
13. Run logs: one JSON-lines log per run (state changes, model calls with secs/tokens, actions, approvals asked + amount, reply intent, guard results, outcome) + a metrics script that computes the 3 starred numbers and the money-safety zeros from eval runs. Numbers catalogue in findings.md.
14. Derived from grader clues (not separately asked): may_pay lives as a typed field on the RUN REQUEST (brief says agents talk via the brief + 'a few fields on the run request'); approval summary always lists items, delivery and total; approval amount is an int; phone from chat.profile; no unnecessary ask() calls; handle session expiry by re-login; eval_results.json must be force-added (gitignored). Model client: small urllib client, no new dependency.
Grilling complete 2026-12-12.

## Goldfish objections — resolutions (2026-12-12)

(filled in as the user decides; objections listed in concepts_brief.md)
- Accepted as fixes (no conflict with user decisions): #1 send QR, #3 stronger total check, #4 price-check/not-sold paths + task kind, #5 close Pay bypasses (Enter in OTP field, /mock URLs), #9 session expiry/OTP everywhere, #10 cycle detection + 480 s clock + call timeouts, #11 strict budget '<' before every ask, #12 deliverables + contract types.
- #8 DECIDED: code first, model as fallback after a pay attempt (code handles 403/502/409, login redirect, /payment/<id>; anything unrecognised → model decides under money rules). Supersedes grill decision 6.
- #7 DECIDED (user, 2026-12-12): no disk-saved state / crash resume. State stays in memory (needed anyway: approved total, asked totals, paid flag). Design note Q3 still walks through crash-after-yes concretely (what would be saved: approved total, cart, order id; before re-paying check the shop for an existing order → never pay twice; same total → no re-ask; changed total → re-ask). SKIPPED LIST entry: 'Crash recovery across restarts — skipped because the evals never restart a run; a real deployment needs it; planned for later.' Supersedes grill decision 9.
- #2 DECIDED, REVISED by user 2026-12-12: re-ask approval only if cart/total changed since last ask, or last reply was question/unclear. NO count cap. Stop on no progress: no answer (None); reply classified 'moved_on' (off-topic, 'nothing to add', 'forget it'); same/equivalent unclear reply twice. Each re-ask gets easier (2nd offers explicit 'yes to pay ₹N / no to cancel / tell me what to change'). Casual yes/no ('ok', 'nah') are clear, never re-asked. Backstop = run wall clock only. Gateway 502 retry: at most 2, then stop (user approved in §7). Skipped list + non-goals: 'endless waiting/reminders until decisive answer — skipped, controlled test env'.
- #6 DECIDED: generic OpenAI-compatible client configured only by LLM_BASE_URL, LLM_API_KEY, LLM_MODEL (no provider-specific code); README shows examples for common providers. User emails Tipstat to ask which model graders use (draft: notes/email_tipstat_model.md, user sends it). All objections resolved 2026-12-12.

## Decisions Made

| Decision | Rationale |
|----------|-----------|
| Plan with EGM (elephant drafts, goldfish reviews) | User request |
| Persist state in task_plan.md / findings.md / progress.md | User may hand off to a different agent |
| Model: local Qwen4-35B-A3B on oMLX, swappable via LLM_BASE_URL / LLM_MODEL / LLM_API_KEY | Zero spend; benchmark 15/18, ~1 s/call, deterministic |
| Two parts (planner, browser agent) with a typed contract; browser agent pauses at approval and resumes | Matches brief, real schema in code, fixes Failure A/B by construction |
| Plain Playwright + own small loop (no agent library) | Library lets the model click Pay and owns the loop (fights Q2/Q3); small prompts for local model; every line defensible |
| Model decides meaning, code holds money rules | Grader checks exact amounts; keyword rules auto-fail; Qwen4 clicked Pay when nothing forbade it (ban not measured); a prompt edit can undo a prompt rule |

## Errors Encountered

| Error | Attempt | Resolution |
|-------|---------|------------|
| EGM skills not exposed as /egm:* in this session | 1 | Following SKILL.md files in ~/.claude/plugins/cache/egm/egm/0.1.1/skills manually |
