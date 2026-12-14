import pytest

from agent.contract import Budget, ContractError, Item, Line, NeedApproval, TaskBrief
from agent.llm import ToolCall
from agent.planner import (
    revise_order,
    answer_question,
    check_cart,
    classify_reply,
    classify_task,
    read_otp,
    reask_text,
    settle_unclear,
    summary,
    write_brief,
)
from tests.fakes import FakeLLM

BRIEF = TaskBrief(
    user_message="Order 1 L milk",
    task_kind="purchase",
    items=(Item("1 L milk", 1),),
    question=None,
    budget=None,
)
A93 = NeedApproval(93, (Line("Toned Milk 1 L", 1, 68),), 25)


def test_task_kind_needs_both_calls():
    llm = FakeLLM(
        {
            "task_goods": [ToolCall("answer", {"kind": "goods"})],
            "task_money": [ToolCall("answer", {"money_should_move": "no"})],
        }
    )
    assert classify_task(llm, "m") is None

    llm = FakeLLM(
        {
            "task_goods": [ToolCall("answer", {"kind": "goods"})],
            "task_money": [ToolCall("answer", {"money_should_move": "yes"})],
        }
    )
    assert classify_task(llm, "m") == "purchase"

    llm = FakeLLM(
        {
            "task_goods": [ToolCall("answer", {"kind": "information"})],
            "task_money": [ToolCall("answer", {"money_should_move": "no"})],
        }
    )
    assert classify_task(llm, "m") == "lookup"

    llm = FakeLLM({"task_goods": [None], "task_money": [ToolCall("answer", {"money_should_move": "yes"})]})
    assert classify_task(llm, "m") is None


def test_settle_unclear_defaults_to_lookup():
    assert settle_unclear(FakeLLM({"clarify": [ToolCall("answer", {"kind": "purchase"})]}), "m", "buy") == "purchase"
    assert settle_unclear(FakeLLM({"clarify": [ToolCall("answer", {"kind": "unclear"})]}), "m", "hmm") == "lookup"
    assert settle_unclear(FakeLLM({"clarify": [None]}), "m", "hmm") == "lookup"


def test_invalid_reply_output_is_unclear():
    for out in (
        None,
        ToolCall("classify_reply", {"intent": "maybe"}),
    ):
        assert classify_reply(FakeLLM({"reply": [out]}), "r", "s", A93, BRIEF).intent == "unclear"


def test_change_carries_full_list():
    out = ToolCall(
        "classify_reply",
        {"intent": "change", "reason": None, "items": [{"query": "1 L milk", "quantity": 2}], "question": None},
    )
    res = classify_reply(FakeLLM({"reply": [out]}), "r", "s", A93, BRIEF)
    assert res.intent == "change"
    assert res.items == (Item("1 L milk", 2),)


def test_summary_lists_items_delivery_total():
    assert (
        summary(NeedApproval(121, (Line("Eggs, pack of 12", 1, 96),), 25))
        == "Eggs, pack of 12 × 1 ₹96 + delivery ₹25 = ₹121"
    )
    assert (
        summary(NeedApproval(260, (Line("Eggs, pack of 12", 2, 192), Line("Toned Milk 1 L", 1, 68)), 0))
        == "Eggs, pack of 12 × 2 ₹192, Toned Milk 1 L × 1 ₹68 + free delivery = ₹260"
    )


def test_reask_text_second_attempt():
    t1 = reask_text(A93, 1)
    t2 = reask_text(A93, 2)
    assert "Reply yes to pay ₹93, no to cancel, or tell me what to change." not in t1
    assert "Reply yes to pay ₹93, no to cancel, or tell me what to change." in t2


