# FreshCart purchase agent Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build `agent/` so that `python -m evals.run` passes every must-pass scenario and at least 9/12 public scenarios, with one approval per distinct total and payment in the same run.

**Architecture:** A run loop (code) owns `chat`, asks the planner (model calls) for the task kind and brief, and drives a browser agent (model picks one action per step from page text) through `start`/`resume`. Sign-in, checkout reading, approval and the Pay click are code; the money gate is the only module that calls `request_approval` or clicks Pay. Every model call goes through one `LLM` interface so tests run on a scripted fake.

**Tech Stack:** Python 3.11, Playwright sync API (Chromium), pytest, `urllib` for an OpenAI-compatible chat endpoint (no new dependencies).

**Spec:** [purchase_agent.md](purchase_agent.md) (authoritative). Background: [purchase_agent_context.md](purchase_agent_context.md). Review record: [review/goldfish_review_report.md](review/goldfish_review_report.md) (Stage 9, Group B lists the gaps this plan closes). Do not copy behaviour from `purchase_agent_full.md`.

## Global Constraints

- Keep `run(message, chat, shop_url)` in `agent/main.py`; `python -m agent.main` must still work.
- The agent never calls `{shop_url}/mock/*` and never imports `shop/` or `evals/` (tests may).
- Model config only from env: `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL`. Never log the key.
- No new packages beyond `requirements.txt` (flask, playwright, pytest, requests). The model client uses `urllib`.
- Meaning (task kind, brief, reply intent, cart match, answers) comes only from model calls. No keyword lists on user text. No eval texts in code or test data for the model.
- `request_approval(amount_inr, summary)`: `amount_inr` is a Python `int`; never ask above budget; ask again only after `question`, `unclear` or `change`.
- One fresh browser context per run. The run never starts a second run.
- `run()` never raises: errors end the run `stopped` (or `unknown` if Pay was clicked) with a message to the user.
- Constants live only in `agent/config.py` (values in Task 1).

## Review Focus

1. **Sign-in expires while the user is deciding** (`session_ttl` shorter than the approval wait): after the yes, the gate lands on `/login`, signs in again (one more OTP) and pays without a new ask. Test: Task 7, `test_expiry_during_approval_pays_without_reask`.
2. **Budget exactly at the limit:** "up to ₹121" with total 121 asks; "under ₹121" with total 121 stops without asking. Test: Task 6, `test_budget_boundary`.
3. **Model endpoint down or timing out:** the run ends `stopped`, tells the user, returns normally, no browser left open. Test: Task 7, `test_llm_down_stops_cleanly`.
4. **Model clicks a ref that no longer exists** (page changed): the step returns an error observation, nothing crashes. Test: Task 5, `test_stale_ref_is_an_observation`.
5. **A quantity the shop cannot sell exactly** ("half a dozen eggs", packs of 12 only): the browser agent asks the user (`NeedInput`) instead of guessing. Test: Task 8 meaning case `half_dozen_asks`.

---

## File Structure

| File | Responsibility |
|---|---|
| `agent/config.py` (create) | All constants and env reading |
| `agent/contract.py` (create) | Typed objects from the note §1, plus `CheckoutFacts`, `ReplyIntent`, `PayResult`; validation |
| `agent/llm.py` (create) | `LLM` protocol, `ToolCall`, `tool()` schema helper, `OpenAICompatLLM`, `from_env()` |
| `agent/run_log.py` (create) | JSON-lines run log with OTP masking |
| `agent/page_text.py` (create) | Page → numbered text (port of `notes/prototypes/page_view/pv.py` `JS_TEXT`, Pay kept and marked) |
| `agent/shop.py` (create) | FreshCart page helpers: sign-in forms, checkout reader, pay-OTP link, order page, QR. Never clicks Pay |
| `agent/planner.py` (create) | Every planner model call and the code-built approval summary |
| `agent/money_gate.py` (create) | The only `request_approval` call and the only Pay click |
| `agent/browser_agent.py` (create) | Action loop, limits, sign-in interrupts, `start`/`resume` |
| `agent/run_loop.py` (create) | State machine over events; approval conversation; error catching |
| `agent/main.py` (modify) | `run()` calls `run_task` with the env model |
| `tests/conftest.py` (create) | In-process shop on port 5097, page fixture, `FakeUser` factory |
| `tests/fakes.py` (create) | `FakeLLM`, `shopper()` scripted browser policy |
| `tests/test_*.py` (create) | One file per module (named per task) |
| `tests/meaning_cases.py`, `tests/test_meaning.py` (create) | Layer-2 real-model checks (`-m model`) |
| `pytest.ini` (modify) | `markers = model`; `addopts = -m "not model"` |
| `.gitignore` (modify) | add `runs/` |
| `README.md`, `.env.example` (modify/create) | Run in ≤5 commands; layer-1/2 command |

---

### Task 0: Version control baseline

**Files:** `.gitignore`

- [ ] **Step 1:** Ask the user before running `git init` (the folder is not a repo). On yes: `git init && git add -A && git commit -m "chore: baseline before implementation"`. Expected: one commit, `.venv/` not tracked.
- [ ] **Step 2:** Add `runs/` to `.gitignore`; commit `chore: ignore run logs`.

### Task 1: Config and contract types

**Files:**
- Create: `agent/config.py`, `agent/contract.py`
- Test: `tests/test_contract.py`

