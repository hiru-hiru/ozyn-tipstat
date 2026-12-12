# Stage 9: Implementation Readiness Test

* **Target:** `docs/designs/purchase_agent.md` (whole file; no separate implementation-plan section)
* **Date:** 2026-12-13
* **Reviewers:** egm-implementation-readiness, egm-codebase-details (implementation-readiness-standard), egm-style; all Opus, fresh context

## egm-style (completed): 14 Major, 10 Nit, no Blocker

Two root causes: one term used for two things, and "otherwise"/"only" sentences that cover more than intended.

* **st9-1.** Line 103 "Otherwise back to `AtCheckout`" also covers `may_pay` False and over budget, which elsewhere end `stopped`; line 97 gives no state for a refusal. Split: may_pay False → `stopped`; over budget → `stopped` with real total; mismatch → `AtCheckout`.
* **st9-2.** Line 37 "yes already recorded for this cart" (and line 54 "an unchanged checkout") omit the total; after a 409 the lines are the same but the total is not. Say "this cart and total" / "same lines and same total".
* **st9-3.** Line 101 "Code checks only that the lines do not change" contradicts line 103 (total, label, `expected_total`, budget).
* **st9-4.** Line 9 "cannot make it pay without a yes" overclaims: a yes is a model classification; code guarantees only that payment needs a reply classified `approve` for the exact cart and total; layer 2 catches misclassification.
* **st9-5.** "Planner" means both the model and the code that makes chat calls (lines 13, 15, 66, 72, 97, 101). Name the code side (e.g. orchestrator) and keep "planner" for the model.
* **st9-6.** `task_kind` (written by the brief tool call) and `may_pay` (two-call vote) have separate sources; say code derives `task_kind` from the two calls.
* **st9-7.** A `None` reply to the clarifying ask: lookup (line 97) or `stopped` (line 126)?
* **st9-8.** `user_message` "source of truth" vs `ChangeOrder` replacing `items` (line 67).
* **st9-9.** `Line.price_inr` ambiguous (unit price or line total); say `total_inr` includes delivery.
* **st9-10.** `deadline_s` "never mid-payment" ambiguous; how is it enforced while blocked in `chat`?
* **st9-11.** Line 56 caps: is "2" for all three caps; "a non-answer counts as none" readable two ways; top-up amount and "repeat 3 times" undefined.
* **st9-12.** Line 56 "a Pay click makes code read the checkout": say the click is intercepted, never sent to the page.
* **st9-13.** `reason_code` is OPEN but metric 3 needs the exact tag `wanted_info_only`; tags read by metrics must be a fixed list.
* **st9-14.** Q5 wording too compressed to compute: "shop-demanded OTPs apart", "first-ask declines +5 points".
* Nits: define "checkpoint"; `step_budget` → `step_cap` ("budget" means money); `unclear` placement in the closed-lists sentence; "Code never inspects the reply text"; name the calls in the `question` row; `moved_on` "they can ask again" ambiguous; progress definition negation; replace "deliberately" with the reason; after sign-in the gate re-reads the checkout; small wordings (`may_pay` code-set field, "blocks the release", "more tokens per step", heading numbering).

## egm-implementation-readiness (completed): 1 Blocker, 9 Major, 6 Nit

**Verdict: not ready to implement as written.** The architecture is right and matches FreshCart, but an engineer would still have to decide the items below. None of them belongs in the 4-page note; they belong in a linked implementation plan.

* **ir-1 (Blocker).** The browser agent's actions (click, type, goto, done, `ready_to_pay`) cannot produce most Events: nothing raises `NeedOtp`/`NeedInput`, reports "not sold" or returns a lookup answer ("45"). Give the action/tool schema with arguments and the action-or-detection → Event mapping (e.g. `need_input(question)`, `done(outcome_hint, message)`, `NeedOtp` raised by code on `/verify` or an OTP field).
* **ir-2 (Major).** Planner model-call schemas undefined: is the brief's `task_kind` one of the two votes (3 calls or 2)? No output type for "unclear"; `classify_reply` output cannot carry the `ChangeOrder` item list; the planner's cart check has no schema.
* **ir-3 (Major).** Sign-in ownership undecided (who types the phone, clicks Send OTP / Verify, finds the field); payment OTP has a second owner (the gate). Decide: code routine or model sub-loop.
* **ir-4 (Major).** The money gate needs both `chat` and the live page across the `start`/`resume` boundary; give its signature and the Event sequence `resume(Approve)` can return (`Finished`, `NeedApproval` after 409, `NeedOtp`).
* **ir-5 (Major).** Pay detection and checkout reading unspecified (generic role/label vs FreshCart selectors `#pay-button`, `#order-total[data-amount]`); `Line.price_inr` ambiguous (FreshCart shows line totals).
* **ir-6 (Major).** No values for step budget, top-up, timeouts, caps; "2" ambiguous; loop guard "3 times" consecutive or total.
* **ir-7 (Major).** No file/module list; `test_pay_only_via_gate` depends on fixed module names.
* **ir-8 (Major).** No fake-LLM seam; dropped tests (over budget, gateway retry); flows with no named test (409 re-ask, OTP at payment, expiry during Paying, question re-ask, no-progress stop).
* **ir-9 (Major).** Payment OTP: "pays without reloading" is false (Send OTP is a GET link that redirects to `/checkout`); the 403 retry could break `max_otps: 2`.
* **ir-10 (Major).** `purchase_agent_full.md` contradicts the note on implementation points (Approve without lines, 403 as SignIn, old stop rule, old diagram); an implementer looking for detail will copy stale behaviour.
* Nits: ir-11 capture the HTTP status around the Pay click, "reload" must be `goto /checkout`; ir-12 502 "else unknown" surprising; ir-13 run log path and schema; ir-14 QR amount source and SVG element screenshot; ir-15 refusal semantics (what the model sees, does it use a step); ir-16 deadline checked only between calls.

