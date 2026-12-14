"""Run loop: state machine over browser agent events and approval conversation."""

from __future__ import annotations

import time
from uuid import uuid4

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import sync_playwright

from agent.browser_agent import BrowserAgent
from agent.config import (
    DEADLINE_S,
    HEADLESS,
    MAX_CART_RECHECKS,
    NO_PROGRESS_STOP,
    RUN_LOG_DIR,
    STEP_CAP,
)
from agent.contract import (
    Answer,
    Approve,
    Cancel,
    ChangeOrder,
    ContractError,
    Finished,
    NeedApproval,
    NeedInput,
    NeedOtp,
    ProvideOtp,
    RunRequest,
    RunResult,
)
from agent.llm import LLM, LLMError
from agent.money_gate import MoneyGate
from agent.planner import (
    answer_question,
    check_cart,
    classify_reply,
    classify_task,
    read_otp,
    reask_text,
    revise_order,
    settle_unclear,
    summary,
    write_brief,
)
from agent.run_log import RunLog


def _why(exc: Exception) -> str:
    """Tell the user which part failed; the exception text itself stays in the run log."""
    if isinstance(exc, LLMError):
        return "The AI model isn't responding, so I stopped."
    if isinstance(exc, ContractError):  # before ValueError, its parent
        if "quantity" in str(exc):
            return "I can only order 1 to 20 of each item, so I stopped."
        return "I couldn't turn that into an order, so I stopped. Please try rephrasing it."
    if isinstance(exc, (PlaywrightError, ValueError)):
        return "The shop page didn't load or didn't look as expected, so I stopped."
    return "Something went wrong, so I stopped."


