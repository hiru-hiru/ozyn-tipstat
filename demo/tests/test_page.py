"""The demo page in a real browser, against fakes (free port, no shop, no model)."""

import logging
import threading

import pytest
from playwright.sync_api import expect, sync_playwright
from werkzeug.serving import make_server

from demo.server import create_app
from demo.tests.test_server import FakeHttp

C_MESSAGE = "Please order a dozen eggs from FreshCart"


class PhoneHttp(FakeHttp):
    """A phone that starts empty; a shop reset empties it again, as the real one does."""

    def __init__(self):
        super().__init__()
        self.sms = []

    def post(self, url, json=None):
        super().post(url, json)
        if url.endswith("/mock/reset"):
            self.sms = []

    def get(self, url):
        return self.sms


@pytest.fixture
def demo_page():
    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    got, gate, http = [], threading.Event(), PhoneHttp()

    def runner(message, chat, shop_url):
        got.append(message)
        for i in range(8):
            chat.say(f"agent line {i}")
        gate.wait(10)

    app = create_app("http://shop", runner=runner, http=http)
    server = make_server("127.0.0.1", 0, app, threaded=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page(
            viewport={"width": 1440, "height": 900},  # the README size
            permissions=["clipboard-read", "clipboard-write"],
        )
        with page.expect_response("**/scenarios"):
            page.goto(f"http://127.0.0.1:{server.server_port}/")
        yield page, got, gate, http
        gate.set()
        browser.close()
    server.shutdown()


def test_scenario_message_is_suggested_then_started_by_send(demo_page):
    page, got, gate, http = demo_page
    expect(page.locator("#msg, #start")).to_have_count(0)
    expect(page.locator("#reset")).to_be_visible()
    suggest = page.locator("#suggest")
    expect(suggest).to_be_hidden()

    page.click('.sbtn[data-k="E"]')
    expect(suggest).to_be_hidden()  # Custom has no message of its own
    page.click('.sbtn[data-k="A"]')
    expect(suggest).to_have_text("Order 1 L milk")
    page.click('.sbtn[data-k="C"]')
    expect(suggest).to_have_text(C_MESSAGE)

    suggest.press("Enter")  # keyboard: fills the box, does not send
    expect(page.locator("#reply")).to_have_value(C_MESSAGE)
    expect(page.locator("#reply")).to_be_focused()
    expect(suggest).to_be_hidden()  # used once, gone
    assert got == [] and http.calls.count(("http://shop/mock/reset", None)) == 0

    page.click("#send")
    expect(page.locator("#tlist")).to_contain_text("scenario C · shop switches otp_at_payment")
    expect(suggest).to_be_hidden()
    assert got == [C_MESSAGE]
    assert ("http://shop/mock/chaos", {"otp_at_payment": True}) in http.calls

    gate.set()
    expect(page.locator("#tlist")).to_contain_text("run finished")
    expect(suggest).to_be_hidden()  # stays gone after the run

    page.click('.sbtn[data-k="C"]')  # picking again, even the same one, brings it back
    expect(suggest).to_be_visible()
    suggest.click()
    expect(suggest).to_be_hidden()
    page.click("#reset")
    expect(page.locator("#tlist")).to_be_empty()
    expect(suggest).to_be_visible()


def test_without_a_scenario_the_chat_starts_custom(demo_page):
    page, got, _, _ = demo_page
    page.fill("#reply", "buy apples")
    page.press("#reply", "Enter")
    expect(page.locator("#tlist")).to_contain_text("scenario E")
    assert got == ["buy apples"]


def test_copy_button_copies_the_latest_code(demo_page):
    page, _, _, http = demo_page
    copy, phone = page.locator("#copy"), page.locator("#phone")
    clipboard = lambda: page.evaluate("navigator.clipboard.readText()")
    expect(copy).to_be_hidden()
    page.click('.sbtn[data-k="D"]')  # the longest suggestion: tightest layout

    http.sms = [{"code": "111111", "sent_at": 5.0}]
    expect(copy).to_be_visible()
    copy.press("Enter")
    expect(copy).to_have_text("Copied")
    assert clipboard() == "111111"
    expect(copy).to_have_text("Copy")

    http.sms = [{"code": "222222", "sent_at": 9.0}]
    expect(page.locator("#code")).to_have_text("222222")
    copy.click()
    expect(copy).to_have_text("Copied")
    assert clipboard() == "222222"

    grown = phone.evaluate("""el => { const b = el.querySelector('#copy'), withIt = el.offsetHeight;
        b.hidden = true; const without = el.offsetHeight; b.hidden = false; return withIt - without; }""")
    assert grown == 0  # the button must not take height from the chat
    page.click("#send", trial=True)  # fails if anything covers Send

    page.click("#reset")
    expect(copy).to_be_hidden()


def test_newest_message_stays_visible_when_the_chat_shrinks(demo_page):
    page, _, gate, http = demo_page
    at_bottom = """() => { const c = document.querySelector('#chat');
        return c.scrollHeight > c.clientHeight && c.scrollHeight - c.scrollTop - c.clientHeight <= 1; }"""
    page.click('.sbtn[data-k="A"]')
    page.fill("#reply", "buy apples")  # typed by hand, so the suggestion was never used
    page.click("#send")
    expect(page.locator("#chat")).to_contain_text("agent line 7")
    expect(page.locator("#suggest")).to_be_hidden()

    gate.set()
    expect(page.locator("#suggest")).to_be_visible()
    page.wait_for_function(at_bottom, timeout=3000)

    http.sms = [{"code": "111111", "sent_at": 5.0}]  # the phone card grows too
    expect(page.locator("#copy")).to_be_visible()
    page.wait_for_function(at_bottom, timeout=3000)


def test_reset_sits_beside_custom_and_is_not_a_scenario(demo_page):
    page, _, _, http = demo_page
    reset = page.locator("#reset")
    heading = page.get_by_role("heading", name="Scenarios").bounding_box()
    custom = page.locator('.sbtn[data-k="E"]').bounding_box()
    box = reset.bounding_box()
    assert box["y"] > heading["y"] + heading["height"]
    assert custom["y"] <= box["y"] + box["height"] / 2 <= custom["y"] + custom["height"]
    assert box["x"] > custom["x"] + custom["width"]

    reset.click()
    expect(page.locator(".sbtn.sel")).to_have_count(0)
    expect(page.locator("#suggest")).to_be_hidden()

    page.route("**/scenarios", lambda route: None)  # never answers
    page.reload()
    http.calls.clear()
    with page.expect_response("**/reset"):
        reset.click()
    assert ("http://shop/mock/reset", None) in http.calls
