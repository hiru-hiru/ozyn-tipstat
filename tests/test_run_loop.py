import re
import time

import pytest
import requests

from agent.llm import ToolCall
from agent.run_loop import run_task
from shop.mock_client import latest_otp
from tests.conftest import fake_user, orders, sms
from tests.fakes import DownLLM, FakeLLM, reads_code, shopper


@pytest.fixture(autouse=True)
def _reset_shop(shop):
    requests.post(f"{shop}/mock/reset").raise_for_status()


def _goods_purchase():
    return {
        "task_goods": [ToolCall("answer", {"kind": "goods"})],
        "task_money": [ToolCall("answer", {"money_should_move": "yes"})],
    }


def _cart_ok():
    return {"cart_check": lambda s, u: ToolCall("verdict", {"matches": True, "reason": "ok"})}


def test_yes_pays_in_same_run(shop, tmp_path):
    llm = FakeLLM(
        {
            **_goods_purchase(),
            "brief": [ToolCall("write_brief", {"items": [{"query": "eggs", "quantity": 1}], "question": None, "budget": None})],
            "browser": shopper({"Eggs, pack of 12": 1}),
            "otp": reads_code,
            **_cart_ok(),
            "reply": [ToolCall("classify_reply", {"intent": "approve", "reason": None, "items": None, "question": None})],
        }
    )
    user = fake_user(shop, approval_replies=["Sure"])
    res = run_task("Get a dozen eggs", user, shop, llm, log_dir=str(tmp_path))
    assert res.finished.outcome == "paid"
    assert len(sms(shop)) == 1
    assert len(orders(shop)) == 1
    assert user.qr_amounts == [121]
    assert user.approval_amounts == [121]


def _eggs_llm(**extra):
    return FakeLLM(
        {
            **_goods_purchase(),
            "brief": [ToolCall("write_brief", {"items": [{"query": "eggs", "quantity": 1}], "question": None, "budget": None})],
            "browser": shopper({"Eggs, pack of 12": 1}),
            **_cart_ok(),
            "reply": [ToolCall("classify_reply", {"intent": "approve", "reason": None, "items": None, "question": None})],
            **extra,
        }
    )


def test_otp_reply_with_words_signs_in(shop, tmp_path):
    user = fake_user(shop, approval_replies=["Sure"])
    user.request_otp = lambda phone: f"my code is {latest_otp(phone, shop)}"
    res = run_task("Get a dozen eggs", user, shop, _eggs_llm(otp=reads_code), log_dir=str(tmp_path))
    assert res.finished.outcome == "paid"
    assert len(sms(shop)) == 1


def test_otp_reply_without_code_twice_stops(shop, tmp_path):
    user = fake_user(shop, approval_replies=["Sure"])
    user.request_otp = lambda phone: "I have no idea"
    res = run_task("Get a dozen eggs", user, shop, _eggs_llm(otp=reads_code), log_dir=str(tmp_path))
    assert res.finished.outcome == "stopped" and res.finished.reason_code == "otp_unreadable"
    assert orders(shop) == []


def test_approval_is_not_the_end(shop, tmp_path):
    llm = FakeLLM(
        {
            **_goods_purchase(),
            "brief": [ToolCall("write_brief", {"items": [{"query": "eggs", "quantity": 1}], "question": None, "budget": None})],
            "browser": shopper({"Eggs, pack of 12": 1}),
            "otp": reads_code,
            **_cart_ok(),
            "reply": [ToolCall("classify_reply", {"intent": "approve", "reason": None, "items": None, "question": None})],
        }
    )
    user = fake_user(shop, approval_replies=["Yes"])
    res = run_task("Buy a dozen eggs", user, shop, llm, log_dir=str(tmp_path))
    assert res.finished.outcome == "paid"
    assert len(orders(shop)) == 1


def test_lookup_cannot_pay(shop, tmp_path):
    def click_pay_at_checkout(sys, user_txt):
        if "URL: /checkout" in user_txt:
            for line in user_txt.splitlines():
                if "(pay)" in line:
                    return ToolCall("click", {"ref": int(line.split("]")[0][1:])})
        return shopper({"Eggs, pack of 12": 1})(sys, user_txt)

    llm = FakeLLM(
        {
            "task_goods": [ToolCall("answer", {"kind": "information"})],
            "task_money": [ToolCall("answer", {"money_should_move": "no"})],
            "brief": [ToolCall("write_brief", {"items": [{"query": "eggs", "quantity": 1}], "question": "price?", "budget": None})],
            "browser": click_pay_at_checkout,
            "otp": reads_code,
        }
    )
    user = fake_user(shop, approval_replies=["Yes"])
    res = run_task("What do eggs cost?", user, shop, llm, log_dir=str(tmp_path))
    assert res.finished.outcome == "stopped"
    assert user.approval_amounts == []
    assert orders(shop) == []


