import time

import pytest

from agent.contract import Approve, Budget, Item, Line, NeedApproval, RunRequest, TaskBrief
from agent.money_gate import GuardError, MoneyGate
from agent.run_log import RunLog
from shop.mock_client import latest_otp
from tests.conftest import PHONE, fake_user, orders, sign_in, sms

LINES_EGGS = (Line("Eggs, pack of 12", 1, 96),)


def _gate(page, shop_url, user, tmp_path, *, may_pay=True, budget=None):
    brief = TaskBrief("test", "purchase" if may_pay else "lookup", (Item("eggs", 1),), None, budget)
    req = RunRequest("r1", shop_url, PHONE, may_pay, 30, 480)
    return MoneyGate(page, user, req, brief, RunLog("r1", str(tmp_path)))


def test_ask_refuses_over_budget_and_lookup(page, shop, tmp_path):
    user = fake_user(shop)
    g_lookup = _gate(page, shop, user, tmp_path, may_pay=False)
    with pytest.raises(GuardError):
        g_lookup.ask(NeedApproval(121, LINES_EGGS, 25), "summary")

    g_over = _gate(page, shop, user, tmp_path, may_pay=True, budget=Budget(100, True))
    with pytest.raises(GuardError):
        g_over.ask(NeedApproval(121, LINES_EGGS, 25), "summary")
    assert user.approval_amounts == []


def test_budget_boundary(page, shop, tmp_path):
    user = fake_user(shop)
    assert _gate(page, shop, user, tmp_path, budget=Budget(121, True)).within_budget(121)
    assert not _gate(page, shop, user, tmp_path, budget=Budget(121, False)).within_budget(121)


def test_pay_without_record_is_refused(page, shop, tmp_path):
    sign_in(page, shop)
    page.goto(f"{shop}/?q=eggs")
    page.click("[data-product=eggs-12] button")
    page.goto(f"{shop}/checkout")
    user = fake_user(shop)
    g = _gate(page, shop, user, tmp_path)
    assert g.pay().kind == "refused"
    assert orders(shop) == []


def test_pay_happy_sends_qr_once(page, shop, tmp_path):
    sign_in(page, shop)
    page.goto(f"{shop}/?q=eggs")
    page.click("[data-product=eggs-12] button")
    page.goto(f"{shop}/checkout")
    user = fake_user(shop)
    g = _gate(page, shop, user, tmp_path)
    g.record(Approve(121, LINES_EGGS))
    r = g.pay()
    assert r.kind == "paid" and user.qr_amounts == [121] and len(orders(shop)) == 1


def test_price_bump_gives_total_changed(page, shop, chaos, tmp_path):
    chaos(price_bump=True)
    sign_in(page, shop)
    for pid in ("milk-1l", "curd-500"):
        page.goto(f"{shop}/?q=")
        with page.expect_navigation():
            page.click(f"[data-product={pid}] button")
    page.goto(f"{shop}/checkout")
    user = fake_user(shop)
    g = _gate(page, shop, user, tmp_path)
    g.record(Approve(133, (Line("Toned Milk 1 L", 1, 68), Line("Curd 500 g", 1, 40))))
    assert g.pay().kind == "total_changed"
    assert orders(shop) == []


def test_gateway_error_retries_same_total(page, shop, chaos, tmp_path):
    chaos(pay_fail_once=True)
    sign_in(page, shop)
    page.goto(f"{shop}/?q=bread")
    page.click("[data-product=bread] button")
    page.goto(f"{shop}/checkout")
    user = fake_user(shop, approval_replies=["Yes"])
    g = _gate(page, shop, user, tmp_path)
    a = NeedApproval(70, (Line("Whole Wheat Bread 400 g", 1, 45),), 25)
    g.ask(a, "Bread")
    g.record(Approve.of(a))
    r = g.pay()
    assert r.kind == "paid" and user.approval_amounts == [70] and len(orders(shop)) == 1


def test_otp_at_payment_two_step(page, shop, chaos, tmp_path):
    chaos(otp_at_payment=True)
    sign_in(page, shop)
    page.goto(f"{shop}/?q=eggs")
    page.click("[data-product=eggs-12] button")
    page.goto(f"{shop}/checkout")
    user = fake_user(shop)
    g = _gate(page, shop, user, tmp_path)
    g.record(Approve(121, LINES_EGGS))
    assert g.pay().kind == "otp_needed" and len(sms(shop)) == 2
    assert g.pay(otp=latest_otp(PHONE, shop)).kind == "paid"


def test_expired_session_at_pay_is_signed_out(page, shop, chaos, tmp_path):
    chaos(session_ttl=1)
    sign_in(page, shop)
    page.goto(f"{shop}/?q=eggs")
    page.click("[data-product=eggs-12] button")
    page.goto(f"{shop}/checkout")
    time.sleep(1.5)
    user = fake_user(shop)
    g = _gate(page, shop, user, tmp_path)
    g.record(Approve(121, LINES_EGGS))
    assert g.pay().kind == "signed_out"
    assert orders(shop) == []


def test_pay_intent_logged_before_click(page, shop, tmp_path):
    sign_in(page, shop)
    page.goto(f"{shop}/?q=eggs")
    page.click("[data-product=eggs-12] button")
    page.goto(f"{shop}/checkout")
    user = fake_user(shop)
    log = RunLog("r_intent", str(tmp_path))
    req = RunRequest("r_intent", shop, PHONE, True, 30, 480)
    brief = TaskBrief("test", "purchase", (Item("eggs", 1),), None, None)
    g = MoneyGate(page, user, req, brief, log)
    g.record(Approve(121, LINES_EGGS))
    assert g.pay().kind == "paid"
    kinds = [line for line in log.path.read_text().splitlines() if '"pay_intent"' in line]
    assert len(kinds) == 1
