"""Demo server: runs the real agent on a background thread and streams events to one page."""

import json
import os
import queue
import threading
from pathlib import Path

import requests
from flask import Flask, Response, jsonify, request, send_from_directory

from demo import hooks
from demo.bus import Bus
from demo.scenarios import CUSTOM_SWITCHES, SCENARIOS
from demo.web_chat import WebChat


class _Http:
    def post(self, url, json=None):
        requests.post(url, json=json, timeout=10).raise_for_status()

    def get(self, url):
        return requests.get(url, timeout=10).json()


def _real_runner(message, chat, shop_url):
    from agent.llm import from_env
    from agent.run_loop import run_task

    run_task(message, chat, shop_url, from_env(), headless=True)


def _fake_runner(message, chat, shop_url):
    """DEMO_FAKE_RUN=1: exercises the page without the model or a browser."""
    log = lambda **e: chat.bus.publish("log", event=e)
    log(kind="state", from_state="Planning", to_state="Shopping")
    chat.bus.publish("model", role="brief", tool="write_brief", args={"items": message}, secs=0.8)
    code = chat.ask("Fake: what is the code?")
    log(kind="state", from_state="Shopping", to_state="AwaitingApproval")
    chat.request_approval(93, "Milk 1 L ₹68 + delivery ₹25")
    chat.bus.publish("gate", check="matches", result=True, total=93, approved=93)
    chat.bus.publish("gate", check="within_budget", result=True, total=93, budget=None)
    log(kind="state", from_state="AwaitingApproval", to_state="Paid")
    log(kind="outcome", outcome="paid", reason_code=None, otps=1, approvals=1, steps=4)
    chat.say(f"Done (fake run, code {code}).")


def create_app(shop_url="http://127.0.0.1:5050", runner=None, http=None) -> Flask:
    app = Flask(__name__)
    runner = runner or (_fake_runner if os.environ.get("DEMO_FAKE_RUN") else _real_runner)
    http = http or _Http()
    bus = Bus()
    chat = WebChat(bus, shop_url)
    lock = threading.Lock()
    run = {"thread": None}

    def active():
        t = run["thread"]
        return t is not None and t.is_alive()

    def work(message):
        bus.publish("chat", role="user", text=message, waiting=None)
        error = None
        try:
            runner(message, chat, shop_url)
        except Exception as exc:
            error = str(exc)
        bus.publish("run_finished", error=error)

    app.bus = bus
    app.run_active = active

    @app.get("/")
    def index():
        return send_from_directory(Path(__file__).parent / "static", "index.html")

    @app.get("/scenarios")
    def scenarios():
        return jsonify(SCENARIOS)

    @app.get("/events")
    def events():
        q = bus.subscribe()

        def stream():
            try:
                yield ": connected\n\n"  # lets the client (and tests) see the stream is open
                while True:
                    try:
                        yield f"data: {json.dumps(q.get(timeout=15))}\n\n"
                    except queue.Empty:
                        yield ": ping\n\n"
            finally:
                bus.unsubscribe(q)

        return Response(stream(), mimetype="text/event-stream")

    @app.post("/start")
    def start():
        body = request.get_json()
        scenario = SCENARIOS[body["scenario"]]
        message = body.get("message") or scenario["message"]
        if scenario.get("custom"):
            asked = body.get("switches") or {}
            if not message.strip() or set(asked) - set(CUSTOM_SWITCHES):
                return jsonify(error="custom needs a message and known switches"), 400
            switches = [k for k in CUSTOM_SWITCHES if asked.get(k)]
        else:
            switches = [scenario["switch"]] if scenario["switch"] else []
        with lock:
            if active():
                return jsonify(error="a run is active"), 409
            http.post(f"{shop_url}/mock/reset")
            if switches:
                http.post(f"{shop_url}/mock/chaos", json={k: True for k in switches})
            chat.reopen()
            hooks.new_run()
            bus.publish("run_started", scenario=body["scenario"], message=message, switches=switches)
            run["thread"] = threading.Thread(target=work, args=(message,), daemon=True)
            run["thread"].start()
        return jsonify(ok=True)

    @app.post("/reply")
    def reply():
        chat.reply(request.get_json()["text"])
        return jsonify(ok=True)

    @app.post("/paid")
    def paid():
        chat.paid()
        return jsonify(ok=True)

    @app.post("/reset")
    def reset():
        with lock:
            chat.cancel()
            if run["thread"]:
                run["thread"].join(10)
            http.post(f"{shop_url}/mock/reset")
            bus.publish("reset")
        return jsonify(ok=True)

    @app.get("/phone")
    def phone():
        sms = http.get(f"{shop_url}/mock/sms?phone={chat.profile['phone']}")
        return jsonify({"code": sms[-1]["code"], "at": sms[-1]["sent_at"]} if sms else {})

    return app


if __name__ == "__main__":
    app = create_app()
    hooks.install(app.bus)
    app.run(host="127.0.0.1", port=5070, threaded=True)
