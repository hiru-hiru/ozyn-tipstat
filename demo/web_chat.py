"""A `chat`-compatible object whose user is the demo page."""

import base64
import queue
import threading
from collections.abc import Callable

from chat import DEMO_PROFILE
from demo.bus import Bus
from shop.mock_client import scan_latest_order

_CANCEL = object()


class WebChat:
    def __init__(
        self,
        bus: Bus,
        shop_url: str,
        profile: dict = DEMO_PROFILE,
        reply_timeout_s: float = 120,
        scan: Callable[[str], None] = scan_latest_order,
    ) -> None:
        self.bus = bus
        self.shop_url = shop_url
        self.profile = profile
        self.timeout = reply_timeout_s
        self._scan = scan
        self._replies: queue.Queue = queue.Queue()
        self._paid = threading.Event()
        self._cancelled = False
        self._waiting = False

    def _say(self, role: str, text: str, waiting=None) -> None:
        self._waiting = self._waiting or bool(waiting)
        self.bus.publish("chat", role=role, text=text, waiting=waiting)

    def _wait(self):
        try:
            if self._cancelled:
                return None
            r = self._replies.get(timeout=self.timeout)
            return None if r is _CANCEL else r
        except queue.Empty:
            return None
        finally:
            self._waiting = False

    def say(self, text: str) -> None:
        self._say("agent", text)

    def ask(self, question: str):
        self._say("agent", question, "reply")
        return self._wait()

    def request_otp(self, phone: str):
        self._say("agent", f"I've sent a code to {phone}. What is it?", "otp")
        return self._wait()

    def request_approval(self, amount_inr: int, summary: str):
        self.bus.publish("approval", amount=amount_inr, summary=summary)
        self._say("agent", f"{summary}\nTotal: ₹{amount_inr}. Shall I pay?", "approval")
        return self._wait()

    def send_payment_qr(self, png_bytes: bytes, amount_inr: int) -> None:
        self.bus.publish("qr", amount=amount_inr, png_b64=base64.b64encode(png_bytes).decode())
        if not self._cancelled and self._paid.wait(self.timeout) and not self._cancelled:
            self._scan(self.shop_url)

    def reply(self, text: str) -> None:
        if not self._waiting:  # a reply nobody asked for must not answer the next question
            return
        self._say("user", text)
        self._replies.put(text)

    def paid(self) -> None:
        self._paid.set()

    def cancel(self) -> None:
        self._cancelled = True
        self._replies.put(_CANCEL)
        self._paid.set()

    def reopen(self) -> None:
        self._cancelled = False
        self._replies = queue.Queue()
        self._paid.clear()
        self._waiting = False
