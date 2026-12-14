"""Playwright browser agent loop with code-enforced limits, sign-in, and Pay gating."""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import replace
from urllib.parse import unquote

from agent import shop
from agent.config import (
    LOOP_REPEAT,
    MAX_NEED_INPUT,
    MAX_OTP_SENDS,
    MAX_PAY_OTP_RETRIES,
    MAX_RELOGINS,
    MAX_TOPUPS,
    STEP_TOPUP,
)
from agent.contract import (
    Answer,
    Approve,
    Cancel,
    ChangeOrder,
    Command,
    Event,
    Finished,
    NeedApproval,
    NeedInput,
    NeedOtp,
    ProvideOtp,
    RunRequest,
    TaskBrief,
)
from agent.llm import LLM, ToolCall, tool
from agent.page_text import fingerprint, observe, ref_locator
from agent.run_log import RunLog

_BASE_TOOLS = [
    tool(
        "click",
        "Click an element by its [ref] number. Set times to repeat the same click, e.g. to add several of an item.",
        {"ref": {"type": "integer"}, "times": {"type": "integer"}},
        ["ref"],
    ),
    tool(
        "type",
        "Type text into an input element by its [ref] number (does not press Enter).",
        {"ref": {"type": "integer"}, "text": {"type": "string"}},
        ["ref", "text"],
    ),
    tool(
        "goto",
        "Navigate to a path on the shop, e.g. '/' or '/cart' or '/checkout'.",
        {"path": {"type": "string"}},
        ["path"],
    ),
    tool(
        "ask_user",
        "Ask the user a clarifying question (e.g. pack size mismatch or unforeseen prompt).",
        {"question": {"type": "string"}},
        ["question"],
    ),
    tool(
        "finish",
        "End browsing when a lookup is answered, an item is not sold, or the task cannot proceed.",
        {
            "kind": {"type": "string", "enum": ["answered", "not_sold", "cannot"]},
            "message": {"type": "string"},
        },
        ["kind", "message"],
    ),
]
_SKIP_ITEM_TOOL = tool(
    "skip_item",
    "Leave one requested item out because the shop does not sell it or it is out of stock. "
    "item is its name exactly as written in the brief.",
    {"item": {"type": "string"}},
    ["item"],
)
_READY_TO_PAY_TOOL = tool(
    "ready_to_pay",
    "Call on /checkout once the cart matches the requested items and quantities.",
    {},
    [],
)

_BROWSER_SYS_PURCHASE = (
    "You operate a browser on FreshCart to prepare a grocery cart. Call exactly one tool per step.\n"
    "Rules:\n"
    "- Search for each requested item using the search box or goto('/?q=term').\n"
    "- If search shows 'No products match.', call finish(kind='not_sold', message=...).\n"
    "- Brief quantities are already in shop pack/unit counts (e.g. '2x eggs' means 2 packs of the shop's egg pack). "
    "Only call ask_user if the item query itself asks for an incompatible sub-unit or size "
    "(e.g. 'half a dozen' or '250 g' when only 'pack of 12' or '500 g' is sold) — do not guess or round in that case.\n"
    "- To add more than one of an item, click its 'Add to cart' button once with times set to how many "
    "you still need. To reduce or remove an item, "
    "goto('/cart'), click Remove, then re-add the needed quantity.\n"
    "- Once the cart matches all requested items and quantities, open /checkout and call ready_to_pay(). "
    "On /checkout, NEVER click 'Send OTP' or fill an OTP field yourself — call ready_to_pay() directly."
)
# added only when the brief has several items, so single-item orders see the same prompt as before
_SKIP_RULE = (
    "\n- This brief has several items. If one is not sold or is out of stock, do not finish: "
    "call skip_item(item=...) for it and carry on with the others."
)
_BROWSER_SYS_LOOKUP = (
    "You operate a browser on FreshCart to look up product information. Call exactly one tool per step.\n"
    "Rules:\n"
    "- Search for the item(s) using the search box or goto('/?q=term').\n"
    "- Do NOT sign in or go to checkout unless needed; prices are shown on search results.\n"
    "- If search shows 'No products match.', call finish(kind='not_sold', message=...).\n"
    "- Once you have the answer, call finish(kind='answered', message=...) with exact prices."
)


