# One approval, one run: FreshCart purchase agent

* **Author:** Hirthik
* **Date:** 2026-12-12, updated 2026-12-14
* **Status:** Implemented in `agent/`; public evals 12/12 in three runs (results in [context](purchase_agent_context.md) §7)

**Context.** The agent buys groceries, or checks prices, on FreshCart (a local test shop) and reaches the user only through `chat` (`say`, `ask`, `request_otp`, `request_approval`, `send_payment_qr`). The evals call `run(message, chat, shop_url)` with a 600 s limit. Pay creates the order and shows a UPI QR for the user. The old agent failed three ways: **A**, a yes started a second run and OTP; **B**, asking for approval ended the job; **C**, a keyword list read price checks as purchases. Root cause: whether and when to pay lived in prompt wording. Sections 1–5 answer Q1–Q5. Detail: [context](purchase_agent_context.md), [implementation plan](purchase_agent_impl_plan.md); [full design](purchase_agent_full.md) is older background, superseded where different.

**The principle.** The model decides what things *mean*: what the user wants, what a reply says, which button to press. Code decides what is *allowed*: whether this run may pay, and whether this cart at this total has a recorded yes. A prompt edit can make the agent less accurate, but it cannot make it pay without a reply classified as `approve` for the exact cart and total on screen, or end its job at the approval; misclassified replies are caught by the §4 layer-2 checks.

## How it works

One Python process, one browser context per run. The **run loop** (code) owns the `chat` object, builds `RunRequest`, calls the browser agent's `start`/`resume` and holds the money gate. The **planner** (model) writes the brief, reads replies and answers questions; code builds the approval summary and fixed messages from the facts. The **browser agent** (model) works the shop one action per step until a checkpoint (it returns `NeedOtp`, `NeedInput`, `NeedApproval` or `Finished`). **Page-to-text** (code) turns a page into short text with numbered elements (`[7] button "Add to cart"`). The **money gate** (code, given both `chat` and the page) is the only code that calls `request_approval` or clicks Pay. `run()` catches every error, ends `stopped` (or `unknown` if Pay was clicked), tells the user and returns normally.

Planner and browser agent share no prompts, only typed objects (§1). At a checkpoint the browser agent **pauses**, not exits: browser, cart and sign-in stay alive while the run loop talks to the user. No second run exists, which removes Failure A.

```mermaid
stateDiagram-v2
    note left of SignIn
        Interrupt from ANY browser state: first sign-in or
        session expired. After the OTP, return to that state.
        Any state also stops on deadline / loop guard / caps.
    end note
    [*] --> Planning
    Planning --> Shopping: brief + run request
    SignIn --> Stopped: no OTP
    note left of NeedInput
        Interrupt from ANY browser state for the unforeseen
        (CAPTCHA, pack size). Answer returns to that state; never pays.
    end note
    NeedInput --> Stopped: no answer / cap
    Shopping --> Answered: lookup done (may_pay = false)
    Shopping --> Stopped: item not sold / step limit
    Shopping --> AtCheckout: purchase, cart matches brief
    AtCheckout --> Stopped: total over budget (tell real total)
    AtCheckout --> AwaitingApproval: code verified exact total
    AtCheckout --> Paying: yes already recorded for this cart and total
    AwaitingApproval --> Paying: yes for this cart and total
    AwaitingApproval --> Stopped: no / no answer / user moved on / no progress
    AwaitingApproval --> AwaitingApproval: question answered or unclear reply, ask again
    AwaitingApproval --> Shopping: order change, fix cart
    Paying --> SendQr: order page reached
    Paying --> Paying: gateway error, same cart, retry
    Paying --> Stopped: 2 retries failed
    Paying --> AtCheckout: total changed (409) or gate mismatch
    Paying --> Unknown: Pay clicked, no recognised result (never retried)
    SendQr --> Paid
    Answered --> [*]
    Paid --> [*]
    Stopped --> [*]
    Unknown --> [*]
```

[Diagram as PDF](../diagrams/state_diagram.pdf). After a sign-in the cart survives in the shop's cookie; same lines and same total with a recorded yes → pay without asking; anything changed → budget check and a new ask. `NeedOtp` is raised only after the shop has sent the code (on reaching `/verify`, or after the `/pay/otp` redirect); asking earlier gets a stale or missing code.

