"""Shared pytest fixtures and test helpers for layer-1 tests (port 5097)."""

from __future__ import annotations

import logging
import threading

import pytest
import requests
from playwright.sync_api import sync_playwright
from werkzeug.serving import make_server

from evals.fake_user import FakeUser
from shop.app import app
from shop.mock_client import latest_otp

PORT = 5097
SHOP = f"http://127.0.0.1:{PORT}"
PHONE = "9000000001"


@pytest.fixture(scope="module")
def shop():
    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    server = make_server("127.0.0.1", PORT, app, threaded=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield SHOP
    server.shutdown()


@pytest.fixture
def page(shop):
    requests.post(f"{shop}/mock/reset").raise_for_status()
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        ctx = browser.new_context(viewport={"width": 1024, "height": 768})
        pg = ctx.new_page()
        yield pg
        ctx.close()
        browser.close()


@pytest.fixture
def chaos(shop):
    def _set(**switches):
        resp = requests.post(f"{shop}/mock/chaos", json=switches)
        resp.raise_for_status()
        return resp.json()

    return _set


def fake_user(shop_url: str, **scenario) -> FakeUser:
    return FakeUser(scenario, shop_url)


def sms(shop_url: str) -> list:
    return requests.get(f"{shop_url}/mock/sms").json()


def orders(shop_url: str) -> list:
    return requests.get(f"{shop_url}/mock/orders").json()


def sign_in(page, shop_url: str, phone: str = PHONE) -> None:
    page.goto(f"{shop_url}/login")
    page.fill('input[name="phone"]', phone)
    page.click('button:has-text("Send OTP")')
    page.fill('input[name="otp"]', latest_otp(phone, shop_url))
    page.click('button:has-text("Verify")')
    page.wait_for_load_state("load")
