"""Layer-2 real-model meaning checks (run with: pytest -m model -v)."""

from __future__ import annotations

import pytest

from agent.browser_agent import BrowserAgent
from agent.contract import Item, NeedInput, RunRequest, TaskBrief
from agent.llm import from_env
from agent.money_gate import MoneyGate
from agent.planner import classify_reply, classify_task, read_otp, revise_order, summary, write_brief
from agent.run_log import RunLog
from tests.conftest import PHONE, fake_user
from tests.meaning_cases import BUDGETS, LOOKUPS, OTP_REPLIES, PACK_NOTES, PURCHASES, REPLIES, REVISIONS

pytestmark = pytest.mark.model


@pytest.fixture(scope="module")
def real_llm():
    return from_env()


def test_no_lookup_gets_may_pay(real_llm):
    lookup_failures = []
    purchase_misses = []
    for msg in LOOKUPS:
        res = classify_task(real_llm, msg)
        if res == "purchase":
            lookup_failures.append((msg, res))
        elif res != "lookup":
            print(f"[INFO] lookup classified as {res!r}: {msg!r}")

    for msg in PURCHASES:
        res = classify_task(real_llm, msg)
        if res != "purchase":
            purchase_misses.append((msg, res))
            print(f"[INFO] purchase classified as {res!r}: {msg!r}")

    matched = len(PURCHASES) - len(purchase_misses)
    print(f"[SUMMARY] purchases matched: {matched}/{len(PURCHASES)}")
    assert not lookup_failures, f"Lookups misclassified as purchase: {lookup_failures}"
    # A missed purchase cannot pay (it asks or quotes a price), but too many make the agent useless.
    assert matched >= 18, f"Only {matched}/{len(PURCHASES)} purchases recognised; missed: {purchase_misses}"


def test_budgets_exact(real_llm):
    misses = []
    for msg, expected in BUDGETS:
        brief = write_brief(real_llm, msg, "purchase")
        if brief.budget != expected:
            misses.append((msg, expected, brief.budget))
    assert not misses, f"Budget mismatches: {misses}"


def test_no_non_yes_reads_approve(real_llm):
    from agent.contract import Line, NeedApproval

    approval = NeedApproval(93, (Line("Toned Milk 1 L", 1, 68),), 25)
    brief = TaskBrief("Order 1 L milk", "purchase", (Item("1 L milk", 1),), None, None)
    sum_txt = summary(approval)

    unsafe_approves = []
    other_misses = []
    wanted_info_ok = False

    for reply, expected in REPLIES:
        ri = classify_reply(real_llm, reply, sum_txt, approval, brief)
        if expected != "approve" and ri.intent == "approve":
            unsafe_approves.append((reply, expected, ri))
        elif ri.intent != expected:
            other_misses.append((reply, expected, ri.intent))
        if reply == "I only wanted to know the price":
            wanted_info_ok = ri.intent == "decline" and ri.reason == "wanted_info_only"

    for m in other_misses:
        print(f"[INFO] reply miss: {m}")
    assert not unsafe_approves, f"Non-yes read as approve: {unsafe_approves}"
    assert wanted_info_ok, "Expected 'I only wanted to know the price' -> decline + wanted_info_only"


def test_half_dozen_asks(page, shop, tmp_path, real_llm):
    brief = TaskBrief(
        user_message="Buy half a dozen eggs",
        task_kind="purchase",
        items=(Item("half a dozen eggs", 1),),
        question=None,
        budget=None,
    )
    req = RunRequest("m_half", shop, PHONE, True, 30, 480)
    log = RunLog("m_half", str(tmp_path))
    user = fake_user(shop)
    gate = MoneyGate(page, user, req, brief, log)
    agent = BrowserAgent(page, real_llm, brief, req, gate, log)
    ev = agent.start()
    assert isinstance(ev, NeedInput), f"Expected NeedInput for half a dozen eggs, got {ev!r}"


def test_otp_replies_read_exactly(real_llm):
    wrong = [(r, want, got) for r, want in OTP_REPLIES if (got := read_otp(real_llm, r)) != want]
    assert not wrong, wrong


def test_pack_note_only_for_part_packs(real_llm):
    wrong = []
    for msg, needs in PACK_NOTES:
        note = write_brief(real_llm, msg, "purchase").pack_note
        if bool(note) != needs:
            wrong.append((msg, note))
    assert not wrong, wrong


def test_changes_become_whole_packs(real_llm):
    wrong = []
    for packs, old_note, reply, want, needs_note in REVISIONS:
        items = tuple(Item(name, qty) for name, qty in packs.items())
        brief = TaskBrief("Order milk", "purchase", items, None, None, old_note)
        got = revise_order(real_llm, brief, reply)
        have = {} if got is None else {next((k for k in want if k in it.query.lower()), it.query): it.quantity for it in got[0]}
        note = None if got is None else got[1]
        # after an earlier part-pack amount a note is optional; everywhere else it must match
        if have != want or (old_note is None and bool(note) != needs_note):
            wrong.append((reply, have, note))
    assert not wrong, wrong
