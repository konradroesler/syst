"""Plays a trading day minute by minute against the simulated broker and a fake messenger."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from pathlib import Path

import msgspec

from trading.approval.chat import ChatUnavailableError, Reply, Resume, Stop, Update
from trading.approval.rules import BERLIN
from trading.config.settings import AccountSettings, SystemSettings, load
from trading.data.daily import DailyCloses
from trading.execution.broker import Order
from trading.execution.costs import order_cost_eur
from trading.execution.daily_run import DailyRun
from trading.execution.decision import Rules
from trading.execution.simulated_broker import SimulatedBroker
from trading.ledger.events import MoneyMoved, Proposal
from trading.ledger.ledger import Ledger
from trading.ledger.state import LedgerState
from trading.sizing.whole_shares import SizingRules
from trading.strategy.base import Decision, Strategy

CONFIG = Path(__file__).parents[1] / "config"
SYSTEM = load(CONFIG / "system.toml", SystemSettings)
ACCOUNT = load(CONFIG / "account.toml", AccountSettings)
DAY = date(2020, 1, 2)
NEXT_DAY = date(2020, 1, 3)


class Wish:
    """A strategy that wants whatever the test sets."""

    def __init__(self) -> None:
        self.weight = 0.0

    def decide(
        self, closes: Mapping[str, Sequence[float]], positions: Mapping[str, int]
    ) -> Decision:
        return Decision(dict.fromkeys(positions, self.weight), "the test wants it")


@dataclass
class FakeFeed:
    prices: list[float]
    problems: list[str] = field(default_factory=list)
    error: Exception | None = None

    def closes(self, day: date) -> DailyCloses:
        if self.error:
            raise self.error
        return DailyCloses("invented", {"ETF": self.prices}, self.problems)


class FakeChat:
    def __init__(self) -> None:
        self.available = True
        self.sent: list[tuple[str, str | None]] = []
        self._updates: list[Update] = []

    def receive(self, after: int | None) -> list[Update]:
        self._check()
        return [u for u in self._updates if u.update_id > (after or 0)]

    def send(self, text: str, proposal_id: str | None = None) -> None:
        self._check()
        self.sent.append((text, proposal_id))

    def write(self, content: Stop | Resume | Reply) -> None:
        self._updates.append(Update(len(self._updates) + 1, content))

    def _check(self) -> None:
        if not self.available:
            raise ChatUnavailableError("invented")


class World:
    """All parts of one system. `restart` throws away everything that is only in memory."""

    def __init__(
        self,
        folder: Path,
        *,
        strategy: Strategy | None = None,
        sizing: SizingRules | None = None,
        account: AccountSettings = ACCOUNT,
        deposit: int = 1000,
        first_day: date = DAY,
    ) -> None:
        self.now = datetime.combine(first_day, time(7, 59), tzinfo=BERLIN)
        self.wish = Wish()
        self.feed = FakeFeed([50.0])
        self.chat = FakeChat()
        self.account = account
        self.rules = Rules(
            strategy=strategy or self.wish,
            sizing=sizing
            or SizingRules(
                vol_target=None,
                vol_window_days=20,
                resize_open_positions=False,
                entry_limit_offset=Decimal("0.01"),
                exit_limit_offset=Decimal("0.03"),
            ),
            limits=account.risk_limits(),
            cost=self.cost,
            traded="ETF",
            leverage=Decimal(2),
            price_decimals=2,
        )
        self.broker = SimulatedBroker(Decimal(deposit), self.cost, self.clock)
        self.broker.set_price("ETF", Decimal(50))
        self._path = folder / "ledger.sqlite"
        self.ledger = Ledger(self._path, self.clock)
        self.ledger.append(MoneyMoved(Decimal(deposit), "start"))
        self.restart()

    def restart(self) -> None:
        self.ledger = Ledger(self._path, self.clock)
        self.daily = DailyRun(
            rules=self.rules,
            account=self.account,
            schedule=SYSTEM.schedule(),
            feed=self.feed,
            ledger=self.ledger,
            broker=self.broker,
            chat=self.chat,
            trading_days=weekdays,
            clock=self.clock,
        )

    def clock(self) -> datetime:
        return self.now

    @staticmethod
    def cost(value: Decimal) -> Decimal:
        return order_cost_eur(value, SYSTEM)

    @property
    def state(self) -> LedgerState:
        return self.ledger.state()

    @property
    def shares(self) -> int:
        return self.broker.holdings["ETF"]

    @property
    def orders(self) -> list[Order]:
        return self.broker.received

    @property
    def alerts(self) -> list[str]:
        return [name for _, name in self.state.alerts]

    @property
    def texts(self) -> str:
        return "\n---\n".join(text for text, _ in self.chat.sent)

    def until(self, clock: str, day: date | None = None) -> None:
        """Tick every minute up to and including this time."""
        end = datetime.combine(
            day or self.now.astimezone(BERLIN).date(), time.fromisoformat(clock), tzinfo=BERLIN
        )
        while self.now < end:
            self.now = min(self.now + timedelta(minutes=1), end)
            self.daily.tick()

    def jump(self, clock: str, day: date | None = None) -> None:
        """The laptop is off until this time."""
        self.now = datetime.combine(
            day or self.now.astimezone(BERLIN).date(), time.fromisoformat(clock), tzinfo=BERLIN
        )
        self.restart()
        self.daily.tick()

    def run_to_the_end(self) -> None:
        def pause() -> None:
            self.now += timedelta(minutes=1)

        self.daily.run(pause)

    @property
    def proposal(self) -> tuple[str, Proposal]:
        """The newest one."""
        name, entry = list(self.state.proposals.items())[-1]
        return name, entry.proposal

    def answer(self, approved: bool) -> None:
        self.chat.write(Reply(self.proposal[0], approved))

    def stop(self) -> None:
        self.chat.write(Stop())

    def resume(self) -> None:
        self.chat.write(Resume(self.now + timedelta(seconds=1)))

    def buy(self) -> None:
        """Go through DAY with an approved entry, and wait until the morning after."""
        self.wish.weight = 0.9
        self.until("08:10")
        self.answer(approved=True)
        self.until("09:45")
        assert self.shares == 17
        self.now = datetime.combine(NEXT_DAY, time(7, 59), tzinfo=BERLIN)


def weekdays(first: date, last: date) -> list[date]:
    days = [first + timedelta(days=i) for i in range((last - first).days + 1)]
    return [day for day in days if day.weekday() < 5]


def with_account(**changes: object) -> AccountSettings:
    return msgspec.structs.replace(ACCOUNT, **changes)


def risk_table() -> list[tuple[str, str]]:
    """Event and response of every row of the risk table in SPEC.md."""
    text = (Path(__file__).parents[1] / "SPEC.md").read_text()
    section = text.split("\n## Risk and failure handling\n")[1].split("\n## ")[0]
    rows = [line.strip("| ").split(" | ") for line in section.splitlines() if line[:1] == "|"]
    return [(event, response) for event, response in rows[2:]]
