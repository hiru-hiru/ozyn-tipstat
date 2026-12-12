# Stage 7: Critic Review, round 1

* **Target:** `docs/designs/purchase_agent.md` (whole file)
* **Date:** 2026-12-13
* **Reviewers:** egm-design (feature-spec-standard), egm-structural (feature-spec-standard), egm-style (persona rules); all Opus, fresh context, direct dispatch

## egm-style (completed): 8 Major, 10 Nit, no Blocker

### Major
* **style-1-1. Who calls `request_approval` / clicks Pay** stated three ways (lines 17, 20, 108, 109, 145). Rewrite: planner writes the summary; the gate calls `chat.request_approval(total, summary)`; on a yes the gate clicks Pay.
* **style-1-2. "Cannot make it stop at the approval" not backed** (lines 9, 109, 143): the agent has a `done` action (line 64) and nothing says what happens if it emits `done` at checkout in a purchase. Rewrite end of line 64: "Reaching `/checkout` hands control to code; in a purchase the agent cannot end the run with `done` there."
* **style-1-3. "A prompt edit can only make the model worse at classifying and clicking" overclaims** (line 143): the model also extracts `budget` and `items`; a misread "under 150" as inclusive would let the gate pay ₹150, and layer 2 does not test budget/item extraction. Rewrite: "can only change what the model extracts and clicks, not what code allows"; add budgets to layer 2 or state they are unguarded.
* **style-1-4. "Two independent calls" unexplained** (line 99).
* **style-1-5. "Closed lists only … outcome and task_kind"** contradicted by the reply-intent list (line 101 vs 113–120). Add reply intent (closed by the `unclear` catch-all).
* **style-1-6. "Code never inspects the text" vs "same unclear reply twice"** (lines 111, 122).
* **style-1-7. "Pay is retried" vs "never retried"** (lines 130, 136). Rewrite: the gate clicks Pay again only after a 502 (confirmed failure) at the same approved total; no response → `unknown`, never retried.
* **style-1-8. Number 3 rollback trigger "Any" is unmeasurable** (lines 159, 161). Put the proxies in the cell (audit hit, or first-ask decline rate up > N points).

### Nit
* style-1-9 (N1) line 84 "run is PAUSED until Finished" inaccurate → agent pauses on each event except `Finished` until a Command arrives.
* style-1-10 (N2) repetition: return-to-state/cookie/re-read total said 4 times (diagram notes, line 62, 130, 137); OTP cap at 62 and 64. Cut line 62; saves ~2 lines.
* style-1-11 (N3) `None` rule twice (111, 126): keep in §4.
* style-1-12 (N4) example totals differ (₹65 line 97, ₹121 line 108): use one cart throughout.
* style-1-13 (N5) `moved_on` example "forget it" reads as decline (line 119).
* style-1-14 (N6) bold "no count cap" sounds open-ended (line 122) → "no fixed count; the stop rules and `deadline_s` bound it".
* style-1-15 (N7) drop two caveats: "may_pay is whether…" (line 99), "(hammering a gateway is itself a risk)" (line 136).
* style-1-16 (N8) "a rise means" → "a rise suggests" (line 163).
* style-1-17 (N9) test timings stated as fact before code exists (145, 146) → "target".
* style-1-18 (N10) wording: "clumsier" → "less accurate" (9); comma splice (22); "measurable progress" → "progress" (64); "persist that pay intent" (130).

## egm-design (completed): 10 Major, 7 Nit, no Blocker

Core idea holds; arithmetic for all 12 public scenarios matches the shop.

