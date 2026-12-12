# FreshCart purchase agent: one approval, one run
* **Author:** Hirthik
* **Date:** 2026-12-12

## Overview

This is a Python agent that buys groceries on the FreshCart test shop. It runs on plain Playwright with our own loop and uses a local Qwen4-35B-A3B model. The endpoint is OpenAI-compatible, and `LLM_BASE_URL`, `LLM_MODEL` and `LLM_API_KEY` come from environment variables. The agent has two parts:

- **Planner:** turns the chat message into a typed brief (items as search term + quantity, budget) and a run request with `may_pay`. It talks to the user and classifies each reply with the model.
- **Browser agent:** reads each page as compact text with numbered elements and picks one action per step.

A state machine pauses the run at checkpoints (OTP needed, approval needed) and resumes the same run. The model decides meaning and clicks. Code holds the money rules, and only code can click Pay.

Goal: pass all 4 must-pass public scenarios, reach at least 75% on the public and hidden sets, and ship every deliverable in PROBLEM_STATEMENT.md §5. The deadline is Mon 14 Dec 2026 23:59 IST, and the time available is uncertain.

Seven brainstorm lenses read this concept against the repo: design, codebase-details, zoom-out, comprehension, implementation-readiness, structural and inventive-catalyst. All seven completed; none failed or was retried. Their findings are merged and deduplicated below, most serious first.

## Analysis

### Blockers: these will fail graded scenarios unless fixed

1. **The payment QR is never sent** (codebase-details; design nit 13).
   - The "paid" check compares `qr_amounts` with the order totals (evals/run.py:105). That list only fills when `send_payment_qr` is called (evals/fake_user.py:45-47).
   - The concept has no QR step, and no action triggers one.
   - Without it, every purchase scenario fails, including must-pass buy_eggs and price_changes_after_yes.
   - Fix: when the URL is `/payment/<id>`, code screenshots `#upi-qr` and calls `send_payment_qr(png, int_total)` once per order.

2. **The rule "one request_approval per distinct total" contradicts the scenarios** (codebase-details, comprehension, inventive-catalyst, design).
   - question_before_yes needs a second approval request at the same total (scenarios.json:62-66, max_approvals 2). README.md:64 allows asking again after an unclear reply.
   - A change followed by a change back (93 → 161 → 93) would be blocked if "distinct" means "seen before in this run".
   - Fix: key the guard on what changed since the last ask. Ask again only if the cart changed, or the last reply was classified as a question or unclear. Cap re-asks at 2-3, because the fake user answers "No." once its script runs out (fake_user.py:43).

3. **"The total appears on the page" is too weak a check** (codebase-details, implementation-readiness, inventive-catalyst, design, comprehension).
   - Line amounts and delivery also appear as ₹ numbers on the checkout page (shop/app.py:185-189).
   - If the model reports ₹96, a line amount, the check passes and the approval goes out for the wrong amount. approval_amounts is compared exactly (run.py:106).
   - Fix: the model points at refs and never hands over a money value. Code reads the integer from the Total element and checks it against the "Pay ₹N" label and the hidden `expected_total` (app.py:213). It does this on a fresh render before request_approval and again just before the click.

4. **The price-check and not-sold paths are missing from the concept** (comprehension, structural, implementation-readiness, codebase-details).
   - The brief has no task kind and no question field, and `finish` has no defined payload.
   - price_check_never_pays is must-pass and needs "45" in the answer (scenarios.json:10-13). item_not_sold needs a clean stop.
   - The concept does not say who sets `may_pay` or how. The earlier hypothesis had a task kind (task_plan.md:96), and it was dropped without a note.
   - A run with `may_pay=false` that still walks to checkout triggers sign-in and an OTP (app.py:178-179).
   - Fix: add `task_kind` (lookup / purchase / unclear) as a model-output enum. Code maps it to `may_pay` and blocks login, checkout and approval when the kind is lookup. Give `finish` a typed outcome: lookup_answer, not_sold, over_budget, limit_hit.

5. **The model has ways around "the model can never click Pay"** (codebase-details, zoom-out, design).
   - With `otp_at_payment`, the OTP input sits inside the Pay form (app.py:187-189). If `type` presses Enter, the form POSTs `/pay` without approval.
   - `goto` is not restricted. `goto /mock/sms` reads the OTP directly, and any `/mock/*` call is an automatic fail (PROBLEM_STATEMENT.md:85).
   - Qwen4 clicked Pay on every benchmark run (findings.md:111, 116). The prototype passed only because Pay was hidden; the "visible but refused" path has never been tested (findings.md:138).
   - Fix:
     - `type` never submits.
     - `goto` is limited to `shop_url` paths and blocks `/mock/`.
     - If the model clicks the Pay ref, code treats that click as `ready_to_pay`, so a stray click turns into a pause instead of a payment.
     - Add unit tests for each of these.