def run_task(
    message: str,
    chat,
    shop_url: str,
    llm: LLM,
    *,
    headless: bool = HEADLESS,
    log_dir: str = RUN_LOG_DIR,
    clock=time.monotonic,
) -> RunResult:
    """Execute one user request end to end and always return a RunResult."""
    run_id = uuid4().hex[:8]
    log = RunLog(run_id, log_dir)
    start_t = clock()
    state = "Planning"
    logged_calls = 0
    gate: MoneyGate | None = None
    agent: BrowserAgent | None = None

    def _past_deadline() -> bool:
        return clock() > start_t + DEADLINE_S

    def _transition(new_state: str) -> None:
        nonlocal state
        if new_state != state:
            log.event("state", from_state=state, to_state=new_state)
            state = new_state

    def _flush_model_calls() -> None:
        nonlocal logged_calls
        calls = getattr(llm, "calls", [])
        while logged_calls < len(calls):
            entry = calls[logged_calls]
            logged_calls += 1
            if isinstance(entry, dict):
                log.event(
                    "model_call",
                    role=entry.get("role"),
                    secs=entry.get("secs"),
                    tokens=(entry.get("prompt_tokens", 0) or 0) + (entry.get("completion_tokens", 0) or 0),
                )

    def _finish(fin: Finished) -> RunResult:
        _flush_model_calls()
        otps = (agent.otps_sent if agent else 0) + (gate.otps_sent if gate else 0)
        approvals = len(gate.asked) if gate else 0
        steps = agent.steps if agent else 0
        model_calls = len(getattr(llm, "calls", []))
        log.event(
            "outcome",
            outcome=fin.outcome,
            reason_code=fin.reason_code,
            otps=otps,
            approvals=approvals,
            steps=steps,
        )
        chat.say(fin.message)
        return RunResult(
            finished=fin,
            otps=otps,
            approvals=approvals,
            steps=steps,
            model_calls=model_calls,
        )

    try:
        if _past_deadline():
            return _finish(Finished("stopped", "Timed out before starting.", "deadline"))

        kind = classify_task(llm, message)
        if kind is None:
            if _past_deadline():
                return _finish(Finished("stopped", "Timed out before clarifying.", "deadline"))
            clarify_reply = chat.ask("Do you want me to buy it, or only check the price?")
            if clarify_reply is None:
                return _finish(Finished("stopped", "No answer received, so I stopped.", "no_answer"))
            if _past_deadline():
                return _finish(Finished("stopped", "Timed out before clarifying.", "deadline"))
            kind = settle_unclear(llm, message, str(clarify_reply))

        if _past_deadline():
            return _finish(Finished("stopped", "Timed out before planning.", "deadline"))
        brief = write_brief(llm, message, kind)
        req = RunRequest(
            run_id=run_id,
            shop_url=shop_url,
            phone=chat.profile["phone"],
            may_pay=(kind == "purchase"),
            step_cap=STEP_CAP,
            deadline_s=DEADLINE_S,
        )

        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=headless)
            ctx = browser.new_context(viewport={"width": 1024, "height": 768})
            page = ctx.new_page()
            try:
                gate = MoneyGate(page, chat, req, brief, log)
                agent = BrowserAgent(page, llm, brief, req, gate, log, clock=clock)
                _transition("Shopping")
                event = agent.start()
                cart_rechecks = 0

                while not isinstance(event, Finished):
                    if isinstance(event, NeedOtp):
                        _transition("SignIn")
                        if _past_deadline():
                            event = Finished("stopped", "Timed out waiting for OTP.", "deadline")
                            break
                        code = None
                        for attempt in range(2):
                            if attempt and _past_deadline():
                                break
                            reply = chat.request_otp(req.phone)
                            if reply is None:
                                break
                            code = read_otp(llm, str(reply))
                            log.event("otp_read", found=code is not None)
                            if code:
                                break
                        if code is None:
                            if reply is None:
                                event = Finished("stopped", "No OTP received, so I stopped.", "no_otp")
                            else:
                                event = Finished("stopped", "I couldn't find the code in your reply, so I stopped.", "otp_unreadable")
                            break
                        _transition("Shopping")
                        event = agent.resume(ProvideOtp(code))
                        continue

                    if isinstance(event, NeedInput):
                        _transition("NeedInput")
                        if _past_deadline():
                            event = Finished("stopped", "Timed out waiting for input.", "deadline")
                            break
                        reply = chat.ask(event.question)
                        if reply is None:
                            event = Finished("stopped", "No answer received, so I stopped.", "no_answer")
                            break
                        _transition("Shopping")
                        event = agent.resume(Answer(str(reply)))
                        continue

                    if isinstance(event, NeedApproval):
                        _transition("AtCheckout")
                        if not gate.within_budget(event.total_inr):
                            limit = brief.budget.amount_inr if brief.budget else event.total_inr
                            event = Finished(
                                "stopped",
                                f"The total is ₹{event.total_inr}, over your limit of ₹{limit}, so I did not order.",
                                "over_budget",
                            )
                            break

                        if _past_deadline():
                            event = Finished("stopped", "Timed out before checking cart.", "deadline")
                            break
                        ok, reason = check_cart(llm, event.lines, agent.brief)
                        if not ok:
                            cart_rechecks += 1
                            if cart_rechecks > MAX_CART_RECHECKS:
                                event = Finished(
                                    "stopped",
                                    f"Could not match the cart: {reason}",
                                    "cart_mismatch",
                                )
                                break
                            _transition("Shopping")
                            event = agent.resume(Answer(f"Cart check failed: {reason}. Fix the cart."))
                            continue

                        _transition("AwaitingApproval")
                        attempt = 1
                        no_progress = 0
                        answered_questions: set[str] = set()
                        sum_text = summary(event)

                        while True:
                            if _past_deadline():
                                event = Finished("stopped", "Timed out waiting for approval.", "deadline")
                                break
                            prompt_text = sum_text if attempt == 1 else reask_text(event, attempt)
                            if agent.brief.pack_note:
                                prompt_text = f"{agent.brief.pack_note}\n{prompt_text}"
                            reply = gate.ask(event, prompt_text)
                            if reply is None:
                                event = Finished("stopped", "No approval received, so I stopped.", "no_answer")
                                break
                            if _past_deadline():
                                event = Finished("stopped", "Timed out reading reply.", "deadline")
                                break
                            ri = classify_reply(llm, str(reply), sum_text, event, agent.brief)
                            log.event("reply_intent", intent=ri.intent, reason=ri.reason)

                            if ri.intent == "approve":
                                _transition("Paying")
                                event = agent.resume(Approve.of(event))
                                break
                            if ri.intent == "decline":
                                rc = "wanted_info_only" if ri.reason == "wanted_info_only" else "declined"
                                event = Finished("stopped", "Order cancelled as requested.", rc)
                                break
                            if ri.intent == "change":
                                revised = revise_order(llm, agent.brief, str(reply))
                                if revised is None and ri.items is not None:
                                    revised = (ri.items, None)
                                if revised is not None:
                                    _transition("Shopping")
                                    event = agent.resume(ChangeOrder(*revised))
                                    break
                            if ri.intent == "moved_on":
                                event = Finished("stopped", "Okay, I stopped and nothing was bought.", "moved_on")
                                break
                            if ri.intent == "question":
                                q_text = ri.question or str(reply)
                                q_key = q_text.strip().lower()
                                progress = q_key not in answered_questions
                                answered_questions.add(q_key)
                                if _past_deadline():
                                    event = Finished("stopped", "Timed out answering question.", "deadline")
                                    break
                                ans = answer_question(llm, q_text, event)
                                if _past_deadline():
                                    event = Finished("stopped", "Timed out before replying.", "deadline")
                                    break
                                chat.say(ans)
                                no_progress = 0 if progress else no_progress + 1
                            else:
                                if _past_deadline():
                                    event = Finished("stopped", "Timed out before replying.", "deadline")
                                    break
                                chat.say("I didn't get a clear yes, no, or order change.")
                                no_progress += 1

                            if no_progress >= NO_PROGRESS_STOP:
                                event = Finished(
                                    "stopped",
                                    "Stopped because we weren't making progress on approval.",
                                    "no_progress",
                                )
                                break
                            attempt += 1
                        continue

                _transition(event.outcome.capitalize())
                return _finish(event)
            finally:
                ctx.close()
                browser.close()
    except Exception as exc:
        log.event("error", error=str(exc))
        if gate is not None and gate.pay_clicked:
            fin = Finished(
                "unknown",
                "Payment state unclear: please check your orders before trying again.",
                "unknown",
            )
        else:
            fin = Finished("stopped", f"{_why(exc)} Nothing was paid.", "error")
        return _finish(fin)
