# Live Demo Page Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A local web page that runs the real purchase agent live and shows, in one window, the chat, the user's phone, a live screencast of the agent's browser with what the model sees, the agent's state ribbon, and a timeline with the money gate's checks.

**Architecture:** A demo-only Flask server in `demo/` wraps six existing agent functions at runtime (observe only, always calling the originals), runs the real `run_task` in a background thread with a web chat object, and streams everything to one static HTML page over Server-Sent Events. Nothing under `agent/`, `shop/`, `evals/`, `chat.py`, `tests/` changes.

**Tech Stack:** Python 3 + repo `.venv` (Flask, Playwright sync API, CDP screencast), one HTML file with vanilla JS and CSS, pytest.

**Spec:** `docs/superpowers/specs/2026-12-14-live-demo-page-design.md` (approved). Read it first; this plan does not repeat its goals.

## Global Constraints

* No changes to `agent/`, `shop/`, `evals/`, `chat.py`, `tests/`, `pytest.ini`, `requirements.txt`. Check with `git diff --stat master -- agent shop evals chat.py tests pytest.ini requirements.txt` → empty.
* No new dependencies, no build step, no CDN or web fonts: the page must work offline.
* Hooks only observe and must always return the original's result unchanged; they must never raise into the agent (wrap forwarding in `try/except Exception: pass`).
* Only the demo server calls the shop's `/mock/*` endpoints. The agent never does.
* Demo tests live in `demo/tests/` and run with `.venv/bin/python -m pytest demo/tests -q`. They are not in `testpaths`, so the graded `pytest` run is unchanged (still 73 passed).
* Shop at `http://127.0.0.1:5050`; demo server on port `5060`. Profile is `chat.DEMO_PROFILE` (`{"name": "Asha", "phone": "9000000001"}`).
* No reply within 120 s → the blocking chat call returns `None`.
* Light theme, laid out for 1440×900 and larger.

## Review Focus

1. **Screencast acks from inside a Playwright event handler.** CDP `Page.screencastFrame` handlers run on the agent's thread; if sending `Page.screencastFrameAck` inside the handler deadlocks or errors, frames stop after the first. Expected: frames keep arriving through a whole run. Pinned by Task 2's live check `test_screencast_streams_frames`.
2. **Reset or a new run while the agent is blocked on a reply.** Expected: the waiting call returns `None`, the run ends `stopped`, the browser closes, and a new run can start. Pinned by Task 1's `test_reset_unblocks_waiting_ask`.
3. **Two scenario clicks in quick succession.** Expected: the second is refused (HTTP 409), one run only. Pinned by Task 3's `test_second_start_is_refused`.
4. **Shop switches leaking between takes.** Expected: every start posts `/mock/reset`, then only that scenario's switch. Pinned by Task 3's `test_start_resets_shop_then_sets_switch`.
5. **A hook raising or the page disconnecting mid-run.** Expected: the agent run is unaffected; the bus drops events nobody reads. Pinned by Task 2's `test_hook_errors_never_reach_agent`.

---

### Task 1: Event bus and web chat

**Files:**
- Create: `demo/__init__.py` (empty), `demo/bus.py`, `demo/web_chat.py`
- Test: `demo/tests/__init__.py` (empty), `demo/tests/test_web_chat.py`

**Interfaces:**
- Produces:
  * `class Bus` in `demo/bus.py`: `publish(kind: str, **data) -> None` (thread-safe; adds `"kind"` and `"t"` = time.time()), `subscribe() -> queue.Queue` (each subscriber gets every later event; queue maxsize 2000, drop on full), `unsubscribe(q) -> None`.
  * `class WebChat` in `demo/web_chat.py`: `__init__(self, bus: Bus, shop_url: str, profile: dict = DEMO_PROFILE, reply_timeout_s: float = 120)`; attribute `profile`; methods `say(text)`, `ask(question) -> str | None`, `request_otp(phone) -> str | None`, `request_approval(amount_inr: int, summary: str) -> str | None`, `send_payment_qr(png_bytes: bytes, amount_inr: int) -> None`; control methods `reply(text: str) -> None`, `paid() -> None`, `cancel() -> None` (makes any waiting or later call return `None` / return immediately until `reopen()`), `reopen() -> None`.
  * Bus events: `chat` with `role` (`"agent"`/`"user"`), `text`, and `waiting` (`"reply"` | `"otp"` | `"approval"` | `None`); `approval` with `amount`, `summary`; `qr` with `amount`, `png_b64`.