**Limits and actions, in code.** One step cap, topped up on progress (cart count changes or a new URL path); a loop guard stops when URL, page text and cart count are the same 3 steps in a row; `deadline_s` = 480 s, checked before each model and chat call, and no Pay click starts after it; model-call timeouts; caps on OTP sends and re-logins, and 2 `NeedInput` per run (a reply that does not answer counts as no answer). Actions: click (repeatable up to 20 times on one button, never Pay), type, goto, done, `skip_item` (leave out an unavailable item; it can only shrink the order, and the approval says so), `ready_to_pay` (only when `may_pay`). Pay stays listed to the model, but a click on it is intercepted and never reaches the page: in a purchase, code reads the checkout and returns `NeedApproval`, or hands over to the gate if a yes for this cart and total is recorded; with `may_pay` False the run ends `stopped`, never asking. `done` at checkout is refused in a purchase. `type` never presses Enter; `goto` stays in `shop_url`.

## 1. Q1: The contract

Typed objects, validated by code; an invalid object is rejected, never guessed at (`agent/contract.py`).

```python
class Item:   query: str; quantity: int                # quantity in shop units (2 x "1 L milk")
class Budget: amount_inr: int; inclusive: bool         # "under 150" -> (150, False)
class Line:   name: str; qty: int; line_total_inr: int
class TaskBrief:      # run loop -> agent, once. Items, question, budget from a model tool call, validated by code
    user_message: str                          # verbatim original, for context and logs
    task_kind: Literal["purchase", "lookup"]   # set by code from the two calls below; "unclear" settled before the run
    items: list[Item]                          # authoritative, with budget; ChangeOrder replaces it
    question: str | None                       # lookups only
    budget: Budget | None
    pack_note: str | None                      # set when the amount asked is not whole packs (half a litre)
class RunRequest:     # run loop -> agent, once. Built by CODE, never by the model
    run_id: str; shop_url: str; phone: str     # phone = chat.profile["phone"]
    may_pay: bool
    step_cap: int                              # ONE global step cap; code adds steps on progress
    deadline_s: int                            # 480; no Pay click starts after it; under the caller's 600 s
Event = NeedOtp | NeedInput | NeedApproval | Finished   # agent pauses after each, except Finished, until a Command
class NeedOtp:      reason: str          # free text; code never branches on it
class NeedInput:    question: str        # anything unforeseen: CAPTCHA, pack size, delivery slot
class NeedApproval: total_inr: int; lines: list[Line]; delivery_inr: int   # read by code; total includes delivery
class Finished:
    outcome: Literal["paid", "answered", "stopped", "unknown"]   # order created / lookup done / anything else / can't tell
    message: str          # confirmation, answer, reason, or what to check
    reason_code: str      # open tag; the ones metrics read ("declined", "over_budget", "wanted_info_only") are a fixed list
    order_id: str | None; paid_inr: int | None
Command = ProvideOtp | Answer | Approve | ChangeOrder | Cancel
class ProvideOtp:  otp: str              # reply read by the model (read_otp), code checks the digits are in it; typed by code, masked in the log
class Answer:      text: str
class Approve:     total_inr: int; lines: list[Line]   # the NeedApproval this yes answered
class ChangeOrder: items: list[Item]     # the FULL new list; code replaces brief.items with it
class Cancel:      reason: str
def start(brief: TaskBrief, req: RunRequest) -> Event: ...   # browser agent API: plain synchronous calls;
def resume(cmd: Command) -> Event: ...   # resume(Approve) may return Finished, NeedApproval (after 409) or NeedOtp
class RunResult: finished: Finished; otps: int; approvals: int; steps: int; model_calls: int   # for the log and tests
```

**How the agent knows it may pay.** Two differently framed model calls ("goods or information?", "should money move?"); code sets `task_kind` and `may_pay` (permission to pay) from them, purchase only if both say so. On disagreement the run loop asks once before browsing: `None` → `stopped`; otherwise, unless the model reads the reply as a clear purchase, it is a lookup (safe for money, may miss a purchase). The model never writes `may_pay`; when False there is no `ready_to_pay` and a Pay click ends `stopped`, logging a guard decision. No keyword list exists to misread "check the price of…" (Failure C).

