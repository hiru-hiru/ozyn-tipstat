"""Planner model calls and code-built approval summaries."""

from __future__ import annotations

import re
from typing import Literal

from agent.contract import (
    Item,
    ContractError,
    Line,
    NeedApproval,
    ReplyIntent,
    TaskBrief,
    parse_budget,
    parse_items,
)
from agent.llm import LLM, tool

_GOODS_TOOL = [
    tool(
        "answer",
        "Classify whether the user wants to acquire physical goods or only get information.",
        {"kind": {"type": "string", "enum": ["goods", "information", "unsure"]}},
        ["kind"],
    )
]
_MONEY_TOOL = [
    tool(
        "answer",
        "Classify whether money should move / an order should be placed.",
        {"money_should_move": {"type": "string", "enum": ["yes", "no", "unsure"]}},
        ["money_should_move"],
    )
]
_CLARIFY_TOOL = [
    tool(
        "answer",
        "Classify the clarified user intent as purchase, lookup, or unclear.",
        {"kind": {"type": "string", "enum": ["purchase", "lookup", "unclear"]}},
        ["kind"],
    )
]
_BRIEF_TOOL = [
    tool(
        "write_brief",
        "Write the structured task brief for the browser agent.",
        {
            "items": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "query": {"type": "string"},
                        "quantity": {"type": "integer"},
                    },
                    "required": ["query", "quantity"],
                },
            },
            "question": {"type": ["string", "null"]},
            "pack_note": {"type": ["string", "null"]},
            "budget": {
                "type": ["object", "null"],
                "properties": {
                    "amount_inr": {"type": "integer"},
                    "inclusive": {"type": "boolean"},
                },
                "required": ["amount_inr", "inclusive"],
            },
        },
        ["items", "question", "budget"],
    )
]
_REPLY_TOOL = [
    tool(
        "classify_reply",
        "Classify the user's reply to a payment approval prompt.",
        {
            "intent": {
                "type": "string",
                "enum": ["approve", "decline", "change", "question", "moved_on", "unclear"],
            },
            "reason": {"type": ["string", "null"]},
            "items": {
                "type": ["array", "null"],
                "items": {
                    "type": "object",
                    "properties": {
                        "query": {"type": "string"},
                        "quantity": {"type": "integer"},
                    },
                    "required": ["query", "quantity"],
                },
            },
            "question": {"type": ["string", "null"]},
        },
        ["intent", "reason", "items", "question"],
    )
]
_REVISE_TOOL = [
    tool(
        "write_order",
        "Write the full new order in whole shop packs.",
        {
            "items": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {"query": {"type": "string"}, "quantity": {"type": "integer"}},
                    "required": ["query", "quantity"],
                },
            },
            "pack_note": {"type": ["string", "null"]},
        },
        ["items", "pack_note"],
    )
]
_CART_TOOL = [
    tool(
        "verdict",
        "Report whether the checkout cart lines match the brief.",
        {
            "matches": {"type": "boolean"},
            "reason": {"type": "string"},
        },
        ["matches", "reason"],
    )
]
_SAY_TOOL = [
    tool(
        "say",
        "Answer the user's question using the checkout facts.",
        {"text": {"type": "string"}},
        ["text"],
    )
]

