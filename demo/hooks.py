"""Observe-only hooks: wrap agent functions at runtime, always return the original's result."""

import time
from functools import wraps

import agent.browser_agent as browser_agent
from agent.llm import OpenAICompatLLM
from agent.money_gate import MoneyGate
from agent.run_log import RunLog

_bus = None
_installed = False
_page = None  # the page whose screencast is running


def _pub(kind, **data):
    try:
        _bus.publish(kind, **data)
    except Exception:
        pass


def new_run():
    global _page
    _page = None


def _start_screencast(page):
    cdp = page.context.new_cdp_session(page)

    def on_frame(params):
        _pub("frame", data=params["data"])
        try:
            cdp.send("Page.screencastFrameAck", {"sessionId": params["sessionId"]})
        except Exception:
            pass

    cdp.on("Page.screencastFrame", on_frame)
    cdp.send("Page.startScreencast", {"format": "jpeg", "quality": 60, "maxWidth": 1024, "maxHeight": 768})


def install(bus) -> None:
    global _bus, _installed
    _bus = bus
    if _installed:
        return
    _installed = True

    observe = browser_agent.observe

    @wraps(observe)
    def observe_hook(page, shop_url):
        global _page
        view = observe(page, shop_url)
        try:
            if _page is not page:
                _page = page
                _start_screencast(page)
            _pub("view", url=page.url, text=view.text)
        except Exception:
            pass
        return view

    browser_agent.observe = observe_hook

    ref_locator = browser_agent.ref_locator

    @wraps(ref_locator)
    def ref_locator_hook(page, ref):
        loc = ref_locator(page, ref)
        try:
            box = loc.bounding_box(timeout=1000)
        except Exception:
            box = None
        _pub("target", ref=ref, box=box)
        return loc

    browser_agent.ref_locator = ref_locator_hook

    llm_call = OpenAICompatLLM.call

    @wraps(llm_call)
    def call_hook(self, role, system, user, tools):
        start = time.time()
        result = llm_call(self, role, system, user, tools)
        try:
            _pub(
                "model",
                role=role,
                tool=result.name if result else None,
                args=result.args if result else None,
                secs=round(time.time() - start, 2),
            )
        except Exception:
            pass
        return result

    OpenAICompatLLM.call = call_hook

    log_event = RunLog.event

    @wraps(log_event)
    def event_hook(self, kind, **fields):
        log_event(self, kind, **fields)
        masked = {k: "******" if k in ("otp", "code") else v for k, v in fields.items()}
        _pub("log", event={"kind": kind, **masked})

    RunLog.event = event_hook

    matches = MoneyGate.matches

    @wraps(matches)
    def matches_hook(self, f):
        result = matches(self, f)
        try:
            approved = self._approved.total_inr if self._approved else None
            _pub("gate", check="matches", result=result, total=f.total_inr, approved=approved)
        except Exception:
            pass
        return result

    MoneyGate.matches = matches_hook

    within_budget = MoneyGate.within_budget

    @wraps(within_budget)
    def within_budget_hook(self, total):
        result = within_budget(self, total)
        try:
            b = self.brief.budget
            budget = b and {"amount_inr": b.amount_inr, "inclusive": b.inclusive}
            _pub("gate", check="within_budget", result=result, total=total, budget=budget)
        except Exception:
            pass
        return result

    MoneyGate.within_budget = within_budget_hook
