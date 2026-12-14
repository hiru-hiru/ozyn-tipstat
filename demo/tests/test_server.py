import json
import threading
import time

import pytest

from demo.server import create_app


class FakeHttp:
    def __init__(self):
        self.calls = []

    def post(self, url, json=None):
        self.calls.append((url, json))

    def get(self, url):
        self.calls.append((url, None))
        return [{"phone": "9000000001", "code": "123456", "sent_at": 5.0}]


@pytest.fixture
def make():
    def _make(runner):
        http = FakeHttp()
        app = create_app("http://shop", runner=runner, http=http)
        return app, app.test_client(), http

    return _make


def _start(client, scenario="A"):
    return client.post("/start", json={"scenario": scenario, "message": "hi"})


def _wait(pred, timeout=3):
    end = time.time() + timeout
    while time.time() < end:
        if pred():
            return True
        time.sleep(0.02)
    return False


def test_start_resets_shop_then_sets_switch(make):
    app, client, http = make(lambda m, c, s: None)
    assert _start(client, "C").status_code == 200
    assert http.calls == [("http://shop/mock/reset", None), ("http://shop/mock/chaos", {"otp_at_payment": True})]
    assert _wait(lambda: not app.run_active())
    http.calls.clear()
    assert _start(client, "A").status_code == 200
    assert http.calls == [("http://shop/mock/reset", None)]


def test_second_start_is_refused(make):
    gate = threading.Event()
    app, client, _ = make(lambda m, c, s: gate.wait(5))
    assert _start(client).status_code == 200
    assert _start(client).status_code == 409
    gate.set()


def test_reply_reaches_waiting_ask(make):
    got = []
    app, client, _ = make(lambda m, c, s: got.append(c.ask("Code?")))
    _start(client)
    time.sleep(0.2)
    client.post("/reply", json={"text": "123456"})
    assert _wait(lambda: got == ["123456"])


def test_reset_stops_blocked_run(make):
    done = threading.Event()

    def runner(m, c, s):
        c.request_approval(93, "Milk")
        done.set()

    app, client, _ = make(runner)
    _start(client)
    time.sleep(0.2)
    assert client.post("/reset").status_code == 200
    assert done.is_set()
    assert _start(client).status_code == 200


def test_phone_returns_newest_code(make):
    _, client, _ = make(lambda m, c, s: None)
    assert client.get("/phone").get_json() == {"code": "123456", "at": 5.0}


def test_events_stream_sends_published_events(make):
    app, client, _ = make(lambda m, c, s: None)
    resp = client.get("/events", buffered=False)
    stream = iter(resp.response)
    assert next(stream) == b": connected\n\n"
    app.bus.publish("ping_test")
    chunk = next(stream)
    resp.close()
    assert json.loads(chunk.decode().split("data: ", 1)[1])["kind"] == "ping_test"


def test_custom_start_posts_only_chosen_switches_and_passes_text_verbatim(make):
    got = []
    app, client, http = make(lambda m, c, s: got.append(m))
    msg = "  buy 2 apples,  please! ₹ "
    resp = client.post("/start", json={"scenario": "E", "message": msg,
                                       "switches": {"price_bump": True, "pay_fail_once": True, "otp_at_payment": False}})
    assert resp.status_code == 200
    assert http.calls == [("http://shop/mock/reset", None),
                          ("http://shop/mock/chaos", {"price_bump": True, "pay_fail_once": True})]
    assert _wait(lambda: got == [msg])


def test_custom_unknown_switch_is_rejected(make):
    _, client, http = make(lambda m, c, s: None)
    resp = client.post("/start", json={"scenario": "E", "message": "hi", "switches": {"drop_db": True}})
    assert resp.status_code == 400
    assert http.calls == []


@pytest.mark.parametrize("message", ["", "   ", None])
def test_custom_needs_a_message(make, message):
    _, client, http = make(lambda m, c, s: None)
    assert client.post("/start", json={"scenario": "E", "message": message}).status_code == 400
    assert http.calls == []