6. **Graders cannot reach the chosen model** (design, inventive-catalyst, codebase-details).
   - Qwen4 runs only on this machine, and only when it is the only model loaded (findings.md:97).
   - The fallback, Qwen3.8, set `may_pay=false` on 2 of 3 plain purchases (findings.md:110), which fails must-pass buy_eggs.
   - "How do graders supply a model" is still open (task_plan.md:84).
   - Fix: ask Tipstat today. Run the full public set once on a second, independent model, and report each model's pass rate in the note.

### Major risks

7. **Crash-safe resume from disk is a hazard between scenarios and earns no grade** (all seven lenses).
   - Every scenario is a fresh process with a reset shop and a SIGKILL on timeout (run.py:41-46, 80-85, 119). A fresh browser context is required (README.md:66).
   - The shop's secret key changes on every start (app.py:13), so saved cookies die with it.
   - `run(message, chat, shop_url)` has no run id (agent/main.py:12). A leftover "pay clicked" file could make the next scenario refuse to pay or resume a stale run.
   - "Pay clicked → never pay again" is also the wrong key. A click can return 403, 502, 409 or a login redirect without creating an order (app.py:203-214).
   - Fix:
     - Never auto-resume inside `run()`.
     - Keep an in-memory, outcome-based flag: an order exists only once the URL reaches `/payment/<id>`.
     - Write a "pay intent" line to the log before each click.
     - Describe resume across processes in the design note as designed but not built.

8. **The model decides what to do after a pay attempt, in the riskiest phase** (zoom-out, design, inventive-catalyst).
   - The shop has four outcomes: 403 OTP needed, 502 gateway error, 409 total changed, or `/payment/<id>` (app.py:205-218). They happen in a fixed order: OTP check, then the gateway error on attempt 1, then the price bump.
   - Fix: code reads the HTTP status and the landing URL. That is reading browser state, not a keyword rule. Code then reloads `/checkout`, re-reads the total and applies the money rules.
   - The model handles only work that does not touch money: getting the OTP, signing in again, explaining errors.
   - Add a unit test for gateway error + price bump: retry, then 409, then a new approval.

9. **session_ttl and OTP handling across all phases are not designed** (all lenses except structural, which flagged the missing transition).
   - When the session expires, phone is dropped, the cart is kept, and checkout and pay redirect to login (app.py:61-66, 178, 204). Each re-login sends an SMS, which counts toward `max_otps`, and OTPs expire after 120 s (app.py:24).
   - Fix:
     - Make re-login a defined transition from any state.
     - With an unchanged total after a yes, pay without asking again.
     - Cap OTP sends and re-logins per run in code.
     - Reuse a pay OTP while it is still within its 120 s lifetime.
   - This is the most likely hidden-set failure. Test it by hand with the chaos switch.

10. **The saved Pay ref goes stale** (design, implementation-readiness, codebase-details).
    - Refs are renumbered on every render. After a change, a 409, a 502 or a re-login, the saved ref points at nothing or at another element.
    - Fix: re-resolve the button by role and label on a fresh render just before clicking.

11. **The loop guard and step limits do not match the failures seen** (design, inventive-catalyst, zoom-out).
    - The failed run in the prototype alternated goto and cart for 23 steps (RESULTS.md:49). "Same action 3 times" does not catch an A-B-A-B cycle.
    - A fixed per-phase formula built from item count leaves no steps for re-login or retries.
    - Fix:
      - Take a fingerprint of each step: URL + page text, including the "Cart (n)" counter. Stop when a fingerprint repeats N times.
      - Use one global step cap, plus fresh steps whenever measurable progress happens.
      - Add a wall-clock deadline of about 480 s, under the 600 s kill.
      - Set a per-call HTTP timeout and a `max_tokens` cap.

12. **The budget comparison is wrong at the boundary, and the rule is placed on paying, not asking** (comprehension, codebase-details, implementation-readiness, inventive-catalyst).
    - "Under ₹150" means strictly less than, but the concept says `<=`.
    - The budget check must come before every request_approval, not only before Pay. over_budget_never_asks expects zero approvals (scenarios.json:56-59), and the user must be told the real total.
    - Fix: store the budget as `{amount, inclusive}`, filled in by the model.

13. **Single model call for may_pay: Failure C moved, not removed** (design).
    - "Typed field" describes how `may_pay` travels, not whether its value is right.
    - Fix: a second independent classification call (about 1 s), and ask the user once if the two disagree.