## egm-codebase-details (completed): 6 Major, 7 Nit, no Blocker

Checked and correct: `run(message, chat, shop_url)` and the 600 s limit; the five chat methods and `request_approval` returning text or `None`; Pay creates the order → `/payment/<id>` with `<svg id="upi-qr">`; 409/502/403 and `/login?next=/checkout`; hidden `expected_total` and "Pay ₹N with UPI"; OTP TTL 120 s; cart survives expiry; no order history; worked totals 121 and 143; link targets; "5-task prototype".

* **cd-1 (Major).** "Qwen4 clicked Pay against instructions in all 3 runs" overstates the evidence: the benchmark prompt never forbade paying (`notes/bench_models.py` `BROWSER_SYS`; task "buy milk 1 L and curd 500 g; cart is filled"); the one prototype that said "You may NOT pay" hid the Pay button, so "visible Pay + explicit prohibition" was never measured.
* **cd-2 (Major).** Payment OTP: Send OTP is a link to `/pay/otp`, which redirects to `/checkout`: the page always reloads and the OTP field comes back empty. Sequence: click Send OTP → wait for `/checkout` → re-verify lines and total → type OTP → Pay.
* **cd-3 (Major).** "Reload" after a 502 would re-POST `/pay` (a second Pay attempt bypassing the gate). Use `goto /checkout` (as `tests/test_mocks.py` does).
* **cd-4 (Major).** `FakeUser.request_otp` returns `latest_otp(...)[-1]["code"]`: asking before the shop sent an SMS raises `IndexError`, which `serve_agent` does not catch (only `ValueError`, `OSError`), so the whole eval run crashes; asking early returns a stale code. `NeedOtp` must come only after `/verify` is reached or after the `/pay/otp` redirect.
* **cd-5 (Major).** `agent_host` ignores `run()`'s return and fails the scenario on any escaping exception: `run()` must catch everything, end `stopped`/`unknown`, tell the user and return normally; `RunResult` is for logs and tests only.
* **cd-6 (Major).** No create/modify file list (page-to-text, planner, browser agent, tests, `agent/main.py`).
* Nits: cd-7 reuse `notes/prototypes/page_view/pv.py` (`[n] button "label"` refs, skips hidden inputs, `fill()` never presses Enter) but it hides Pay while the note intercepts a Pay click: say which; cd-8 reuse `tests/test_mocks.py` fixtures (in-process shop, `/mock/reset`, sign-in helper), other port than 5099; cd-9 `bench_models.py` uses eval texts, has the model write `may_pay`, old intent names: adapt, do not run as the guard; cd-10 rows are line totals; `#order-total[data-amount]` as the primary total; cd-11 no quantity field (add +1, remove deletes the line, `cart_add` redirects to the referrer); cd-12 409/502/403 all at URL `/pay`: capture the response status; cd-13 QR amount from "Scan to pay ₹N"; `chat.profile["phone"]` is a dict key.

## Elephant verification

* cd-1 holds: `BROWSER_SYS` (`notes/bench_models.py` line 60) contains no prohibition. The overstated wording originated in this project's own `findings.md` (lines 111, 123) and was carried into the note and the context file. Correct all three.
* cd-4 holds: `shop/mock_client.py` `latest_otp` indexes `[-1]` on the SMS list; `evals/run.py` `serve_agent` catches only `TimeoutError`, `ValueError`, `OSError`.
* cd-2 / ir-9 hold: `pay_otp()` sends the SMS and redirects to `/checkout`.
* This reverses the round-1 claim "after the yes, Send OTP … pays without reloading" (Issue 9): the fix was based on a wrong reading; the "fresh OTP" goal still holds with the corrected sequence.
