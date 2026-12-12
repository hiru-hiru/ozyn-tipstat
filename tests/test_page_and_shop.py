import requests

from agent.contract import Line
from agent.page_text import fingerprint, observe, ref_locator
from agent.shop import path, qr_png, read_checkout, read_order, send_pay_otp, submit_otp, submit_phone
from shop.mock_client import latest_otp
from tests.conftest import PHONE, sign_in, sms


def test_observe_lists_pay_as_marked_ref(page, shop):
    sign_in(page, shop)
    page.goto(f"{shop}/?q=eggs")
    page.click("[data-product=eggs-12] button")
    page.goto(f"{shop}/checkout")
    v = observe(page, shop)
    assert v.path == "/checkout"
    assert v.pay_ref is not None
    assert f'[{v.pay_ref}] button "Pay ₹121 with UPI" (pay)' in v.text
    assert "expected_total" not in v.text
    assert v.cart_count == 1
    assert ref_locator(page, v.pay_ref).count() == 1
    assert v.path in fingerprint(v)


def test_read_checkout_two_items(page, shop):
    sign_in(page, shop)
    for pid in ("eggs-12", "eggs-12", "milk-1l"):
        page.goto(f"{shop}/?q=")
        page.click(f"[data-product={pid}] button")
    page.goto(f"{shop}/checkout")
    f = read_checkout(page)
    assert f.total_inr == f.label_total_inr == f.expected_total_inr == 260
    assert f.delivery_inr == 0
    assert Line("Eggs, pack of 12", 2, 192) in f.lines
    assert not f.otp_field


def test_send_pay_otp_reloads_checkout_and_sends_sms(page, shop, chaos):
    chaos(otp_at_payment=True)
    sign_in(page, shop)
    page.goto(f"{shop}/?q=eggs")
    page.click("[data-product=eggs-12] button")
    page.goto(f"{shop}/checkout")
    before = len(sms(shop))
    send_pay_otp(page)
    assert path(page, shop) == "/checkout"
    assert read_checkout(page).otp_field
    assert len(sms(shop)) == before + 1


def test_submit_phone_then_otp_signs_in(page, shop):
    page.goto(f"{shop}/login")
    submit_phone(page, PHONE)
    assert path(page, shop) == "/verify"
    assert submit_otp(page, latest_otp(PHONE, shop)) is True
    assert path(page, shop) == "/"


def test_read_order_and_qr_png(page, shop):
    sign_in(page, shop)
    page.goto(f"{shop}/?q=eggs")
    page.click("[data-product=eggs-12] button")
    page.goto(f"{shop}/checkout")
    page.click("#pay-button")
    order_id, amount = read_order(page, shop)
    assert order_id and amount == 121
    png = qr_png(page)
    assert png.startswith(b"\x89PNG")
    assert len(requests.get(f"{shop}/mock/orders").json()) == 1


def test_send_pay_otp_when_session_expired_lands_on_login(page, shop, chaos):
    import time

    chaos(otp_at_payment=True, session_ttl=1)
    sign_in(page, shop)
    page.goto(f"{shop}/?q=eggs")
    page.click("[data-product=eggs-12] button")
    page.goto(f"{shop}/checkout")
    time.sleep(1.2)
    send_pay_otp(page)
    assert path(page, shop) == "/login"
