# Live demo page: design

Date: 2026-12-14. Deadline for the whole take-home: 23:59 IST today.

## Why

The take-home needs a screen recording of the demo, under 5 minutes (PROBLEM_STATEMENT.md §5). The graders should see, in one window, the whole story: the user's chat, the sign-in code (OTP) arriving and being given to the agent, the real browser the agent drives, and how the agent decides inside (states, model calls, the money gate). Hirthik records it live: he types the user's side himself.

## Goals

* One local web page, story-mode layout (picked from three mockups):
  * **State ribbon** across the top. It lights up the agent's current state as it moves: Planning → Shopping → SignIn → AtCheckout → AwaitingApproval → Paying → Paid, plus the branches as they happen (back to AtCheckout after a price change, a second code at payment, Stopped with its reason, a gateway-error retry, Answered for a price check, NeedInput).
  * **Left column:** six scenario buttons (A–F below), the chat, the user's phone (SMS inbox showing the latest code), and a reply box where Hirthik types.
  * **Right column, the agent's browser:** a live screencast (moving video, not per-step screenshots) of the agent's own Chromium page, with the URL above it. Alongside or toggled: **what the agent sees**, i.e. the exact numbered page text the model was given this step, and the action it chose (`click 6`, `type 3 "milk"`, `goto /checkout`, `ready_to_pay`). The element it clicks or types into is highlighted on the video.
  * **Bottom strip, timeline:** each model call (role, answer, seconds), each code decision (`may_pay = True`), each browser action, each code sent, each approval asked, how each reply was read, and the **money gate's checks** at Pay with values: "yes recorded for ₹N ✓", "page total ₹N = approved ✓", "within budget ✓", or the refusal.
* Live runs of the real agent (`run_task`) against the real shop and the local model. Nothing scripted.
* Six scenarios, one button each. The message is prefilled in the input and editable; the button also sets the shop's failure switch and resets the shop first.

| | Scenario | Prefilled message | Shop switch | What it shows |
|---|---|---|---|---|
| A | Order | "Order 1 L milk" | none | One run, one sign-in code, approval of the exact total, Pay, QR |
| B | Price check | "What does a whole wheat bread cost on FreshCart? Only tell me the price." | none | Never asks for approval, never pays |
| C | Price changes after yes | "Order a litre of milk and a curd from FreshCart" | `price_bump` | Re-checks, asks again for the new total, pays only on a new yes |
| D | Code at payment | "Please order a dozen eggs from FreshCart" | `otp_at_payment` | Pauses mid-checkout for a second code, resumes in the same browser |
| E | Over budget | "Order eggs and a litre of milk, but only if the total stays under ₹150" | none | Money gate refuses before asking |
| F | Gateway error | "Buy a loaf of whole wheat bread" | `pay_fail_once` | Retries once at the same total without asking again |

Messages B–F are the public eval texts, already known to pass. A is new and short for the opening.

