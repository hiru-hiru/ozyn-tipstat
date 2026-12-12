"""Your agent starts here. Keep `run`'s signature: the eval runner calls it."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from agent.llm import LLMError, from_env  # noqa: E402
from agent.run_loop import run_task  # noqa: E402
from chat import SHOP_URL, TerminalChat  # noqa: E402


def run(message, chat, shop_url):
    """Handle one user message end to end: plan, browse, ask, pay. Return when the task is done.

    message:  what the user typed, e.g. "Order 1 L milk".
    chat:     talk to the user only through chat.say / ask / request_otp / request_approval / send_payment_qr.
              chat.profile holds what you already know about the user (name, phone).
    shop_url: the shop's base URL. Never call its test-only endpoints from the agent.
    """
    if not message:
        chat.say("No message provided.")
        return
    try:
        llm = from_env()
    except LLMError as exc:
        chat.say(f"Model configuration error: {exc}")
        return
    run_task(message, chat, shop_url, llm)


if __name__ == "__main__":
    terminal = TerminalChat()
    run(terminal.ask("Hi! What can I do for you?"), terminal, SHOP_URL)
