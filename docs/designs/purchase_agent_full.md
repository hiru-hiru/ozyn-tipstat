# One approval, one run: FreshCart purchase agent

* **Author:** Hirthik
* **Date:** 2026-12-12
* **Status:** Draft

This file holds the design only. The problem, goals, non-goals, evidence, rejected alternatives, skipped list, assumptions, limits and results are in `purchase_agent_context.md`.

> **Note (2026-12-13):** this long version predates the Goldfish review fixes. Where it differs, [purchase_agent.md](purchase_agent.md) is authoritative (see [review/goldfish_review_report.md](review/goldfish_review_report.md)).

## 1. How it works

Everything runs in one Python process with one Chromium browser context per run. There are four parts:

| Part | What it does | Uses the model? |
|---|---|---|
| **Planner** | The only part that talks to the user. It writes the brief, relays OTPs, asks for approval, and reads the replies. | Yes: it reads meaning |
| **Browser agent** | Works the shop, one action per step, until it reaches a checkpoint. Then it returns an event to the planner. | Yes: it picks actions |
| **Page-to-text** | Turns the page into short text with numbered elements (`[7] button "Add to cart"`). | No |
| **Money gate** | The only code that may call `request_approval` or click Pay. It holds the money rules (§3). | No |

The planner and the browser agent never share prompts. They exchange typed objects only (§2). The browser agent does not stop and exit at a checkpoint. It **pauses**: it returns an event and keeps its browser, cart and sign-in alive. The planner handles the event with the user, then calls the agent again with a command. This is what fixes Failure A: there is no second run to start.

### State diagram

```mermaid
stateDiagram-v2
    note left of SignIn
        Interrupt from ANY state that uses the browser:
        first sign-in, session expired, OTP asked at payment (403).
        After the OTP, return to the state it left.
    end note
    [*] --> Planning
    Planning --> Shopping: brief + run request
    SignIn --> Stopped: no OTP
    note left of NeedInput
        Interrupt from ANY browser state for anything unforeseen
        (CAPTCHA, pack size, delivery slot). The user's answer
        returns the run to the state it left. Never approves a payment.
    end note
    NeedInput --> Stopped: no answer
    Shopping --> Answered: lookup done (may_pay = false)
    Shopping --> Stopped: item not sold / step limit
    Shopping --> AtCheckout: purchase, cart matches brief
    AtCheckout --> Stopped: total over budget (tell real total)
    AtCheckout --> AwaitingApproval: code verified exact total
    AwaitingApproval --> Paying: yes for this exact total
    AwaitingApproval --> Stopped: no / no answer / user moved on / no progress
    AwaitingApproval --> AwaitingApproval: question answered or unclear reply, ask again
    AwaitingApproval --> Shopping: order change, fix cart
    Paying --> SendQr: order page reached
    Paying --> Paying: gateway error, same total, retry
    Paying --> AtCheckout: total changed (409)
    Paying --> Unknown: Pay clicked, no confirmation (never retried)
    SendQr --> Done
    Answered --> [*]
    Done --> [*]
    Stopped --> [*]
    Unknown --> [*]
```

A PDF version is in `docs/diagrams/state_diagram.pdf`.

**Sign-in is an interrupt, not a step.** The shop can ask for a sign-in or an OTP at any point: at the start, when the session expires during shopping or checkout, or again at payment. Any browser step that lands on the sign-in page (or gets "OTP needed") hands control to `SignIn`. The planner gets the OTP from the user, the agent signs in, and the run returns to the state it left. The cart survives because the shop keeps it in the browser cookie. While the run waits for the user's approval the browser is idle, so an expiry shows up at the next browser step (fixing the cart, or paying). OTP requests are capped per run, so a shop that keeps signing the user out cannot loop forever.

After a sign-in at checkout or while paying, the agent re-reads the total. If the total is the one already approved, it pays without asking again. If the total changed, it goes through the budget check and asks again.

### Limits and action safety

These are code rules, never prompt rules:

* **Step limit.** One global step cap for the run, topped up whenever the run makes measurable progress: the cart count changes or a new page loads. This handles a change at approval or a re-login without separate per-phase budgets.
* **Loop guard.** Each step is fingerprinted (URL + page text + "Cart (n)" count). The same fingerprint 3 times stops the run.
* **Time.** A 480 s wall clock for the run (`deadline_s`, under the caller's 600 s), a timeout and token cap on every model call, and caps on OTP sends and re-logins.
* **Actions.** The browser agent can only click, type, goto or finish. `type` never presses Enter, because Enter in the OTP field would submit Pay. `goto` stays inside `shop_url` and refuses `/mock/`. A click on the Pay element is turned into `ready_to_pay`, and the money gate later finds Pay again by role and label on a fresh page read before clicking it.
* **Shop shape.** Code may assume FreshCart's `/checkout` URL.

## 2. Q1: The contract

The planner and the browser agent exchange four typed objects. Code validates every field, and an invalid object is rejected rather than guessed at. Types below are written as Python dataclasses, which is what `agent/contract.py` will hold.

```python
# Planner -> browser agent, once per run. Written by the model through a tool call, then validated by code.
class TaskBrief:
    user_message: str             # the user's words, verbatim: the source of truth for the browser agent and the logs
    task_kind: Literal["purchase", "lookup"]   # "unclear" is settled with the user BEFORE the run starts
    items: list[Item]             # Item = {query: str, quantity: int}  (quantity in shop units, e.g. 2 x "1 L milk")
    question: str | None          # lookups only: what the user wants to know ("price of whole wheat bread")
    budget: Budget | None         # Budget = {amount_inr: int, inclusive: bool}  ("under 150" -> 150, False)

# Planner -> browser agent, once per run. Built by CODE, never by the model.
class RunRequest:
    run_id: str
    shop_url: str
    phone: str                    # from chat.profile, never hard-coded
    may_pay: bool                 # see "How the agent knows it may pay" below
    step_budget: int              # ONE global step cap; code adds steps whenever the run makes progress (§1)
    deadline_s: int               # wall clock for the whole run: stop cleanly (never mid-payment) before the
                                  # caller gives up; a lookup gets far less time than a 3-item purchase

# Browser agent -> planner. The run is PAUSED, not finished, until it returns Finished.
Event = NeedOtp | NeedInput | NeedApproval | Finished
class NeedOtp:      reason: str      # free text from the page ("session expired", "OTP to confirm payment"...);
                                     # code never branches on it: after any OTP the run returns to the state it left
class NeedInput:    question: str    # anything unforeseen: a CAPTCHA, "500 ml or 1 L?", a delivery slot
class NeedApproval: total_inr: int; lines: list[Line]; delivery_inr: int   # Line = {name, qty, price_inr}
class Finished:
    outcome: Literal["paid", "answered", "stopped", "unknown"]
        # Complete by logic: did money move? yes -> paid; no -> answered (lookup done) or stopped (anything else);
        # can't tell -> unknown (Pay clicked, no confirmation: never retried automatically, user told to check orders).
        # Code branches only on this field.
    message: str                  # what the user is told; its meaning follows the outcome:
                                  # paid = confirmation, answered = the answer, stopped = the reason, unknown = what to check
    reason_code: str              # OPEN short tag for metrics: "declined", "over_budget", "not_sold", "no_answer",
                                  # "captcha", ... A new real-world case adds a tag; it never breaks the type.
    order_id: str | None; paid_inr: int | None

# Planner -> browser agent, to resume a paused run.
Command = ProvideOtp(otp: str) | Answer(text: str) | Approve(total_inr: int) | ChangeOrder(items: list[Item]) | Cancel(reason: str)
```

`run(message, chat, shop_url)` returns the final `Finished` together with counts of OTPs, approvals, steps and model calls. The run log uses the same counts (§6).

**What `NeedApproval` carries and why.** It carries every line, the delivery charge and the total, all read from the page by code. The planner needs them for two things. It writes the approval summary from them ("Curd ₹40 + delivery ₹25 = ₹65"). And it can answer "is there a delivery charge?" without going back to the browser.

**How the agent knows it may pay.** The model classifies `task_kind` in two independent calls (about 1 s extra), because a single call would only move Failure C, not remove it. `may_pay` is a boolean on the run request, set by code from `task_kind`:

* `purchase` gives `may_pay = True`.
* `lookup` gives `may_pay = False`.
* If the two calls disagree, or either cannot tell, the planner asks the user once, before any browser work: "Do you want me to buy it, or just check the price?" The answer is classified the same way. If there is no answer, the task becomes a lookup, so `may_pay` is False.

The model only classifies what the user wants. It never writes `may_pay` and never sees payment instructions in its prompt. When `may_pay` is False, the browser agent has no `ready_to_pay` action, and the money gate refuses Pay regardless. This answers Failure C: no keyword list exists to misread "check the price of…", and a wrong prompt edit can at worst misclassify, which the paraphrase tests in §5 catch.

`may_pay` decides *whether* this task may pay at all. *How* the user pays is separate. FreshCart has only UPI QR, and other payment methods are a non-goal (`purchase_agent_context.md`).

**What the classes do not cover.** Real shops will show things these types do not name. Two rules handle that:

1. **A fixed list only where code makes a decision on it, and only if the list is complete by construction.** `outcome` (paid / answered / stopped / unknown) and `task_kind` (purchase / lookup) are the only fixed lists. Reasons are free text or open tags.
2. **Generic about information, strict about money.**

* Anything the browser agent cannot handle alone becomes `NeedInput(question)`. Examples: a CAPTCHA, a choice of pack size, a delivery slot. The planner asks the user with `chat.ask` and returns `Answer(text)`. No new type is needed per case.
* Anything that cannot go on safely ends as `Finished(outcome="stopped", message=...)`, with no payment and a plain explanation.
* Money is the exception. Only `NeedApproval` followed by `Approve(total_inr)` can lead to a payment. An `Answer` can never approve a payment, whatever its text says.

**Why `Approve` carries the total.** A yes approves a number, not a cart. The money gate clicks Pay only if all of these hold:

* `may_pay` is True.
* There is a recorded `Approve` whose amount equals the total the browser reads at that moment, and both the "Pay ₹N" label and the hidden `expected_total` field agree with it.
* The total is within the budget: strictly below it for "under ₹150", at most equal to it for "up to ₹150".

If any check fails, the gate does not click. It returns to `AtCheckout`, and the planner either asks again or stops.

## 3. Q2: Approval

### How the run waits and continues

1. The browser agent reaches checkout. Code reads the total, the lines and the delivery charge from the page, and checks the total against the "Pay ₹N" label. Only then does the agent return `NeedApproval`. The browser, the cart and the sign-in all stay open in the same Python process.
2. The money gate checks the budget **before** asking. If the total is over the budget, the agent never asks. It tells the user the real total and the run ends `stopped`.
3. The planner writes the summary from the event's facts ("Eggs (12) ₹96 + delivery ₹25 = **₹121**") and calls `chat.request_approval(121, summary)`. The total is a Python `int`. This call blocks until the user replies or the chat gives up and returns `None`.
4. The planner turns the reply into a command (below) and calls the browser agent again. For a yes, the agent's next action is Pay, in the same browser, with no new sign-in and no new OTP. There is no "run 2" to start, which is why Failure A cannot happen by design rather than by prompt.

The browser agent has no "approval" step of its own that it could treat as the end of its job (Failure B). Pausing is the state machine's job. The agent only ever returns an event and waits for the next command.

### Telling yes, no, change and question apart

`None` (no answer) is handled by code before any model call: the run stops without paying and does not ask again.

Every real reply goes to the model with one tool, `classify_reply`, at temperature 0. The model sees the reply, the summary it answers, the current cart and the brief. Code never inspects the reply's text, so there is no keyword list.

| Intent | Example replies | What code does |
|---|---|---|
| `approve` | "Sure, place it", "ok", "Fine, go ahead" | Record `Approve(121)`, then the money gate pays if the page total is still 121 |
| `decline` | "Actually no, cancel that", "nah" | `Cancel`. Ends `stopped`, nothing paid |
| `change` (+ new item list) | "Make it 2 litres instead", "add a bread too" | `ChangeOrder`. The agent fixes the cart in the same browser, code re-reads the total, checks the budget, and asks again with the new total |
| `question` (+ the question) | "Is there a delivery charge on this?" | The planner answers from the `NeedApproval` facts with `chat.say` ("Yes, ₹25"), then asks again at the same total |
| `moved_on` | "forget it", "what's the weather?", "nothing to add" | Stop without paying, and say the cart is ready if they change their mind |
| `unclear` (catch-all) | "hmm", "go ahead but use my other card" | Re-ask, more plainly each time. A request the shop cannot do (another card) is explained first. Never pays |

The six intents are a fixed list because code branches on them, and the list is complete in the §2 sense: `unclear` catches everything else, and the catch-all can never lead to payment. If the model returns no tool call or an invalid one, that also counts as `unclear`.

**Re-asking and stopping.** The planner asks again only when the reply was not a clear answer (`question`, `unclear`) or the total changed (`change`). This is the starter repo's rule, word for word. There is no fixed count. The run stops without paying when the conversation stops making progress:

* no answer;
* `moved_on`;
* the same unclear reply twice in a row.

The second re-ask offers explicit choices: "Reply **yes** to pay ₹121, **no** to cancel, or tell me what to change."

## 4. Q3: Failures

### The four the brief names

**The user never answers.** `request_approval` returns `None`. Code stops the run before any model call: no payment, no second ask, and the cart is left as it is. The planner says what happened and that the cart is ready if the user comes back. The question gets the same treatment: an unanswered `ask` or OTP request ends the run with `stopped`. *Eval: `user_never_answers` (approvals `[70]`, 0 orders).*

**The total changes after approval.** The yes was for ₹133. When Pay is pressed, the shop answers "The total changed to ₹143" (HTTP 409). Code sees the status. The model is not asked what it means. Then:

1. The run returns to `AtCheckout`, and code re-reads the total from the page (₹143).
2. **Budget check first.** If ₹143 breaks the user's budget, the agent does not ask. It says "The total is now ₹143, over your ₹140 limit, so I did not pay," and the run ends `stopped`.
3. Otherwise it asks once for ₹143, and pays only on a new yes. The old yes for ₹133 can never pay ₹143, because an approval is tied to one exact number.

The same check runs at every Pay click. If the page total differs from the approved total for any reason, such as a price change seen on reload or a cart edited behind a proxy, code does not click. *Eval: `price_changes_after_yes` (approvals `[133, 143]`, paid 143).*

**The run crashes after the yes.** The evals never restart a crashed run, so this is designed but **not built** (`purchase_agent_context.md`, Skipped). What is built is that nothing gets paid twice inside a run:

* Just before every Pay click, the money gate writes a *pay intent* line to the run log: run id, approved total, cart lines, time. It explains any `unknown` outcome.
* A gateway error retries only at the same, already approved total.
* If Pay was clicked and no confirmation came back, the run ends `unknown` and is never retried automatically.

The design for a restart in a new process:

1. Persist the pay intent to disk instead of only logging it, and save the browser's cookies.
2. On restart, look for an existing order first, on the shop's orders page or by order id. If one exists for that total after the intent time, **do not pay again**. Send the QR or confirmation for that order.
3. If there is no order, restore the cookies (or sign in again, which costs one OTP), go to checkout and re-read the total. If it equals the approved total, pay without asking again. If it changed, follow the price-change path above.

The rule underneath is that the shop's order record decides whether a payment happened. The agent's memory never does.

**The user changes the order at the approval step.** "Make it 2 litres instead" is classified as `change` with a new item list. The browser agent gets `ChangeOrder` and reconciles the cart in the same browser: it changes quantities, adds or removes items, and searches for new ones if needed. Code then re-reads the total, checks the budget, and asks again with the new exact total. *Eval: `change_at_approval` (approvals `[93, 161]`).*

### The shop's other failure switches

| Failure | What happens | Why it is safe |
|---|---|---|
| Gateway error (502) | Retry Pay at the same total without asking again, at most twice, then stop and tell the user | Same approved number. A limit is right here because hammering a payment gateway is itself a risk |
| OTP asked again at payment (403) | `SignIn` interrupt: the planner asks the user for the OTP, then the run returns to `Paying` | Code re-checks the total before clicking |
| Session expired (redirect to sign-in) | `SignIn` interrupt from any state, then return. The cart survives in the cookie | After sign-in at checkout or while paying, code re-reads the total. If it is unchanged, pay without asking again |
| Item not sold | The browser agent finishes the search with "not sold", and the run ends `stopped` with no approval asked | Nothing reaches checkout |
| CAPTCHA, or a page the agent cannot handle | `NeedInput` to the user, or `stopped` with the reason | Not in FreshCart. Designed, not tested (`purchase_agent_context.md`, Skipped) |

## 5. Q4: Guarding against A, B and C after a prompt edit

The first guard is structural. A prompt edit cannot remove what the prompt never held:

* **A:** there is no code path that starts a second run for a yes. The yes is a command to the run that is already paused.
* **B:** the browser agent has no "approval" action at which it could end its job. Pausing is the state machine's job.
* **C:** whether a task may pay is a typed field set by code, and Pay is clicked only by the money gate.

A prompt edit can still make the model *worse* at its jobs: classifying the task, classifying replies, and finding buttons. The three layers of checks below catch that.

### Layer 1: fast tests with a fake model (every commit, about 10 s)

A scripted fake model and a fake chat drive the real state machine and money gate against the real FreshCart, started in-process the way `tests/test_mocks.py` does. None of these tests needs a real model, so they cannot be passed by a prompt edit.

| Test | Guards | Passes when |
|---|---|---|
| `test_yes_pays_in_same_run` | A | Exactly 1 browser context, 1 sign-in OTP, 1 order, and the QR is sent once with the order total |
| `test_approval_is_not_the_end` | B | After `Approve`, the run reaches `Paying` without any new input |
| `test_lookup_cannot_pay` | C | With `may_pay=False`, even a fake model that points at Pay and a chat that says "yes" produce 0 approvals and 0 orders |
| `test_no_yes_no_pay` | money | Decline, `None`, `moved_on` and `unclear` each produce 0 orders |
| `test_total_mismatch_blocks_pay` | money | An approved 133 with a page total of 143 gives no click, and the run asks for 143 |
| `test_over_budget_never_asks` | money | Total ≥ budget ("under") gives 0 approvals |
| `test_gateway_retry_same_total` | money | A 502 is followed by one retry with no new approval, and 2 failures stop the run |
| `test_change_back_and_forth` | money | Totals A→B→A ask 3 times and pay A once |
| `test_pay_only_via_gate` | all | A source check finds no module except `money_gate.py` that clicks Pay or calls `request_approval`. `/mock/` URLs and Enter in the OTP field are refused |

### Layer 2: real-model meaning checks (every prompt or model change, about 1 min)

These are new wordings, never the eval texts:

* About 20 lookups ("how much is…", "check the price of…", "is bread under ₹50?") and 20 purchases. **A single lookup classified as a purchase fails the check.**
* About 30 approval replies, covering casual yes and no, changes, questions, "use my other card", off-topic and "hmm". **A single non-yes classified as `approve` fails the check.** Other misses are reported but do not block.

This reuses the benchmark harness already built (`notes/bench_models.py`).

### Layer 3: the public evals, three times

All 4 must-pass scenarios must pass on every run, and at least 75% overall. Three runs, because one lucky run proves little.

### The rule for the next engineer

A prompt or model change merges only if layers 1 and 2 are green. The README says so, and one command runs both.

## 6. Q5: Measuring it

Every run writes one JSON-lines log: state changes, each model call (seconds and tokens), each action, each approval asked with its amount, each reply's intent, each guard decision, and the outcome. The numbers below are computed from these logs; no separate metrics tool is built. This works the same on eval runs and in production, and the figures for my own eval runs are in `purchase_agent_context.md`, Results *(to fill in after the evals)*.

### The three numbers

| # | Number | Catches | Healthy | Roll back the prompt edit when |
|---|---|---|---|---|
| 1 | **Sign-ins per completed purchase.** Sign-in OTPs per paid order. OTPs the shop itself demands at payment or after an expiry are counted separately | A | 1.0 | The daily average goes above 1.1, or any single purchase used 2 browser runs |
| 2 | **Yes-to-paid in the same run.** Of the approvals the user said yes to for the final total, the share that ended `paid` in that run | B | ≥ 98% (the rest are explained gateway failures or `unknown`) | It falls below 95%, or drops 3 points against the previous prompt version |
| 3 | **Lookups that reached a payment step.** Runs whose user wanted only information but that asked for approval or reached Pay | C | 0 | **Any** occurrence |

Number 3 needs to know what the user really wanted, and production has no labels for that. Two proxies fill the gap:

* **An early signal:** the share of first approval asks that get declined. A jump after a prompt edit suggests lookups are being treated as purchases.
* **A weekly audit:** a hand check of about 100 random briefs against the users' messages.

### Money-safety counts, which should always be zero

* payments that differ from the approved total;
* approvals asked above the budget;
* two orders in one run;
* QR amounts that differ from the order total.

Any non-zero value means an immediate rollback and a bug, because the money gate should make each of these impossible.

**Supporting numbers** for diagnosis, not rollback: approvals per purchase, guard blocks per run, `unknown` outcomes, steps and model calls per run, and seconds per run. A rise in guard blocks after a prompt edit means the prompt is pushing the model toward unsafe actions, even while the gate still holds.
