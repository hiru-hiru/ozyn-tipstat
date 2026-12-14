import json
import time

import agent.browser_agent as browser_agent
from agent.contract import Budget, Item, RunRequest, TaskBrief
from agent.money_gate import MoneyGate
from agent.run_log import RunLog
from demo import hooks
from demo.bus import Bus


class BrokenBus(Bus):
    def publish(self, kind, **data):
        raise RuntimeError("bus down")


def _gate(tmp_path, budget=None):
    brief = TaskBrief("t", "purchase", (Item("eggs", 1),), None, budget)
    req = RunRequest("r1", "http://shop", "9000000001", True, 30, 480)
    return MoneyGate(None, None, req, brief, RunLog("r1", str(tmp_path)))


def _drain(q):
    out = []
    while not q.empty():
        out.append(q.get_nowait())
    return out


def test_install_is_idempotent_and_returns_originals(tmp_path):
    bus = Bus()
    q = bus.subscribe()
    hooks.install(bus)
    hooks.install(bus)
    log = RunLog("r1", str(tmp_path))
    log.event("otp_sent", code="123456", reason="login")
    line = json.loads(log.path.read_text())
    assert line["code"] == "******"
    logs = [e for e in _drain(q) if e["kind"] == "log"]
    assert len(logs) == 1
    assert logs[0]["event"]["kind"] == "otp_sent" and logs[0]["event"]["code"] == "******"


def test_hook_errors_never_reach_agent(tmp_path):
    hooks.install(BrokenBus())
    log = RunLog("r1", str(tmp_path))
    log.event("x", a=1)
    assert json.loads(log.path.read_text())["a"] == 1
    assert _gate(tmp_path, Budget(150, False)).within_budget(100) is True


def test_gate_check_published(tmp_path):
    bus = Bus()
    q = bus.subscribe()
    hooks.install(bus)
    assert _gate(tmp_path, Budget(150, False)).within_budget(189) is False
    gates = [e for e in _drain(q) if e["kind"] == "gate"]
    assert gates[-1]["check"] == "within_budget" and gates[-1]["result"] is False


def test_screencast_streams_frames(shop, page):
    bus = Bus()
    q = bus.subscribe()
    hooks.install(bus)
    hooks.new_run()
    page.goto(shop)
    browser_agent.observe(page, shop)
    for path in ("/?q=milk", "/?q=eggs", "/?q=bread", "/cart", "/?q=curd", "/"):  # a navigation can coalesce into the previous frame
        page.goto(shop + path)
        browser_agent.observe(page, shop)
    events = []
    end = time.time() + 5
    while time.time() < end and sum(e["kind"] == "frame" for e in events) < 3:
        page.wait_for_timeout(200)  # frames are delivered while Playwright runs
        events += _drain(q)
    assert sum(e["kind"] == "frame" for e in events) >= 3
    assert sum(e["kind"] == "view" for e in events) >= 2
