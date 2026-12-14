import time
from dataclasses import dataclass

import pytest

from agent.browser_agent import BrowserAgent
from agent.contract import (
    Approve,
    CheckoutFacts,
    Finished,
    Item,
    Line,
    NeedApproval,
    NeedOtp,
    PayResult,
    ProvideOtp,
    RunRequest,
    TaskBrief,
)
from agent.llm import ToolCall
from agent.run_log import RunLog
from shop.mock_client import latest_otp
from tests.conftest import PHONE, orders, sms
from tests.fakes import FakeLLM, shopper


@dataclass
class _StubGate:
    matches_val: bool = False
    pay_result: PayResult = PayResult("paid", "ord1", 121)
    cleared: int = 0
    recorded: Approve | None = None
    otps_sent: int = 0

    def matches(self, facts: CheckoutFacts) -> bool:
        return self.matches_val

    def pay(self, otp: str | None = None) -> PayResult:
        return self.pay_result

    def clear(self) -> None:
        self.cleared += 1

    def record(self, a: Approve) -> None:
        self.recorded = a


def _make_agent(page, shop_url, llm, *, items=(Item("Eggs, pack of 12", 1),), may_pay=True, gate=None, tmp_path=None, clock=time.monotonic):
    brief = TaskBrief(
        user_message="test",
        task_kind="purchase" if may_pay else "lookup",
        items=items,
        question=None if may_pay else "price?",
        budget=None,
    )
    req = RunRequest(
        run_id="r1",
        shop_url=shop_url,
        phone=PHONE,
        may_pay=may_pay,
        step_cap=30,
        deadline_s=480,
    )
    log_dir = str(tmp_path) if tmp_path else "/tmp/freshcart_test_logs"
    page.goto(shop_url + "/")
    return BrowserAgent(page, llm, brief, req, gate or _StubGate(), RunLog("r1", log_dir), clock=clock)


def test_purchase_reaches_approval_with_one_signin(page, shop, tmp_path):
    agent = _make_agent(page, shop, FakeLLM({"browser": shopper({"Eggs, pack of 12": 1})}), may_pay=True, tmp_path=tmp_path)
    ev = agent.start()
    assert ev == NeedOtp("sign-in") and len(sms(shop)) == 1
    ev = agent.resume(ProvideOtp(latest_otp(PHONE, shop)))
    assert ev == NeedApproval(121, (Line("Eggs, pack of 12", 1, 96),), 25)


def test_lookup_pay_click_stops_without_approval(page, shop, tmp_path):
    def click_pay_at_checkout(sys, user):
        if "URL: /checkout" in user:
            for line in user.splitlines():
                if "(pay)" in line:
                    ref = int(line.split("]")[0][1:])
                    return ToolCall("click", {"ref": ref})
        return shopper({"Eggs, pack of 12": 1})(sys, user)

    agent = _make_agent(page, shop, FakeLLM({"browser": click_pay_at_checkout}), may_pay=False, tmp_path=tmp_path)
    ev = agent.start()
    if isinstance(ev, NeedOtp):
        ev = agent.resume(ProvideOtp(latest_otp(PHONE, shop)))
    assert isinstance(ev, Finished)
    assert ev.outcome == "stopped" and ev.reason_code == "guard_lookup_pay"


def test_finish_at_checkout_refused_in_purchase(page, shop, tmp_path):
    tried_finish = {"done": False}

    def policy(sys, user):
        if "URL: /checkout" in user and not tried_finish["done"]:
            tried_finish["done"] = True
            return ToolCall("finish", {"kind": "cannot", "message": "stop here"})
        return shopper({"Eggs, pack of 12": 1})(sys, user)

    agent = _make_agent(page, shop, FakeLLM({"browser": policy}), may_pay=True, tmp_path=tmp_path)
    ev = agent.start()
    assert ev == NeedOtp("sign-in")
    ev = agent.resume(ProvideOtp(latest_otp(PHONE, shop)))
    assert isinstance(ev, NeedApproval)
    assert tried_finish["done"] is True


