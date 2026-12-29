"""What the daily run needs from a messenger. Telegram and the tests both provide it."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol


class ChatUnavailableError(Exception):
    """The messenger could not be reached or gave an unusable answer. Never holds the token."""


@dataclass(frozen=True)
class Stop:
    pass


@dataclass(frozen=True)
class Resume:
    sent_at: datetime


@dataclass(frozen=True)
class Reply:
    proposal_id: str
    approved: bool


@dataclass(frozen=True)
class Ignored:
    """Not a command, or not from the user."""

    why: str


@dataclass(frozen=True)
class Update:
    update_id: int
    content: Stop | Resume | Reply | Ignored


class Chat(Protocol):
    def receive(self, after: int | None) -> Sequence[Update]:
        """New updates in order. Those up to `after` are forgotten by the messenger."""
        ...

    def send(self, text: str, proposal_id: str | None = None) -> None:
        """With a proposal ID, the message has buttons to approve or reject it."""
        ...