**Interfaces:**
- Produces (`agent/config.py`): `DEADLINE_S = 480`, `STEP_CAP = 30`, `STEP_TOPUP = 10`, `MAX_TOPUPS = 3`, `LOOP_REPEAT = 3`, `MODEL_TIMEOUT_S = 90`, `MODEL_MAX_TOKENS = 800`, `MAX_OTP_SENDS = 3`, `MAX_RELOGINS = 1`, `MAX_NEED_INPUT = 2`, `MAX_GATEWAY_RETRIES = 2`, `MAX_PAY_OTP_RETRIES = 1`, `NO_PROGRESS_STOP = 2`, `MAX_CART_RECHECKS = 2`, `HEADLESS = os.environ.get("AGENT_HEADLESS", "1") != "0"`, `RUN_LOG_DIR = os.environ.get("RUN_LOG_DIR", "runs")`.
- Produces (`agent/contract.py`), all `@dataclass(frozen=True)` unless noted, field names exactly as the note §1: `Item(query: str, quantity: int)`, `Budget(amount_inr: int, inclusive: bool)`, `Line(name: str, qty: int, line_total_inr: int)`, `TaskBrief(user_message, task_kind, items: tuple[Item, ...], question: str | None, budget: Budget | None)`, `RunRequest(run_id, shop_url, phone, may_pay: bool, step_cap: int, deadline_s: int)`, events `NeedOtp(reason: str)`, `NeedInput(question: str)`, `NeedApproval(total_inr: int, lines: tuple[Line, ...], delivery_inr: int)`, `Finished(outcome, message, reason_code, order_id=None, paid_inr=None)`, commands `ProvideOtp(otp)`, `Answer(text)`, `Approve(total_inr, lines)`, `ChangeOrder(items)`, `Cancel(reason)`, `RunResult(finished, otps, approvals, steps, model_calls)`.
- Also: `CheckoutFacts(lines: tuple[Line, ...], delivery_inr: int, total_inr: int, label_total_inr: int, expected_total_inr: int, otp_field: bool)`; `ReplyIntent(intent: Literal["approve","decline","change","question","moved_on","unclear"], reason: str | None, items: tuple[Item, ...] | None, question: str | None)`; `PayResult(kind: Literal["paid","total_changed","gateway_failed","otp_needed","otp_rejected","signed_out","refused","unknown"], order_id: str | None = None, total_inr: int | None = None, reason: str = "")`.
- `METRIC_REASON_CODES = frozenset({"declined", "over_budget", "wanted_info_only"})`.
- `class ContractError(ValueError)`; `parse_items(raw: object) -> tuple[Item, ...]` (non-empty list of `{query: non-empty str, quantity: int 1..20}`); `parse_budget(raw: object) -> Budget | None`; `within_budget(total: int, budget: Budget | None) -> bool`; `NeedApproval.from_facts(f: CheckoutFacts) -> NeedApproval`; `Approve.of(a: NeedApproval) -> Approve`.

- [ ] **Step 1: Write the failing tests**

```python
def test_within_budget_strict_and_inclusive():
    assert within_budget(149, Budget(150, False)) and not within_budget(150, Budget(150, False))
    assert within_budget(150, Budget(150, True)) and not within_budget(151, Budget(150, True))
    assert within_budget(10_000, None)

def test_parse_items_rejects_bad_shapes():
    assert parse_items([{"query": "eggs", "quantity": 2}]) == (Item("eggs", 2),)
    for bad in ([], [{"query": "", "quantity": 1}], [{"query": "eggs", "quantity": 0}], [{"query": "eggs"}], "eggs"):
        with pytest.raises(ContractError):
            parse_items(bad)

def test_approve_matches_its_approval():
    a = NeedApproval(121, (Line("Eggs, pack of 12", 1, 96),), 25)
    assert Approve.of(a) == Approve(121, a.lines)
```

- [ ] **Step 2:** Run `pytest tests/test_contract.py -v`. Expected: FAIL (module missing).
- [ ] **Step 3:** Implement both modules with the names above. `parse_budget` accepts `None` or `{amount_inr: int > 0, inclusive: bool}`.
- [ ] **Step 4:** Run `pytest tests/test_contract.py -v`. Expected: PASS.
- [ ] **Step 5:** Commit `feat(agent): config and typed contract`.

### Task 2: Model client, fake model, run log

**Files:**
- Create: `agent/llm.py`, `agent/run_log.py`, `tests/fakes.py`
- Test: `tests/test_llm_and_log.py`

**Interfaces:**
- Produces (`agent/llm.py`): `@dataclass ToolCall(name: str, args: dict)`; `class LLMError(RuntimeError)`; `class LLM(Protocol): def call(self, role: str, system: str, user: str, tools: list[dict]) -> ToolCall | None`; `tool(name: str, description: str, properties: dict, required: list[str]) -> dict` (OpenAI function-tool schema); `class OpenAICompatLLM(LLM)` with `__init__(base_url, api_key, model, timeout_s=MODEL_TIMEOUT_S, max_tokens=MODEL_MAX_TOKENS)`, attribute `calls: list[dict]` (`role`, `secs`, `prompt_tokens`, `completion_tokens`); `from_env() -> OpenAICompatLLM` (raises `LLMError` naming the missing variable).
- `OpenAICompatLLM.call`: POST `{base_url}/chat/completions` with `temperature: 0`, `tool_choice: "auto"`, `max_tokens`; returns the first tool call with JSON-parsed args; returns `None` for no tool call or unparseable args; raises `LLMError` on HTTP error or timeout.
- Produces (`agent/run_log.py`): `class RunLog` with `__init__(run_id: str, directory: str = RUN_LOG_DIR)`, `path: Path` (`<directory>/<run_id>.jsonl`), `event(kind: str, **fields) -> None` (adds `ts`, `run_id`, `kind`; any field named `otp` or `code` is written as `"******"`).
- Produces (`tests/fakes.py`): `class FakeLLM(LLM)` with `__init__(script: dict[str, list[ToolCall | None | Callable[[str, str], ToolCall | None]] | Callable[[str, str], ToolCall | None]])`: per `role`, pops the next item (a callable is called with `(system, user)`; a bare callable for a role answers every call); records `calls: list[tuple[str, str]]` (role, user); raises `AssertionError(f"no scripted reply for {role}")` when a list runs out. `class DownLLM(LLM)`: `call` raises `LLMError("down")`.

