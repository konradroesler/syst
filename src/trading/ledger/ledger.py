"""Append-only event log in SQLite. The database itself refuses to change or delete events."""

import copy
import sqlite3
from collections.abc import Callable, Iterator
from contextlib import closing, contextmanager
from datetime import datetime
from pathlib import Path

import msgspec

from trading.execution.broker import Fill
from trading.ledger.events import AnyEvent, Entry, Filled, Frozen, OrderIntended
from trading.ledger.state import LedgerError, LedgerState, apply

__all__ = ["FrozenError", "Ledger", "LedgerError"]


class FrozenError(Exception):
    """An order was refused because the system is frozen."""


class Ledger:
    def __init__(self, path: Path, clock: Callable[[], datetime]) -> None:
        self._path = path
        self._clock = clock
        self._state = LedgerState()
        self._last_id = 0
        path.parent.mkdir(parents=True, exist_ok=True)
        with self._transaction() as connection:
            connection.execute(
                "create table if not exists events (id integer primary key autoincrement,"
                " time text not null, key text unique, data text not null) strict"
            )
            for action in ("update", "delete"):
                connection.execute(
                    f"create trigger if not exists events_no_{action} before {action} on events"
                    " begin select raise(abort, 'the ledger is append-only'); end"
                )

    def append(self, *events: AnyEvent) -> None:
        """Store all events or none. An event that contradicts the ledger is refused.

        The check for a freeze is part of the same transaction, so an order cannot slip past a
        freeze that another process has just recorded.
        """
        with self._transaction() as connection:
            self._catch_up(connection)
            # Tried on a copy, so that a refused event leaves the state untouched.
            state = copy.deepcopy(self._state)
            last_id = self._last_id
            now = self._clock()
            for event in events:
                if isinstance(event, OrderIntended) and state.frozen:
                    raise FrozenError(state.frozen.reason)
                try:
                    cursor = connection.execute(
                        "insert into events (time, key, data) values (?, ?, ?)",
                        [now.isoformat(), event.key, msgspec.json.encode(event).decode()],
                    )
                except sqlite3.IntegrityError as error:
                    raise LedgerError(f"already in the ledger: {event.key}") from error
                if cursor.lastrowid is None:
                    raise LedgerError("the event was not written")
                last_id = cursor.lastrowid
                apply(state, Entry(last_id, now, event))
        self._state, self._last_id = state, last_id

    def record_fill(self, fill: Fill) -> bool:
        """False if exactly this fill is already known: brokers repeat messages."""
        for known in self.state().fills.get(fill.order_id, []):
            if known.fill_id == fill.fill_id:
                if known != fill:
                    raise LedgerError(f"fill {fill.fill_id} differs from the one in the ledger")
                return False
        self.append(Filled(fill))
        return True

    def freeze(self, reason: str, *, by_konrad: bool = False) -> None:
        self.append(Frozen(reason, by_konrad))

    def state(self) -> LedgerState:
        """The current state, including events from other processes. Do not change it."""
        with self._transaction() as connection:
            self._catch_up(connection)
        return self._state

    def entries(self) -> list[Entry]:
        with self._transaction() as connection:
            return list(_read(connection, after=0))

    def _catch_up(self, connection: sqlite3.Connection) -> None:
        for entry in _read(connection, after=self._last_id):
            apply(self._state, entry)
            self._last_id = entry.id

    @contextmanager
    def _transaction(self) -> Iterator[sqlite3.Connection]:
        with closing(sqlite3.connect(self._path, isolation_level=None, timeout=30)) as connection:
            connection.execute("pragma synchronous = full")
            connection.execute("begin immediate")
            try:
                yield connection
            except BaseException:
                connection.execute("rollback")
                raise
            connection.execute("commit")


def _read(connection: sqlite3.Connection, *, after: int) -> Iterator[Entry]:
    rows = connection.execute("select id, time, data from events where id > ? order by id", [after])
    for number, time, data in rows.fetchall():
        yield Entry(number, datetime.fromisoformat(time), msgspec.json.decode(data, type=AnyEvent))
