# Stage 5: Initial Zoom Out Review

* **Target:** `docs/designs/purchase_agent.md` (whole file; no implementation-plan section)
* **Date:** 2026-12-13
* **Reviewers:** egm-zoom-out (Opus), egm-inventive-catalyst (Opus, Mode: REVIEW), fresh context
* **GoldfishContext:** purchase_agent_context.md, PROBLEM_STATEMENT.md, chat.py, shop/app.py, evals/scenarios.json, evals/fake_user.py

## Part 1: Zoom Out (egm-zoom-out)

**Verdict:** Approve once the Major findings are fixed.

The design addresses the root cause (code, not prompt wording, decides whether and when a run may pay). It fits the problem statement's two-agent setup with a brief plus run-request fields, and it answers Q1–Q5 directly with a real schema and state machine. Nothing in the codebase overlaps the proposed parts; `notes/bench_models.py` is already reused. The findings below are about clarity, internal consistency and a few spots of extra mechanism; none challenges the core idea.

### 1. Major: who calls `request_approval` is contradictory
Lines 20 and 145 say only the money gate (`money_gate.py`) may call it; lines 17 and 108 say the planner calls `chat.request_approval(121, summary)`. This is the design's main boundary. **Fix:** one split (e.g. the planner writes the summary text, the gate makes the call with the total it verified) and make lines 17, 20, 108, 145 agree.

### 2. Major: 502 retry vs "Pay clicked without confirmation → unknown, never retried"
A 502 after Pay is literally "Pay clicked, no confirmation", yet line 136 retries it while line 130 says that case is never retried. The real distinction: an explicit gateway-error page is a known failure (in `shop/app.py` 207–209 the 502 returns before any order exists); a missing or unreadable response is `unknown`. **Fix:** define "known not paid" (explicit 502 or 409 page) vs `unknown`. Also the diagram has no `Paying --> Stopped` edge for "retries used up".

### 3. Major (YAGNI): two "independent" task_kind calls
The context file reports temperature-0 runs were identical, so two calls with the same prompt are not independent: they will almost always agree, adding latency for nothing. **Options:** say what makes them independent (different framing or model), or use one call with an explicit "can't tell" option (the Failure C protection comes from code setting `may_pay` and the gate). If kept, defend in one sentence with evidence.

### 4. Nit: overlapping limits; detail too fine for a 2–4 page note
Five mechanisms bound runaway runs. Progress top-ups make the step cap soft (any page-loading loop refills it), leaving the loop guard and wall clock as the real bounds; a fixed cap sized for the largest scenario plus the clock is easier to reason about. Items like "`type` never presses Enter", "`goto` refuses `/mock/`", "re-found by role and label" are implementation rules for the full doc or code. **Fix:** cut line 64 to one sentence.

### 5. Nit: `ChangeOrder(items)` full list or delta?
"Make it 2 litres" reads as a replacement, "add a bread too" as an addition. **Suggestion:** `ChangeOrder` carries the full new item list; the agent reconciles the cart to it.

### 6. Nit: name the pause mechanism
Chat calls block and everything is one process, so it is a plain synchronous step loop: the agent returns an `Event`; `resume(command)` continues. Say so in one clause so readers don't imagine concurrency.

### 7. Nit: gate refusal on a lookup has no checkout to return to; triple total check
If the gate refuses because `may_pay` is False, the run should end `stopped`/`answered` as a guard block. The gate checks three readings of one number; the shop already enforces `expected_total` server-side with 409 (`shop/app.py` 213). **Simplification:** approved amount vs one page reading plus the Pay label; let 409 be the final check.

### 8. Nit: pay-intent line purpose; `/checkout` assumption placement
Say the pay-intent line is for audit now and recovery later. The `/checkout` assumption belongs with stated limits in the context file, not the safety paragraph.

### 9. Nit: the note does not stand alone
It never restates Failures A, B, C. A one-line gloss each (~3 lines) makes it readable alone; make clear which file is the graded note.

### 10. Nit: Q5 dilution
Q5 asks for 3 numbers; the section adds proxies, four always-zero invariants and four supporting metrics. Keep the table; shrink "Always zero" and "Supporting" to one sentence or move them to the full doc.

