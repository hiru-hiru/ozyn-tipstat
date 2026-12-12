# Stage 7: Critic Review, round 2

* **Target:** `docs/designs/purchase_agent.md` (whole file, 171 lines, after the round-1 fixes)
* **Date:** 2026-12-13
* **Reviewers:** egm-design, egm-structural (feature-spec-standard), egm-style; all Opus, fresh context

## egm-structural (completed): 1 Major, 8 Nit, no Blocker

Meets the PROBLEM_STATEMENT §5 shape; Q3 sub-cases in the brief's order; context-file cross-references point to the right sections; both relative links resolve.

* **structural-2-1 (Major).** "Rejected and limits" (L170) sits inside "## 5. Q5: Measuring it" with no heading; a grader looking for "what you rejected" will not look under Q5. Fix: own H2 after Q5; pay by cutting L146's second sentence (repeats L103 and the limits line).
* **structural-2-2 (Nit).** SignIn/NeedInput still drawn with no entry/return edge; the 403 → SignIn → Paying path is not drawn; the L21 note says "OTP at payment" is a SignIn interrupt but L136 handles it inside Paying (only 403 falls back). Fix: "403 at payment" in the note; optionally `Paying --> SignIn: 403`, `SignIn --> Paying: OTP ok`; cut L56's second sentence.
* **structural-2-3 (Nit).** State names vs contract names: `Done` vs outcome `paid`, `SignIn` vs `NeedOtp`. Rename `Done` → `Paid` (optional `SignIn` → `NeedOtp`).
* **structural-2-4 (Nit).** Unnumbered "How it works" is acceptable and explained; do not renumber. (No fix.)
* **structural-2-5 (Nit).** Q4 title not parallel: "Guarding A, B and C after a prompt edit" → "Guarding it".
* **structural-2-6 (Nit).** Command classes defined in a different order from the union (L89 vs L90–94).
* **structural-2-7 (Nit).** Double blank line (L99–100); PDF link hidden inside "Interrupts".
* **structural-2-8 (Nit).** `money_gate.py` has no path; write `agent/money_gate.py`.
* **structural-2-9 (Nit).** Limits never name the main security risk: shop page text is untrusted model input (prompt injection); the gate is the mitigation. Add one clause; cut L160's parenthetical.

## egm-design (completed): 7 Major, 11 Nit, no Blocker

Q1–Q5 answered; schema and diagram present.

* **design-2-1 (Major).** 403 at `/pay` means a missing/wrong payment OTP, not an expired session (expiry redirects to `/login`). Sending 403 to SignIn costs a sign-in OTP plus another payment OTP → breaks `max_otps: 2` in otp_again_at_payment. Map 403 → request a new payment OTP once (counted in the OTP cap), else `stopped`; `/login` → SignIn.
* **design-2-2 (Major).** Line 58 lets `ready_to_pay`/Pay click return `NeedApproval` without "in a purchase": a lookup could reach `request_approval` (fails price_check_never_pays). Say with `may_pay` False a Pay click ends `stopped` and never asks.
* **design-2-3 (Major).** Who checks "cart matches brief" is unstated (code matching would be a keyword rule; model check is prompt-sensitive; a wrong quantity changes the approved amount, e.g. free_delivery_two_items [260]). State who checks and the mismatch path.
* **design-2-4 (Major).** `moved_on` says "the cart is ready", but each run has a fresh browser context, so the cart is gone; inviting a later yes recreates Failure A. Say nothing was bought, ask again to order.
* **design-2-5 (Major).** Crash recovery: with no readable order history, "none found" cannot be told from "cannot check", so the design would pay twice; a restart has a fresh context so the cart must be rebuilt from the logged lines. No history → `unknown`; pay again only if history is readable and shows no order.
* **design-2-6 (Major).** NeedInput is bounded only by `None`, which FakeUser never returns ("Sorry, I have nothing to add."); add a NeedInput cap and "a reply that does not answer counts as no answer". Same fallback hits the task-kind disagreement ask.
* **design-2-7 (Major).** The blocking pause (live browser while `chat` blocks) has no named alternative or limit: persist state and resume on a chat event (rejected: fresh context per run); limit: one live browser per pending approval, approvals bounded by `deadline_s`.
* Nits: N1 two same-model calls are correlated, give a rate or soften; N2 `Approve` lacks lines; N3 say "changed → unknown" after 502 is deliberate; N4 QR source (element screenshot of `#upi-qr`); N5 does an eval regression block merges; N6 metric 2 noise from gateway double failures; N7 minimum sample size for "±N points"; N8 sharper reason for rejecting Browser Use/Stagehand; N9 "new URL" refills on every search, use URL path or cap top-ups; N10 SignIn/NeedInput edges; N11 prompt injection via page text.

## Elephant verification

* design-2-1 holds: `/pay` returns a redirect to login when not signed in and 403 only when `otp_at_payment` and the OTP is invalid (`shop/app.py` `/pay`).
* design-2-4 holds: PROBLEM_STATEMENT.md line 64 "Start a fresh browser context for each run."
* design-2-3 holds and is a **failed round-1 fix**: round-1 Issue 7 added "the browser agent judges when the cart matches the list", but that sentence was lost while trimming to 4 pages (grep finds no such line). Re-opened.
* design N4 holds: the QR is an inline `<svg id="upi-qr">` (`shop/app.py` line 103).

## egm-style (completed): 5 Major, 12 Nit, no Blocker

* **style-2-1 (Major).** Line 13 says the planner is "the only part that talks to the user", but the gate calls `request_approval` and code calls `request_otp`; who calls `send_payment_qr` is unsaid. Rewrite: the planner writes every message the user sees; code makes the `chat` calls.
* **style-2-2 (Major).** Line 105 checks "a recorded `Approve` matches the lines and total", but `Approve` holds only `total_inr` (line 93). Add `lines` to `Approve`, or reword.
* **style-2-3 (Major).** Line 101 "anything but a clear 'buy it'" reads like a keyword rule (auto-fail). Say the model reads the reply; "guard block" → "refuses Pay and logs a guard decision".
* **style-2-4 (Major).** Line 118: who sets `wanted_info_only` is unsaid while "code never inspects the text"; `classify_reply` returns intent + reason tag.
* **style-2-5 (Major).** Line 58 says `ready_to_pay` always returns `NeedApproval`, but line 39/56 allow AtCheckout → Paying when a yes is already recorded. Say "or pays directly if a yes for this cart and total is recorded".
* Nits: N1 drop "This note is authoritative"; N2 line 9 "stop at the approval" → "end its job at the approval", line 150 repeats line 9; N3 loop-guard wording, one verb for step top-ups; N4 "480 s clock" vs `deadline_s`; N5 caps named without values; N6 wrapped comment lines 82–83; N7 "complete by construction", "anything unsafe" undefined; N8 define `expected_total`; N9 "the 120 s OTP"; N10 "empty or changed" missing noun, "proxy carts"; N11 "Healthy" → "Target", "counted apart", "final-total yeses"; N12 quantify screenshots or drop, name the model, say when layer 3 runs. Optional: Status "Draft"; "the agent" vs "browser agent"; double blank line.
