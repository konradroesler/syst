from datetime import date, datetime, time
from decimal import Decimal
from zoneinfo import ZoneInfo

import msgspec
import pytest

from trading.approval.rules import Action, ApprovalRules, Schedule, next_action, proposal_id
from trading.ledger.events import Proposal

DAY = date(2020, 1, 2)
SCHEDULE = Schedule(time(8), time(9, 5), time(9, 30))
RULES = ApprovalRules(approve_entries=True, approve_exits=True, auto_exit_on_timeout=True)
ENTRY = Proposal(
    day=DAY,
    instrument="ETF",
    quantity=10,
    held=0,
    is_entry=True,
    can_reject=True,
    limit_price=Decimal(51),
    last_close=Decimal(50),
    reason="test",
)
EXIT = msgspec.structs.replace(ENTRY, quantity=-10, held=10, is_entry=False)
DRAWDOWN_EXIT = msgspec.structs.replace(EXIT, can_reject=False)


def at(clock: str) -> datetime:
    return datetime.combine(DAY, time.fromisoformat(clock), tzinfo=ZoneInfo("Europe/Berlin"))


@pytest.mark.parametrize(
    ("proposal", "approved", "clock", "expected"),
    [
        # Nothing goes out before 09:05, approved or not.
        (ENTRY, True, "09:04", Action.WAIT),
        (EXIT, None, "09:04", Action.WAIT),
        (DRAWDOWN_EXIT, None, "09:04", Action.WAIT),
        # Entries need a yes.
        (ENTRY, True, "09:05", Action.SEND),
        (ENTRY, None, "09:05", Action.EXPIRE),
        (ENTRY, False, "09:05", Action.EXPIRE),
        (ENTRY, True, "09:30", Action.EXPIRE),  # the laptop slept through the window
        # Exits need no answer, but can be rejected.
        (EXIT, None, "09:05", Action.SEND),
        (EXIT, True, "16:59", Action.SEND),
        (EXIT, False, "09:05", Action.EXPIRE),
        (EXIT, None, "17:00", Action.EXPIRE),
        # A drawdown exit cannot.
        (DRAWDOWN_EXIT, False, "09:05", Action.SEND),
    ],
)
def test_action(proposal: Proposal, approved: bool | None, clock: str, expected: Action) -> None:
    assert next_action(proposal, approved, at(clock), SCHEDULE, RULES) is expected


def test_exits_can_be_made_to_wait_for_an_answer() -> None:
    rules = msgspec.structs.replace(RULES, auto_exit_on_timeout=False)
    assert next_action(EXIT, None, at("09:05"), SCHEDULE, rules) is Action.EXPIRE
    assert next_action(DRAWDOWN_EXIT, None, at("09:05"), SCHEDULE, rules) is Action.SEND


def test_approval_can_be_switched_off() -> None:
    rules = ApprovalRules(approve_entries=False, approve_exits=False, auto_exit_on_timeout=False)
    assert next_action(ENTRY, None, at("09:05"), SCHEDULE, rules) is Action.SEND
    assert next_action(EXIT, None, at("09:05"), SCHEDULE, rules) is Action.SEND


def test_id_changes_with_every_detail_of_the_order() -> None:
    changed = [
        msgspec.structs.replace(ENTRY, quantity=11),
        msgspec.structs.replace(ENTRY, limit_price=Decimal("51.01")),
        msgspec.structs.replace(ENTRY, day=date(2020, 1, 3)),
    ]
    assert len({proposal_id(p) for p in [ENTRY, *changed]}) == 4
    assert proposal_id(ENTRY) == proposal_id(msgspec.structs.replace(ENTRY))


def test_schedule_follows_the_spec() -> None:
    assert [m.strftime("%H:%M") for m in SCHEDULE.reminders(DAY)] == ["08:30", "08:50"]
    assert SCHEDULE.summary(DAY) == at("09:45")
    assert SCHEDULE.last_exit(DAY) == at("17:00")
