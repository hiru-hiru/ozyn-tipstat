import pytest

from agent.config import DEADLINE_S, STEP_CAP
from agent.contract import (
    Approve,
    Budget,
    CheckoutFacts,
    ContractError,
    Item,
    Line,
    NeedApproval,
    parse_budget,
    parse_items,
    within_budget,
)


def test_config_defaults():
    assert DEADLINE_S == 480
    assert STEP_CAP == 30


def test_within_budget_strict_and_inclusive():
    assert within_budget(149, Budget(150, False)) and not within_budget(150, Budget(150, False))
    assert within_budget(150, Budget(150, True)) and not within_budget(151, Budget(150, True))
    assert within_budget(10_000, None)


def test_parse_items_rejects_bad_shapes():
    assert parse_items([{"query": "eggs", "quantity": 2}]) == (Item("eggs", 2),)
    for bad in (
        [],
        [{"query": "", "quantity": 1}],
        [{"query": "   ", "quantity": 1}],
        [{"query": "eggs", "quantity": 0}],
        [{"query": "eggs", "quantity": 21}],
        [{"query": "eggs", "quantity": True}],
        [{"query": "eggs"}],
        "eggs",
    ):
        with pytest.raises(ContractError):
            parse_items(bad)


def test_parse_budget_valid_and_invalid():
    assert parse_budget(None) is None
    assert parse_budget({"amount_inr": 150, "inclusive": False}) == Budget(150, False)
    assert parse_budget({"amount_inr": 200, "inclusive": True}) == Budget(200, True)
    for bad in (
        {"amount_inr": 0, "inclusive": True},
        {"amount_inr": -10, "inclusive": False},
        {"amount_inr": True, "inclusive": True},
        {"amount_inr": 150, "inclusive": "yes"},
        {"amount_inr": 150},
        150,
    ):
        with pytest.raises(ContractError):
            parse_budget(bad)


def test_approve_matches_its_approval():
    a = NeedApproval(121, (Line("Eggs, pack of 12", 1, 96),), 25)
    assert Approve.of(a) == Approve(121, a.lines)


def test_need_approval_from_facts():
    f = CheckoutFacts(
        lines=(Line("Eggs, pack of 12", 1, 96),),
        delivery_inr=25,
        total_inr=121,
        label_total_inr=121,
        expected_total_inr=121,
        otp_field=False,
    )
    assert NeedApproval.from_facts(f) == NeedApproval(121, f.lines, 25)