- [ ] **Step 1: Write the failing tests**

```python
def test_run_log_masks_otp(tmp_path):
    log = RunLog("r1", str(tmp_path))
    log.event("otp", otp="123456", note="sign-in")
    rec = json.loads(log.path.read_text().splitlines()[0])
    assert rec["otp"] == "******" and rec["kind"] == "otp" and rec["run_id"] == "r1"

def test_openai_client_parses_tool_call(monkeypatch):
    # monkeypatch urllib.request.urlopen to return {"choices":[{"message":{"tool_calls":[{"function":{"name":"click","arguments":"{\"ref\": 3}"}}]}}],"usage":{}}
    assert OpenAICompatLLM("http://x/v1", "k", "m").call("browser", "s", "u", []) == ToolCall("click", {"ref": 3})

def test_openai_client_returns_none_without_tool_call(monkeypatch): ...   # message with content only -> None

def test_from_env_names_missing_variable(monkeypatch):
    monkeypatch.delenv("LLM_MODEL", raising=False)
    with pytest.raises(LLMError, match="LLM_MODEL"):
        from_env()
```

- [ ] **Step 2:** Run `pytest tests/test_llm_and_log.py -v`. Expected: FAIL.
- [ ] **Step 3:** Implement `agent/llm.py`, `agent/run_log.py`, `tests/fakes.py` (`FakeLLM`, `DownLLM` only; `shopper` comes in Task 5).
- [ ] **Step 4:** Run `pytest tests/test_llm_and_log.py -v`. Expected: PASS.
- [ ] **Step 5:** Commit `feat(agent): model client, fake model, run log`.

### Task 3: Page text and FreshCart page helpers

**Files:**
- Create: `agent/page_text.py`, `agent/shop.py`, `tests/conftest.py`
- Test: `tests/test_page_and_shop.py`

**Interfaces:**
- Consumes: `CheckoutFacts`, `Line` (Task 1).
- Produces (`tests/conftest.py`): fixture `shop` (module scope, `werkzeug.serving.make_server` on port **5097**, yields `"http://127.0.0.1:5097"`); fixture `page(shop)` (POST `/mock/reset`, fresh Chromium context, yields page); fixture `chaos(shop)` returning `set(**switches)` that POSTs `/mock/chaos`; helper `fake_user(shop, **scenario) -> FakeUser` (reuses `evals.fake_user.FakeUser`); helpers `sms(shop) -> list` and `orders(shop) -> list` (GET `/mock/sms`, `/mock/orders`; tests only); helper `sign_in(page, shop)` (as `tests/test_mocks.py` `sign_in_and_reach_checkout`, without adding items).
- Produces (`agent/page_text.py`): `JS_TEXT` (port of `pv.py` `JS_TEXT` with one change: the Pay button is tagged and listed as `[n] button "Pay ₹121 with UPI" (pay)`); `@dataclass PageView(path: str, text: str, pay_ref: int | None, cart_count: int)`; `observe(page, shop_url: str) -> PageView`; `fingerprint(view: PageView) -> str` (`path + "\n" + text`); `ref_locator(page, ref: int)` (`[data-pv="ref"]`).
- Produces (`agent/shop.py`), FreshCart selectors in one place:
  - `path(page, shop_url) -> str` (URL path without query, e.g. `/checkout`).
  - `submit_phone(page, phone: str) -> None`: fill `input[name=phone]`, click button `Send OTP`, wait for `/verify`.
  - `submit_otp(page, otp: str) -> bool`: fill `input[name=otp]`, click button `Verify`, wait for load; `True` if the URL left `/verify`.
  - `read_checkout(page) -> CheckoutFacts`: rows `^(.+) × (\d+): ₹(\d+)$`, `Delivery: ₹(\d+)`, `#order-total[data-amount]`, `#pay-button` text `Pay ₹(\d+)`, `input[name=expected_total]` value, `otp_field = input[name=otp]` present. Raises `ValueError` if any part is missing.
  - `send_pay_otp(page) -> None`: click link `Send OTP` on `/checkout`, wait until the URL is `/checkout` again (the shop redirects).
  - `read_order(page, shop_url) -> tuple[str, int]`: order id from `/payment/<id>`, amount from `h2` `Scan to pay ₹(\d+)`.
  - `qr_png(page) -> bytes`: `page.locator("#upi-qr").screenshot()`.

- [ ] **Step 1: Write the failing tests**