- [ ] **Step 1: Write the failing tests** in `demo/tests/test_web_chat.py`:
  * `test_ask_returns_typed_reply`: thread calls `chat.ask("Buy?")`; main thread calls `chat.reply("yes")`; result `== "yes"`; bus saw `chat` agent event with `waiting == "reply"` then a `chat` user event `"yes"`.
  * `test_ask_times_out_to_none`: `reply_timeout_s=0.2`, `chat.ask("x") is None`.
  * `test_reset_unblocks_waiting_ask`: thread blocked in `request_approval(93, "Milk")`; `chat.cancel()`; thread returns `None` within 1 s; a later `ask` also returns `None` until `reopen()`.
  * `test_request_approval_publishes_amount`: bus gets `approval` with `amount == 93`.
  * `test_payment_qr_waits_for_paid`: `send_payment_qr(b"png", 93)` blocks until `chat.paid()`; bus got `qr` with `amount == 93`; the shop's scan is called once (inject `scan=lambda shop_url: calls.append(shop_url)` as an optional constructor parameter `scan: Callable[[str], None] = scan_latest_order`).
- [ ] **Step 2: Run** `.venv/bin/python -m pytest demo/tests/test_web_chat.py -q` → FAIL (module missing).
- [ ] **Step 3: Implement** `Bus` and `WebChat`. One `queue.Queue` of replies; `cancel()` sets a flag and puts a sentinel. `send_payment_qr` waits on a `threading.Event` set by `paid()` (or `cancel()`), with the same timeout, then calls `scan(shop_url)` only if paid.
- [ ] **Step 4: Run** the same command → 5 passed.
- [ ] **Step 5: Commit** `git add demo && git commit -m "feat(demo): event bus and web chat"`

### Task 2: Observe-only hooks and screencast

**Files:**
- Create: `demo/hooks.py`
- Test: `demo/tests/test_hooks.py`

