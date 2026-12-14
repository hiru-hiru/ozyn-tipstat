"""Code-enforced money gate: the only module that asks for approval or clicks Pay."""

from __future__ import annotations

from dataclasses import asdict
from urllib.parse import urlparse

from agent import shop
from agent.config import MAX_GATEWAY_RETRIES
from agent.contract import (
    Approve,
    CheckoutFacts,
    NeedApproval,
    PayResult,
    RunRequest,
    TaskBrief,
    within_budget as _within_budget,
)
from agent.run_log import RunLog


class GuardError(RuntimeError):
    """Raised when a caller violates a money-gate invariant."""


class MoneyGate:
    """Enforces budget, approval matching, and payment execution."""

    def __init__(self, page, chat, req: RunRequest, brief: TaskBrief, log: RunLog) -> None:
        self.page = page
        self.chat = chat
        self.req = req
        self.brief = brief
        self.log = log

        self.asked: list[int] = []
        self.pay_clicked = False
        self.otps_sent = 0
        self._approved: Approve | None = None
        self._gateway_retries = 0

    def within_budget(self, total: int) -> bool:
        return _within_budget(total, self.brief.budget)

    def ask(self, approval: NeedApproval, text: str) -> str | None:
        if not self.req.may_pay:
            self.log.event("guard", rule="ask_lookup", decision="blocked")
            raise GuardError("Cannot request approval when may_pay is False")
        if not self.within_budget(approval.total_inr):
            self.log.event("guard", rule="ask_over_budget", decision="blocked", total=approval.total_inr)
            raise GuardError(f"Total ₹{approval.total_inr} exceeds budget")
        amount = int(approval.total_inr)
        reply = self.chat.request_approval(amount, text)
        self.asked.append(amount)
        self.log.event("approval_asked", total=amount)
        return reply

    def record(self, a: Approve) -> None:
        self._approved = a

    def clear(self) -> None:
        self._approved = None

    def matches(self, f: CheckoutFacts) -> bool:
        if self._approved is None:
            return False
        key = lambda l: (l.name, l.qty, l.line_total_inr)
        return (
            sorted(self._approved.lines, key=key) == sorted(f.lines, key=key)
            and self._approved.total_inr
            == f.total_inr
            == f.label_total_inr
            == f.expected_total_inr
        )

    def pay(self, otp: str | None = None) -> PayResult:
        if not self.req.may_pay:
            self.log.event("guard", rule="pay_lookup", decision="refused")
            return PayResult("refused", reason="may_pay is False")

        checkout_url = self.req.shop_url.rstrip("/") + "/checkout"
        if shop.path(self.page, self.req.shop_url) != "/checkout":
            self.page.goto(checkout_url)
            self.page.wait_for_load_state("load")

        if shop.path(self.page, self.req.shop_url) == "/login":
            return PayResult("signed_out")

        try:
            facts = shop.read_checkout(self.page)
        except ValueError as exc:
            return PayResult("refused", reason=str(exc))

        if not self.matches(facts) or not self.within_budget(facts.total_inr):
            self.log.event("guard", rule="pay_mismatch_or_budget", decision="refused", total=facts.total_inr)
            return PayResult("refused", reason="approval mismatch or over budget")

        if facts.otp_field and otp is None:
            shop.send_pay_otp(self.page)
            self.otps_sent += 1
            self.log.event("otp_sent", reason="payment")
            if shop.path(self.page, self.req.shop_url) == "/login":
                return PayResult("signed_out")
            try:
                facts = shop.read_checkout(self.page)
            except ValueError as exc:
                return PayResult("refused", reason=str(exc))
            if not self.matches(facts) or not self.within_budget(facts.total_inr):
                return PayResult("refused", reason="changed after payment OTP")
            return PayResult("otp_needed")

        if otp is not None and facts.otp_field:
            self.page.locator('input[name="otp"]').fill(otp)

        self.log.event(
            "pay_intent",
            total=facts.total_inr,
            lines=[asdict(ln) for ln in facts.lines],
        )

        try:
            with self.page.expect_response(
                lambda r: r.request.method == "POST" and urlparse(r.url).path == "/pay"
            ) as resp_info:
                self.pay_clicked = True
                self.page.locator("#pay-button").click()
            resp = resp_info.value
            self.page.wait_for_load_state("load")
        except Exception as exc:
            return PayResult("unknown", reason=f"pay error: {exc}")

        final_path = shop.path(self.page, self.req.shop_url)
        if final_path.startswith("/payment/") and resp.status in (200, 302, 303):
            order_id, amount = shop.read_order(self.page, self.req.shop_url)
            self.chat.send_payment_qr(shop.qr_png(self.page), amount)
            seen = shop.payment_seen(self.page)
            self.log.event("payment_status", paid=seen)
            return PayResult("paid", order_id=order_id, total_inr=amount, payment_seen=seen)

        if final_path == "/login":
            return PayResult("signed_out")
        if resp.status == 409:
            return PayResult("total_changed")
        if resp.status == 403:
            return PayResult("otp_rejected")
        if resp.status == 502:
            self.page.goto(checkout_url)
            self.page.wait_for_load_state("load")
            if shop.path(self.page, self.req.shop_url) == "/login":
                return PayResult("signed_out")
            try:
                new_facts = shop.read_checkout(self.page)
            except ValueError:
                return PayResult("unknown", reason="cart empty after 502")
            if self.matches(new_facts) and self._gateway_retries < MAX_GATEWAY_RETRIES:
                self._gateway_retries += 1
                return self.pay(otp=otp)
            if self.matches(new_facts):
                return PayResult("gateway_failed")
            return PayResult("unknown", reason="cart changed after 502")

        return PayResult("unknown", reason=f"unexpected status {resp.status} at {final_path}")
