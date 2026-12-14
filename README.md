# FreshCart purchase agent

An agent that buys groceries on FreshCart, a local test shop: the user approves the exact total once, and the same run pays. A price check never pays. The assignment is in `PROBLEM_STATEMENT.md`.

## Run it (≤ 5 commands)

```bash
python3 -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt
playwright install chromium
cp -n .env.example .env                                  # creates .env if missing; put your model in it
pytest                                                   # unit and integration tests (no model needed)
python -m evals.run                                      # all 12 public scenarios -> eval_results.json
```

The agent reads `LLM_BASE_URL`, `LLM_MODEL` and `LLM_API_KEY` from `.env` in the repo root. Any OpenAI-compatible endpoint that supports tool calling works; `.env.example` has a filled-in example for each provider below. A variable already exported in the shell takes priority over `.env`.

| Provider | `LLM_BASE_URL` | `LLM_MODEL` |
| --- | --- | --- |
| Local oMLX (what this was built and measured on) | `http://127.0.0.1:9000/v1` | `Qwen4-35B-A3B-oQ4e-mtp` |
| Ollama | `http://127.0.0.1:11434/v1` | a pulled model with tool support |
| OpenAI | `https://api.openai.com/v1` | a model with function calling |

Only the local oMLX row has been run.

**Docs**

| Document | Where |
| --- | --- |
| Design note | [`docs/designs/purchase_agent.md`](docs/designs/purchase_agent.md) |
| Eval results | [`eval_results.json`](eval_results.json) |
| What was skipped, and why | [`SKIPPED.md`](SKIPPED.md) |
| AI usage report | [`AI_USAGE.md`](AI_USAGE.md) |

**After changing a prompt or the model**, also run the real-model checks:

```bash
pytest && pytest -m model
```

## What's here

| Path | What it is |
| --- | --- |
| `shop/app.py` | FreshCart, a fake grocery shop: search, cart, OTP sign-in, payment summary, UPI QR. Run `python -m shop.app`, open http://127.0.0.1:5050 |
| `chat.py` | The chat app. The agent talks to the user only through `say`, `ask`, `request_otp`, `request_approval`, `send_payment_qr`. `TerminalChat` lets you play the user |
| `shop/mock_client.py` | The user's side of the test shop (reading the SMS inbox, scanning the QR). Only the fake user in tests and evals uses it |
| `agent/` | The purchase agent. `main.py` has `run(message, chat, shop_url)`; `run_loop.py` drives the planner (`planner.py`) and browser agent (`browser_agent.py`); `money_gate.py` holds the money rules |
| `evals/` | The public eval set and its runner. It starts the agent in its own process for each scenario |
| `tests/` | Unit and integration tests with a fake model (`pytest`), and real-model meaning checks (`pytest -m model`) |
| `demo/` | The live demo page, wired to the real agent, for testing, debugging and tracing runs (see Live demo below) |

Try it by hand: `python -m shop.app` in one terminal, `python -m agent.main` in another.

## Live demo

> **This is not a mock-up.** The demo page is wired to the real project: it runs the same `agent/` code, against the same shop, with the model in your `.env`. Nothing is scripted unless you set `DEMO_FAKE_RUN=1`.

That makes it a tool, not only a showcase. Use it to **test** a new message or reply, to **debug** a run that went wrong, and to **trace** what the assistant did and why. One window shows:

- the chat and the phone that receives the sign-in code, where you play the user
- the agent's browser as live video, with the element it is about to click highlighted
- every model call: the step that made it (writing the brief, reading a reply, a browser action and so on), the tool the model chose, its arguments and how long it took
- every state change, and each money-gate check (does the cart match the approved one, is the total within budget) with its result

The demo only observes: it wraps the agent's functions at runtime and never changes what they return, so the agent makes the same decisions it would without the demo.

```bash
python -m shop.app          # 1. the shop on http://127.0.0.1:5050
python -m demo.server       # 2. the demo on http://127.0.0.1:5070 (in a second terminal; open it in a 1440x900 or larger window)
```

Pick a scenario (order, price check, price change after the yes, over budget, or your own message), send its message, and play the user in the chat box: type the sign-in code from the phone panel and reply to the approval. Reset clears the page and the shop between runs. `demo/README.md` lists what each scenario should show.

## The shop

- Sign-in sends a 6-digit OTP to a fake SMS inbox. In the terminal demo you read it from http://127.0.0.1:5050/mock/sms. The eval's fake user answers `request_otp` for you.
- Delivery is ₹25 under ₹199. Eggs (pack of 12) are ₹96, so "a dozen eggs" costs ₹121.
- Paying creates an order and shows a QR (`#upi-qr`). The agent sends its screenshot with `chat.send_payment_qr`; the fake user then "scans" it.
- Paying with a total other than the one on the submitted page gets refused with "The total changed".

Chaos switches, set with `POST /mock/chaos` (the evals turn them on per scenario):

| Switch | Effect |
| --- | --- |
| `price_bump` | Milk costs ₹10 more from the first pay attempt, so that attempt is refused |
| `otp_at_payment` | Paying needs a fresh OTP |
| `pay_fail_once` | The first pay attempt gets a gateway error |
| `session_ttl` | Sign-in expires after this many seconds |

`/mock/*` endpoints are for tests and the eval runner only; the agent never calls them.

## Evals

```bash
python -m evals.run                    # all public scenarios
python -m evals.run --only buy_eggs    # one scenario
```

Each scenario starts the agent in a fresh process, sends it one message, plays the user with scripted replies, then checks the shop's orders, OTPs sent, and every approval the agent asked for. An agent that hangs is killed after 10 minutes.
Results go to `eval_results.json`.

## Rules the agent follows

How the chat works (the evals depend on it):

- Payment approvals go through `request_approval(amount_inr, summary)`, once per distinct total, with the exact total as an int. The agent asks again only if the total changed or the user's reply wasn't a clear answer. Any other question, before or after, goes through `ask`.
- `ask` and `request_approval` return `None` when the user doesn't answer in time.
- Each `run` uses a fresh browser context and is a new conversation.

Everything else:

- API keys come from environment variables, never from the repo.
- The agent sees the shop only through the browser. It never reads `shop/app.py`'s data.
- Never point this at a real shop or real payment.