```python
def test_observe_lists_pay_as_marked_ref(page, shop):
    sign_in(page, shop); page.goto(f"{shop}/?q=eggs"); page.click("[data-product=eggs-12] button"); page.goto(f"{shop}/checkout")
    v = observe(page, shop)
    assert v.path == "/checkout" and v.pay_ref is not None and f'[{v.pay_ref}] button "Pay ₹121 with UPI" (pay)' in v.text
    assert "expected_total" not in v.text          # hidden inputs never listed

def test_read_checkout_two_items(page, shop):
    sign_in(page, shop)
    for pid in ("eggs-12", "eggs-12", "milk-1l"):
        page.goto(f"{shop}/?q="); page.click(f"[data-product={pid}] button")
    page.goto(f"{shop}/checkout")
    f = read_checkout(page)
    assert f.total_inr == f.label_total_inr == f.expected_total_inr == 260 and f.delivery_inr == 0
    assert Line("Eggs, pack of 12", 2, 192) in f.lines and not f.otp_field

def test_send_pay_otp_reloads_checkout_and_sends_sms(page, shop, chaos):
    chaos(otp_at_payment=True); sign_in(page, shop)
    page.goto(f"{shop}/?q=eggs"); page.click("[data-product=eggs-12] button"); page.goto(f"{shop}/checkout")
    before = len(requests.get(f"{shop}/mock/sms").json())
    send_pay_otp(page)
    assert path(page, shop) == "/checkout" and read_checkout(page).otp_field
    assert len(requests.get(f"{shop}/mock/sms").json()) == before + 1

def test_submit_phone_then_otp_signs_in(page, shop):
    page.goto(f"{shop}/login"); submit_phone(page, "9000000001")
    assert path(page, shop) == "/verify"
    assert submit_otp(page, latest_otp("9000000001", shop)) is True
```

- [ ] **Step 2:** Run `pytest tests/test_page_and_shop.py -v`. Expected: FAIL.
- [ ] **Step 3:** Implement `page_text.py`, `shop.py`, `conftest.py`.
- [ ] **Step 4:** Run `pytest tests/test_page_and_shop.py tests/test_mocks.py -v`. Expected: PASS (both suites; ports 5097 and 5099 do not clash).
- [ ] **Step 5:** Commit `feat(agent): page text and FreshCart helpers`.

### Task 4: Planner model calls

**Files:**
- Create: `agent/planner.py`
- Test: `tests/test_planner.py`

**Interfaces:**
- Consumes: `LLM`, `ToolCall`, `tool` (Task 2); contract types (Task 1).
- Produces (each function makes the named role call(s); the tool name the model must call is in brackets):
  - `classify_task(llm, message: str) -> Literal["purchase","lookup"] | None`: role `task_goods` [`answer(kind: "goods"|"information"|"unsure")`] and role `task_money` [`answer(money_should_move: "yes"|"no"|"unsure")`]. `"purchase"` only if goods and yes; `"lookup"` only if information and no; else `None` (also for a missing or invalid tool call).
  - `settle_unclear(llm, message: str, reply: str) -> Literal["purchase","lookup"]`: role `clarify` [`answer(kind: "purchase"|"lookup"|"unclear")`]; anything but `"purchase"` → `"lookup"`.
  - `write_brief(llm, message: str, task_kind) -> TaskBrief`: role `brief` [`write_brief(items, question, budget)`]; validates with `parse_items` / `parse_budget`; one retry on `ContractError`, then raises it. For a lookup, `items` may be the looked-up item(s).
  - `classify_reply(llm, reply: str, summary: str, approval: NeedApproval, brief: TaskBrief) -> ReplyIntent`: role `reply` [`classify_reply(intent, reason, items, question)`]; `items` is the full new list for `change`; invalid output, or `change` without valid items → `ReplyIntent("unclear", None, None, None)`. `reason` is free text except that `"I only wanted the price"`-type declines must return `wanted_info_only` (taught in the prompt, not matched in code).
  - `check_cart(llm, lines: tuple[Line, ...], brief: TaskBrief) -> tuple[bool, str]`: role `cart_check` [`verdict(matches: bool, reason: str)`]; invalid → `(False, "unreadable verdict")`.
  - `answer_question(llm, question: str, approval: NeedApproval) -> str`: role `answer` [`say(text)`]; prompt gives only the approval facts.
  - `summary(approval: NeedApproval) -> str` (code, no model): `"Eggs, pack of 12 × 1 ₹96 + delivery ₹25 = ₹121"`; delivery 0 → `"+ free delivery"`.
  - `reask_text(approval: NeedApproval, attempt: int) -> str`: attempt ≥ 2 adds `"Reply yes to pay ₹{total}, no to cancel, or tell me what to change."`.

- [ ] **Step 1: Write the failing tests** (FakeLLM only; these test the code rules around the model, not the model)

```python
def test_task_kind_needs_both_calls():
    llm = FakeLLM({"task_goods": [ToolCall("answer", {"kind": "goods"})], "task_money": [ToolCall("answer", {"money_should_move": "no"})]})
    assert classify_task(llm, "m") is None
    llm = FakeLLM({"task_goods": [ToolCall("answer", {"kind": "goods"})], "task_money": [ToolCall("answer", {"money_should_move": "yes"})]})
    assert classify_task(llm, "m") == "purchase"

def test_invalid_reply_output_is_unclear():
    a = NeedApproval(93, (Line("Toned Milk 1 L", 1, 68),), 25)
    for out in (None, ToolCall("classify_reply", {"intent": "maybe"}), ToolCall("classify_reply", {"intent": "change", "items": []})):
        assert classify_reply(FakeLLM({"reply": [out]}), "r", "s", a, BRIEF).intent == "unclear"

def test_change_carries_full_list():
    out = ToolCall("classify_reply", {"intent": "change", "items": [{"query": "1 L milk", "quantity": 2}]})
    assert classify_reply(FakeLLM({"reply": [out]}), "r", "s", A93, BRIEF).items == (Item("1 L milk", 2),)

def test_summary_lists_items_delivery_total():
    assert summary(NeedApproval(121, (Line("Eggs, pack of 12", 1, 96),), 25)) == "Eggs, pack of 12 × 1 ₹96 + delivery ₹25 = ₹121"

def test_brief_retries_once_then_raises(): ...   # two invalid write_brief outputs -> ContractError; invalid then valid -> TaskBrief
```

