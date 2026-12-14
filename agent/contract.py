"""Typed contract between the run loop, planner, browser agent, and money gate."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal


class ContractError(ValueError):
    """Raised when model-produced data violates the contract schema."""


METRIC_REASON_CODES = frozenset({"declined", "over_budget", "wanted_info_only"})


@dataclass(frozen=True)
class Item:
    query: str
    quantity: int


@dataclass(frozen=True)
class Budget:
    amount_inr: int
    inclusive: bool


@dataclass(frozen=True)
class Line:
    name: str
    qty: int
    line_total_inr: int


@dataclass(frozen=True)
class TaskBrief:
    user_message: str
    task_kind: Literal["purchase", "lookup"]
    items: tuple[Item, ...]
    question: str | None
    budget: Budget | None
    pack_note: str | None = None  # shown with the approval: a part pack rounded up, or an item left out


@dataclass(frozen=True)
class RunRequest:
    run_id: str
    shop_url: str
    phone: str
    may_pay: bool
    step_cap: int
    deadline_s: int


@dataclass(frozen=True)
class CheckoutFacts:
    lines: tuple[Line, ...]
    delivery_inr: int
    total_inr: int
    label_total_inr: int
    expected_total_inr: int
    otp_field: bool


@dataclass(frozen=True)
class NeedOtp:
    reason: str


@dataclass(frozen=True)
class NeedInput:
    question: str


@dataclass(frozen=True)
class NeedApproval:
    total_inr: int
    lines: tuple[Line, ...]
    delivery_inr: int

    @classmethod
    def from_facts(cls, f: CheckoutFacts) -> NeedApproval:
        return cls(total_inr=f.total_inr, lines=f.lines, delivery_inr=f.delivery_inr)


@dataclass(frozen=True)
class Finished:
    outcome: Literal["paid", "answered", "stopped", "unknown"]
    message: str
    reason_code: str
    order_id: str | None = None
    paid_inr: int | None = None


Event = NeedOtp | NeedInput | NeedApproval | Finished


@dataclass(frozen=True)
class ProvideOtp:
    otp: str


@dataclass(frozen=True)
class Answer:
    text: str


@dataclass(frozen=True)
class Approve:
    total_inr: int
    lines: tuple[Line, ...]

    @classmethod
    def of(cls, a: NeedApproval) -> Approve:
        return cls(total_inr=a.total_inr, lines=a.lines)


@dataclass(frozen=True)
class ChangeOrder:
    items: tuple[Item, ...]
    pack_note: str | None = None


@dataclass(frozen=True)
class Cancel:
    reason: str


Command = ProvideOtp | Answer | Approve | ChangeOrder | Cancel


@dataclass(frozen=True)
class RunResult:
    finished: Finished
    otps: int
    approvals: int
    steps: int
    model_calls: int


@dataclass(frozen=True)
class ReplyIntent:
    intent: Literal["approve", "decline", "change", "question", "moved_on", "unclear"]
    reason: str | None
    items: tuple[Item, ...] | None
    question: str | None


@dataclass(frozen=True)
class PayResult:
    kind: Literal[
        "paid",
        "total_changed",
        "gateway_failed",
        "otp_needed",
        "otp_rejected",
        "signed_out",
        "refused",
        "unknown",
    ]
    order_id: str | None = None
    total_inr: int | None = None
    reason: str = ""
    payment_seen: bool = False


def _is_strict_int(val: object) -> bool:
    return isinstance(val, int) and not isinstance(val, bool)


def parse_items(raw: object) -> tuple[Item, ...]:
    """Validate and convert raw item dicts to a non-empty tuple of Item."""
    if not isinstance(raw, list) or not raw:
        raise ContractError("items must be a non-empty list")
    parsed: list[Item] = []
    for entry in raw:
        if not isinstance(entry, dict):
            raise ContractError("each item must be a dict")
        query = entry.get("query")
        quantity = entry.get("quantity")
        if not isinstance(query, str) or not query.strip():
            raise ContractError("item query must be a non-empty string")
        if not _is_strict_int(quantity) or not (1 <= quantity <= 20):
            raise ContractError("item quantity must be an int in 1..20")
        parsed.append(Item(query=query.strip(), quantity=quantity))
    return tuple(parsed)


def parse_budget(raw: object) -> Budget | None:
    """Validate and convert raw budget dict or None to Budget | None."""
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise ContractError("budget must be a dict or None")
    amount = raw.get("amount_inr")
    inclusive = raw.get("inclusive")
    if not _is_strict_int(amount) or amount <= 0:
        raise ContractError("budget amount_inr must be a positive int")
    if not isinstance(inclusive, bool):
        raise ContractError("budget inclusive must be a bool")
    return Budget(amount_inr=amount, inclusive=inclusive)


def within_budget(total: int, budget: Budget | None) -> bool:
    """Return True if total is allowed under budget (or no budget is set)."""
    if budget is None:
        return True
    if budget.inclusive:
        return total <= budget.amount_inr
    return total < budget.amount_inr