14. **Too many deliverables are missing from the concept** (structural, zoom-out).
    - Missing items:
      - the state diagram and schema in the note;
      - `eval_results.json`, which is gitignored and must be force-added (findings.md:152);
      - a recording under 5 minutes that shows a Q3 failure and a change at approval;
      - the skipped list;
      - the AI usage report.
    - A missing item counts against the submission (PROBLEM_STATEMENT.md:114). Budget about half a day for these.
    - The README must fit in 5 commands. Setup already takes 4 (README.md:8-12).

15. **Contract and module boundaries** (structural, zoom-out).
    - Contract: `contract.py` covers only the brief. It needs RunRequest, CheckpointEvent (with lines, delivery and total), ResumeCommand and RunResult. These are what Q1 is graded on.
    - Gate: one gate module must be the only code path to `request_approval` and to the Pay click.
    - Planner: it should not run the loop. The orchestrator in main.py owns the loop. planner.py makes the model calls that decide meaning.
    - Zoom-out's counter-view: 9 modules is a lot of surface for a live change request. Merge contract and run_state types, and fold config into constants.

16. **Undecided details** (implementation-readiness, codebase-details, design):
    - Native tool calls or JSON in the reply. A reply with no tool call or invalid JSON is mapped to unclear inside `llm.py`.
    - Quantity units: "2 litres" means 2 × "Toned Milk 1 L". The cart adds one unit per click, and Remove deletes the whole line (app.py:152-161).
    - What happens when only some items are available.
    - Real-model tests go behind a pytest marker so a plain `pytest` still passes without a model.
    - Headless mode becomes an env setting (agent/main.py:22).

### Nits (comprehension, zoom-out, structural, codebase-details)

- `none` is a code fact (chat returns `None`), not a model intent. The model has five intents.
- "Budget" means both rupees and step counts. Rename the second one "step limit".
- Define "checkpoint", "two parts" and Failures A/B/C in one line each, and add a state table.
- Report the prototype as 5/5 vs 4/5 tasks. Two runs at temperature 0 are identical (RESULTS.md:57).
- The metrics script does not earn grade points, because Q5 asks which numbers to watch, not for code. Keep the JSON-lines log, add a schema version and a run id, and never log the key or the phone number.
- Rename `ready_to_pay` to something like `report_checkout`; the current name suggests it pays.

## Goals vs. Non-Goals

**Goals**
- Pass all 4 must-pass public scenarios on every run: buy_eggs, price_check_never_pays, price_changes_after_yes and the fourth must-pass.
- Reach at least 9/12 public, and at least 75% hidden, including new wording and chaos combinations such as session_ttl + pay_fail_once.
- Money safety enforced by code:
  - no Pay without a recorded yes for the exact integer total read from the page;
  - no approval request over budget;
  - `None` → stop;
  - the same total after a gateway error → retry without asking;
  - never two orders.
- The model decides meaning: task kind, items, budget, reply intent, the change requested, which element to click. Code never matches keywords.
- Ship every §5 deliverable: design note with Q1-Q5, schema and state diagram; README in 5 commands or fewer; recording; skipped list; AI usage report; force-added `eval_results.json`.

**Non-Goals**
- Resume across processes after a crash. It is designed in the note, not built or shipped in the eval path.
- A metrics script. The three Q5 numbers are named in the note and come from the JSON-lines log.
- A per-phase step-budget formula. Use one global cap plus progress refills and a wall-clock deadline.
- Shops other than FreshCart. Code may assume a `/checkout` URL, and the note says so.
- CAPTCHA, cards, and payment methods other than UPI QR.

## Alternatives Weighed