**Interfaces:**
- Consumes: `Bus` (Task 1).
- Produces: `install(bus: Bus) -> None` (idempotent) and `new_run() -> None` (forget the previous run's page so the next `observe` starts a fresh screencast) in `demo/hooks.py`.
- Wraps (assign on the module/class where the agent looks them up):
  * `agent.browser_agent.observe` → after the original: on the first call for a page, `cdp = page.context.new_cdp_session(page)`, `cdp.on("Page.screencastFrame", handler)`, `cdp.send("Page.startScreencast", {"format": "jpeg", "quality": 60, "maxWidth": 1024, "maxHeight": 768})`; handler publishes `frame` (`data` = base64 JPEG) and sends `Page.screencastFrameAck` with the frame's `sessionId`. Every call publishes `view` with `url` (`page.url`) and `text` (the returned `PageView.text`).
  * `agent.browser_agent.ref_locator` → publishes `target` with `ref` and `box` (`locator.bounding_box()` or `None`, in the 1024×768 viewport's CSS pixels).
  * `agent.llm.OpenAICompatLLM.call` → times the original; publishes `model` with `role`, `tool` (name or `None`), `args`, `secs` (rounded to 2).
  * `agent.run_log.RunLog.event` → calls the original, then publishes `log` with `event` = the same kind and fields (OTP fields stay masked as the original masks them: publish the masked record, i.e. mask `otp`/`code` the same way).
  * `agent.money_gate.MoneyGate.matches` and `.within_budget` → publish `gate` with `check` (`"matches"` / `"within_budget"`), `result` (bool), and values: for `matches`, the facts' `total_inr` and the recorded approval's total (read what the original reads; look at `MoneyGate.matches` to find the attribute); for `within_budget`, `total` and the brief's budget (`amount_inr`, `inclusive`) or `None`.

- [ ] **Step 1: Write the failing tests** in `demo/tests/test_hooks.py`:
  * `test_install_is_idempotent_and_returns_originals`: after `install(bus)` twice, calling the wrapped `RunLog.event` on a temp-dir `RunLog` writes the same file line as before and publishes exactly one `log` event.
  * `test_hook_errors_never_reach_agent`: a `Bus` whose `publish` raises; wrapped `RunLog.event` and `MoneyGate.within_budget` still return the original results without raising.
  * `test_gate_check_published`: build a `MoneyGate` the way `tests/test_money_gate.py` does (reuse its setup); `within_budget(189)` with a `Budget(150, False)` publishes `gate` with `result is False`.
  * `test_screencast_streams_frames` (uses the `shop` and `page` fixtures from `tests/conftest.py`; import them into `demo/tests/conftest.py` with `from tests.conftest import shop, page  # noqa: F401`): after `install`, call `agent.browser_agent.observe(page, shop)` then click through two links with `page.goto` + `observe` again; at least 3 `frame` events and 2 `view` events within 5 s.
- [ ] **Step 2: Run** `.venv/bin/python -m pytest demo/tests/test_hooks.py -q` → FAIL.
- [ ] **Step 3: Implement** `demo/hooks.py`. If acking inside the handler fails (Review Focus 1), keep the latest `sessionId` and ack it at the start of the next `observe`/`ref_locator` hook instead; say in the commit message which one works.
- [ ] **Step 4: Run** → 4 passed. Also run `.venv/bin/python -m pytest -q` → 73 passed (graded suite unaffected).
- [ ] **Step 5: Commit** `git add demo && git commit -m "feat(demo): observe-only hooks and screencast"`

### Task 3: Demo server

**Files:**
- Create: `demo/server.py`, `demo/scenarios.py`
- Test: `demo/tests/test_server.py`

**Interfaces:**
- Consumes: `Bus`, `WebChat` (Task 1); `install`, `new_run` (Task 2).
- Produces:
  * `SCENARIOS: dict[str, dict]` in `demo/scenarios.py`, keys `"A"`–`"F"`, each `{"title", "message", "switch"}` with the spec's table verbatim (switch is `None`, `"price_bump"`, `"otp_at_payment"` or `"pay_fail_once"`).
  * `create_app(shop_url: str = "http://127.0.0.1:5050", runner=None, http=None) -> Flask` in `demo/server.py`. `runner(message, chat, shop_url)` defaults to `lambda m, c, s: run_task(m, c, s, from_env(), headless=True)`; `http` defaults to a small object with `post(url, json=None)` and `get(url)` using `requests` (already installed) so tests can fake the shop.
  * Routes: `GET /` → `demo/static/index.html`; `GET /scenarios` → `SCENARIOS`; `GET /events` → SSE stream (`data: <json>\n\n` per bus event, plus `: ping` every 15 s); `POST /start {"scenario": "A", "message": "..."}` → 200, or 409 if a run is active; `POST /reply {"text"}`; `POST /paid`; `POST /reset` → cancel chat, wait up to 10 s for the run thread, `POST {shop}/mock/reset`, publish `reset`; `GET /phone` → newest SMS for the profile phone from `{shop}/mock/sms?phone=...` as `{"code": ..., "at": ...}` or `{}`.
  * `/start`: `POST {shop}/mock/reset`, then if `switch`: `POST {shop}/mock/chaos` with `{switch: true}`; `chat.reopen()`, `hooks.new_run()`; publish `run_started` with scenario, message, switch; start a daemon thread that publishes the user's message as a `chat` user event, calls `runner`, then publishes `run_finished` (with `error` text if it raised).
  * `python -m demo.server` runs on `127.0.0.1:5060` with `threaded=True` after `hooks.install(bus)`.

- [ ] **Step 1: Write the failing tests** in `demo/tests/test_server.py` with a fake `runner` (blocks on a `threading.Event` or calls `chat.ask`) and a fake `http` recording calls:
  * `test_start_resets_shop_then_sets_switch`: start `"C"` → http calls in order `/mock/reset`, `/mock/chaos` with `{"price_bump": True}`; start `"A"` after the run finishes → `/mock/reset` only.
  * `test_second_start_is_refused`: while the fake runner blocks, a second `/start` → 409.
  * `test_reply_reaches_waiting_ask`: runner returns `chat.ask("Code?")`; `/reply {"text": "123456"}` → runner got `"123456"`.
  * `test_reset_stops_blocked_run`: runner blocked in `chat.request_approval`; `/reset` → run thread ends within 10 s, a new `/start` → 200.
  * `test_events_stream_sends_published_events`: read the first `data:` line from `/events` after a `bus.publish("ping_test")`.
- [ ] **Step 2: Run** `.venv/bin/python -m pytest demo/tests/test_server.py -q` → FAIL.
- [ ] **Step 3: Implement** `demo/scenarios.py` and `demo/server.py`.
- [ ] **Step 4: Run** `.venv/bin/python -m pytest demo/tests -q` → all passed.
- [ ] **Step 5: Commit** `git add demo && git commit -m "feat(demo): server, scenarios and controls"`

### Task 4: The page

**Files:**
- Create: `demo/static/index.html` (HTML, CSS and JS in one file)

**Interfaces:**
- Consumes: Task 3's routes and the bus event kinds from Tasks 1–3 (`chat`, `approval`, `qr`, `frame`, `view`, `target`, `model`, `log`, `gate`, `run_started`, `run_finished`, `reset`).

Layout is the spec's story mode (mockup B in `.superpowers/brainstorm/*/content/layout.html`, if present): ribbon on top; left column with scenario buttons (A–F, title and switch shown), chat, phone panel (poll `/phone` every 1.5 s; show the code large), message box (prefilled from the clicked scenario, editable; a Start button) and reply box; right column with the URL bar, the screencast (an `<img>` updated per `frame`, with an absolutely-positioned highlight box from `target`, scaled from 1024×768 to the image's displayed size, fading after 1.5 s) and the agent's view (latest `view.text`, monospace, the chosen ref's line highlighted using the last `model` event with `role == "browser"`, plus the chosen action as a chip such as `click 6`); bottom timeline listing `model`, `log` and `gate` events with short labels (gate: `✓`/`✗` with values, e.g. "page total ₹93 = approved ₹93 ✓").