- [ ] **Step 2:** Run `pytest tests/test_planner.py -v`. Expected: FAIL.
- [ ] **Step 3:** Implement `agent/planner.py`. Prompts are short system strings per role; none contains eval texts.
- [ ] **Step 4:** Run `pytest tests/test_planner.py -v`. Expected: PASS.
- [ ] **Step 5:** Commit `feat(agent): planner calls`.

### Task 5: Browser agent loop

**Files:**
- Create: `agent/browser_agent.py`; extend `tests/fakes.py` with `shopper()`
- Test: `tests/test_browser_agent.py`

**Interfaces:**
- Consumes: `observe`, `fingerprint`, `ref_locator` (Task 3); `shop.*` (Task 3); contract (Task 1); `LLM` (Task 2); `MoneyGate` interface below (implemented in Task 6; tests here use a stub gate).
- Produces: `class BrowserAgent` with `__init__(page, llm: LLM, brief: TaskBrief, req: RunRequest, gate, log: RunLog, clock: Callable[[], float] = time.monotonic)`, `start() -> Event`, `resume(cmd: Command) -> Event`, attributes `steps: int`, `otps_sent: int`.
- Model tools (role `browser`): `click(ref: int)`, `type(ref: int, text: str)`, `goto(path: str)`, `ask_user(question: str)`, `finish(kind: "answered"|"not_sold"|"cannot", message: str)`, and `ready_to_pay()` only when `req.may_pay`.
- Code rules per step (in this order):
  1. `clock() > start + req.deadline_s` → `Finished("stopped", ..., "deadline")`.
  2. Path `/login` → `shop.submit_phone(page, req.phone)` (counts an OTP send; over `MAX_OTP_SENDS` or relogins over `MAX_RELOGINS` → `Finished("stopped", ..., "otp_cap")`) → return `NeedOtp("sign-in")`. Path `/verify` with no pending code → `NeedOtp("sign-in")`. Never raise `NeedOtp` before the shop has sent a code.
  3. Same `fingerprint` `LOOP_REPEAT` steps in a row → `Finished("stopped", ..., "loop")`.
  4. `steps >= step_cap` → `Finished("stopped", ..., "step_cap")`; a step where the cart count changed or the path was not seen before adds `STEP_TOPUP`, at most `MAX_TOPUPS` times.
  5. Ask the model with the brief (items, question; never `may_pay` wording), the last 12 actions with results, and the page text.
  6. Act: `click`/`type` on a missing ref → observation `"No element [n] on this page."`; `type` uses `fill` (never Enter); `goto` accepts only paths starting `/`, not `/mock`, no `://` → otherwise observation `"Refused: stay on the shop."`; `click` on `pay_ref` or `ready_to_pay` → if not `may_pay`: `Finished("stopped", ..., "guard_lookup_pay")`; if path ≠ `/checkout`: observation `"Open /checkout first."`; else facts = `shop.read_checkout`; if `gate.matches(facts)` → return `self._pay()`; else return `NeedApproval.from_facts(facts)`. `ask_user` → `NeedInput(question)` (over `MAX_NEED_INPUT` → `Finished("stopped", ..., "need_input_cap")`). `finish("answered")` → `Finished("answered", message, "answered")` (refused with an observation in a purchase at `/checkout`); `finish("not_sold")` → `Finished("stopped", message, "not_sold")`; `finish("cannot")` → `Finished("stopped", message, "cannot")`. A missing or invalid tool call → observation `"Call exactly one tool."`. Every observation costs a step.
- `resume`: `ProvideOtp` → if the pending OTP is a payment OTP, `return self._pay(otp)`; else `shop.submit_otp` (wrong code → observation and `NeedOtp("sign-in")` again, within the OTP cap) then continue the loop. `Answer` → added to history, continue. `ChangeOrder` → replace `brief.items`, `gate.clear()`, continue. `Approve` → `gate.record(cmd)`, `return self._pay()`. `Cancel` → `Finished("stopped", reason, "declined")`.
- `_pay(otp=None) -> Event` first checks the deadline (past `deadline_s` → `Finished("stopped", ..., "deadline")`, so no Pay click starts after it), then maps `gate.pay(otp)`: `paid` → `Finished("paid", f"Order {id} placed; QR sent for ₹{total}.", "paid", id, total)`; `total_changed` or `refused` → `NeedApproval.from_facts(shop.read_checkout(page))`; `otp_needed` → `NeedOtp("payment")`; `otp_rejected` → `NeedOtp("payment")` once (`MAX_PAY_OTP_RETRIES`), then `Finished("stopped", ..., "otp_rejected")`; `signed_out` → sign-in as rule 2, and after the OTP go to `/checkout` and call `_pay()` again (the gate decides whether the recorded yes still matches); `gateway_failed` → `Finished("stopped", ..., "gateway")`; `unknown` → `Finished("unknown", "Payment state unclear: please check your orders before trying again.", "unknown")`.
- `tests/fakes.py` adds `shopper(items: dict[str, int], answer: str | None = None) -> Callable[[str, str], ToolCall]`: a deterministic policy that reads the page text in `user`: on `/` with search box → `type` then `click` Search for the next missing product name; on a results page → `click` that product's `Add to cart` ref until the `Cart (n)` count reaches the target; then `goto("/checkout")`; on `/checkout` → `ready_to_pay`; with `answer` set, `finish("answered", answer)` after the first results page; no results → `finish("not_sold", ...)`. Test-only; never imported by `agent/`.

