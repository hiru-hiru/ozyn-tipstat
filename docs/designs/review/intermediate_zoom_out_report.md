# Stage 8: Intermediate Zoom Out Review

* **Target:** `docs/designs/purchase_agent.md` (whole file, after two critic rounds)
* **Date:** 2026-12-13
* **Reviewer:** egm-zoom-out (Opus), fresh context, zoom-out-standard; prior context: [zoom_out_report.md](zoom_out_report.md)

**Verdict: Approve.** No Blockers, no Majors, 7 optional Nits. The note still solves the root problem (code, not prompt wording, decides whether and when a run may pay) and now reads on its own. The later additions (`Line`, `RunResult`, "Unforeseen cases", "Who checks the cart", the 403 row, the merge rule) each answer a question directly; they are not scope creep. Scenario totals (121, 65, 70, 260, 133→143, 93→161) and the scripted-user handling match `shop/app.py` and `evals/fake_user.py`. No existing code is reinvented (`agent/` holds only the starter `main.py`).

## Earlier findings: status

| # | Earlier finding | Status |
|---|---|---|
| 1 | Who calls `request_approval` | Resolved |
| 2 | 502 retry vs "unknown, never retried" | Resolved (reload + same-cart check adopted from IC-3; `Paying --> Stopped` edge added) |
| 3 | Two "independent" task-kind calls | Largely resolved; leftover is N1 |
| 4 | Overlapping limits, too much detail | Remains (N2) |
| 5 | `ChangeOrder` full list or delta | Resolved |
| 6 | Name the pause mechanism | Resolved (synchronous `start`/`resume`) |
| 7a | Gate refusal on a lookup | Resolved in substance; wording conflict N3 |
| 7b | Gate checks one total three ways | Remains (N4) |
| 8 | Pay-intent purpose; `/checkout` assumption | Partly resolved (N5) |
| 9 | Note does not stand alone | Resolved |
| 10 | Q5 padding | Resolved |
| IC-1 | "No answer" fallback never fires | Resolved |
| IC-2 | Number 3 labels | Resolved (`wanted_info_only` + audit of flagged runs) |
| IC-3 | 502 retry / restart | Resolved |
| IC-4 | Repeated unclear replies by text | Resolved (counted by state) |

## Findings

* **N1.** Two purchase-or-lookup calls still have no evidence they disagree where it matters (temperature-0 runs were identical); Failure C is already blocked structurally. Add one sentence of evidence, or use one call with "can't tell".
* **N2.** The limits paragraph is still too detailed: five limits; progress top-ups make the step cap soft; `type`/`goto`/NeedInput rules are code rules; "(2; a non-answer counts as none)" is hard to parse. Cut to two sentences, move the rest to the full design.
* **N3.** Line 103 "Otherwise back to `AtCheckout`" also covers `may_pay` False, which lines 56 and 97 end as `stopped`. Split the two cases.
* **N4.** The gate's `expected_total` check repeats the shop's own 409 check, which the note already handles. Keep approval vs lines and total plus the Pay label.
* **N5.** The crash paragraph is long for an unbuilt part; the readable-history branch pays in a new process, which sits uneasily with "no code path starts a second run"; unclear whether the pay-intent line is written today. Shorten: pay intent is written today for audit; on restart the order record decides; FreshCart has none → `unknown`; resuming with the original yes on a shop with history is future work.
* **N6.** Two ways back after sign-in during payment: the table sends `SignIn` back to `Paying`, the prose re-reads the checkout. Pick one (returning to `AtCheckout` is simpler).
* **N7.** `user_message` is called "source of truth", but `ChangeOrder` replaces `brief.items`. Say `items` and `budget` are authoritative; `user_message` is context and audit record.

**What not to add:** more on CAPTCHA, other shops, reminders or payment methods.

## Elephant notes

* N4 conflicts with the round-1 decision (Issue 21) to keep the `expected_total` check because the 409 is specific to this shop; earlier decided, so it stays settled unless the user reopens it.
* N1 conflicts with the user's Step 6 decision to use two calls; keep unless the user reopens it.
* N3, N5, N6 and N7 are internal consistency fixes and cheap; N2 trades detail for brevity, and the note now has room (3 pages), so cutting is optional.