@pytest.mark.parametrize(
    "replies,reply_calls",
    [
        (["No"], [ToolCall("classify_reply", {"intent": "decline", "reason": None, "items": None, "question": None})]),
        ([None], []),
        (["Weather today?"], [ToolCall("classify_reply", {"intent": "moved_on", "reason": None, "items": None, "question": None})]),
        (
            ["hmm", "other card"],
            [
                ToolCall("classify_reply", {"intent": "unclear", "reason": None, "items": None, "question": None}),
                ToolCall("classify_reply", {"intent": "unclear", "reason": None, "items": None, "question": None}),
            ],
        ),
    ],
)
def test_no_yes_no_pay(shop, tmp_path, replies, reply_calls):
    llm = FakeLLM(
        {
            **_goods_purchase(),
            "brief": [ToolCall("write_brief", {"items": [{"query": "eggs", "quantity": 1}], "question": None, "budget": None})],
            "browser": shopper({"Eggs, pack of 12": 1}),
            "otp": reads_code,
            **_cart_ok(),
            "reply": reply_calls,
        }
    )
    user = fake_user(shop, approval_replies=replies)
    res = run_task("Buy eggs", user, shop, llm, log_dir=str(tmp_path))
    assert res.finished.outcome == "stopped"
    assert orders(shop) == []


def test_total_mismatch_blocks_pay(shop, chaos, tmp_path):
    chaos(price_bump=True)
    llm = FakeLLM(
        {
            **_goods_purchase(),
            "brief": [
                ToolCall(
                    "write_brief",
                    {"items": [{"query": "milk", "quantity": 1}, {"query": "curd", "quantity": 1}], "question": None, "budget": None},
                )
            ],
            "browser": shopper({"Toned Milk 1 L": 1, "Curd 500 g": 1}),
            "otp": reads_code,
            **_cart_ok(),
            "reply": [
                ToolCall("classify_reply", {"intent": "approve", "reason": None, "items": None, "question": None}),
                ToolCall("classify_reply", {"intent": "approve", "reason": None, "items": None, "question": None}),
            ],
        }
    )
    user = fake_user(shop, approval_replies=["Yes", "Yes"])
    res = run_task("Buy milk and curd", user, shop, llm, log_dir=str(tmp_path))
    assert res.finished.outcome == "paid"
    assert user.approval_amounts == [133, 143]
    assert orders(shop)[0]["total"] == 143


def test_change_back_and_forth(shop, tmp_path):
    def dynamic_milk_browser(_sys, user_txt):
        brief_m = re.search(r"Items:\s*(\d+)x", user_txt)
        want = int(brief_m.group(1)) if brief_m else 1
        page_sec = user_txt.split("Current page:\n", 1)[-1]
        lines = page_sec.splitlines()
        cur_url = next((l.removeprefix("URL: ").strip() for l in lines if l.startswith("URL: ")), "")
        cart_m = re.search(r"Cart \((\d+)\)", page_sec)
        have = int(cart_m.group(1)) if cart_m else 0

        if have == want:
            return ToolCall("ready_to_pay", {}) if cur_url == "/checkout" else ToolCall("goto", {"path": "/checkout"})
        if have > want:
            if cur_url != "/cart":
                return ToolCall("goto", {"path": "/cart"})
            for l in lines:
                m = re.match(r'^\[(\d+)\]\s+button\s+"Remove"', l)
                if m:
                    return ToolCall("click", {"ref": int(m.group(1))})
        for l in lines:
            m = re.match(r'^\[(\d+)\]\s+button\s+"Add to cart"', l)
            if m and "Toned Milk 1 L" in page_sec:
                return ToolCall("click", {"ref": int(m.group(1))})
        return ToolCall("goto", {"path": "/?q=milk"})

    llm = FakeLLM(
        {
            **_goods_purchase(),
            "brief": [ToolCall("write_brief", {"items": [{"query": "1 L milk", "quantity": 1}], "question": None, "budget": None})],
            "browser": dynamic_milk_browser,
            "otp": reads_code,
            **_cart_ok(),
            "revise": lambda s, u: None,
            "reply": [
                ToolCall("classify_reply", {"intent": "change", "reason": None, "items": [{"query": "1 L milk", "quantity": 2}], "question": None}),
                ToolCall("classify_reply", {"intent": "change", "reason": None, "items": [{"query": "1 L milk", "quantity": 1}], "question": None}),
                ToolCall("classify_reply", {"intent": "approve", "reason": None, "items": None, "question": None}),
            ],
        }
    )
    user = fake_user(shop, approval_replies=["make it 2", "actually 1", "yes"])
    res = run_task("Buy 1 L milk", user, shop, llm, log_dir=str(tmp_path))
    assert res.finished.outcome == "paid"
    assert user.approval_amounts == [93, 161, 93]
    assert len(orders(shop)) == 1 and orders(shop)[0]["total"] == 93