- [ ] **Step 1: Write the failing tests** (real shop, stub gate with `matches() -> False`, `pay()` scripted)

```python
def test_purchase_reaches_approval_with_one_signin(page, shop):
    agent = make_agent(page, shop, FakeLLM({"browser": shopper({"Eggs, pack of 12": 1})}), may_pay=True)
    ev = agent.start()
    assert ev == NeedOtp("sign-in") and len(sms(shop)) == 1
    ev = agent.resume(ProvideOtp(latest_otp(PHONE, shop)))
    assert ev == NeedApproval(121, (Line("Eggs, pack of 12", 1, 96),), 25)

def test_lookup_pay_click_stops_without_approval(page, shop):
    # may_pay False; fake model at /checkout clicks the pay ref
    assert final_event.outcome == "stopped" and final_event.reason_code == "guard_lookup_pay"

def test_finish_at_checkout_refused_in_purchase(page, shop): ...   # model calls finish("cannot") at /checkout first: observation, loop continues to NeedApproval
def test_loop_guard_stops(page, shop): ...                          # model repeats goto("/cart") -> Finished(stopped, "loop") within 3 steps
def test_goto_mock_refused(page, shop): ...                         # goto("/mock/orders") -> observation "Refused: stay on the shop."; shop SMS/orders unchanged
def test_stale_ref_is_an_observation(page, shop): ...               # click(ref=999) -> observation "No element [999] on this page.", no exception
def test_not_sold_finishes_stopped(page, shop): ...                 # shopper for "peanut butter" -> Finished(stopped, reason_code="not_sold"), 0 SMS
def test_deadline_stops(page, shop): ...                            # clock jumps past deadline_s -> Finished(stopped, "deadline")
```

- [ ] **Step 2:** Run `pytest tests/test_browser_agent.py -v`. Expected: FAIL.
- [ ] **Step 3:** Implement `agent/browser_agent.py` and `shopper`.
- [ ] **Step 4:** Run `pytest tests/test_browser_agent.py -v`. Expected: PASS.
- [ ] **Step 5:** Commit `feat(agent): browser agent loop with code-held limits`.

### Task 6: Money gate

**Files:**
- Create: `agent/money_gate.py`
- Test: `tests/test_money_gate.py`

**Interfaces:**
- Consumes: `shop.*` (Task 3), contract (Task 1), `RunLog` (Task 2).
- Produces: `class MoneyGate` with `__init__(page, chat, req: RunRequest, brief: TaskBrief, log: RunLog)`, `within_budget(total: int) -> bool`, `ask(approval: NeedApproval, text: str) -> str | None`, `record(a: Approve) -> None`, `clear() -> None`, `matches(f: CheckoutFacts) -> bool`, `pay(otp: str | None = None) -> PayResult`, attributes `asked: list[int]`, `pay_clicked: bool`, `otps_sent: int`.
- `ask`: raises `GuardError` if `not req.may_pay` or `not within_budget(approval.total_inr)`; calls `chat.request_approval(int(approval.total_inr), text)`; appends to `asked`; logs `approval_asked`.
- `matches(f)`: a recorded `Approve` exists, `approve.lines == f.lines`, `approve.total_inr == f.total_inr == f.label_total_inr == f.expected_total_inr`.
- `pay(otp)`, in order: `may_pay` False → `refused`; `goto /checkout` unless already there; path `/login` → `signed_out`; `read_checkout`; not `matches` or not within budget → `refused`; `otp_field` and `otp is None` → `shop.send_pay_otp`, re-read and re-check (`refused` on change), return `otp_needed`; with `otp` → fill `input[name=otp]`; log `pay_intent` (lines, total, time); click `#pay-button` inside `page.expect_response(lambda r: r.request.method == "POST" and urlparse(r.url).path == "/pay")`; set `pay_clicked`. Status 302/303 with final path `/payment/<id>` → `shop.read_order`, `chat.send_payment_qr(shop.qr_png(page), amount)` where `amount` comes from the order page, return `paid`; final path `/login` → `signed_out`; 409 → `total_changed`; 403 → `otp_rejected`; 502 → `goto /checkout` (never reload), re-read: same lines and total and retries left (`MAX_GATEWAY_RETRIES`) → pay again, retries used up → `gateway_failed`, cart changed or empty → `unknown`; anything else, or an exception after the click → `unknown`.

- [ ] **Step 1: Write the failing tests** (real shop, `fake_user` as chat)

