# FreshCart purchase agent: context, evidence and limits

* **Author:** Hirthik
* **Date:** 2026-12-12
* **Status:** Draft

Companion to `purchase_agent.md`, which holds the design itself (how it works, the contract, approval, failures, guarding, measuring).

## 1. The problem in my words

Buying 1 L of milk took up to 7 browser runs and 2 OTPs, and nothing was bought. All three failures have the same root cause: **whether a task may pay, and when it may pay, was written as words in a prompt, so each prompt edit changed it.**

* **A:** "Stop before paying" made the run end at approval, so a yes started a new run with a new sign-in and a new OTP.
* **B:** "Ask the user to approve" was read as the end of the job.
* **C:** A keyword list decided "is this a purchase?" and misread price checks.

My design takes these decisions out of the prompt. The model decides what things *mean*: what the user wants, what their reply says, and which button to press. Code decides what is *allowed*: whether this run may pay, and whether this exact total has a recorded yes. A prompt edit can make the agent clumsier, but it cannot make it pay without a yes, and it cannot make it stop at the approval.

## 2. Goals

1. A purchase asks the user **once, at checkout, with the exact total** (an integer), and the **same run** pays on a yes. That means the same browser and the same sign-in.
2. A lookup ("check the price of…") **can never pay**. This is enforced by a typed field, not by wording.
3. A changed order at the approval step updates the cart in the same run, then asks again with the new total.
4. A budget in the message ("under ₹150") is never exceeded. The agent never asks for approval above it and never pays above it. It reports the real total instead.
5. The shop's failures are handled inside the run:
   * the price changes after the yes,
   * the payment gateway errors,
   * the shop asks for an OTP again at payment,
   * the session expires,
   * the user never answers.
6. Each failure above stays fixed after a prompt edit, because tests catch the regression and per-run numbers show it.
7. It works with any model that speaks the OpenAI-style chat API, set by three environment variables: the address, the key and the model name.

## 3. Non-goals

What I deliberately did not build, each with a reason. The full list is in §6, Skipped.

* **Resuming a crashed run in a new process.** The evals never restart a run, and a leftover state file could break the next scenario. I describe the design in `purchase_agent.md` §3 (Q3) but did not build it.
* **Other shops, CAPTCHA, and carts that empty behind a proxy.** The test shop has none of these. `purchase_agent.md` §3 says how each would be handled.
* **Waiting endlessly for a decisive answer.** In a real chat app an approval could stay open for hours, with reminders, until the user clearly says yes or no. Here the agent keeps re-asking only while the replies make progress. It stops without paying when there is no answer, when the reply moves on to something else, or when it repeats with nothing new. Because this is a controlled test environment with scripted replies, I skipped the long-wait and reminder flow. The run's time limit is the only backstop.
* **Choosing a payment method ("use my other card").** FreshCart has only UPI QR. The agent tells the user and asks again.
* **Screenshots as the page view.** I measured my own page-to-text instead, and §5 shows why I chose it.

## 4. Evidence: reply classification

On my 10-reply benchmark, Qwen4 classified 9 of 10 the same way on every run. Its one miss was reading "go ahead but use my other card" as `change`. That is safe, because a change always leads to a new approval and never to a payment, but it is wrong. The prompt now names unsupported requests as `unclear`, and this reply is part of the paraphrase tests (`purchase_agent.md` §4). The other model tested, Qwen3.8, read it as `approve`. That is unsafe, and it is the reason a yes must always match an exact total that code checks again before paying.

## 5. Alternatives I rejected