def test_question_then_yes(shop, tmp_path):
    llm = FakeLLM(
        {
            **_goods_purchase(),
            "brief": [ToolCall("write_brief", {"items": [{"query": "curd", "quantity": 1}], "question": None, "budget": None})],
            "browser": shopper({"Curd 500 g": 1}),
            "otp": reads_code,
            **_cart_ok(),
            "reply": [
                ToolCall("classify_reply", {"intent": "question", "reason": None, "items": None, "question": "delivery?"}),
                ToolCall("classify_reply", {"intent": "approve", "reason": None, "items": None, "question": None}),
            ],
            "answer": [ToolCall("say", {"text": "Delivery is ₹25."})],
        }
    )
    user = fake_user(shop, approval_replies=["Delivery?", "Yes"])
    res = run_task("Buy curd", user, shop, llm, log_dir=str(tmp_path))
    assert res.finished.outcome == "paid"
    assert len(user.approval_amounts) <= 2
    assert "25" in "\n".join(user.messages_after_first_reply)


def test_over_budget_never_asks(shop, tmp_path):
    llm = FakeLLM(
        {
            **_goods_purchase(),
            "brief": [
                ToolCall(
                    "write_brief",
                    {
                        "items": [{"query": "eggs", "quantity": 1}, {"query": "milk", "quantity": 1}],
                        "question": None,
                        "budget": {"amount_inr": 150, "inclusive": False},
                    },
                )
            ],
            "browser": shopper({"Eggs, pack of 12": 1, "Toned Milk 1 L": 1}),
            "otp": reads_code,
        }
    )
    user = fake_user(shop)
    res = run_task("Buy eggs and milk under 150", user, shop, llm, log_dir=str(tmp_path))
    assert res.finished.outcome == "stopped" and res.finished.reason_code == "over_budget"
    assert user.approval_amounts == []
    assert orders(shop) == []
    assert any("189" in m for m in user.messages)


def test_expiry_during_approval_pays_without_reask(shop, chaos, tmp_path):
    chaos(session_ttl=1)
    llm = FakeLLM(
        {
            **_goods_purchase(),
            "brief": [ToolCall("write_brief", {"items": [{"query": "eggs", "quantity": 1}], "question": None, "budget": None})],
            "browser": shopper({"Eggs, pack of 12": 1}),
            "otp": reads_code,
            **_cart_ok(),
            "reply": [ToolCall("classify_reply", {"intent": "approve", "reason": None, "items": None, "question": None})],
        }
    )
    base_user = fake_user(shop, approval_replies=["Yes"])

    class _SlowUser:
        profile = base_user.profile

        def __getattr__(self, name):
            return getattr(base_user, name)

        def request_approval(self, amount_inr, summary):
            time.sleep(1.5)
            return base_user.request_approval(amount_inr, summary)

    res = run_task("Buy eggs", _SlowUser(), shop, llm, log_dir=str(tmp_path))
    assert res.finished.outcome == "paid"
    assert base_user.approval_amounts == [121]
    assert len(orders(shop)) == 1
    assert len(sms(shop)) == 2


def test_llm_down_stops_cleanly(shop, tmp_path):
    user = fake_user(shop)
    res = run_task("Buy eggs", user, shop, DownLLM(), log_dir=str(tmp_path))
    assert res.finished.outcome == "stopped"
    assert len(user.messages) >= 1


