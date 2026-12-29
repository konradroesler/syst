"""When a proposed order may go out. Pure functions: the clock and the answer are inputs."""

import hashlib
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from enum import Enum
from zoneinfo import ZoneInfo

import msgspec

from trading.ledger.events import Proposal

BERLIN = ZoneInfo("Europe/Berlin")


@dataclass(frozen=True)
class Schedule:
    """Times of the daily run in Berlin. The rest of the day follows from the three settings."""

    run_time: time
    order_time: time
    entry_cancel_time: time

    def start(self, day: date) -> datetime:
        return _at(day, self.run_time)

    def order(self, day: date) -> datetime:
        return _at(day, self.order_time)

    def cancel(self, day: date) -> datetime:
        return _at(day, self.entry_cancel_time)

    def reminders(self, day: date) -> list[datetime]:
        return [self.order(day) - timedelta(minutes=before) for before in (35, 15)]

    def summary(self, day: date) -> datetime:
        return self.cancel(day) + timedelta(minutes=15)

    def last_exit(self, day: date) -> datetime:
        return _at(day, time(17))


class ApprovalRules(msgspec.Struct, frozen=True):
    approve_entries: bool
    approve_exits: bool
    auto_exit_on_timeout: bool


class Action(Enum):
    WAIT = "wait"
    SEND = "send"
    EXPIRE = "expire"


def next_action(
    proposal: Proposal,
    approved: bool | None,
    now: datetime,
    schedule: Schedule,
    rules: ApprovalRules,
) -> Action:
    """What to do with a proposal for which nothing was sent yet. `approved` None: no answer."""
    if now < schedule.order(proposal.day):
        return Action.WAIT
    if proposal.is_entry:
        in_time = now < schedule.cancel(proposal.day)
        wanted = bool(approved) or (approved is None and not rules.approve_entries)
        return Action.SEND if in_time and wanted else Action.EXPIRE
    if now >= schedule.last_exit(proposal.day):
        return Action.EXPIRE
    if not proposal.can_reject:
        return Action.SEND
    if approved is None:
        approved = rules.auto_exit_on_timeout or not rules.approve_exits
    return Action.SEND if approved else Action.EXPIRE


def proposal_id(proposal: Proposal) -> str:
    """Depends on every detail, so an approval can only be for exactly this order."""
    return hashlib.sha256(msgspec.json.encode(proposal)).hexdigest()[:20]


def _at(day: date, moment: time) -> datetime:
    return datetime.combine(day, moment, tzinfo=BERLIN)
