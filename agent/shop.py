"""FreshCart-specific selectors and page readers (never clicks Pay)."""

from __future__ import annotations

import re
from urllib.parse import urlparse

from playwright.sync_api import Error as PlaywrightError

from agent.contract import CheckoutFacts, Line

_LINE_RE = re.compile(r"^(.+?)\s+×\s+(\d+):\s+₹(\d+)$", re.MULTILINE)
_DELIVERY_RE = re.compile(r"^Delivery:\s+₹(\d+)$", re.MULTILINE)
_PAY_LABEL_RE = re.compile(r"Pay\s+₹(\d+)")
_ORDER_PATH_RE = re.compile(r"^/payment/([^/]+)$")
_SCAN_RE = re.compile(r"Scan to pay\s+₹(\d+)")


def path(page, shop_url: str) -> str:
    """Return the current URL path without query parameters."""
    _ = shop_url
    return urlparse(page.url).path or "/"


def submit_phone(page, phone: str) -> None:
    """Fill the login phone number and submit to trigger OTP sending."""
    page.locator('input[name="phone"]').fill(phone)
    page.locator('button:has-text("Send OTP")').click()
    page.wait_for_url(lambda u: urlparse(u).path == "/verify")
    page.wait_for_load_state("load")


def submit_otp(page, otp: str) -> bool:
    """Fill the verification OTP and submit; return True if sign-in left /verify."""
    page.locator('input[name="otp"]').fill(otp)
    page.locator('button:has-text("Verify")').click()
    page.wait_for_load_state("load")
    return urlparse(page.url).path != "/verify"


def read_checkout(page) -> CheckoutFacts:
    """Parse line items, delivery, total, Pay label, expected_total, and OTP presence."""
    body_text = page.locator("body").inner_text()
    lines = tuple(
        Line(name=m.group(1).strip(), qty=int(m.group(2)), line_total_inr=int(m.group(3)))
        for m in _LINE_RE.finditer(body_text)
    )
    if not lines:
        raise ValueError("Checkout page missing line items")

    deliv_m = _DELIVERY_RE.search(body_text)
    if not deliv_m:
        raise ValueError("Checkout page missing delivery fee")
    delivery_inr = int(deliv_m.group(1))

    total_loc = page.locator("#order-total")
    if total_loc.count() == 0:
        raise ValueError("Checkout page missing #order-total")
    total_attr = total_loc.first.get_attribute("data-amount")
    if total_attr is None:
        raise ValueError("Checkout page missing #order-total[data-amount]")
    total_inr = int(total_attr)

    pay_loc = page.locator('form[action="/pay"] button')
    if pay_loc.count() == 0:
        raise ValueError("Checkout page missing pay button")
    pay_m = _PAY_LABEL_RE.search(pay_loc.first.inner_text())
    if not pay_m:
        raise ValueError("Pay button missing amount label")
    label_total_inr = int(pay_m.group(1))

    exp_loc = page.locator('input[name="expected_total"]')
    if exp_loc.count() == 0:
        raise ValueError("Checkout page missing expected_total input")
    exp_val = exp_loc.first.get_attribute("value")
    if exp_val is None:
        raise ValueError("Checkout page missing expected_total value")
    expected_total_inr = int(exp_val)

    otp_field = page.locator('input[name="otp"]').count() > 0
    return CheckoutFacts(
        lines=lines,
        delivery_inr=delivery_inr,
        total_inr=total_inr,
        label_total_inr=label_total_inr,
        expected_total_inr=expected_total_inr,
        otp_field=otp_field,
    )


def send_pay_otp(page) -> None:
    """Click the payment Send OTP link and wait for the redirect back to /checkout or /login."""
    page.locator('a[href="/pay/otp"]').click()
    page.wait_for_url(lambda u: urlparse(u).path in ("/checkout", "/login"))
    page.wait_for_load_state("load")


def read_order(page, shop_url: str) -> tuple[str, int]:
    """Read order_id and amount_inr from /payment/<id>."""
    _ = shop_url
    m_path = _ORDER_PATH_RE.match(urlparse(page.url).path)
    if not m_path:
        raise ValueError(f"Not on an order payment page: {page.url}")
    order_id = m_path.group(1)
    h2_loc = page.locator("h2")
    if h2_loc.count() == 0:
        raise ValueError("Order page missing h2")
    m_amt = _SCAN_RE.search(h2_loc.first.inner_text())
    if not m_amt:
        raise ValueError("Order page missing Scan to pay amount")
    return order_id, int(m_amt.group(1))


def payment_seen(page) -> bool:
    """Reload the order page and say whether the shop now marks it paid."""
    try:
        page.reload()
        return page.locator("#order-status").get_attribute("data-status", timeout=5000) == "paid"
    except PlaywrightError:  # the order exists either way, so this must not end the run as a failure
        return False


def qr_png(page) -> bytes:
    """Capture PNG bytes of the #upi-qr element."""
    return page.locator("#upi-qr").screenshot()