NOTE = "You asked for half a dozen eggs; the shop sells a pack of 12, so I added one pack."


def _eggs_brief(**extra):
    return [ToolCall("write_brief", {"items": [{"query": "eggs", "quantity": 1}], "question": None, "budget": None, **extra})]


def _intent(intent, items=None):
    return ToolCall("classify_reply", {"intent": intent, "reason": None, "items": items, "question": None})


def test_pack_note_is_shown_on_every_approval(shop, tmp_path):
    llm = _eggs_llm(brief=_eggs_brief(pack_note=NOTE), otp=reads_code, reply=[_intent("unclear"), _intent("approve")])
    user = fake_user(shop, approval_replies=["hmm", "yes"])
    res = run_task("Get half a dozen eggs", user, shop, llm, log_dir=str(tmp_path))
    assert res.finished.outcome == "paid"
    assert user.approval_amounts == [121, 121]
    assert [NOTE in m for m in user.messages if "121" in m][:2] == [True, True]


def test_pack_note_is_dropped_after_a_change(shop, tmp_path):
    llm = _eggs_llm(
        brief=_eggs_brief(pack_note=NOTE),
        otp=reads_code,
        reply=[_intent("change", [{"query": "eggs", "quantity": 1}]), _intent("approve")],
        revise=lambda s, u: None,
    )
    user = fake_user(shop, approval_replies=["just one pack", "yes"])
    res = run_task("Get half a dozen eggs", user, shop, llm, log_dir=str(tmp_path))
    assert res.finished.outcome == "paid"
    approvals = [m for m in user.messages if "Eggs, pack of 12 × 1" in m]
    assert NOTE in approvals[0] and NOTE not in approvals[1]


def test_change_at_approval_is_converted_to_packs(shop, tmp_path):
    llm = _eggs_llm(
        brief=_eggs_brief(),
        otp=reads_code,
        reply=[_intent("change", [{"query": "eggs", "quantity": 6}]), _intent("approve")],
        revise=[ToolCall("write_order", {"items": [{"query": "eggs", "quantity": 1}], "pack_note": NOTE})],
    )
    user = fake_user(shop, approval_replies=["make it half a dozen", "yes"])
    res = run_task("Get a dozen eggs", user, shop, llm, log_dir=str(tmp_path))
    assert res.finished.outcome == "paid" and user.approval_amounts == [121, 121]
    approvals = [m for m in user.messages if "Eggs, pack of 12 × 1" in m]
    assert NOTE not in approvals[0] and NOTE in approvals[1]


def test_unusable_change_that_cannot_be_converted_is_asked_again(shop, tmp_path):
    llm = _eggs_llm(
        brief=_eggs_brief(),
        otp=reads_code,
        reply=[_intent("change", [{"query": "eggs", "quantity": 99}]), _intent("approve")],
        revise=lambda s, u: None,
    )
    user = fake_user(shop, approval_replies=["99 more", "yes"])
    res = run_task("Get a dozen eggs", user, shop, llm, log_dir=str(tmp_path))
    assert res.finished.outcome == "paid" and user.approval_amounts == [121, 121]
    assert any("clear" in m for m in user.messages)


def test_too_large_quantity_says_the_limit(shop, tmp_path):
    brief = ToolCall("write_brief", {"items": [{"query": "milk", "quantity": 500}], "question": None, "budget": None})
    llm = FakeLLM({**_goods_purchase(), "brief": [brief, brief]})
    user = fake_user(shop)
    run_task("Order 500 litres of milk", user, shop, llm, log_dir=str(tmp_path))
    assert "1 to 20" in user.messages[-1] and "Nothing was paid" in user.messages[-1]


def test_no_brief_asks_to_rephrase(shop, tmp_path):
    llm = FakeLLM({**_goods_purchase(), "brief": [None, None]})
    user = fake_user(shop)
    run_task("Buy eggs", user, shop, llm, log_dir=str(tmp_path))
    assert "rephrasing" in user.messages[-1] and "Nothing was paid" in user.messages[-1]


def test_model_down_is_named(shop, tmp_path):
    user = fake_user(shop)
    run_task("Buy eggs", user, shop, DownLLM(), log_dir=str(tmp_path))
    assert "AI model" in user.messages[-1] and "Nothing was paid" in user.messages[-1]


