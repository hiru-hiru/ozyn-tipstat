Status: resolved (auto accept, 2026-12-13): 21 issues, all PROPOSE FIX items applied; declined parts as listed under "Not fixed". Note re-measured at 4 pages (about 2 lines spare); state diagram PDF regenerated.

# Goldfish Annotated Review Report

**Target:** `docs/designs/purchase_agent.md` (full file, lines 1–164)
**Round:** Stage 7 round 1, consolidated with the open Stage 5 and Stage 6 findings
**Sources:** [zoom_out_report.md](zoom_out_report.md) (zoom-out, inventive catalyst), [comprehension_report.md](comprehension_report.md), [critic_report.md](critic_report.md) (design, structural, style)

Findings raised by several reviewers are merged into one issue; the ids in brackets trace each one back.

**Page budget warning.** The note has 3–5 spare lines. Fixes 1–13 add about 20 lines; fixes 17–21 remove about 10. After applying, the note will likely run about 4.2 pages, and further trimming (or moving the action-safety detail to `purchase_agent_full.md`) will be needed. I will measure after applying.

## Prioritized Findings & AI Suggestions

### [Issue 1] [design, structural, style, zoom-out, comprehension] - Severity: Major
*   **Affected Scope:** [Lines 17–20, 108–109, 145](../purchase_agent.md#L17-L145) (§1 table, §3 steps, §5 tests)
*   **Discrepancy Description:** Lines 20 and 145 say only the money gate calls `request_approval` and clicks Pay; lines 17 and 108 say the planner calls `request_approval`; line 109 says "the agent's next action is Pay". [zoom-out #1, comprehension #3, style-1-1, structural-1-1, design-1-3]
*   **Rationale:** It is the design's main safety boundary, and the note's own `test_pay_only_via_gate` would fail against §3.
*   ***AI Suggestion:*** PROPOSE FIX
*   ***Justification:*** Valid. The intended split: the planner (model) writes the summary text; the gate (code) makes the `request_approval` call with the total it verified, and clicks Pay.
*   ***Proposed Edit:***
    *   Line 17: "asks for approval" → "writes the approval summary".
    *   Line 108: "The planner writes the summary from the event; the gate calls `chat.request_approval(total, summary)` with the verified total as a Python `int` and blocks until a reply or `None`."
    *   Line 109: "On a yes the gate clicks Pay in the same browser, no new sign-in."

### [Issue 2] [design, zoom-out, inventive catalyst, comprehension, style] - Severity: Major
*   **Affected Scope:** [Lines 50–52, 128–137](../purchase_agent.md#L50-L137) (diagram, §4)
*   **Discrepancy Description:** A 502 is "Pay clicked, no confirmation", yet it is retried while line 130 says that case is never retried. Outcomes after Pay are not sorted into "known not paid" vs `unknown`; a session expiry at Pay redirects to `/login` with status 200, not an error code. "At most 2" is ambiguous (retries or attempts). The 502 retry does not follow the note's own rule "the shop's order record decides". [zoom-out #2, IC-3, comprehension #7, style-1-7, design-1-9, design-1-10, design-1-14]
*   **Rationale:** This distinction is what prevents a double charge, and a hidden session-expiry-at-Pay scenario would end `unknown` instead of re-signing in.
*   ***AI Suggestion:*** PROPOSE FIX
*   ***Justification:*** Valid. Verified in `shop/app.py` `/pay`: the 502 returns before any order is created, and order creation clears `session["cart"]`. That gives a browser-visible check.
*   ***Proposed Edit:*** Replace the shop-failure table (lines 134–139) with a "What code sees after Pay" table:
    *   order page `/payment/<id>` → `SendQr`, outcome `paid`;
    *   409 → `AtCheckout` (budget check, new approval);
    *   502 → reload `/checkout`: same cart and total → retry at the approved total (at most 2 retries, then `stopped`); empty or changed cart → `unknown`;
    *   403 or landing on `/login` → `SignIn`, then back;
    *   anything else or no response → `unknown`, never retried.
    *   Keep "Item not sold" and "CAPTCHA" as two short sentences. Line 130: "a Pay click with no recognised result ends `unknown`, never retried."

### [Issue 3] [inventive catalyst, design, zoom-out, comprehension, style] - Severity: Major
*   **Affected Scope:** [Line 99](../purchase_agent.md#L99), [line 146](../purchase_agent.md#L146) (§2 may_pay, §5 layer 2)
*   **Discrepancy Description:** Two calls with the same model and prompt at temperature 0 are not independent, so they rarely disagree on exactly the tasks that need catching. In the evals an unscripted `ask` returns "Sorry, I have nothing to add.", never `None`, so "no answer → lookup" never fires, and the note does not say how that reply is read. Layer 2 does not say whether it tests one call or the combined result. [IC-1, zoom-out #3, comprehension #9, style-1-4, design-1-4, design-1-15]
*   **Rationale:** This is the Failure C guard; misreading the clarification reply fails `buy_eggs` or `price_check_never_pays`.
*   ***AI Suggestion:*** PROPOSE FIX
*   ***Justification:*** Valid (verified `evals/fake_user.py` `ask`). Keeps your Step 6 decision (two calls) but makes them genuinely different.
*   ***Proposed Edit:*** Line 99: "The model classifies the task in two differently framed calls: one asks whether the user wants goods delivered or information back; the other asks whether money should move. Code sets `may_pay` only when both say purchase. If they disagree or either cannot tell, the planner asks once before any browser work; the reply goes through the same reply classifier, and anything but a clear 'buy it' becomes a lookup (safe for money, at the cost of a missed purchase)." Line 146: "~40 lookups/purchases run through both calls and the combined rule".

### [Issue 4] [comprehension, style] - Severity: Major
*   **Affected Scope:** [Lines 64, 99, 109](../purchase_agent.md#L64-L109)
*   **Discrepancy Description:** `ready_to_pay` is not in the contract or the listed actions (click, type, goto, done). Nothing says what happens if the model emits `done` at checkout in a purchase, so the claim "cannot make it stop at the approval" is unsupported. [comprehension #4, style-1-2]
*   **Rationale:** This is the Failure B guard.
*   ***AI Suggestion:*** PROPOSE FIX
*   ***Justification:*** Valid.
*   ***Proposed Edit:*** Line 64 actions: "click, type, goto, done, and `ready_to_pay` (offered only when `may_pay`). `ready_to_pay`, or any click on Pay, makes code read the checkout and return `NeedApproval`; in a purchase, `done` at checkout is refused."

### [Issue 5] [design, zoom-out, structural] - Severity: Major
*   **Affected Scope:** [Lines 22, 84, 97](../purchase_agent.md#L22-L97)
*   **Discrepancy Description:** How events and commands pass between planner and agent is unstated; `run()` returning only `Finished` cannot also hand back `NeedApproval`. The `run()` return value is prose only. [design-1-2, zoom-out #6, structural-1-10, style-1-9]
*   **Rationale:** Q1 asks "what comes back"; Q2 asks how the paused run waits.
*   ***AI Suggestion:*** PROPOSE FIX
*   ***Justification:*** Valid.
*   ***Proposed Edit:*** Add to the schema: `agent.start(brief, req) -> Event` and `agent.resume(cmd) -> Event` (plain synchronous calls; the browser sits idle while `chat` blocks) and `class RunResult: finished: Finished; otps: int; approvals: int; steps: int; model_calls: int`. Line 84 comment: "agent pauses after each event except `Finished` until a Command arrives".

### [Issue 6] [structural, comprehension] - Severity: Major
*   **Affected Scope:** [Lines 74–94](../purchase_agent.md#L74-L94) (schema)
*   **Discrepancy Description:** `Line` is undefined; `Item` and `Budget` exist only in comments; command payloads are untyped; line 94 is not valid Python. [structural-1-3, comprehension #15]
*   **Rationale:** Q1 asks for an exact schema.
*   ***AI Suggestion:*** PROPOSE FIX
*   ***Proposed Edit:*** One line each: `class Item: query: str; quantity: int`, `class Budget: amount_inr: int; inclusive: bool`, `class Line: name: str; qty: int; price_inr: int`; commands typed as classes on one line each, e.g. `class ChangeOrder: items: list[Item]  # the full new list`.

### [Issue 7] [design, zoom-out] - Severity: Major
*   **Affected Scope:** [Lines 42, 94, 117, 132](../purchase_agent.md#L42-L132)
*   **Discrepancy Description:** `ChangeOrder(items)`: full list or delta? The brief is never updated, so "cart matches brief" can never hold after a change. Who judges the match is unsaid (brief queries are free text, shop names differ). [zoom-out #5, design-1-6]
*   ***AI Suggestion:*** PROPOSE FIX
*   ***Proposed Edit:*** "`ChangeOrder.items` is the full new item list (the classifier applies the change to the current cart); code replaces `brief.items` with it. The browser agent (model) judges when the cart matches the list and says so with `ready_to_pay`; code then reads the real lines and total."

### [Issue 8] [design, comprehension, structural] - Severity: Major
*   **Affected Scope:** [Lines 62, 103, 115](../purchase_agent.md#L62-L115)
*   **Discrepancy Description:** An approval binds only to the total, so a stale yes can pay for a different cart with the same total (a change landing on the same total, a cart rebuilt after re-login). Line 62 ("after a sign-in at checkout, unchanged → pay without asking") reads as paying with no approval, since the first sign-in happens at checkout. [design-1-7, comprehension #6, structural-1-9]
*   **Rationale:** Money path.
*   ***AI Suggestion:*** PROPOSE FIX
*   ***Justification:*** Valid; `NeedApproval` already carries the lines, so binding costs nothing.
*   ***Proposed Edit:*** Line 103: "a recorded `Approve` matches the lines and total read *now* … A yes approves this cart at this total; any `ChangeOrder` or return to `Shopping` clears it." Line 62: "If a yes for this cart and total is already recorded, an unchanged checkout after sign-in pays without asking again."

### [Issue 9] [design] - Severity: Major
*   **Affected Scope:** [Lines 27–29, 62, 137](../purchase_agent.md#L27-L137)
*   **Discrepancy Description:** With `otp_at_payment`, FreshCart shows a "Send OTP" link and an `otp` field inside the Pay form (`shop/app.py` line 188), not a sign-in page; the note models only a reactive 403. OTPs live 120 s (`OTP_TTL_SECONDS`), so one fetched before a slow approval expires, and `otp_again_at_payment` allows at most 2 OTPs. A reload after typing would wipe the field. OTP values may also land in model context and logs. [design-1-8, design-1-16]
*   ***AI Suggestion:*** PROPOSE FIX
*   ***Justification:*** Verified in `shop/app.py` (lines 24, 188, 194–196) and `evals/scenarios.json`.
*   ***Proposed Edit:*** Add to §4: "OTP at payment: if the checkout shows an OTP field, after the yes code clicks Send OTP, gets it with `request_otp`, types it and clicks Pay without reloading; the 403 path is the fallback. Code types OTPs directly; they never enter a prompt and are masked in the log."

### [Issue 10] [design, style] - Severity: Major
*   **Affected Scope:** [Lines 76, 143, 146](../purchase_agent.md#L76-L146)
*   **Discrepancy Description:** The budget comes from one model extraction that no test checks; a misread "under 150" as inclusive would let the gate pay ₹150. "A prompt edit can only make the model worse at classifying and clicking" overclaims. [design-1-5, style-1-3]
*   ***AI Suggestion:*** PROPOSE FIX
*   ***Proposed Edit:*** Line 143: "A prompt edit can only change what the model extracts and clicks, not what code allows." Layer 2 adds "~15 budget wordings (presence, amount, under vs up to); a wrong budget fails".

### [Issue 11] [comprehension, zoom-out, structural] - Severity: Major
*   **Affected Scope:** [Lines 7–9](../purchase_agent.md#L7-L9) and throughout
*   **Discrepancy Description:** The note does not stand alone: Failures A, B, C are never defined; Q1–Q5, the `chat` channel, the evals and "the caller" with its 600 s timeout are not introduced; what Pay and the QR do is unexplained. [comprehension #1, #2, #5, #10, #11, #12; zoom-out #9; structural-1-7]
*   ***AI Suggestion:*** PROPOSE FIX
*   ***Justification:*** Do not contest a comprehension gap; a grader may read only this file.
*   ***Proposed Edit:*** Replace line 7 with a 3–4 line context paragraph: the agent runs on FreshCart (a local test shop) and reaches the user only through `chat` (say, ask, request_otp, request_approval, send_payment_qr); the evals call `run()` with a 600 s limit; Pay creates the order and shows a UPI QR that the agent sends to the user; the root cause and A (yes started a second run and a second OTP), B (asking for approval was read as the end of the job), C (a keyword list misread price checks). Sections answer the brief's Q1–Q5.

### [Issue 12] [design, structural] - Severity: Major
*   **Affected Scope:** [Line 7](../purchase_agent.md#L7)
*   **Discrepancy Description:** No alternatives and no limits in the graded note; the feature-spec standard fails a single-path spec, and PROBLEM_STATEMENT §6 grades "honest limits, defended trade-offs". [structural-1-4, design-1-1, structural-1-6]
*   ***AI Suggestion:*** PROPOSE FIX
*   ***Justification:*** Your earlier choice moved these to the context file; this keeps them there and adds only a short summary.
*   ***Proposed Edit:*** A 5–6 line "Rejected and limits" paragraph at the end: rejected one agent, prompt-only guardrails (Qwen4 clicked Pay against instructions on all 3 runs), Browser Use/Stagehand (they own the loop and let the model click Pay), screenshots; limits: measured on one local model and a 5-task prototype, crash recovery designed not built, CAPTCHA and proxies untested.

### [Issue 13] [structural, design, zoom-out] - Severity: Major
*   **Affected Scope:** [Lines 24–58](../purchase_agent.md#L24-L58) (state diagram)
*   **Discrepancy Description:** Missing edges: `Paying --> Stopped` after the retries; gate mismatch back to `AtCheckout`; `AtCheckout --> Paying` when a yes for this cart is already recorded; any-state stops (deadline, loop guard, OTP/re-login caps); `SignIn` and `NeedInput` render as orphans. [structural-1-2, design-1-13, zoom-out #2]
*   ***AI Suggestion:*** PROPOSE FIX
*   ***Proposed Edit:*** Add `Paying --> Stopped: 2 retries failed`, `AtCheckout --> Paying: yes already recorded for this cart`, widen the label to `total changed (409) or gate mismatch`, add to the SignIn note "any state can also stop on deadline / loop / OTP cap". Regenerate the PDF (the generator's hand-placed coordinates need editing).

### [Issue 14] [comprehension, design] - Severity: Major
*   **Affected Scope:** [Line 128](../purchase_agent.md#L128)
*   **Discrepancy Description:** "ask once for ₹143" seems to override the re-ask rules of §3. [comprehension #8, design-1-14]
*   ***AI Suggestion:*** PROPOSE FIX
*   ***Proposed Edit:*** "… else ask for ₹143 (a new approval, same re-ask rules as §3) and pay only on a new yes."

### [Issue 15] [style] - Severity: Major
*   **Affected Scope:** [Line 101](../purchase_agent.md#L101)
*   **Discrepancy Description:** "Closed lists only … `outcome` and `task_kind`" omits the reply-intent list that code also branches on. [style-1-5]
*   ***AI Suggestion:*** PROPOSE FIX
*   ***Proposed Edit:*** "`outcome`, `task_kind` and the reply intent (closed by the `unclear` catch-all)".

### [Issue 16] [inventive catalyst, style, design] - Severity: Major
*   **Affected Scope:** [Lines 111, 122](../purchase_agent.md#L111-L122)
*   **Discrepancy Description:** "The same unclear reply twice in a row" needs a text comparison, which contradicts "code never inspects the text", and misses varied unclear replies ("hmm", "not sure", "hmm"). [IC-4, style-1-6, design-1-12]
*   ***AI Suggestion:*** PROPOSE FIX
*   ***Justification:*** Keeps your "no count cap" decision for replies that make progress.
*   ***Proposed Edit:*** "Stop without paying after 2 replies in a row that change nothing (no cart change, no new total, no new question answered)." Replace "**no count cap**" with "no fixed count; these stop rules and `deadline_s` bound it".

### [Issue 17] [style, inventive catalyst, design, zoom-out, structural] - Severity: Major
*   **Affected Scope:** [Lines 155–163](../purchase_agent.md#L155-L163) (§6)
*   **Discrepancy Description:** Number 3's trigger "Any" cannot be measured (no production labels); the decline-rate proxy has no threshold; the section pads the three numbers with eight more. [style-1-8, IC-2, design-1-11, zoom-out #10, structural-1-11]
*   ***AI Suggestion:*** PROPOSE FIX
*   ***Proposed Edit:*** Row 3 "Roll back when": "Any confirmed case (a decline tagged `wanted_info_only`, or an audit hit), or first-ask decline rate up 5 points vs the previous prompt". Line 161 → one sentence on the tag and the audit aimed at flagged runs. Line 163 → one sentence labelled "Guardrails (not the three)".

### [Issue 18] [zoom-out, comprehension] - Severity: Nit
*   **Affected Scope:** [Line 64](../purchase_agent.md#L64)
*   **Discrepancy Description:** Limits paragraph too detailed for a 4-page note; progress top-ups make the step cap soft ("a new page loads" refills it); caps have no values. [zoom-out #4, comprehension #13]
*   ***AI Suggestion:*** PROPOSE FIX (partly)
*   ***Proposed Edit:*** Define progress as "the cart count changes or a URL not seen before in this run"; keep the paragraph to 2 sentences and move action-safety detail to `purchase_agent_full.md` (after Issue 4's sentence). Cap values stay in code config (declined here).

### [Issue 19] [style, structural] - Severity: Nit
*   **Affected Scope:** throughout
*   **Discrepancy Description:** Repetition and wording: interrupt rules said 4 times; `None` rule twice; OTP cap twice; example totals differ (₹65 vs ₹121); "forget it" reads as decline; two low-value caveats; "a rise means"; test timings stated as facts; "clumsier"; comma splice; section numbers off by one from Q numbers; file references mixed and not links; which design file is authoritative. [style-1-9…18, structural-1-5, structural-1-8, design-1-17]
*   ***AI Suggestion:*** PROPOSE FIX
*   ***Proposed Edit:*** Apply all style rewrites as given in critic_report.md; make "How it works" unnumbered so §N answers QN (update cross-references in the note and context file); link files relative to the note; line 7 states this note is authoritative.

### [Issue 20] [zoom-out, design] - Severity: Nit
*   **Affected Scope:** [Line 130](../purchase_agent.md#L130)
*   **Discrepancy Description:** The pay-intent line reads as half-built recovery; restart step 2 relies on an order history FreshCart lacks (only `/mock/orders`, forbidden) and matches by total alone. [zoom-out #8, design-1-10]
*   ***AI Suggestion:*** PROPOSE FIX
*   ***Proposed Edit:*** "The pay-intent line serves audit now and recovery later." Restart: "needs the shop's order history (FreshCart has none, so not buildable here); match lines + total + time, not total alone."

### [Issue 21] [zoom-out] - Severity: Nit
*   **Affected Scope:** [Line 103](../purchase_agent.md#L103)
*   **Discrepancy Description:** A gate refusal on a lookup has no checkout to return to; the triple total check could be simplified because the shop enforces `expected_total` with 409. [zoom-out #7]
*   ***AI Suggestion:*** PROPOSE FIX (first half) / DECLINE (second half)
*   ***Justification:*** The lookup case needs one clause ("a refusal with `may_pay` False ends the run as a guard block"). Keep the label and `expected_total` checks: they cost nothing and the 409 is specific to this shop.

## Not fixed

* comprehension #14 (SignIn/NeedInput as notes): handled by Issue 13.
* comprehension #16 (what "production" means): DECLINE, a Nit; the brief's Q5 itself speaks of production.
* zoom-out #7 second half: DECLINE (see Issue 21).
* comprehension #13 cap values: DECLINE, they belong in code config.


---

# Round 2 (Stage 7 re-audit)

Status: resolved (auto accept, 2026-12-13): R2-1 to R2-13 applied; declined nits as listed. Diagram PDF regenerated (Done → Paid, notes shortened, NeedInput cap). Note measured at 3 pages (A4, 10.5 pt and 11 pt) and 4 pages at 12 pt / 25 mm margins.

Originally: open. Source: [critic_report_round2.md](critic_report_round2.md). Round 1 is not clean: new Majors were raised, and one round-1 fix (Issue 7, who judges the cart) was lost during trimming. EGM allows one re-audit per stage, so after this round the review moves to Stage 8.

**Page budget.** The fixes below add about 8 lines. Proposed cuts: shorten both diagram notes, drop "This note is authoritative", drop the duplicate "Item not sold / CAPTCHA" sentence, shorten the number-3 labels sentence, trim the Q4 test list. I will measure after applying.

### [R2-1] [design, style] - Severity: Major
*   **Scope:** lines 93, 105 (`Approve`, money gate)
*   **Discrepancy:** the gate checks that an `Approve` matches lines and total, but `Approve` holds only `total_inr`. [style-2-2, design N2]
*   ***AI Suggestion:*** PROPOSE FIX. `class Approve: total_inr: int; lines: list[Line]` (the `NeedApproval` the yes answered).

### [R2-2] [design, structural] - Severity: Major
*   **Scope:** lines 21, 136, 143 (OTP at payment)
*   **Discrepancy:** a 403 at `/pay` means a missing or wrong payment OTP, not an expired session; routing it to SignIn costs a sign-in OTP and breaks `max_otps: 2`. The SignIn diagram note still lists "OTP at payment". [design-2-1, structural-2-2]
*   ***AI Suggestion:*** PROPOSE FIX. Table: "403 (payment OTP missing or wrong) → fetch a new payment OTP once, counted in the OTP cap, else `stopped`"; "landing on `/login`" → SignIn. Diagram note: "first sign-in, session expired"; payment OTP is handled inside Paying. Regenerate the PDF.

### [R2-3] [design, style] - Severity: Major
*   **Scope:** line 58 (`ready_to_pay`)
*   **Discrepancy:** reads as if a lookup could reach `NeedApproval`; also contradicts the AtCheckout → Paying edge when a yes is already recorded. [design-2-2, style-2-5]
*   ***AI Suggestion:*** PROPOSE FIX. "In a purchase, `ready_to_pay` or a click on Pay makes code read the checkout and return `NeedApproval`, or pay directly if a yes for this cart and total is recorded. With `may_pay` False, a Pay click ends `stopped` as a guard block and never asks."

### [R2-4] [design] - Severity: Major (re-opened round-1 Issue 7)
*   **Scope:** line 36, §1 money gate
*   **Discrepancy:** who checks "cart matches brief" and what happens on a mismatch is unstated; the round-1 sentence was lost while trimming. [design-2-3]
*   ***AI Suggestion:*** PROPOSE FIX. "The browser agent (model) judges that the cart matches `brief.items` and calls `ready_to_pay`; before asking, the planner (model) checks the lines code read against the brief, and a mismatch goes back to Shopping. Code then checks only that the lines do not change between the yes and Pay."

### [R2-5] [design] - Severity: Major
*   **Scope:** line 121 (`moved_on`)
*   **Discrepancy:** "say the cart is ready" invites a later yes into a new run (fresh browser context per run): Failure A. [design-2-4]
*   ***AI Suggestion:*** PROPOSE FIX. "Stop; say nothing was bought and they can ask again."

### [R2-6] [design] - Severity: Major
*   **Scope:** line 132 (crash after the yes)
*   **Discrepancy:** without a readable order history the design would pay twice; the cart must be rebuilt from logged lines after a restart. [design-2-5]
*   ***AI Suggestion:*** PROPOSE FIX. "If the shop has no readable order history (FreshCart has none), end `unknown` and ask the user to check; pay again only when history is readable and shows no matching order, after rebuilding the cart from the logged lines."

### [R2-7] [design] - Severity: Major
*   **Scope:** diagram NeedInput, line 58 limits, line 101
*   **Discrepancy:** NeedInput is bounded only by `None`, which the eval chat never returns. [design-2-6]
*   ***AI Suggestion:*** PROPOSE FIX. Add "NeedInput cap 2 per run; a reply that does not answer the question counts as no answer" to the limits.

### [R2-8] [design] - Severity: Major
*   **Scope:** lines 15, 170
*   **Discrepancy:** the blocking pause has no named alternative or limit. [design-2-7]
*   ***AI Suggestion:*** PROPOSE FIX. Rejected: "persisting state and resuming on a chat event (the cart and sign-in die with the browser, and each run gets a fresh one)". Limit: "one live browser per pending approval; an approval must arrive within `deadline_s`."

### [R2-9] [structural] - Severity: Major
*   **Scope:** line 170
*   **Discrepancy:** "Rejected and limits" sits inside Q5 with no heading. [structural-2-1]
*   ***AI Suggestion:*** PROPOSE FIX. Own H2 "## Rejected and limits" after Q5, adding the prompt-injection clause ("shop page text is untrusted model input; it can change what is clicked, not whether Pay is allowed"). [structural-2-9, design N11]

### [R2-10] [style] - Severity: Major
*   **Scope:** line 13
*   **Discrepancy:** "the planner is the only part that talks to the user" vs the gate calling `request_approval` and code calling `request_otp` / `send_payment_qr`. [style-2-1]
*   ***AI Suggestion:*** PROPOSE FIX. "The planner (model) writes every message the user sees …; code makes the `chat` calls (`request_approval` only from the gate)." QR source: "element screenshot of `#upi-qr`". [design N4]

### [R2-11] [style] - Severity: Major
*   **Scope:** line 101
*   **Discrepancy:** "anything but a clear 'buy it'" reads like a keyword rule; "guard block" undefined. [style-2-3]
*   ***AI Suggestion:*** PROPOSE FIX. "unless the model reads the reply as a clear purchase, the task becomes a lookup"; "refuses Pay and logs a guard decision".

### [R2-12] [style] - Severity: Major
*   **Scope:** lines 113, 118
*   **Discrepancy:** who sets `wanted_info_only` is unsaid. [style-2-4]
*   ***AI Suggestion:*** PROPOSE FIX. "`classify_reply` returns an intent and an open reason tag (e.g. `wanted_info_only`)."

### [R2-13] [style, structural, design] - Severity: Nit (bundle)
*   ***AI Suggestion:*** PROPOSE FIX: rename `Done` → `Paid` (diagram + PDF); Q4 title "Guarding it"; command classes in union order; remove double blank line; `agent/money_gate.py`; drop "This note is authoritative"; line 9 "end its job at the approval"; one verb for step top-ups ("topped up") and "new URL path" (design N9); "`deadline_s` = 480 s"; "the page's hidden `expected_total` field"; "OTP (valid 120 s)"; "empty or changed cart"; "carts emptied by a proxy"; column "Target"; "counted separately"; "yeses to the final total"; name Qwen4-35B-A3B; "changed → `unknown`, deliberately"; layer 3 "before each release; a must-pass failure blocks it"; Browser Use/Stagehand reason "they own the loop; pausing at checkout and routing Pay through our gate means patching their action layer".
*   ***DECLINE:*** cap values (config, settled in round 1); "complete by construction" wording (defined in the same sentence); two-call disagreement rate (not measured yet; the note already says "differently framed", not "independent"); metric 2 noise and minimum sample size (operational detail for the full note); screenshot token figure (not measured; reason kept qualitative).

---

# Stage 9 (Implementation Readiness)

Status: resolved (auto accept, 2026-12-13): Group A S9-1 to S9-16 applied to the note (benchmark claim also corrected in the context file, findings.md and task_plan.md; concepts_brief.md left as the historical brainstorm record). Group B escalated: implementation plan to be written as the first Phase 3 step. Note: 3 pages at 10.5 pt, 4 pages at 11–12 pt; 64 key decisions checked present; schema parses.

Originally: open. Source: [implementation_readiness_report.md](implementation_readiness_report.md). The note is a graded 4-page design note with no implementation-plan section, so findings split in two groups: **A** errors and ambiguities in the note itself (fix in the note), and **B** implementation detail that belongs in a separate, linked implementation plan (needs a decision on when to write it).

## Group A: fix in the note

### [S9-1] [codebase] - Severity: Major
*   **Discrepancy:** "Qwen4 clicked Pay against instructions in all 3 runs" overstates the evidence: the benchmark prompt never forbade paying. [cd-1; verified `notes/bench_models.py` line 60; the wording came from our own `findings.md` lines 111, 123]
*   ***AI Suggestion:*** PROPOSE FIX. Note, context file and `findings.md`: "With Pay visible and nothing forbidding it, Qwen4 clicked Pay at checkout in 3 of 3 runs; a visible Pay with an explicit prohibition was not measured." The rejection of prompt-only guardrails still stands on the structural argument (a prompt edit can undo a prompt rule).

### [S9-2] [codebase, impl-readiness] - Severity: Major
*   **Discrepancy:** payment OTP "pays without reloading" is false: Send OTP is a GET link to `/pay/otp`, which redirects to `/checkout` (page reloads, field empty). This corrects round-1 Issue 9. [cd-2, ir-9]
*   ***AI Suggestion:*** PROPOSE FIX. "After the yes, if the checkout shows an OTP field: click Send OTP, wait for `/checkout` to load, re-verify lines and total, `request_otp`, type the code, click Pay. A 403 fetches one new payment OTP (counted in the OTP cap), else `stopped`."

### [S9-3] [codebase, impl-readiness, style] - Severity: Major
*   **Discrepancy:** "Reload" after a 502 would re-POST `/pay` (a second Pay outside the gate); 409/502/403 all sit at URL `/pay`; the "else `unknown`" reason is unstated. [cd-3, cd-12, ir-11, ir-12, st9 N8]
*   ***AI Suggestion:*** PROPOSE FIX. Table: "Code reads the HTTP status of the Pay response (all three pages are at `/pay`)"; 502 row: "`goto /checkout`: same lines and total → retry … ; else `unknown` (a real gateway may have charged)".

### [S9-4] [codebase] - Severity: Major
*   **Discrepancy:** asking for an OTP before the shop sent one crashes the eval grader (`latest_otp` `IndexError`, uncaught) or returns a stale code. [cd-4; verified]
*   ***AI Suggestion:*** PROPOSE FIX. "`NeedOtp` is raised only after the shop has sent the code: on reaching `/verify`, or after the `/pay/otp` redirect."

### [S9-5] [codebase] - Severity: Major
*   **Discrepancy:** an exception escaping `run()` fails the scenario; `agent_host` ignores the return value. [cd-5]
*   ***AI Suggestion:*** PROPOSE FIX. "`run()` catches every error, ends `stopped` (or `unknown` if Pay was clicked), tells the user and returns normally; `RunResult` feeds the log and tests."

### [S9-6] [style, zoom-out] - Severity: Major
*   **Discrepancy:** gate refusal "otherwise back to `AtCheckout`" also covers `may_pay` False and over budget (`stopped` elsewhere); "yes recorded for this cart" omits the total (a 409 keeps lines, changes total); "code checks only that the lines do not change" contradicts the gate. [st9-1, st9-2, st9-3, Stage 8 N3]
*   ***AI Suggestion:*** PROPOSE FIX. Gate tail: "`may_pay` False → `stopped` (guard decision logged); over budget → `stopped` with the real total; lines, total or label differ from the recorded yes → back to `AtCheckout` for a new ask." Use "this cart and total" everywhere; "Code does not judge the match; it checks that lines and total at Pay equal those approved."

### [S9-7] [style] - Severity: Major
*   **Discrepancy:** line 9 "cannot make it pay without a yes" overclaims: a yes is itself a model classification. [st9-4]
*   ***AI Suggestion:*** PROPOSE FIX. "…cannot make it pay without a reply classified as `approve` for the exact cart and total on screen, or end its job at the approval; misclassified replies are caught by the §4 layer-2 checks."

### [S9-8] [style, impl-readiness] - Severity: Major
*   **Discrepancy:** "planner" means both the model and the code that makes `chat` calls; the gate's place across `start`/`resume` is unclear. [st9-5, ir-4]
*   ***AI Suggestion:*** PROPOSE FIX. Name the code side the **run loop**: it owns the `chat` object, builds `RunRequest`, calls `start`/`resume`, and holds the money gate (which gets both `chat` and the page). "Planner" = the model calls only. `resume(Approve)` may return `Finished`, `NeedApproval` (after a 409) or `NeedOtp`.

### [S9-9] [style, impl-readiness] - Severity: Major
*   **Discrepancy:** `task_kind` (brief tool call) and the two-call vote are separate sources; a `None` reply to the clarifying ask is either lookup or `stopped`. [st9-6, st9-7, ir-2 part]
*   ***AI Suggestion:*** PROPOSE FIX. "Code sets `task_kind` and `may_pay` from the two calls; the brief call fills items, question and budget. A `None` reply to the clarifying ask → `stopped`."

### [S9-10] [style, zoom-out] - Severity: Major
*   **Discrepancy:** `user_message` called "source of truth" while `ChangeOrder` replaces `items`. [st9-8, Stage 8 N7]
*   ***AI Suggestion:*** PROPOSE FIX. "`user_message`: verbatim original, for context and logs; `items` and `budget` are authoritative."

### [S9-11] [style, impl-readiness, codebase] - Severity: Major
*   **Discrepancy:** `Line.price_inr` ambiguous (FreshCart shows line totals); total including delivery unstated; primary total source unnamed. [st9-9, ir-5 part, cd-10]
*   ***AI Suggestion:*** PROPOSE FIX. `Line: name; qty; line_total_inr`; `NeedApproval.total_inr` "includes delivery"; code reads the total from `#order-total[data-amount]`, cross-checked with the Pay label and `expected_total` (FreshCart selectors; the note already assumes FreshCart).

### [S9-12] [style, codebase] - Severity: Major
*   **Discrepancy:** is the Pay button listed to the model (click intercepted) or hidden as in the prototype? [st9-12, cd-7]
*   ***AI Suggestion:*** PROPOSE FIX. "Pay stays listed (so the model can say it is ready); a click on it is intercepted and never reaches the page." This matches the earlier technical decision to keep Pay visible but code-gated.

### [S9-13] [style] - Severity: Major
*   **Discrepancy:** `reason_code` is OPEN, but metric 3 needs the exact tag `wanted_info_only`. [st9-13]
*   ***AI Suggestion:*** PROPOSE FIX. "Open tags, except those metrics read (`wanted_info_only`, `declined`, `over_budget`), which code checks against a fixed list."

### [S9-14] [style, impl-readiness] - Severity: Major
*   **Discrepancy:** caps wording ambiguous ("2" for all three or one; "a non-answer counts as none"; loop guard "3 times"); deadline "never mid-payment" ambiguous; Q5 wording too compressed to compute. [st9-10, st9-11, st9-14, ir-6 part, ir-16]
*   ***AI Suggestion:*** PROPOSE FIX (wording only; numbers go in the implementation plan). "Caps on OTP sends, re-logins and `NeedInput` (2 `NeedInput` per run; a reply that does not answer counts as no answer)"; "the same fingerprint 3 steps in a row"; "no Pay click starts after `deadline_s`, which is checked before each model and chat call"; metric 1 "excluding payment OTPs and re-logins after expiry"; metric 3 "share of first approval asks answered `decline` up 5 points vs the previous version".

### [S9-15] [impl-readiness] - Severity: Major
*   **Discrepancy:** the linked full design contradicts the note on implementation points; an implementer will copy stale behaviour. [ir-10]
*   ***AI Suggestion:*** PROPOSE FIX. Relabel the link on line 7: "[full design](purchase_agent_full.md) (older background; superseded where different)". Updating the full design is left out (cost; the implementation plan will carry the detail instead).

### [S9-16] Nit bundle [style, codebase]
*   ***AI Suggestion:*** PROPOSE FIX: define "checkpoint"; rename `step_budget` → `step_cap`; move `unclear` next to reply intent; "Code never inspects the reply text"; name `say` + `request_approval` in the `question` row; `moved_on` "tell the user nothing was bought"; positive progress definition; QR amount read from "Scan to pay ₹N", element screenshot of `#upi-qr`; `chat.profile["phone"]`; "permission to pay (`may_pay`)"; "blocks the release"; "more tokens per step".
*   ***DECLINE:*** heading numbering style (QN mapping was a round-1 fix).

## Group B: implementation plan (decision needed)

ir-1 (Blocker), ir-2, ir-3, ir-5, ir-6, ir-7, ir-8, ir-13, ir-15, cd-6, cd-8, cd-9, cd-11 all ask for implementation detail: the browser agent's tool schema and action → Event mapping, every planner call's schema, the sign-in routine and its owner, checkout selectors and Pay detection, a constants table, the file/module list, the fake-LLM seam and a test matrix per failure flow, the run-log path and schema, refusal semantics, reuse of `pv.py`, `tests/test_mocks.py` fixtures and an adapted `bench_models.py`, and FreshCart cart mechanics (add +1, remove deletes the line).

*   ***AI Suggestion:*** ESCALATE (scope and timing are your call). Recommendation: do not put this in the 4-page note. Write it as `docs/designs/purchase_agent_impl_plan.md`, linked from line 7, as the first step of Phase 3 (implementation), following the staging list in `concepts_brief.md`. The Blocker ir-1 is a gap for an implementer, not an error in the note.