* The user's side, all typed by Hirthik in the reply box:
  * `ask` and `request_otp` and `request_approval` block the agent until he sends a reply. No reply within 120 s counts as no answer (`None`), as in the real chat.
  * The phone panel shows the newest SMS code for the profile's phone, read by the demo server from the shop's `/mock/sms` (the user's side, allowed). He reads it there and types it.
  * `send_payment_qr` shows the QR image and amount in the chat with an "I've paid" button; the button marks the order paid (`/mock/scan`, as `chat.py` does) and lets the agent return.
* A "Reset" control: stops nothing mid-run, but clears the page and the shop between takes.
* Looks clean and modern enough for a recording at 1440×900 or larger. Light theme.

## Non-goals

* No replay mode in this build (it was discussed as a backup; deferred).
* No change to anything under `agent/`, `shop/`, `evals/`, `chat.py`. The graded code, tests, evals and submission zip must stay valid.
* Not part of the graded deliverable unless Hirthik later chooses to add it; it lives in its own folder.
* No auth, no multi-user, no mobile layout. Runs on localhost only.

## Anti-goals

* Anything that makes the agent behave differently from the graded agent (extra waits inside its logic, different prompts, different limits). Hooks only observe; the one exception is the screencast, which must not slow steps noticeably.
* The agent calling `/mock/*`. Only the demo server (playing the user and the test harness) does.
* A page that looks faked: every panel must come from the live run.

## Constraints

* Python 3 with the repo's `.venv` (Flask and Playwright already installed). No new dependencies, no build step, no CDN (the page must work offline): plain HTML, CSS and JavaScript in one file.
* The agent uses Playwright's sync API in its own thread. Playwright objects may only be touched from that thread. CDP screencast frames are delivered only while that thread is inside a Playwright call; during a model call (about 1 s) the picture simply holds, which is fine because nothing on the page changes then.
* The model is the local oMLX Qwen4 at `LLM_BASE_URL`; one run at a time.
* The shop runs at `http://127.0.0.1:5050` (`python -m shop.app`).

## Approaches considered

1. **Demo-only wrapper (chosen).** A `demo/` folder with a small Flask server and one HTML page. At start-up the server wraps four existing functions at runtime and runs the real `run_task` in a background thread with a web chat object. Graded code untouched. Risk: the hooks depend on internal names, which will not change before the deadline.
2. Add an event hook inside the agent. Cleaner, but changes graded code, so all tests and evals would have to be re-run and the zip rebuilt today. Rejected for time and risk.
3. Read the run log file only, with a real headed browser window beside the page. Least work, but no in-page video and no agent's view, which Hirthik chose. Rejected.

## How (decided)

* **Hooks** (installed by the demo server, wrapping the originals and always calling them):
  * `agent.browser_agent.observe` (imported there from `agent/page_text.py`): on first call in a run, open a CDP session on the page and start `Page.startScreencast` (JPEG); forward frames. Every call: send the returned view text (what the model sees) and URL.
  * `agent.browser_agent.ref_locator`: read the element's bounding box and send it with the ref, for the highlight.
  * `LLM.call` on the run's model client: send role, the chosen tool name and arguments, and seconds, live (the run log batches model calls, so it is not live enough).
  * `RunLog.event`: forward every log event (states, otp_sent, approval_asked, reply_intent, guard, pay_intent, outcome) to the timeline and the ribbon. The log file is still written as normal.
  * `MoneyGate.matches` and `MoneyGate.within_budget`: send each check's inputs and result, for the gate checks in the timeline.
* **Web chat:** a class with the five `chat` methods and `profile` (`DEMO_PROFILE` from `chat.py`). Messages go to the page; blocking calls wait on a queue fed by the page's reply box.
* **Server to page:** Server-Sent Events for everything going to the page (frames included); plain POSTs for start, reply, paid, reset.
* **Run:** `run_task(message, web_chat, shop_url, llm, headless=True)`, so no extra window appears; the screencast is the browser view.

## Calls made without asking (check these)

* Starting a run while one is active is refused; the scenario buttons are disabled during a run.
* Reset during a run answers any waiting question with no answer (`None`), so the agent stops cleanly, then clears the page and the shop.
* The highlight box is scaled from the page's 1024×768 viewport to the size the video is shown at.
* The "yes recorded for ₹N" gate check comes from wrapping `MoneyGate.matches` (approved cart and total against the page's) and `within_budget`; "page total" is the total the gate read.
* The agent's final message (`chat.say` at the end of `run_task`) shows in the chat like any other.
* `.superpowers/` (mockup files) is added to `.gitignore`.

## Left to the builder

* Visual details: colours, fonts, spacing, exact component shapes, how the agent's view is laid out next to the video (side by side or toggle), animation of the ribbon.
* Port for the demo server, file names inside `demo/`, how frames are encoded on the wire, how branches are drawn on the ribbon.
* How to start everything (a short `demo/README.md` with the commands).