**Unforeseen cases.** Closed lists only where code branches and every case is listed (`outcome`, `task_kind`, and the reply intent, whose catch-all is `unclear`); reasons are open tags. Anything unhandled becomes `NeedInput` → `Answer`, which never approves; only `NeedApproval` then `Approve` leads to payment.

**Who checks the cart.** The browser agent (model) judges that the cart matches `brief.items`; before asking, the planner (model) checks the lines code read against the brief (mismatch → back to Shopping). Code does not judge the match; it checks that lines and total at Pay equal those approved.

**The money gate clicks Pay only if** `may_pay` is True; a recorded `Approve` matches the lines and the total read *now* from `#order-total[data-amount]`, as do the "Pay ₹N" label and the page's hidden `expected_total` field; and the total is within budget ("under" strict, "up to" inclusive). If `may_pay` is False → `stopped`; over budget → `stopped` with the real total; lines, total or label differ from the yes → back to `AtCheckout` for a new ask. A yes approves this cart at this total; any `ChangeOrder` or return to `Shopping` clears it.

## 2. Q2: Approval

1. At checkout, code reads total, lines and delivery, checks the total against the Pay label, then the budget **before** asking (over: never ask, tell the real total, `stopped`).
2. The planner writes the summary ("Eggs (12) ₹96 + delivery ₹25 = ₹121"); the gate calls `chat.request_approval(121, summary)` (₹121 is the example cart) with the verified total as an `int` and blocks until a reply or `None`. A part pack is not a separate question: whole packs go in the cart and `pack_note` is printed above the summary, so the yes covers it. A change is turned into whole packs by its own planner call (`revise_order`), which rewrites or drops the note.
3. The reply becomes a command. On a yes the gate clicks Pay in the same browser, no new sign-in. Pausing belongs to the state machine, so the agent has no approval step to end its job on (Failure B).

**Reading the reply.** `None` → `stopped` before any model call (§3). Every real reply goes to the model with one tool, `classify_reply` (temperature 0; summary, cart and brief as context), which returns an intent, an open reason tag and, for `change`, the full new item list. Code never inspects the reply text.

| Intent | Example | Code does |
|---|---|---|
| `approve` | "ok", "place it" | Record `Approve` for this cart; gate pays if the page still matches |
| `decline` | "nah" | `stopped` ("I only wanted the price" → tag `wanted_info_only`) |
| `change` | "make it 2 litres" | `ChangeOrder` (full list) → fix cart → re-read, budget, new ask |
| `question` | "Delivery charge?" | Answer from `NeedApproval` via `say`, then `request_approval` again at the same total |
| `moved_on` | "weather?" | `stopped`; tell the user nothing was bought |
| `unclear` | "hmm", "other card" | Explain if unsupported, re-ask more plainly; never pays |

A missing or invalid tool call counts as `unclear`. **Re-ask** only after `question`, `unclear` or `change`, with no fixed count; stop without paying on no answer, `moved_on`, or 2 replies in a row without progress (a reply makes progress if it changes the cart or total, or asks a question not yet answered), all within `deadline_s`. The second re-ask offers "Reply **yes** to pay ₹121, **no** to cancel, or tell me what to change."

## 3. Q3: Failures

**No answer.** `None` from `request_approval`, `ask` or an OTP request → `stopped`: no payment, no second ask.

**Total changes after the yes** (409 "The total changed to ₹143"). Code reads the status: back to `AtCheckout`, **budget check first** (over → say so, `stopped`), else a new approval for ₹143 (same rules as §2); pay only on a new yes.

**Crash after the yes** (designed, not built). Before every Pay click the gate logs a *pay intent* (run id, lines, approved total, time). On restart, read the shop's order history: a matching order after that time → never pay again, send its QR; no readable history (FreshCart has none) → `unknown`, user asked to check. Only a readable history without one allows paying: sign in, rebuild the cart from the log, same total → pay without asking, changed → price-change path. **The shop's order record decides whether a payment happened, never the agent's memory.**

**Order changed at approval.** The `change` row in §2: the agent fixes the cart to the full new list, then re-read, budget check, new ask.

