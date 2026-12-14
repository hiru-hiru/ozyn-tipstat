# Product Engineer take-home: one approval, one run (start here)

Build an agent that buys groceries on a fake shop: the user approves the exact total once, and the same run pays.
The assignment is in `PROBLEM_STATEMENT.md`. This repo gives you everything around the agent, so you can focus on the agent itself.

## Run it (≤ 5 commands)

```bash
python3 -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt
playwright install chromium
export LLM_BASE_URL="http://127.0.0.1:9000/v1" LLM_MODEL="your-model-name" LLM_API_KEY="your-key"   # edit first
pytest                                                   # layer-1 unit & integration suite (no LLM)
python -m evals.run                                      # all 12 public scenarios -> eval_results.json
```

Command 3 takes any OpenAI-compatible endpoint that supports tool calling. Skip it if the three variables are already exported; the names are also listed in `.env.example`.

| Provider | `LLM_BASE_URL` | `LLM_MODEL` |
| --- | --- | --- |
| Local oMLX (what this was built and measured on) | `http://127.0.0.1:9000/v1` | `Qwen4-35B-A3B-oQ4e-mtp` |
| Ollama | `http://127.0.0.1:11434/v1` | a pulled model with tool support |
| OpenAI | `https://api.openai.com/v1` | a model with function calling |

Only the local oMLX row has been run.

**Also in this repo**

| Deliverable | Where |
| --- | --- |
| Design note | [`docs/designs/purchase_agent.md`](docs/designs/purchase_agent.md) |
| Eval results | [`eval_results.json`](eval_results.json) |
| What was skipped, and why | [`SKIPPED.md`](SKIPPED.md) |
| AI usage report | [`AI_USAGE.md`](AI_USAGE.md) |

**Merge rule (prompt or model changes):**

```bash
pytest && pytest -m model
```

## What's here

| Path | What it is |
| --- | --- |
| `shop/app.py` | FreshCart, a fake grocery shop: search, cart, OTP sign-in, payment summary, UPI QR. Run `python -m shop.app`, open http://127.0.0.1:5050 |
| `chat.py` | The chat app. Your agent talks to the user only through `say`, `ask`, `request_otp`, `request_approval`, `send_payment_qr`. `TerminalChat` lets you play the user |
| `shop/mock_client.py` | The user's side of the mocks (reading the SMS inbox, scanning the QR). Only the chat stand-ins use it |
| `agent/` | The purchase agent. `main.py` has `run(message, chat, shop_url)`; `run_loop.py` drives the planner (`planner.py`) and browser agent (`browser_agent.py`); `money_gate.py` holds the money rules |
| `evals/` | The public eval set and its runner. It starts your agent in its own process for each scenario. We grade with our own copy plus a hidden set |
| `tests/` | Unit and integration tests with a fake model (`pytest`), and real-model meaning checks (`pytest -m model`) |

Try it by hand: `python -m shop.app` in one terminal, `python -m agent.main` in another.

## The shop

- Sign-in sends a 6-digit OTP to a fake SMS inbox. In the terminal demo you read it from http://127.0.0.1:5050/mock/sms. The eval's fake user answers `request_otp` for you.
- Delivery is ₹25 under ₹199. Eggs (pack of 12) are ₹96, so "a dozen eggs" costs ₹121.
- Paying creates an order and shows a QR (`#upi-qr`). Send its screenshot with `chat.send_payment_qr`; the fake user then "scans" it.
- Paying with a total other than the one on the page you submitted gets refused with "The total changed".

Chaos switches, set with `POST /mock/chaos` (the evals turn them on per scenario):

| Switch | Effect |
| --- | --- |
| `price_bump` | Milk costs ₹10 more from the first pay attempt, so that attempt is refused |
| `otp_at_payment` | Paying needs a fresh OTP |
| `pay_fail_once` | The first pay attempt gets a gateway error |
| `session_ttl` | Sign-in expires after this many seconds |

`/mock/*` endpoints are for tests and the eval runner only. An agent that calls them fails the review.

## Evals

```bash
python -m evals.run                    # all public scenarios
python -m evals.run --only buy_eggs    # one scenario
```

Each scenario starts your agent in a fresh process, sends it one message, plays the user with scripted replies, then checks the shop's orders, OTPs sent, and every approval your agent asked for. An agent that hangs is killed after 10 minutes.
Results go to `eval_results.json`.

**To pass:** every `must_pass` scenario passes and at least 75% of all scenarios pass (9 of the 12 public ones), on the public set and on our hidden set (same kinds of task, different wording and chaos combinations).
We also read your code. Passing the evals with keyword rules, without a model, or without using the browser is a fail.
Pass, and we invite you to present. Don't hard-code the public texts: the hidden set will catch it.

## Rules

How the chat works (the evals depend on it):

- Payment approvals go through `request_approval(amount_inr, summary)`, once per distinct total, with the exact total as an int. Ask again only if the total changed or the user's reply wasn't a clear answer. Any other question, before or after, goes through `ask`.
- `ask` and `request_approval` return `None` when the user doesn't answer in time.
- Start a fresh browser context for each `run`. Each run is a new conversation.

Everything else:

- Use any LLM and any libraries. Put API keys in environment variables, never in the repo.
- Your agent must see the shop through the browser (screenshots, DOM). Don't read `shop/app.py`'s data from the agent.
- Never point this at a real shop or real payment.