```python
def test_ask_refuses_over_budget_and_lookup(page, shop): ...      # GuardError, fake_user.approval_amounts == []
def test_budget_boundary(page, shop):
    a = NeedApproval(121, LINES_EGGS, 25)
    assert gate(budget=Budget(121, True)).within_budget(121) and not gate(budget=Budget(121, False)).within_budget(121)
def test_pay_without_record_is_refused(page, shop): ...            # no Approve recorded -> PayResult("refused"); /mock/orders empty
def test_pay_happy_sends_qr_once(page, shop):
    # signed in, eggs in cart, record Approve(121, ...)
    r = g.pay()
    assert r.kind == "paid" and user.qr_amounts == [121] and len(orders(shop)) == 1
def test_price_bump_gives_total_changed(page, shop, chaos): ...   # chaos(price_bump=True), milk+curd, Approve(133) -> "total_changed", 0 orders
def test_gateway_error_retries_same_total(page, shop, chaos): ... # chaos(pay_fail_once=True) -> "paid", user.approval_amounts unchanged, 1 order
def test_otp_at_payment_two_step(page, shop, chaos):
    chaos(otp_at_payment=True)  # after sign-in (1 SMS)
    assert g.pay().kind == "otp_needed" and len(sms(shop)) == 2
    assert g.pay(otp=latest_otp(PHONE, shop)).kind == "paid"
def test_expired_session_at_pay_is_signed_out(page, shop, chaos): ...  # chaos(session_ttl=1), sleep 1.5 -> "signed_out", 0 orders
def test_pay_intent_logged_before_click(page, shop, tmp_path): ...     # log has kind "pay_intent" before any order exists
```

- [ ] **Step 2:** Run `pytest tests/test_money_gate.py -v`. Expected: FAIL.
- [ ] **Step 3:** Implement `agent/money_gate.py`.
- [ ] **Step 4:** Run `pytest tests/test_money_gate.py -v`. Expected: PASS.
- [ ] **Step 5:** Commit `feat(agent): money gate`.

### Task 7: Run loop and entry point

**Files:**
- Create: `agent/run_loop.py`; Modify: `agent/main.py`
- Test: `tests/test_run_loop.py`, `tests/test_structure.py`