_GOODS_SYS = (
    "You classify requests for a grocery assistant. "
    "Is the user asking to acquire/buy physical goods ('goods'), "
    "only asking for information such as price or availability ('information'), "
    "or is it ambiguous ('unsure')? Call answer."
)
_MONEY_SYS = (
    "You assess payment intent for a grocery assistant. "
    "Should money be spent or an order be placed for this request ('yes'), "
    "should no purchase or payment happen ('no'), "
    "or is it ambiguous ('unsure')? Call answer."
)
_CLARIFY_SYS = (
    "Given the original message and the user's clarification, decide if they want to "
    "buy something ('purchase'), only check information ('lookup'), or if it is still unclear ('unclear'). "
    "Call answer."
)
_BRIEF_SYS = (
    "Extract a structured task brief for a grocery shopper on FreshCart. Call write_brief with:\n"
    "- items: non-empty list of {query, quantity} in shop pack/unit counts (not individual count or weight): "
    "eggs are sold in packs of 12 (12 eggs or 1 dozen = quantity 1, 2 dozen = quantity 2), "
    "milk in 1 L packs, bread in 400 g loaves, curd in 500 g tubs. "
    "For a lookup, list the item(s) asked about with quantity 1.\n"
    "- question: for a lookup, the user's question; null for a purchase.\n"
    "- pack_note: null when the amount asked is a whole number of packs, or no amount is given. "
    "Only when it is not (e.g. half a litre of milk, 6 eggs, 250 g of curd): one short sentence to the user saying "
    "what they asked for, what size the shop sells, and how many packs you put in the order.\n"
    "- budget: null if no spending limit is mentioned, else {amount_inr: int, inclusive: bool}. "
    "Use inclusive=false for strict wording ('under', 'below', 'less than'). "
    "Use inclusive=true for inclusive wording ('up to', 'at most', 'no more than', 'max', 'maximum', 'within')."
)
_REPLY_SYS = (
    "Classify the user's reply to a payment approval request by calling classify_reply.\n"
    "Intents:\n"
    "- approve: clear yes ('yes', 'ok', 'sure', 'go ahead', 'place it', 'buy it', 'fine').\n"
    "- decline: clear no/cancel ('no', 'cancel', 'never mind'). If they say they only wanted the price/info, "
    "set reason='wanted_info_only'.\n"
    "- change: user wants to change items or quantities, by any amount, even a part pack "
    "('half a litre more'). Put the FULL updated item list in items (keeping unchanged items from the brief).\n"
    "- question: user asks a question about delivery, items, or total; put it in question.\n"
    "- moved_on: user changed the subject or gave up ('forget it', 'nothing to add', off-topic).\n"
    "- unclear: hesitant ('hmm') or asks for an unsupported payment method (e.g. 'use my other card')."
)
_REVISE_SYS = (
    "The user is changing a FreshCart order. Call write_order with the FULL new order.\n"
    "Quantities are whole shop packs, never litres, grams or single eggs: eggs come in packs of 12, "
    "milk in 1 L packs, bread in 400 g loaves, curd in 500 g tubs.\n"
    "- items: every item still wanted as {query, quantity}. Keep unchanged items. query is the product name "
    "only, without a size. quantity is the smallest number of packs that covers the amount wanted "
    "(a dozen eggs = 1, two dozen = 2, 30 eggs = 3, 1.5 L of milk = 2).\n"
    "- When the user adds to an amount, add to what they really asked for (see the earlier note), then round up.\n"
    "- pack_note: null if every amount the user wants is a whole number of packs. Otherwise one short sentence "
    "to the user saying what they asked for, what size the shop sells, and how many packs are in the order."
)
_CART_SYS = (
    "Check whether the checkout cart lines match the requested items and quantities in the brief. "
    "Brief quantities are already in shop pack counts (e.g. eggs = pack of 12, milk = 1 L, bread = 400 g, curd = 500 g). "
    "Call verdict(matches, reason)."
)
_ANSWER_SYS = (
    "Answer the user's question concisely using ONLY the checkout facts provided. "
    "Include exact rupee amounts. Call say(text)."
)

_OTP_TOOL = [
    tool(
        "answer",
        "Report the one-time code found in the user's reply.",
        {"code": {"type": ["string", "null"]}},
        ["code"],
    )
]
_OTP_SYS = (
    "The user was asked for the one-time code the shop just sent by SMS. "
    "Return the code exactly as written in their reply, digits only. "
    "Return null if the reply contains no code or is not giving one. Call answer(code)."
)

_VALID_INTENTS = frozenset({"approve", "decline", "change", "question", "moved_on", "unclear"})


def classify_task(llm: LLM, message: str) -> Literal["purchase", "lookup"] | None:
    """Run two differently framed calls to classify purchase vs lookup."""
    g = llm.call("task_goods", _GOODS_SYS, message, _GOODS_TOOL)
    m = llm.call("task_money", _MONEY_SYS, message, _MONEY_TOOL)
    kind = g.args.get("kind") if g and g.name == "answer" else None
    money = m.args.get("money_should_move") if m and m.name == "answer" else None
    if kind == "goods" and money == "yes":
        return "purchase"
    if kind == "information" and money == "no":
        return "lookup"
    return None


def settle_unclear(llm: LLM, message: str, reply: str) -> Literal["purchase", "lookup"]:
    """Resolve an unclear task_kind from a single user clarification reply."""
    prompt = f"Original message: {message}\nUser reply: {reply}"
    tc = llm.call("clarify", _CLARIFY_SYS, prompt, _CLARIFY_TOOL)
    if tc and tc.name == "answer" and tc.args.get("kind") == "purchase":
        return "purchase"
    return "lookup"


def read_otp(llm: LLM, reply: str) -> str | None:
    """Read the OTP out of a free-text reply; code checks the digits really are in the reply."""
    tc = llm.call("otp", _OTP_SYS, reply, _OTP_TOOL)
    code = tc.args.get("code") if tc and tc.name == "answer" else None
    if isinstance(code, str) and re.fullmatch(r"\d{4,8}", code) and code in re.findall(r"\d+", reply):
        return code
    return None


def _pack_note(raw: object) -> str | None:
    note = str(raw or "").strip()
    return None if note.lower() in ("", "null", "none") else note


def revise_order(llm: LLM, brief: TaskBrief, reply: str) -> tuple[tuple[Item, ...], str | None] | None:
    """Turn a change to the order into whole shop packs; None if the model gives no usable order."""
    current = ", ".join(f"{it.quantity} x {it.query}" for it in brief.items)
    prompt = (
        f"Current order, in packs: {current}\n"
        f"First message: {brief.user_message}\n"
        f"Earlier note to the user: {brief.pack_note or 'none'}\n"
        f"The user's change: {reply}"
    )
    tc = llm.call("revise", _REVISE_SYS, prompt, _REVISE_TOOL)
    if not tc or tc.name != "write_order":
        return None
    try:
        items = parse_items(tc.args.get("items"))
    except ContractError:
        return None
    return items, _pack_note(tc.args.get("pack_note"))