def test_brief_retries_once_then_raises():
    bad = ToolCall("write_brief", {"items": [], "question": None, "budget": None})
    good = ToolCall(
        "write_brief",
        {
            "items": [{"query": "eggs", "quantity": 1}],
            "question": None,
            "budget": {"amount_inr": 150, "inclusive": False},
        },
    )
    brief = write_brief(FakeLLM({"brief": [bad, good]}), "Get eggs under 150", "purchase")
    assert brief.items == (Item("eggs", 1),)
    assert brief.budget == Budget(150, False)

    with pytest.raises(ContractError):
        write_brief(FakeLLM({"brief": [bad, bad]}), "Get eggs", "purchase")

    null_str_budget = ToolCall(
        "write_brief",
        {"items": [{"query": "bread", "quantity": 1}], "question": "price?", "budget": "null"},
    )
    b2 = write_brief(FakeLLM({"brief": [null_str_budget]}), "Price of bread?", "lookup")
    assert b2.budget is None


def test_check_cart_and_answer_question():
    ok, reason = check_cart(
        FakeLLM({"cart_check": [ToolCall("verdict", {"matches": True, "reason": "exact match"})]}),
        A93.lines,
        BRIEF,
    )
    assert ok is True and reason == "exact match"

    ok2, reason2 = check_cart(FakeLLM({"cart_check": [None]}), A93.lines, BRIEF)
    assert ok2 is False and reason2 == "unreadable verdict"

    ans = answer_question(
        FakeLLM({"answer": [ToolCall("say", {"text": "Delivery is ₹25."})]}),
        "Is there a delivery charge?",
        A93,
    )
    assert ans == "Delivery is ₹25."


def _otp(reply, answer):
    return read_otp(FakeLLM({"otp": [ToolCall("answer", {"code": answer})]}), reply)


def test_read_otp_accepts_only_digits_present_in_reply():
    assert _otp("The otp is 338027", "338027") == "338027"
    assert _otp("The otp is 338027", "111111") is None
    assert _otp("The otp is 338027", None) is None
    assert _otp("code 123", "123") is None
    assert _otp("code 123456789", "123456789") is None
    assert read_otp(FakeLLM({"otp": [None]}), "338027") is None


@pytest.mark.parametrize("raw,want", [(" Only 1 L is sold. ", "Only 1 L is sold."), ("null", None), ("", None), (None, None)])
def test_brief_pack_note(raw, want):
    tc = ToolCall("write_brief", {"items": [{"query": "milk", "quantity": 1}], "question": None, "budget": None, "pack_note": raw})
    assert write_brief(FakeLLM({"brief": [tc]}), "milk", "purchase").pack_note == want


def _order(items, note=None):
    return ToolCall("write_order", {"items": items, "pack_note": note})


def test_revise_order_returns_packs_and_note_and_sees_the_old_note():
    seen = []
    llm = FakeLLM({"revise": lambda s, u: seen.append(u) or _order([{"query": "milk", "quantity": 1}], "Only 1 L is sold.")})
    brief = TaskBrief("half a litre of milk", "purchase", (Item("milk", 1),), None, None, "You asked for half a litre.")
    assert revise_order(llm, brief, "add half a litre more") == ((Item("milk", 1),), "Only 1 L is sold.")
    assert "You asked for half a litre." in seen[0] and "add half a litre more" in seen[0]


@pytest.mark.parametrize("answer", [None, _order([]), _order([{"query": "eggs", "quantity": 0}])])
def test_revise_order_gives_nothing_on_bad_output(answer):
    brief = TaskBrief("m", "purchase", (Item("milk", 1),), None, None)
    assert revise_order(FakeLLM({"revise": lambda s, u: answer}), brief, "r") is None


def test_change_with_unusable_items_is_still_a_change():
    tc = ToolCall("classify_reply", {"intent": "change", "reason": None, "items": [{"query": "eggs", "quantity": 24}], "question": None})
    brief = TaskBrief("m", "purchase", (Item("milk", 1),), None, None)
    ri = classify_reply(FakeLLM({"reply": [tc]}), "two dozen eggs too", "s", A93, brief)
    assert (ri.intent, ri.items) == ("change", None)