Ribbon: states from `log` events with `event == "state"` (`from_state` → `to_state`): Planning, Shopping, SignIn, AtCheckout, AwaitingApproval, Paying, then the `outcome` event's result (Paid / Answered / Stopped: reason_code / Unknown). Show branches as extra chips appended in order, e.g. a second `AtCheckout` after `Paying` labelled "price changed", `otp_sent` with `reason == "payment"` labelled "code at payment", `guard` events labelled with their rule.

- [ ] **Step 1: Build the page.**
- [ ] **Step 2: Verify without the model**: start the shop (`.venv/bin/python -m shop.app`) and the demo with a fake runner (`DEMO_FAKE_RUN=1` env var in `server.py` that swaps `runner` for one that calls `chat.ask`, `chat.request_approval(93, "Milk 1 L ₹68 + delivery ₹25")` and publishes a few fake `log` state events); open `http://127.0.0.1:5060`, click A, reply twice; the chat, ribbon and timeline update, Reset clears everything, no console errors.
- [ ] **Step 3: Commit** `git add demo && git commit -m "feat(demo): story-mode page"`

### Task 5: Live run of all six scenarios and README

**Files:**
- Create: `demo/README.md` (≤ 6 commands: start shop, export LLM vars, start demo, open URL; what each scenario shows; the user's replies to type)
- Modify: any `demo/` file as needed for fixes found here.

- [ ] **Step 1:** With the shop, the demo server (real runner) and the local model running, run each scenario A–F in the browser, typing the code from the phone panel and replies such as "yes". Expected outcomes: A paid with QR and "I've paid"; B answered, no approval; C asks twice (second total ₹10 higher), paid; D two codes (sign-in and payment), paid; E stopped over budget, no approval asked; F paid after one retry with one approval. Every run shows moving video, the agent's view, a highlighted target on clicks, the ribbon and gate checks.
- [ ] **Step 2:** Fix what fails; re-run `.venv/bin/python -m pytest demo/tests -q` and `.venv/bin/python -m pytest -q` (73 passed) and the Global Constraints diff check (empty).
- [ ] **Step 3: Commit** `git add demo && git commit -m "docs(demo): README; fixes from live runs"`