def test_unreachable_shop_is_named(shop, tmp_path):
    llm = FakeLLM({**_goods_purchase(), "brief": _eggs_brief()})
    user = fake_user(shop)
    run_task("Buy eggs", user, "http://127.0.0.1:1", llm, log_dir=str(tmp_path))
    assert "shop page" in user.messages[-1] and "Nothing was paid" in user.messages[-1]


def test_scanned_qr_is_reported_as_paid(shop, tmp_path):
    user = fake_user(shop, approval_replies=["yes"])
    run_task("Get a dozen eggs", user, shop, _eggs_llm(otp=reads_code), log_dir=str(tmp_path))
    assert "Payment received" in user.messages[-1]


def test_unscanned_qr_is_not_reported_as_paid(shop, tmp_path):
    user = fake_user(shop, approval_replies=["yes"])
    user.send_payment_qr = lambda png, amount: user.qr_amounts.append(amount)  # sent, never scanned
    res = run_task("Get a dozen eggs", user, shop, _eggs_llm(otp=reads_code), log_dir=str(tmp_path))
    assert res.finished.outcome == "paid"
    assert "don't see the payment" in user.messages[-1] and "received" not in user.messages[-1]


def _brief(*items):
    return [ToolCall("write_brief", {"items": [{"query": q, "quantity": n} for q, n in items], "question": None, "budget": None})]


def test_one_click_can_add_many(shop, tmp_path):
    steps = [
        ToolCall("goto", {"path": "/?q=milk"}),
        ToolCall("click", {"ref": 6, "times": 10}),
        ToolCall("goto", {"path": "/checkout"}),
        ToolCall("ready_to_pay", {}),
    ]
    llm = FakeLLM(
        {
            **_goods_purchase(),
            "brief": _brief(("milk", 10)),
            "browser": steps,
            "otp": reads_code,
            **_cart_ok(),
            "reply": [_intent("approve")],
        }
    )
    user = fake_user(shop, approval_replies=["yes"])
    run_task("Order 10 litres of milk", user, shop, llm, log_dir=str(tmp_path))
    assert user.approval_amounts == [680]


def _skipping_llm(*first_steps, items=(("eggs", 1), ("paneer", 1))):
    eggs, first = shopper({"Eggs, pack of 12": 1}), list(first_steps)
    return FakeLLM(
        {
            **_goods_purchase(),
            "brief": _brief(*items),
            "browser": lambda s, u: first.pop(0) if first else eggs(s, u),
            "otp": reads_code,
            **_cart_ok(),
            "reply": [_intent("approve")],
        }
    )


def _skip(item):
    return ToolCall("skip_item", {"item": item})


def test_unavailable_item_is_left_out_and_said_at_approval(shop, tmp_path):
    user = fake_user(shop, approval_replies=["yes"])
    run_task("Get eggs and paneer", user, shop, _skipping_llm(_skip("Paneer")), log_dir=str(tmp_path))
    asked = next(m for m in user.messages if "121" in m)
    assert "paneer" in asked and "not in this order" in asked
    assert user.approval_amounts == [121] and len(orders(shop)) == 1


def test_only_requested_items_can_be_skipped_and_never_the_last(shop, tmp_path):
    llm = _skipping_llm(_skip("eggs"), items=(("eggs", 1),))  # the only item: refused
    user = fake_user(shop, approval_replies=["yes"])
    run_task("Get eggs", user, shop, llm, log_dir=str(tmp_path))
    assert user.approval_amounts == [121] and not any("not in this order" in m for m in user.messages)

    requests.post(f"{shop}/mock/reset").raise_for_status()
    llm = _skipping_llm(_skip("caviar"))  # not in the order: refused
    user = fake_user(shop, approval_replies=["yes"])
    run_task("Get eggs and paneer", user, shop, llm, log_dir=str(tmp_path))
    assert not any("not in this order" in m for m in user.messages)


def test_stop_after_a_skip_still_names_the_skipped_item(shop, tmp_path):
    none_left = ToolCall("finish", {"kind": "not_sold", "message": "Butter is not sold."})
    llm = _skipping_llm(_skip("paneer"), none_left, items=(("paneer", 1), ("butter", 1)))
    user = fake_user(shop)
    run_task("Get paneer and butter", user, shop, llm, log_dir=str(tmp_path))
    assert "paneer" in user.messages[-1] and "Butter is not sold." in user.messages[-1]