def _element(view, ref: int) -> str:
    """The page-view line that describes element [ref], or '' if it is not on the page."""
    return next((ln for ln in view.text.splitlines() if ln.startswith(f"[{ref}] ")), "")


def _described(view, ref: int) -> str:
    """Element [ref] with the plain text line above it (its product), e.g. '[6] button "Add to cart" (Toned Milk 1 L  ₹68)'."""
    lines = view.text.splitlines()
    i = next((n for n, ln in enumerate(lines) if ln.startswith(f"[{ref}] ")), None)
    if i is None:
        return ""
    above = lines[i - 1] if i > 0 and not lines[i - 1].startswith(("[", "URL: ")) else ""
    return f"{lines[i]} ({above.strip()})" if above else lines[i]


class BrowserAgent:
    """Stateful browser agent that pauses at checkpoints and resumes on commands."""

    def __init__(
        self,
        page,
        llm: LLM,
        brief: TaskBrief,
        req: RunRequest,
        gate,
        log: RunLog,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.page = page
        self.llm = llm
        self.brief = brief
        self.req = req
        self.gate = gate
        self.log = log
        self._clock = clock

        self.steps = 0
        self.otps_sent = 0
        self._start_time = clock()
        self._step_cap = req.step_cap
        self._topups = 0
        self._history: list[str] = []
        self._last_fp: str | None = None
        self._same_fp_count = 0
        self._seen_paths: set[str] = set()
        self._prev_cart_count: int | None = None
        self._initialized_progress = False
        self._signed_in_once = False
        self._relogins = 0
        self._pending_otp_kind: str | None = None
        self._resume_to_pay_after_signin = False
        self._need_inputs = 0
        self._skipped: list[str] = []  # lines telling the user what was left out
        self._pay_otp_retries = 0
        self._verify_attempts = 0

    def _total_otps(self) -> int:
        return self.otps_sent + int(getattr(self.gate, "otps_sent", 0))

    def _tools(self) -> list[dict]:
        if self.req.may_pay:
            skip = [_SKIP_ITEM_TOOL] if len(self.brief.items) > 1 else []
            return _BASE_TOOLS + skip + [_READY_TO_PAY_TOOL]
        return list(_BASE_TOOLS)

    def _brief_text(self) -> str:
        items_str = ", ".join(f"{it.quantity}x {it.query}" for it in self.brief.items)
        if self.brief.question:
            return f"Items: {items_str}\nQuestion: {self.brief.question}"
        return f"Items: {items_str}"

    def _record_action(self, tool_name: str, args: dict, result: str) -> None:
        self._history.append(f"{tool_name}({args}) -> {result}")
        self.log.event("action", tool=tool_name, args=args, result=result)

    def start(self) -> Event:
        """Start browsing from the shop home page."""
        self.page.goto(self.req.shop_url.rstrip("/") + "/")
        self.page.wait_for_load_state("load")
        return self._loop()

    def resume(self, cmd: Command) -> Event:
        """Resume from a paused checkpoint with the run loop's command."""
        if isinstance(cmd, ProvideOtp):
            if self._pending_otp_kind == "payment":
                self._pending_otp_kind = None
                return self._pay(cmd.otp)
            ok = shop.submit_otp(self.page, cmd.otp)
            if ok:
                self._signed_in_once = True
                self._pending_otp_kind = None
                self._verify_attempts = 0
                self._history.append("sign-in OTP verified")
                if self._resume_to_pay_after_signin:
                    self._resume_to_pay_after_signin = False
                    self.page.goto(self.req.shop_url.rstrip("/") + "/checkout")
                    self.page.wait_for_load_state("load")
                    return self._pay()
                return self._loop()
            self._verify_attempts += 1
            self._history.append("submit_otp -> wrong or expired OTP")
            if self._total_otps() >= MAX_OTP_SENDS or self._verify_attempts >= MAX_OTP_SENDS:
                return Finished("stopped", "Too many OTP attempts.", "otp_cap")
            return NeedOtp("sign-in")

        if isinstance(cmd, Answer):
            self._history.append(f"user answered: {cmd.text}")
            self._same_fp_count = 0
            return self._loop()

        if isinstance(cmd, ChangeOrder):
            self.brief = TaskBrief(
                user_message=self.brief.user_message,
                task_kind=self.brief.task_kind,
                items=cmd.items,
                question=self.brief.question,
                budget=self.brief.budget,
                pack_note=cmd.pack_note,
            )
            self.gate.clear()
            self._same_fp_count = 0
            self._history.append(
                "order changed to: " + ", ".join(f"{it.quantity}x {it.query}" for it in cmd.items)
            )
            return self._loop()

        if isinstance(cmd, Approve):
            self.gate.record(cmd)
            return self._pay()

        if isinstance(cmd, Cancel):
            return Finished("stopped", cmd.reason, "declined")

        raise TypeError(f"Unsupported command: {cmd!r}")

    def _pay(self, otp: str | None = None) -> Event:
        if not self.req.may_pay:
            return Finished("stopped", "Price checks cannot pay.", "guard_lookup_pay")
        if self._clock() > self._start_time + self.req.deadline_s:
            return Finished("stopped", "Timed out before payment.", "deadline")

        res = self.gate.pay(otp)
        if res.kind == "paid":
            message = (
                f"Payment received. Order {res.order_id} for ₹{res.total_inr} is placed."
                if res.payment_seen
                else f"Order {res.order_id} is placed, but I don't see the payment of ₹{res.total_inr} yet. "
                "Please scan the QR to finish paying."
            )
            return Finished(
                "paid",
                message,
                "paid",
                res.order_id,
                res.total_inr,
            )
        if res.kind in ("total_changed", "refused"):
            if shop.path(self.page, self.req.shop_url) != "/checkout":
                self.page.goto(self.req.shop_url.rstrip("/") + "/checkout")
                self.page.wait_for_load_state("load")
            try:
                facts = shop.read_checkout(self.page)
            except ValueError:
                return Finished("stopped", res.reason or "Checkout unavailable.", "refused")
            return NeedApproval.from_facts(facts)
        if res.kind == "otp_needed":
            self._pending_otp_kind = "payment"
            return NeedOtp("payment")
        if res.kind == "otp_rejected":
            if self._pay_otp_retries < MAX_PAY_OTP_RETRIES and self._total_otps() < MAX_OTP_SENDS:
                self._pay_otp_retries += 1
                self.page.goto(self.req.shop_url.rstrip("/") + "/checkout")
                self.page.wait_for_load_state("load")
                return self._pay(otp=None)
            return Finished("stopped", "Payment OTP was rejected.", "otp_rejected")
        if res.kind == "signed_out":
            self._resume_to_pay_after_signin = True
            return self._loop()
        if res.kind == "gateway_failed":
            return Finished("stopped", "Payment gateway failed after retries.", "gateway")
        return Finished(
            "unknown",
            "Payment state unclear: please check your orders before trying again.",
            "unknown",
        )

    def _loop(self) -> Event:
        while True:
            if self._clock() > self._start_time + self.req.deadline_s:
                return Finished("stopped", "Timed out before completing the task.", "deadline")

            cur_path = shop.path(self.page, self.req.shop_url)
            if cur_path == "/login":
                if self._total_otps() >= MAX_OTP_SENDS or (
                    self._signed_in_once and self._relogins >= MAX_RELOGINS
                ):
                    return Finished("stopped", "Too many sign-in or OTP attempts.", "otp_cap")
                if self._signed_in_once:
                    self._relogins += 1
                shop.submit_phone(self.page, self.req.phone)
                self.otps_sent += 1
                self._pending_otp_kind = "sign-in"
                self.log.event("otp_sent", reason="sign-in")
                return NeedOtp("sign-in")
            if cur_path == "/verify" and self._pending_otp_kind != "sign-in":
                self._pending_otp_kind = "sign-in"
                return NeedOtp("sign-in")

            view = observe(self.page, self.req.shop_url)
            fp = fingerprint(view)
            if fp == self._last_fp:
                self._same_fp_count += 1
            else:
                self._last_fp = fp
                self._same_fp_count = 1
            if self._same_fp_count >= LOOP_REPEAT:
                return Finished("stopped", "Stopped because the page did not change.", "loop")

            made_progress = (
                view.cart_count != self._prev_cart_count or view.path not in self._seen_paths
            )
            if made_progress:
                self._seen_paths.add(view.path)
                self._prev_cart_count = view.cart_count
                if self._initialized_progress and self._topups < MAX_TOPUPS:
                    self._step_cap += STEP_TOPUP
                    self._topups += 1
            self._initialized_progress = True

            if self.steps >= self._step_cap:
                return Finished("stopped", "Reached step limit before finishing.", "step_cap")

            hist_txt = "\n".join(f"{i + 1}. {h}" for i, h in enumerate(self._history[-12:])) or "(none)"
            user_prompt = (
                f"BRIEF:\n{self._brief_text()}\n\n"
                f"Recent actions:\n{hist_txt}\n\n"
                f"Current page:\n{view.text}"
            )
            sys_prompt = _BROWSER_SYS_PURCHASE if self.req.may_pay else _BROWSER_SYS_LOOKUP
            if self.req.may_pay and len(self.brief.items) > 1:
                sys_prompt += _SKIP_RULE
            tc: ToolCall | None = self.llm.call("browser", sys_prompt, user_prompt, self._tools())
            self.steps += 1

            if tc is None:
                self._record_action("none", {}, "Call exactly one tool.")
                continue

            name, args = tc.name, tc.args
            if name == "click":
                ref = args.get("ref")
                if not isinstance(ref, int) or isinstance(ref, bool):
                    self._record_action("click", args, "Call exactly one tool.")
                    continue
                if view.pay_ref is not None and ref == view.pay_ref:
                    ev = self._handle_pay_trigger(view)
                    if ev is not None:
                        return ev
                    continue
                loc = ref_locator(self.page, ref)
                if loc.count() == 0:
                    self._record_action("click", args, f"No element [{ref}] on this page.")
                    continue
                times = args.get("times")
                times = max(1, min(times, 20)) if type(times) is int else 1
                done = 0
                try:
                    target = _element(view, ref)
                    while done < times:
                        if done:  # the page reloaded: tag it again and repeat only on the same button
                            now = observe(self.page, self.req.shop_url)
                            if now.path != view.path or now.pay_ref == ref or _element(now, ref) != target:
                                break
                        loc.first.click(timeout=5000)
                        self.page.wait_for_load_state("load")
                        done += 1
                    # refs are renumbered per page: name what was clicked and the cart size, so the model does not add an item twice
                    result = "ok" if times == 1 else f"ok, clicked {done} times"
                    cart_now = observe(self.page, self.req.shop_url).cart_count
                    self._record_action("click", args, f"{_described(view, ref)} -> {result}, cart now {cart_now}")
                except Exception as exc:
                    self._record_action("click", args, f"Click failed after {done}: {str(exc)[:120]}")
                continue

            if name == "type":
                ref = args.get("ref")
                text = args.get("text")
                if not isinstance(ref, int) or isinstance(ref, bool) or not isinstance(text, str):
                    self._record_action("type", args, "Call exactly one tool.")
                    continue
                loc = ref_locator(self.page, ref)
                if loc.count() == 0:
                    self._record_action("type", args, f"No element [{ref}] on this page.")
                    continue
                try:
                    loc.first.fill(text, timeout=5000)
                    self._record_action("type", args, "ok")
                except Exception as exc:
                    self._record_action("type", args, f"Type failed: {str(exc)[:120]}")
                continue

            if name == "goto":
                dest = args.get("path")
                # check the path the shop routes: the browser makes \ into / and drops tabs/newlines, the shop decodes %XX
                plain = unquote(dest.replace("\\", "/").translate({9: None, 10: None, 13: None})) if isinstance(dest, str) else ""
                if (
                    not isinstance(dest, str)
                    or not dest.startswith("/")
                    or plain.startswith("/mock")
                    or "/mock/" in plain
                    or "://" in dest
                ):
                    self._record_action("goto", args, "Refused: stay on the shop.")
                    continue
                try:
                    self.page.goto(self.req.shop_url.rstrip("/") + dest)
                    self.page.wait_for_load_state("load")
                    self._record_action("goto", args, "ok")
                except Exception as exc:
                    self._record_action("goto", args, f"Goto failed: {str(exc)[:120]}")
                continue

            if name == "ready_to_pay":
                ev = self._handle_pay_trigger(view)
                if ev is not None:
                    return ev
                continue

            if name == "ask_user":
                question = args.get("question")
                if not isinstance(question, str) or not question.strip():
                    self._record_action("ask_user", args, "Call exactly one tool.")
                    continue
                self._need_inputs += 1
                self._record_action("ask_user", args, "paused for user input")
                if self._need_inputs > MAX_NEED_INPUT:
                    return Finished("stopped", "Too many clarifying questions.", "need_input_cap")
                return NeedInput(question.strip())

            if name == "skip_item":
                self._skip_item(args)
                continue

            if name == "finish":
                kind = args.get("kind")
                message = args.get("message")
                if kind not in ("answered", "not_sold", "cannot") or not isinstance(message, str):
                    self._record_action("finish", args, "Call exactly one tool.")
                    continue
                if self.req.may_pay and view.path == "/checkout":
                    self._record_action(
                        "finish", args, "At checkout for a purchase: call ready_to_pay instead."
                    )
                    continue
                self._record_action("finish", args, kind)
                if kind == "answered":
                    return Finished("answered", message, "answered")
                return Finished("stopped", "\n".join([*self._skipped, message]), kind)

            self._record_action(name, args, "Call exactly one tool.")

    def _skip_item(self, args: dict) -> None:
        """Drop one requested item. The agent can only shrink the order, and the approval says what was dropped."""
        name = str(args.get("item", "")).strip().lower()
        kept = tuple(it for it in self.brief.items if it.query.strip().lower() != name)
        if not self.req.may_pay or not kept or len(kept) == len(self.brief.items):
            self._record_action("skip_item", args, "Refused: not an item that can be left out.")
            return
        dropped = next(it.query for it in self.brief.items if it not in kept)
        line = f"I couldn't get {dropped} on FreshCart, so it is not in this order."
        note = f"{self.brief.pack_note}\n{line}" if self.brief.pack_note else line
        self.brief = replace(self.brief, items=kept, pack_note=note)
        self._skipped.append(line)
        self.log.event("item_skipped", item=dropped)
        self._record_action("skip_item", args, "ok, left out of the order")

    def _handle_pay_trigger(self, view) -> Event | None:
        if not self.req.may_pay:
            self.log.event("guard", rule="lookup_pay", decision="stopped")
            self._record_action("ready_to_pay", {}, "guard_lookup_pay")
            return Finished("stopped", "Price checks cannot pay.", "guard_lookup_pay")
        if view.path != "/checkout":
            self._record_action("ready_to_pay", {}, "Open /checkout first.")
            return None
        facts = shop.read_checkout(self.page)
        if self.gate.matches(facts):
            self._record_action("ready_to_pay", {}, "gate matched; paying")
            return self._pay()
        self._record_action("ready_to_pay", {}, "approval needed")
        return NeedApproval.from_facts(facts)