### Major
* **design-1-1.** No alternatives and no risks/limits in the graded note (line 7); the feature-spec standard fails a single-path spec; PROBLEM_STATEMENT §6 grades "honest limits, defended trade-offs". Add an ~8–10 line "Rejected and limits" block.
* **design-1-2.** The planner↔agent passing mechanism is unstated (22, 84, 97): `run()` returning only `Finished` cannot also hand back `NeedApproval`. State e.g. `agent.start(brief, req) -> Event; agent.resume(cmd) -> Event`.
* **design-1-3.** Who calls `request_approval` (17, 20, 108, 145).
* **design-1-4.** Two "independent" task_kind calls (99, 146); layer 2 should test the combined pipeline that sets `may_pay`.
* **design-1-5.** Budget rests on one model extraction with no test (76, 103, 107, 146). Add budget presence/amount/inclusive to layer 2; consider the two-call rule.
* **design-1-6.** `ChangeOrder` semantics undefined and the brief is not updated after a change (42, 94, 117, 132); who judges "cart matches brief" is unsaid.
* **design-1-7.** An approval binds only to the total (62, 103, 115): a stale yes can pay for a different cart with the same total. Bind to (total, lines, delivery); clear on `ChangeOrder` or return to `Shopping`.
* **design-1-8.** OTP-at-payment does not match FreshCart (27–29, 62, 137): the shop puts a "Send OTP" link and an `otp` input inside the Pay form (`shop/app.py` 188); the note models a reactive 403. OTP TTL is 120 s, so an OTP fetched before a slow approval expires; `otp_again_at_payment` allows only 2 OTPs. After the yes: Send OTP → `request_otp` → type → gate clicks Pay without reloading; 403 only as fallback.
* **design-1-9.** Pay-click outcomes are not sorted into "known not paid" vs `unknown` (52, 130, 136–137); a session expiry at Pay redirects to `/login` (status 200), not an error code. Add an outcome table: order page → SendQr; 409 → AtCheckout; 502 → retry; 403 or `/login` → SignIn; anything else → Unknown.
* **design-1-10.** Restart relies on an order history FreshCart lacks (only `/mock/orders`, forbidden); matching by total alone is ambiguous; the 502 retry does not follow "the order record decides" (130, 136). State the assumption; match lines + total + time.

### Nit
* design-1-11 Q5 padded; Number 3 can never trigger; give the decline-rate proxy a threshold.
* design-1-12 "same unclear reply" vs "code never inspects the text" (111, 122).
* design-1-13 diagram misses edges (AtCheckout → Paying on unchanged total after sign-in; Paying → Stopped after retry cap; SignIn/NeedInput edges; Planning clarification ask).
* design-1-14 ambiguities: "at most 2" retries or attempts; "ask once for ₹143" vs uncapped re-ask; 480 s source and that it bounds human approval time.
* design-1-15 the pre-run clarification ask vs FakeUser (`ask` never returns `None`; a pre-run ask in question_before_yes would consume the scripted "Alright, buy it").
* design-1-16 OTP values may land in model context and logs; mask them.
* design-1-17 three overlapping design files risk drift; say which is authoritative.

## egm-structural (completed): 4 Major, 7 Nit, no Blocker

Compliant: Q1–Q5 answered in order; schema and state diagram present; Q3 covers all four walkthroughs; Q4 names tests; headings, tables and fences well-formed.

### Major
* **structural-1-1. Who calls `request_approval`** (lines 17, 20, 108, 145): two owners; the note's own `test_pay_only_via_gate` would fail against §3's flow.
* **structural-1-2. State diagram misses transitions the text requires** (24–58 vs 62, 64, 103, 136): (a) no `Paying --> Stopped` after 2 failed retries; (b) gate mismatch returning to `AtCheckout` has no edge (only "409"); (c) deadline / loop guard / OTP and re-login caps can stop any state, diagram shows only "step limit" from Shopping; (d) `SignIn` and `NeedInput` render as orphans; (e) no edge for a cart that does not match the brief. Fix edges and regenerate the PDF.
* **structural-1-3. `Line` type undefined; command payloads untyped** (87, 74, 76, 94); line 94 is not valid Python inside a python fence. Add `class Line`, type command fields.
* **structural-1-4. No Alternatives in the graded note** (line 7 pointer only). PROBLEM_STATEMENT §6 grades "defended trade-offs"/"what you rejected"; §4 asks what agent libraries did for you. Fix: 3–4 line "Rejected" paragraph.

### Nit
* structural-1-5 section numbers off by one from Q numbers (§2 = Q1 …); make "How it works" unnumbered so §N = QN.
* structural-1-6 risks/limits scattered; the main limit (single local model, 5-task prototype) is only in the context file; add one sentence.
* structural-1-7 no problem sentence (root cause) in the note.
* structural-1-8 file references mix path bases, are not links; PDF path does not resolve from docs/designs/.
* structural-1-9 line 62 "after a sign-in at checkout … pay without asking" reads as paying with no approval (first sign-in happens at checkout, shop/app.py line 179).
* structural-1-10 `run()` return value only in prose; add `RunResult` to the schema.
* structural-1-11 Q5 shows more than three numbers; label line 163 as guardrails, not the three.