def test_loop_guard_stops(page, shop, tmp_path):
    agent = _make_agent(page, shop, FakeLLM({"browser": lambda s, u: ToolCall("goto", {"path": "/cart"})}), tmp_path=tmp_path)
    ev = agent.start()
    assert isinstance(ev, Finished)
    assert ev.outcome == "stopped" and ev.reason_code == "loop"


@pytest.mark.parametrize("path", ["/mock/orders", "/%6Dock/orders", "/\\mock/orders", "/mo\tck/orders"])
def test_goto_mock_refused(page, shop, tmp_path, path):
    seq = [
        ToolCall("goto", {"path": path}),
        ToolCall("finish", {"kind": "cannot", "message": "done"}),
    ]
    llm = FakeLLM({"browser": seq})
    agent = _make_agent(page, shop, llm, tmp_path=tmp_path)
    ev = agent.start()
    assert isinstance(ev, Finished) and ev.reason_code == "cannot"
    assert "Refused: stay on the shop." in llm.calls[1][1]
    assert sms(shop) == [] and orders(shop) == []


def test_stale_ref_is_an_observation(page, shop, tmp_path):
    seq = [
        ToolCall("click", {"ref": 999}),
        ToolCall("finish", {"kind": "cannot", "message": "done"}),
    ]
    llm = FakeLLM({"browser": seq})
    agent = _make_agent(page, shop, llm, tmp_path=tmp_path)
    ev = agent.start()
    assert isinstance(ev, Finished) and ev.reason_code == "cannot"
    assert "No element [999] on this page." in llm.calls[1][1]


def test_click_history_names_product_and_cart_count(page, shop, tmp_path):
    # refs are renumbered per page, so "click ref 6" alone hid that milk was already in the cart
    seq = [
        ToolCall("click", {"ref": 6}),  # home page: Toned Milk's Add to cart
        ToolCall("finish", {"kind": "cannot", "message": "done"}),
    ]
    llm = FakeLLM({"browser": seq})
    agent = _make_agent(page, shop, llm, tmp_path=tmp_path)
    agent.start()
    history = llm.calls[1][1].split("Current page:")[0]
    assert '"Add to cart" (Toned Milk 1 L' in history
    assert "cart now 1" in history


def test_not_sold_finishes_stopped(page, shop, tmp_path):
    agent = _make_agent(
        page,
        shop,
        FakeLLM({"browser": shopper({"Peanut butter": 1})}),
        items=(Item("Peanut butter", 1),),
        tmp_path=tmp_path,
    )
    ev = agent.start()
    assert isinstance(ev, Finished)
    assert ev.outcome == "stopped" and ev.reason_code == "not_sold"
    assert sms(shop) == []


def test_deadline_stops(page, shop, tmp_path):
    t = {"now": 100.0}

    def clock():
        val = t["now"]
        t["now"] += 500.0
        return val

    agent = _make_agent(page, shop, FakeLLM({"browser": lambda s, u: ToolCall("goto", {"path": "/cart"})}), tmp_path=tmp_path, clock=clock)
    ev = agent.start()
    assert isinstance(ev, Finished)
    assert ev.outcome == "stopped" and ev.reason_code == "deadline"


def test_wrong_signin_otp_hits_otp_cap(page, shop, tmp_path):
    agent = _make_agent(page, shop, FakeLLM({"browser": shopper({"Eggs, pack of 12": 1})}), may_pay=True, tmp_path=tmp_path)
    ev = agent.start()
    assert ev == NeedOtp("sign-in")
    for _ in range(2):
        ev = agent.resume(ProvideOtp("000000"))
        assert ev == NeedOtp("sign-in")
    ev = agent.resume(ProvideOtp("000000"))
    assert isinstance(ev, Finished)
    assert ev.outcome == "stopped" and ev.reason_code == "otp_cap"


def test_pay_refused_with_empty_cart_stops_cleanly(page, shop, tmp_path):
    gate = _StubGate(matches_val=False, pay_result=PayResult("refused", reason="empty cart"))
    agent = _make_agent(page, shop, FakeLLM({"browser": []}), may_pay=True, gate=gate, tmp_path=tmp_path)
    ev = agent.resume(Approve(121, (Line("Eggs, pack of 12", 1, 96),)))
    assert isinstance(ev, Finished)
    assert ev.outcome == "stopped" and ev.reason_code == "refused"