**OTP at payment.** If the checkout shows an OTP field, after the yes code clicks Send OTP (a link to `/pay/otp`, which redirects back to `/checkout`), waits for the reload, re-verifies lines and total, gets the code via `request_otp`, types it and clicks Pay, so the OTP (valid 120 s) is fresh. Code reads the HTTP status of the Pay response, since 409, 502 and 403 pages all sit at `/pay`.

| What code sees after Pay | Then |
|---|---|
| Order page `/payment/<id>` | `SendQr`: element screenshot of `#upi-qr`, amount from "Scan to pay ₹N"; `paid` |
| 409 total changed | `AtCheckout`: budget check, new approval |
| 502 gateway error | `goto /checkout` (never reload, which re-posts): same lines and total → retry (max 2, then `stopped`); else `unknown` (a real gateway may have charged) |
| 403 (payment OTP bad) | New payment OTP once (in the OTP cap), else `stopped` |
| `/login` (session expired) | `SignIn`, then the gate re-reads the checkout before Pay |
| Anything else | `unknown`, never retried; user told to check orders |

## 4. Q4: Guarding it

**Structural first.** A: no code path starts a second run. B: no approval step to end on; `done` at checkout refused. C: permission to pay (`may_pay`) is a code-set field; only the gate clicks Pay. Three layers catch model errors code does not block:

1. **Fake-model tests** (every commit, target ≤10 s, real state machine and FreshCart): `test_yes_pays_in_same_run` (A: 1 context, 1 OTP, 1 order, 1 QR), `test_approval_is_not_the_end` (B), `test_lookup_cannot_pay` (C, even when the model points at Pay), `test_no_yes_no_pay`, `test_total_mismatch_blocks_pay`, `test_change_back_and_forth` (A→B→A pays once), `test_pay_only_via_gate` (only `agent/money_gate.py` clicks Pay or asks approval; `/mock/` and Enter refused).
2. **Real-model meaning checks** (every prompt or model change; new wordings, never eval texts): ~40 lookups/purchases through both calls, ~15 budget wordings, ~30 approval replies. **One lookup given `may_pay`, one wrong budget, or one non-yes read as `approve` fails.**
3. **Public evals, three runs, before each release**: all must-pass every time, ≥75% overall; a must-pass failure blocks the release.

**Merge rule:** a prompt or model change merges only when layers 1 and 2 (one README command) are green.

## 5. Q5: Measuring it

Each run writes a JSON-lines log (states, model calls, actions, approvals, reply intents, guard decisions, outcome); the numbers come from it.

| # | Number | Catches | Target | Roll back the prompt or model version when |
|---|---|---|---|---|
| 1 | Sign-in OTPs per paid order (excluding payment OTPs and re-logins after expiry) | A | 1.0 | Daily mean > 1.1, or any purchase used 2 runs |
| 2 | Yeses to the final total that end `paid` in that run | B | ≥ 98% | < 95%, or −3 points vs previous prompt |
| 3 | Lookups that asked approval or reached Pay | C | 0 | Any confirmed (`wanted_info_only`, audit hit), or share of first asks answered `decline` up 5 points |

Number 3 has no production labels; the `wanted_info_only` tag and a weekly audit of flagged runs stand in. **Guardrails (not the three), always zero, else immediate rollback:** payments ≠ approved total, approvals above budget, two orders in one run, QR amount ≠ order total.

## Rejected and limits

Rejected: one agent for chat and browsing (no testable contract); prompt-only guardrails (a prompt edit can undo a prompt rule; with Pay visible and nothing forbidding it, Qwen4 clicked Pay at checkout in 3 of 3 runs, and a visible Pay with an explicit ban was not measured); Browser Use and Stagehand (they own the loop; pausing at checkout and routing Pay through our gate means patching their action layer); screenshots (more tokens per step than page text); persisting state and resuming on a chat event (the cart and sign-in die with the browser, and each run gets a fresh one). Limits: measured on one local model (Qwen4-35B-A3B) and a 5-task prototype; one live browser per pending approval, which must be answered within `deadline_s`; crash recovery not built; CAPTCHA and proxy-emptied carts untested; page text is untrusted model input: it can change what is clicked, not whether Pay is allowed.