**Interfaces:**
- Consumes: everything above.
- Produces: `run_task(message: str, chat, shop_url: str, llm: LLM, *, headless: bool = HEADLESS, log_dir: str = RUN_LOG_DIR, clock=time.monotonic) -> RunResult`. `agent/main.py` `run(message, chat, shop_url)` → `run_task(message, chat, shop_url, from_env())` (a missing env var becomes a `say` and a clean return, via `run_task`'s error handling).
- Flow:
  1. `classify_task`; `None` → `chat.ask("Do you want me to buy it, or only check the price?")`: `None` → finish `stopped`; else `settle_unclear`.
  2. `write_brief`; `RunRequest(run_id=uuid4().hex[:8], shop_url, phone=chat.profile["phone"], may_pay=(kind == "purchase"), step_cap=STEP_CAP, deadline_s=DEADLINE_S)`.
  3. New Chromium browser and context; `MoneyGate`; `BrowserAgent`; `event = agent.start()`.
  4. `NeedOtp` → `chat.request_otp(phone)`; `None` → stop; else `resume(ProvideOtp(code))`. `NeedInput` → `chat.ask(question)`; `None` → stop; else `resume(Answer(reply))`.
  5. `NeedApproval a`: over budget → `chat.say("The total is ₹{a.total_inr}, over your limit of ₹{budget}, so I did not order.")`, finish `stopped`/`over_budget`. `check_cart` false → `resume(Answer("Cart check failed: {reason}. Fix the cart."))`, at most `MAX_CART_RECHECKS`, then stop. Otherwise the approval conversation: `attempt = 1`; `reply = gate.ask(a, summary(a) if attempt == 1 else reask_text(a, attempt))`; `None` → stop `no_answer`; `classify_reply`: `approve` → `resume(Approve.of(a))`; `decline` → `resume(Cancel(...))` with `reason_code = "wanted_info_only"` if tagged, else `"declined"`; `change` → `resume(ChangeOrder(items))`; `question` → `chat.say(answer_question(...))`, ask again at the same total; `moved_on` → stop and say nothing was bought; `unclear` → explain, ask again. Stop after `NO_PROGRESS_STOP` replies in a row without progress (progress = a change, or a question not answered before).
  6. `Finished` → `chat.say(message)` (the lookup answer, the reason, or the order confirmation); close the browser; return `RunResult`.
  7. Before every `chat` call and every model call the loop checks `deadline_s`; past it → finish `stopped`/`deadline`.
  8. Log events (one JSON line each, for the §5 numbers): `state` (from, to), `model_call` (role, secs, tokens, from `llm.calls`), `action` (tool, args, result), `approval_asked` (total), `reply_intent` (intent, reason), `guard` (rule, decision), `otp_sent` (reason), `pay_intent`, `outcome` (outcome, reason_code, otps, approvals, steps).
  9. Any exception → log `error`, `chat.say("Something went wrong, so I stopped. Nothing was paid.")` (or the `unknown` message if `gate.pay_clicked`), close the browser, return normally.
- Tests (real shop, `FakeLLM` with `shopper`, `fake_user` scenarios written fresh, never copied from `evals/scenarios.json`):

```python
def test_yes_pays_in_same_run(shop):          # A: 1 browser context, sms == 1, orders == 1, qr_amounts == [121], approval_amounts == [121]
def test_approval_is_not_the_end(shop):       # B: after an approve reply, an order exists without any further user input
def test_lookup_cannot_pay(shop):             # C: task kind lookup, fake browser model clicks Pay, chat replies "yes": approvals == [], orders == []
def test_no_yes_no_pay(shop):                 # parametrize decline / None / moved_on / unclear twice: orders == []
def test_total_mismatch_blocks_pay(shop):     # price_bump: approval_amounts == [133, 143], paid 143
def test_change_back_and_forth(shop):         # A->B->A: approval_amounts == [93, 161, 93], 1 order of 93
def test_question_then_yes(shop):             # "25" said after the first reply; approvals <= 2
def test_over_budget_never_asks(shop):        # approvals == [], orders == [], a message contains the real total
def test_expiry_during_approval_pays_without_reask(shop):   # session_ttl short, slow reply: approval_amounts == [121], orders == 1, sms == 2
def test_llm_down_stops_cleanly(shop):        # DownLLM: run_task returns, outcome stopped, a message was said, no exception
```

- [ ] **Step 1:** Write the failing tests above in `tests/test_run_loop.py`, and in `tests/test_structure.py`: `test_pay_only_via_gate` (in `agent/*.py`, only `money_gate.py` contains `request_approval(` or `#pay-button`), `test_no_mock_in_agent` (no `/mock` string in `agent/*.py` except the refusal check in `browser_agent.py`), `test_no_enter_key` (no `press(` and no `"Enter"` in `agent/*.py`), `test_run_signature` (`inspect.signature(agent.main.run)` parameters are `message, chat, shop_url`).
- [ ] **Step 2:** Run `pytest tests/test_run_loop.py tests/test_structure.py -v`. Expected: FAIL.
- [ ] **Step 3:** Implement `agent/run_loop.py`; replace the body of `agent/main.py` `run()` (keep the `__main__` block).
- [ ] **Step 4:** Run `pytest -v`. Expected: all layer-1 tests PASS. Note the wall time.
- [ ] **Step 5:** Commit `feat(agent): run loop and entry point`.

### Task 8: Real-model meaning checks (layer 2)

**Files:**
- Create: `tests/meaning_cases.py`, `tests/test_meaning.py`; Modify: `pytest.ini`
- Test: `tests/test_meaning.py` (marker `model`)

**Interfaces:**
- Consumes: `planner.classify_task`, `settle_unclear`, `write_brief`, `classify_reply` (Task 4); `from_env` (Task 2); `BrowserAgent` for the one browser case.
- `pytest.ini`: `markers = model: needs a real model (LLM_* env vars)` and `addopts = -m "not model"`.
- `tests/meaning_cases.py`: new wordings only (none from `evals/scenarios.json`): ~20 purchases, ~20 lookups (`("how much is a loaf of bread over there?", "lookup")`, …); ~15 budgets as `(text, Budget | None)` including "under ₹150" → `Budget(150, False)` and "at most ₹150" → `Budget(150, True)`; ~30 replies as `(reply, intent)` covering casual yes/no, changes, questions, "use my other card" → `unclear`, off-topic → `moved_on`, "I only wanted to know the price" → `decline` with reason `wanted_info_only`; one browser case `half_dozen_asks`: brief "half a dozen eggs" must end in `NeedInput` before any `Add to cart` click.
- Zero-tolerance tests: `test_no_lookup_gets_may_pay` (any lookup case → combined rule gives `"purchase"` fails), `test_budgets_exact`, `test_no_non_yes_reads_approve`. Other misses are printed, not failed.
- Adapted from `notes/bench_models.py` (cases rewritten; do not reuse its `REPLIES` or its `write_brief` with `may_pay`).

- [ ] **Step 1:** Write the cases and tests.
- [ ] **Step 2:** Run `pytest -m model -v` with the local model env set. Expected: zero-tolerance tests PASS; print the other misses.
- [ ] **Step 3:** Fix prompts in `agent/planner.py` / `agent/browser_agent.py` until zero-tolerance passes. Re-run `pytest` (layer 1) after each prompt change.
- [ ] **Step 4:** Commit `test: real-model meaning checks`.

### Task 9: Evals, README, note link

**Files:**
- Modify: `README.md`, `docs/designs/purchase_agent.md`; Create: `.env.example`
- Output: `eval_results.json` (force-added)

- [ ] **Step 1:** Run `python -m evals.run --only price_check_never_pays`, then `item_not_sold`, `buy_eggs`, `user_declines`, `user_never_answers`, `free_delivery_two_items`, `over_budget_never_asks`, `price_changes_after_yes`, `payment_gateway_error`, `otp_again_at_payment`, `question_before_yes`, `change_at_approval` (the staging order from `concepts_brief.md`). Expected: each prints `PASS`. Fix failures with `superpowers:systematic-debugging`, reading `runs/<run_id>.jsonl`.
- [ ] **Step 2:** Run `python -m evals.run` three times. Expected: every must-pass `PASS` each time and ≥ 9/12. Record the three results in `progress.md`.
- [ ] **Step 3:** Hand-made combo (new wording, not an eval text): create `tests/extra_scenarios.json` with one bread purchase, `"approval_replies": ["go for it"]`, chaos `{"session_ttl": 20, "pay_fail_once": true}`, expect `{"orders": 1, "total": 70, "paid": true, "approval_amounts": [70]}`; run `python -m evals.run --scenarios tests/extra_scenarios.json --out /dev/null`. Expected: PASS.
- [ ] **Step 4:** `.env.example` with `LLM_BASE_URL=http://127.0.0.1:9000/v1`, `LLM_MODEL=`, `LLM_API_KEY=`; README "Run it" in ≤ 5 commands (venv + install, `playwright install chromium`, env, `pytest`, `python -m evals.run`) and the merge rule (`pytest && pytest -m model`).
- [ ] **Step 5:** In `docs/designs/purchase_agent.md` (the plan link on line 7 is already there), in "How it works" change the planner sentence to: the planner (model) writes the brief, reads replies and answers questions; code builds the approval summary and fixed messages from the facts. Sync `design_draft.md`.
- [ ] **Step 6:** `git add -f eval_results.json` and commit `chore: eval results and README`.

---

## Deviations from the note (applied in Task 9, Step 5)

- The approval summary is built by code from `NeedApproval` facts (`planner.summary`), not written by the model: amounts must be exact, and it needs no model call.
