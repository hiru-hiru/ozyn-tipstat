# Stage 6: Comprehension Test

* **Target:** `docs/designs/purchase_agent.md` (FeatureRange = whole file, lines 1–164; DetailedRange = N/A)
* **Date:** 2026-12-13
* **Reviewer:** egm-comprehension (Opus), fresh context, read only the target and its persona; no document standard

## What this proposes

An agent that shops on FreshCart for a user. It handles both "buy X" and "check the price of X". For a purchase, it asks the user once to approve the exact total, then pays in the same browser session without starting a new run. The design has four parts in one process. A model-driven planner talks to the user. A model-driven browser agent clicks through the shop. A converter turns each page into numbered text. A code-only "money gate" is the one component allowed to ask for approval or click Pay. The planner and the agent exchange typed objects. The agent pauses at checkpoints (OTP, unforeseen input, approval) instead of exiting. Code, not the model, decides whether the run may pay. A purchase is paid only when a recorded approval matches the total currently on the page and the total is within budget. The rest of the document covers how replies are read, how shop failures are handled, three test layers that guard against three named failures (A, B, C), and log-derived metrics with rollback thresholds.

## How the existing system works, per this document

FreshCart is a web shop with a `/checkout` page and a "Pay ₹N" button. The page has a hidden `expected_total` field. The shop returns 409 when the total changes, 403 when it wants an OTP at payment, and 502 on gateway errors. It keeps the cart in a cookie, and payment is by UPI QR. The user is reached through a `chat` interface (`ask`, `say`, `request_approval`, `profile`). `request_approval` blocks and returns a reply or `None`. An earlier agent apparently showed three failures, A, B and C. Guessed, never stated: A means a second run (with a second sign-in) after the user says yes. B means the agent treats asking for approval as the end of its job. C means a price check gets misread as a purchase because of a keyword list. Behavior is scored by "public evals" with must-pass cases. The document leaves most of this existing system to other files (line 7), so this paraphrase is partly reconstructed from fragments.

## Findings

1. **Major: Failures A, B, C are never defined** (lines 22, 99, 109, 141–145, 155–159). §5 is organized around them and every §6 row says which it catches. **Fix:** a short definition of each at first use.
2. **Major: the note is not self-contained** (line 7, the Q1–Q5 headings). A reader alone does not know the five questions, who the user is or what channel they use, whether FreshCart is real or a local mock, or what the evals are. **Fix:** a two-to-three-sentence context paragraph.
3. **Major: who calls `request_approval`** (line 20 and line 145 say the gate; line 108 says the planner). Contradiction.
4. **Major: `ready_to_pay` is undefined** (lines 64, 99 vs line 84). It is not among the events, commands or listed actions (line 64 lists click, type, goto, done). The path "agent reaches Pay → NeedApproval → gate clicks" is unclear.
5. **Major: what Pay and the QR do is unexplained** (lines 49, 53, 89, 99, 130, 163). Does clicking Pay create an order with a QR the user scans, or move money with the QR as a receipt? This changes what `outcome = "paid"` ("money moved") means, what "QR amount ≠ order total" protects against, and who receives the QR through which `chat` call.
6. **Major: re-pay after sign-in can read as paying without a yes** (line 62). A sign-in "at checkout" can happen before any approval. **Fix:** "if a yes for this total is already recorded".
7. **Major: retryable 502 vs never-retried `Unknown`** (line 136 vs lines 52, 130). The note does not say how code tells them apart, which is exactly what prevents a double charge.
8. **Major: "ask once for ₹143"** (line 128) vs §3's re-ask with no count cap (line 122). Override, or one fresh approval cycle?
9. **Major: what makes the two `task_kind` calls independent** (line 99). Same prompt at temperature 0 would nearly always agree.
10. **Major: "the caller" and its timeout are unnamed** (lines 82, 64), so the 480 s choice cannot be checked.
11. **Nit:** the `chat` interface is used but not introduced; "121" in line 108 is not labelled as an example; why "a Python `int`" matters is unsaid; how OTPs reach the user and return is implicit.
12. **Nit:** `/mock/` and `expected_total` are unexplained (lines 64, 103, 145).
13. **Nit:** caps have no values (initial `step_budget`, top-up size, OTP and re-login caps); "measurable progress" is given by example only; the interaction of a page load each step with the fingerprint guard is not spelled out (line 64).
14. **Nit:** in the diagram, `SignIn` and `NeedInput` have no transitions, only notes (lines 24–58).
15. **Nit:** `Line` is not defined (line 87), the caller of `run()` is unnamed (line 97), and `notes/bench_models.py` is assumed known (line 146).
16. **Nit:** §6 does not say what gets rolled back (prompt or model version) or what "production" means for a take-home agent (lines 155–163).

**Reviewer's summary:** the core idea, the contract and the approval flow can be paraphrased from this file alone. The main gaps are the undefined Failures A/B/C and missing context (1–2), and inconsistencies around who calls `request_approval`, `ready_to_pay`, re-pay after sign-in, and 502 vs `Unknown` (3, 4, 6, 7).

## Elephant notes

* The paraphrase matches the intended design. The guessed meanings of A, B, C are right, which shows they are inferable but should still be stated.
* Overlaps with Stage 5: #3 = zoom-out #1; #7 = zoom-out #2 / IC-3; #9 = zoom-out #3 / IC-1; #1 = zoom-out #9.
* New in this stage: #4 (`ready_to_pay`), #5 (Pay vs QR meaning), #6 (re-pay after sign-in wording), #8 ("ask once" vs re-ask rules), #2 and #10 (missing context).