def write_brief(llm: LLM, message: str, task_kind: Literal["purchase", "lookup"]) -> TaskBrief:
    """Turn the user message into a validated TaskBrief (1 retry on ContractError)."""
    prompt = f"Task kind: {task_kind}\nUser message: {message}"
    last_err: ContractError | None = None
    for _ in range(2):
        tc = llm.call("brief", _BRIEF_SYS, prompt, _BRIEF_TOOL)
        if not tc or tc.name != "write_brief":
            last_err = ContractError("missing write_brief tool call")
            continue
        raw_budget = tc.args.get("budget")
        if raw_budget in ("null", "None", ""):
            raw_budget = None
        try:
            items = parse_items(tc.args.get("items"))
            budget = parse_budget(raw_budget)
        except ContractError as exc:
            last_err = exc
            continue
        raw_q = tc.args.get("question")
        question = raw_q.strip() if isinstance(raw_q, str) and raw_q.strip() else None
        return TaskBrief(
            user_message=message,
            task_kind=task_kind,
            items=items,
            question=question,
            budget=budget,
            pack_note=_pack_note(tc.args.get("pack_note")),
        )
    assert last_err is not None
    raise last_err


def classify_reply(
    llm: LLM,
    reply: str,
    summary_text: str,
    approval: NeedApproval,
    brief: TaskBrief,
) -> ReplyIntent:
    """Classify the user's reply to an approval prompt."""
    brief_items = ", ".join(f"{it.quantity}x {it.query}" for it in brief.items)
    lines_txt = ", ".join(f"{ln.name} x{ln.qty} (₹{ln.line_total_inr})" for ln in approval.lines)
    prompt = (
        f"Approval summary: {summary_text}\n"
        f"Current cart lines: {lines_txt}; delivery: ₹{approval.delivery_inr}; total: ₹{approval.total_inr}\n"
        f"Original requested items: {brief_items}\n"
        f"User reply: {reply}"
    )
    tc = llm.call("reply", _REPLY_SYS, prompt, _REPLY_TOOL)
    if not tc or tc.name != "classify_reply":
        return ReplyIntent("unclear", None, None, None)

    intent = tc.args.get("intent")
    if intent not in _VALID_INTENTS:
        return ReplyIntent("unclear", None, None, None)

    raw_reason = tc.args.get("reason")
    reason = raw_reason.strip() if isinstance(raw_reason, str) and raw_reason.strip() else None
    raw_q = tc.args.get("question")
    question = raw_q.strip() if isinstance(raw_q, str) and raw_q.strip() else None

    if intent == "change":
        try:
            items = parse_items(tc.args.get("items"))
        except ContractError:
            items = None  # e.g. "24 eggs" as 24 packs; revise_order reads the reply itself
        return ReplyIntent("change", reason, items, question)

    return ReplyIntent(intent, reason, None, question)


def check_cart(llm: LLM, lines: tuple[Line, ...], brief: TaskBrief) -> tuple[bool, str]:
    """Verify via model that checkout lines match brief.items."""
    want = ", ".join(f"{it.quantity}x {it.query}" for it in brief.items)
    got = ", ".join(f"{ln.qty}x {ln.name} (₹{ln.line_total_inr})" for ln in lines)
    prompt = f"Requested items: {want}\nCheckout cart lines: {got}"
    tc = llm.call("cart_check", _CART_SYS, prompt, _CART_TOOL)
    if not tc or tc.name != "verdict":
        return False, "unreadable verdict"
    matches = tc.args.get("matches")
    reason = tc.args.get("reason")
    if not isinstance(matches, bool) or not isinstance(reason, str):
        return False, "unreadable verdict"
    return matches, reason


def answer_question(llm: LLM, question: str, approval: NeedApproval) -> str:
    """Answer a user's question from NeedApproval facts only."""
    facts = summary(approval)
    prompt = (
        f"Checkout facts: {facts} (delivery ₹{approval.delivery_inr}, total ₹{approval.total_inr})\n"
        f"User question: {question}"
    )
    tc = llm.call("answer", _ANSWER_SYS, prompt, _SAY_TOOL)
    if tc and tc.name == "say":
        text = tc.args.get("text")
        if isinstance(text, str) and text.strip():
            return text.strip()
    return facts


def summary(approval: NeedApproval) -> str:
    """Build exact approval summary string from NeedApproval facts."""
    parts = [f"{ln.name} × {ln.qty} ₹{ln.line_total_inr}" for ln in approval.lines]
    deliv = "free delivery" if approval.delivery_inr == 0 else f"delivery ₹{approval.delivery_inr}"
    return f"{', '.join(parts)} + {deliv} = ₹{approval.total_inr}"


def reask_text(approval: NeedApproval, attempt: int) -> str:
    """Format re-ask prompt; attempt >= 2 adds explicit reply options."""
    base = summary(approval)
    if attempt >= 2:
        return f"{base}\nReply yes to pay ₹{approval.total_inr}, no to cancel, or tell me what to change."
    return f"{base}\nShall I place this order?"
