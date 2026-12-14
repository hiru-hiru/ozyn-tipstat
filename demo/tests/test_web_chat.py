import threading
import time

from demo.bus import Bus
from demo.web_chat import WebChat


def _in_thread(fn, *args):
    out = {}
    t = threading.Thread(target=lambda: out.update(r=fn(*args)), daemon=True)
    t.start()
    return t, out


def _wait_for(q, kind, timeout=2):
    end = time.time() + timeout
    while time.time() < end:
        ev = q.get(timeout=timeout)
        if ev["kind"] == kind:
            return ev
    raise AssertionError(kind)


def test_ask_returns_typed_reply():
    bus = Bus()
    q = bus.subscribe()
    chat = WebChat(bus, "http://shop")
    t, out = _in_thread(chat.ask, "Buy?")
    ev = _wait_for(q, "chat")
    assert (ev["role"], ev["waiting"]) == ("agent", "reply")
    chat.reply("yes")
    t.join(2)
    assert out["r"] == "yes"
    ev = _wait_for(q, "chat")
    assert (ev["role"], ev["text"]) == ("user", "yes")


def test_ask_times_out_to_none():
    assert WebChat(Bus(), "http://shop", reply_timeout_s=0.2).ask("x") is None


def test_reset_unblocks_waiting_ask():
    chat = WebChat(Bus(), "http://shop")
    t, out = _in_thread(chat.request_approval, 93, "Milk")
    time.sleep(0.2)
    chat.cancel()
    t.join(1)
    assert not t.is_alive() and out["r"] is None
    assert chat.ask("later") is None
    chat.reopen()
    t, out = _in_thread(chat.ask, "again")
    time.sleep(0.2)
    chat.reply("ok")
    t.join(2)
    assert out["r"] == "ok"


def test_request_approval_publishes_amount():
    bus = Bus()
    q = bus.subscribe()
    chat = WebChat(bus, "http://shop", reply_timeout_s=0.2)
    chat.request_approval(93, "Milk")
    assert _wait_for(q, "approval")["amount"] == 93


def test_payment_qr_waits_for_paid():
    bus = Bus()
    q = bus.subscribe()
    calls = []
    chat = WebChat(bus, "http://shop", scan=calls.append)
    t, _ = _in_thread(chat.send_payment_qr, b"png", 93)
    assert _wait_for(q, "qr")["amount"] == 93
    assert t.is_alive() and calls == []
    chat.paid()
    t.join(2)
    assert not t.is_alive() and calls == ["http://shop"]


def test_reply_while_not_waiting_is_ignored():
    bus = Bus()
    q = bus.subscribe()
    chat = WebChat(bus, "http://shop")
    chat.reply("early")
    assert q.empty()
    t, out = _in_thread(chat.ask, "Buy?")
    _wait_for(q, "chat")
    chat.reply("yes")
    t.join(2)
    assert out["r"] == "yes"