**Root-problem and alignment check: passes.** Scenario totals (121, 65, 133→143, 93→161) match scenarios.json and FreshCart pricing; the re-ask policy fits the starter rule; 480 s sits under the runner's 600 s timeout (`evals/run.py` line 35).

## Part 2: Inventive Catalyst (egm-inventive-catalyst)

**Verdict:** The core architecture removes the main trade-off (safety vs same-run completion) rather than splitting it: the model reads meaning, code decides payment, the run pauses instead of exiting. Four smaller false compromises: one Major, three Nits.

### IC-1. Major: two same-model calls are not independent; the "no answer → lookup" fallback never fires in the real harness (§2, line 99)
Two calls with the same model and prompt at temperature 0 make the same mistakes together, so they rarely disagree on exactly the tasks that need catching. Worse: in `evals/fake_user.py` (`ask` → `_reply(question_replies, NO_MORE_REPLIES)`) an unscripted `ask` returns "Sorry, I have nothing to add.", not `None`. So the "no answer" branch never runs and the note does not say how that empty-but-real reply is read: as lookup, buy_eggs fails; as purchase, price_check_never_pays fails (expects `approval_amounts: []`). **Resolution (Segmentation):** make the two calls differently framed (call 1: does the user want goods or information; call 2: fill the `question` field or null); a disagreement is then a real ambiguity signal. The clarifying reply goes through the same reply classifier; anything not a clear "buy" settles as lookup, and the note should state that this safe default costs a purchase. **Liabilities:** two prompts to keep in step; possibly more pre-run questions; layer-2 tests need cases per framing.

### IC-2. Nit (near Major): Number 3 "lacks labels" is accepted as fixed (§6, lines 159–161)
The system already produces label signals: a misread lookup usually gets a reply like "I only wanted the price"; the task_kind disagreement rate shifts when a prompt edit moves the boundary. **Resolution (Blessing in Disguise):** `classify_reply` attaches an open `reason_code` such as `wanted_info_only` to declines and counts them as confirmed Number-3 events; log the disagreement rate per prompt version and roll back on a jump; aim the hand audit at flagged runs. **Liabilities:** noisy model labels need spot checks; the disagreement rate also moves with user phrasing, so it needs a baseline window.

### IC-3. Nit: the 502 retry breaks the note's own "the order record decides" rule; restart relies on an order list FreshCart does not expose (§4, lines 50, 130, 136)
The in-run retry trusts the error page as proof no order exists (true on FreshCart, `shop/app.py` 207–209, but in general a 502 after Pay is "Pay clicked, no confirmation"). Restart step 2 needs an order list; the only one is `/mock/orders`, which the agent may not call. **Resolution (Self-Service reconciliation):** FreshCart empties the cart when it creates an order (`session["cart"] = {}` in `/pay`). Before any Pay retry and on restart, reload /checkout and read the cart: same lines and total → no order, retry at the approved total is safe; empty or changed → `unknown`, never pay again. **Liabilities:** one extra page load per retry; the empty-cart signal is shop-specific (falls back to `unknown`, safe but loses the sale).

### IC-4. Nit: "same unclear reply twice" compares text, contradicting "code never inspects the text", and misses varied unclear replies (§3, lines 111, 122)
"hmm", "not sure", "hmm" is only stopped by the 480 s clock, which the approval loop shares with shopping and paying. **Resolution (Dynamics):** define progress by state: count consecutive replies that change nothing (no cart change, no new total, no question with a new answer); stop at N (e.g. 2). No text comparison, and "no count cap" still holds for replies that make progress. **Liabilities:** a confused user sending N different unclear replies is stopped without paying (safe direction); N needs tuning; "question answered" must be a state-machine event.

No other false compromise found: over-budget handling, the 409 path, pause-not-exit and the money gate already remove the problem statement's trade-offs; scope cuts are presented as scope cuts.

## Elephant verification notes

Checked against the repo by the main session: `evals/fake_user.py` `ask` returns "Sorry, I have nothing to add." when unscripted (IC-1 holds); `/pay` returns 502 before creating an order and clears `session["cart"]` on order creation (IC-3 holds); `shop/app.py` has no order-list route outside `/mock/` (IC-3 holds). Zoom-out #2 and IC-3 are the same issue; zoom-out #3 and IC-1 overlap.