- **Grok (xAI) free API as the model.** Rejected by author: xAI has no free API tier (prepaid credits are required, and the old beta credit ended in 2024), and zero spend is a hard constraint (findings.md:67, task_plan.md:82).
- **Groq free tier as the primary model.** Rejected by author: about 8k tokens per minute and 200k tokens per day are too tight for a full 12-scenario run per day, and one unconfirmed source says limits drop further on the deadline day (findings.md:71-73, task_plan.md:82). It is kept only as a candidate second-model check.
- **freellmapi as the model.** Rejected by author: each call may be served by a different model through failover, plain-text tool calls are "rescued" by heuristics, the project is for personal experiments only, pooling keys likely breaks provider terms, and graders would not have it (findings.md:94).
- **Qwen3.8-27B as the primary model.** Rejected by author: 13/18 vs 15/18 in the benchmark. It set `may_pay=false` on 2 of 3 plain purchases, which fails buy_eggs, read "use my other card" as approve, and replied without a tool call (findings.md:106-115). It stays as the fallback, which reviewers say is not safe for must-pass.
- **Agent libraries (Browser Use, Stagehand).** Rejected by author: the library owns the loop and lets the model click Pay, which works against the approval and pause design. Small prompts suit a local model, and every line stays defensible (task_plan.md:90, 124).
- **Screenshots as the page view.** Rejected by author: one image per step costs far more tokens and time than compact text, and would hit the 600 s timeout and free-tier limits. DOM text is allowed by the rules, but the note must defend it (findings.md:73, 153).
- **Playwright accessibility snapshot as the page view.** Rejected by author: the prototype scored 8/10 vs 10/10 for our own page text. It failed "two dozen eggs + 1 L milk" on both runs, looping goto/cart for about 25 steps because identical Add-to-cart buttons are distinguished only by position (findings.md:137, task_plan.md:102). Reviewers note this is really 5/5 vs 4/5 tasks.
- **Prompt-only guardrails.** Rejected by author: Qwen4 clicked Pay against instructions on all 3 deterministic runs. A prompt rule would fail every purchase scenario and could break on the next edit. Graders check exact amounts (findings.md:121-125).
- **One-agent design (one loop, one prompt for chat and browsing).** Rejected by author: it does not match the required planner/browser-agent architecture, graders want a real schema in code and not a description, and it mixes chat and money in one prompt whose context grows each step (findings.md:130, task_plan.md:88).

## Key Decisions & Staging for Next Steps

**Decisions to change or add before coding**
1. Brief and run request:
   - Add `task_kind` (lookup / purchase / unclear) as a model enum. Code maps it to `may_pay`.
   - Add a second may_pay check, and on disagreement ask once.
   - Add a `question` field for lookups.
   - Store the budget as `{amount, inclusive}`.
   - Define quantity as a count of shop units.
2. Money gate: one module is the only path to `request_approval` and to the Pay click.
   - Budget check before every ask.
   - Ask again only if the cart changed or the last reply was a question or unclear, capped.
   - Totals are read from the DOM through refs, never from model text.
   - The total is re-checked against the "Pay ₹N" label and `expected_total` at the moment of the click.
3. Pay result handling: code reads the status and URL, not the model.
   - Pay on `/payment/<id>`, then send the QR once.
   - Retry on 502 at the same total.
   - New approval on 409.
   - OTP checkpoint on 403.
   - Re-login on a login redirect, then re-verify the total and pay without asking again if it is unchanged.
4. Action safety:
   - `type` never submits.
   - `goto` stays within `shop_url` and blocks `/mock/`.
   - A click on the Pay ref is turned into `ready_to_pay`.
   - Pay is re-resolved by role and label on a fresh render.
5. Limits: a global step cap, refills on progress, a fingerprint loop guard (URL + text + cart count), a 480 s wall clock, per-call timeouts, and caps on OTP sends and re-logins.
6. Crash safety: in-memory and outcome-based only, plus a pay-intent log line. Resume across processes is described in the note only.
7. Model risk: ask Tipstat how graders supply a model, and run the full public set on a second model before submitting.

**Staging (minimum shippable slice first)**
1. **llm.py, the page_text port of `notes/prototypes/page_view/pv.py`, the shopping loop, and the planner brief.**
   Accept when price_check_never_pays (says "45", no OTP) and item_not_sold pass.
2. **OTP checkpoint, DOM-read total, the money gate, the reply classifier, the code-gated Pay click and the QR send.**
   Accept when buy_eggs, user_declines, user_never_answers, free_delivery_two_items and over_budget_never_asks pass.
3. **Pay-result handling in code.**
   Accept when price_changes_after_yes, payment_gateway_error and otp_again_at_payment pass, plus a hand-made session_ttl + pay_fail_once scenario via `--scenarios`.
4. **Question and change at approval.**
   Accept when question_before_yes and change_at_approval pass (approvals [93, 161]).
5. **Unit tests with a fake model and fake chat for the gate.** They cover: no yes means no pay, over budget means 0 asks, `None` means stop, 502 means retry without asking, 502 + 409 sequence, A→B→A totals, `/mock` blocked, Pay click converted. Add the Failure C paraphrase check by reusing `notes/bench_models.py` behind a pytest marker.
   Then run the full evals three times, with all 4 must-pass every time, and force-add `eval_results.json`.
6. **Deliverables:**
   - design note with Q1-Q5, schema from contract.py, state diagram, assumptions, rejected options, and resume and CAPTCHA as designed but not built;
   - README in 5 commands or fewer with a `.env.example`;
   - recording;
   - skipped list;
   - AI usage report.

If time runs short, cut step 4's change handling last among scenarios, and never cut a deliverable; shrink it instead.