| Alternative | Rejected because |
|---|---|
| **One agent** (one loop, one prompt for chat and browsing) | The brief's setup has two agents, and mixing chat and money in one ever-growing prompt is how A, B and C happened. A typed contract between two parts can be tested. |
| **Prompt-only guardrails** ("never click Pay before a yes") | A prompt edit can undo a prompt rule, and the next edit can break it again. Measured: with Pay visible and nothing forbidding it, Qwen4 clicked Pay at checkout in 3 of 3 benchmark runs, the same way each time. A visible Pay with an explicit ban was not measured. |
| **Agent libraries** (Browser Use, Stagehand) | The library owns the loop and lets the model click anything, Pay included. My design depends on the run pausing at checkout and Pay being reachable only through code. |
| **Screenshots as the page view** | One image per step costs far more tokens and time than compact text. Text is enough for this shop, and the rules allow DOM reading. |
| **Playwright's accessibility snapshot** | Measured on the same 5 tasks, 2 runs each: 8/10 against **10/10** for my own page text, and 16.6 s against 11.8 s per task. It looped for 25 steps on "two dozen eggs and 1 L milk", because identical "Add to cart" buttons differ only by position. Runs at temperature 0 were identical, so in fairness this is 5/5 against 4/5 tasks. |
| **Hosted model APIs** (Grok, Groq free tier, freellmapi) | A zero-spend constraint. Grok has no free tier. Groq's free limits (about 8k tokens per minute) cannot finish a 12-scenario run inside the time limits. freellmapi switches models between calls and breaks provider terms. |
| **Qwen3.8-27B as the main model** | It scored 13/18 against 15/18 on my 18-task benchmark. It turned plain purchases into lookups and read "use my other card" as a yes. |

## 6. Skipped, assumptions and honest limits

### Skipped, and why

See [`SKIPPED.md`](../../SKIPPED.md).

### Assumptions

* "Under ₹150" means strictly below 150. "Up to" or "at most ₹150" means 150 is allowed.
* Quantities are in the shop's units: "a dozen eggs" is 1 pack of 12, and "2 litres" is 2 × "1 L milk".
* The total includes delivery, which is what the shop charges and what the user is asked to approve.
* One shop per run, and the shop's address comes from the caller (`shop_url`).

### Honest limits

* **The model is the biggest risk.** I developed and measured everything on one local model, Qwen4-35B-A3B. The code takes any OpenAI-compatible endpoint through `LLM_BASE_URL`, `LLM_API_KEY` and `LLM_MODEL`. A weaker model will be slower and will miss more steps, but the money gate holds whatever the model is. I have asked Tipstat which model the graders use.
* **The prototype is small:** 5 tasks, 2 runs each. It shows a direction, not a guarantee.
* **Production numbers need labels I do not have.** Number 3 in `purchase_agent.md` §5 relies on proxies and a manual audit.

## 7. Results

Measured on 13 Dec 2026 with Qwen4-35B-A3B on a local oMLX server.

**Public evals** (`python -m evals.run`): 12/12 in each of three consecutive runs. [`eval_results.json`](../../eval_results.json) is the third. Scenarios took 3 to 25 s each, against a 600 s limit.

**Real-model meaning checks** (`pytest -m model`, new wordings, not eval texts): 4/4 tests passed.

| Check | Result |
| --- | --- |
| Lookups (20) given permission to pay | 0 |
| Purchases (20) recognised | 19; one was not classified, which leads to a clarifying question, not a payment |
| Budgets (15) read exactly | 15 |
| Non-yes replies (30 replies in the set) read as `approve` | 0; one "forget it, never mind" was read as `decline` instead of `moved_on`, and both stop |

**The `purchase_agent.md` §5 numbers**, from the 36 run logs of the three eval runs:

| Number | Result | Target |
| --- | --- | --- |
| Sign-in OTPs per paid order | 1.0 (21 over 21) | 1.0 |
| Yeses to the final total that ended `paid` in the same run | 21 of 21 | at least 98% |
| Lookups that asked approval or reached Pay | 0 of 3 | 0 |

Guardrails: in all 12 scenarios of `eval_results.json`, each paid total equalled the last approved total and its QR amount, and no run made two orders. The logs show no errors. Each run made 9.3 model calls and used about 6,900 tokens on average; the median call took 0.86 s.

These are 12 scripted scenarios on one model, run three times at temperature 0, so they show the paths work, not production rates.
