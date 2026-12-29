"""One trading day in paper and live trading.

`tick` is called every few seconds. Each call reads the ledger, does the next thing that is due
and returns. Nothing important is kept in memory, so a restart at any point continues safely.
Incoming messages are read first in every call, so a /stop is seen before the next order.
"""

import logging
from collections.abc import Callable, Sequence
from dataclasses import replace
from datetime import date, datetime, timedelta
from decimal import Decimal

from trading.approval.chat import Chat, ChatUnavailableError, Ignored, Reply, Resume, Stop
from trading.approval.rules import BERLIN, Action, Schedule, next_action, proposal_id
from trading.config.settings import AccountSettings
from trading.data.daily import Feed
from trading.execution.broker import Broker, Order, OrderState
from trading.execution.decision import Rules, check_order, decide_day
from trading.execution.messages import Alert, alert_text, order_line, proposal_text, summary_text
from trading.execution.sender import Sender, differences, resume
from trading.ledger.events import (
    AccountValued,
    Answered,
    AnyEvent,
    ChatFailed,
    ChatRecovered,
    DayFinished,
    DayMissed,
    DayStarted,
    Decided,
    DrawdownHit,
    Frozen,
    MessageQueued,
    MessageSent,
    Proposal,
    ProposalClosed,
    Proposed,
    Reconciled,
    Reminded,
    UpdateHandled,
)
from trading.ledger.ledger import Ledger
from trading.ledger.state import ProposalState
from trading.risk.check import Restrictions
from trading.risk.losses import AccountValue, measure_losses, restrictions

_log = logging.getLogger(__name__)

type TradingDays = Callable[[date, date], Sequence[date]]  # first and last day, both included


class DailyRun:
    def __init__(
        self,
        *,
        rules: Rules,
        account: AccountSettings,
        schedule: Schedule,
        feed: Feed,
        ledger: Ledger,
        broker: Broker,
        chat: Chat,
        trading_days: TradingDays,
        clock: Callable[[], datetime],
    ) -> None:
        self._rules = rules
        self._cap = Decimal(account.capital_cap_eur)
        self._approval = account.approval_rules()
        self._schedule = schedule
        self._feed = feed
        self._ledger = ledger
        self._broker = broker
        self._sender = Sender(ledger, broker)
        self._chat = chat
        self._trading_days = trading_days
        self._clock = clock

    def run(self, pause: Callable[[], None]) -> None:
        """Run until the day is finished. Any unexpected error freezes the system."""
        try:
            while not self.tick():
                pause()
        except Exception as error:
            self._freeze_after(error)
            raise

    def tick(self) -> bool:
        """Do what is due now. True when there is nothing left to do today."""
        now = self._clock()
        day = now.astimezone(BERLIN).date()
        if not self._trading_days(day, day):
            return True
        if now < self._schedule.start(day):
            return False
        self._receive(now, day)
        state = self._ledger.state()
        if day in state.finished:
            self._deliver()
            return True
        if day not in state.started:
            self._start(day)
        elif state.frozen is None:
            self._trade(now, day)
        elif state.frozen.by_konrad and state.open_orders:
            self._cancel_open_orders(day)
        finished = self._finish(now, day)
        self._deliver()
        return finished

    # Messages

    def _receive(self, now: datetime, day: date) -> None:
        state = self._ledger.state()
        try:
            updates = self._chat.receive(state.last_update)
            if state.chat_failed_since:
                since = state.chat_failed_since.astimezone(BERLIN)
                detail = f"Since {since:%Y-%m-%d %H:%M}. It counted as no answer."
                self._chat.send(alert_text(Alert.CHAT_UNREACHABLE, detail))
                self._ledger.append(ChatRecovered())
        except ChatUnavailableError as error:
            self._chat_failed(error)
            return
        for update in updates:
            seen = UpdateHandled(update.update_id)
            match update.content:
                case Stop():
                    # In one step: a stop is never marked as seen without the freeze.
                    self._ledger.append(seen, Frozen("/stop", by_konrad=True))
                    self._alert(Alert.STOPPED, "No orders until you send /resume.")
                case Resume(sent_at=sent_at):
                    self._ledger.append(seen)
                    self._resume(sent_at)
                case Reply() as reply:
                    self._ledger.append(seen)
                    self._say(self._answer(reply, now, day))
                case Ignored(why=why):
                    self._ledger.append(seen)
                    _log.warning("ignored a Telegram update: %s", why)

    def _answer(self, reply: Reply, now: datetime, day: date) -> str:
        entry = self._ledger.state().proposals.get(reply.proposal_id)
        if entry is None or entry.proposal.day != day or entry.result is not None:
            return "This order is no longer open. Your answer has no effect."
        line = order_line(entry.proposal)
        if not entry.proposal.can_reject:
            return f"{line}\nThis order does not depend on an answer. Only /stop prevents it."
        if entry.approved is not None:
            return f"{line}\nYou have already answered. The first answer counts."
        if now >= self._schedule.order(day):
            return f"{line}\nYour answer came too late and has no effect."
        self._ledger.append(Answered(reply.proposal_id, reply.approved))
        return f"{line}\n{'Approved' if reply.approved else 'Rejected'}."

    def _resume(self, sent_at: datetime) -> None:
        frozen = self._ledger.state().frozen
        if frozen is None:
            self._say("The system is not frozen.")
            return
        if sent_at <= frozen.time:
            self._say("Your /resume was older than the freeze and has no effect. Send it again.")
            return
        try:
            found = resume(self._ledger, self._broker)
        except ConnectionError:
            self._say("Still frozen: the broker cannot be reached, so nothing can be compared.")
            return
        self._say("\n".join(["Still frozen:", *found]) if found else "Resumed.")

    def _deliver(self) -> None:
        for number, message in list(self._ledger.state().unsent.items()):
            entry = self._ledger.state().proposals.get(message.proposal_id or "")
            is_open = entry is not None and entry.result is None and entry.approved is None
            try:
                self._chat.send(message.text, message.proposal_id if is_open else None)
            except ChatUnavailableError as error:
                self._chat_failed(error)
                return
            self._ledger.append(MessageSent(number))

    def _chat_failed(self, error: ChatUnavailableError) -> None:
        _log.warning("Telegram: %s", error)
        if self._ledger.state().chat_failed_since is None:
            self._ledger.append(ChatFailed(str(error)))

    def _say(self, text: str) -> None:
        self._ledger.append(MessageQueued(text))

    def _alert(self, alert: Alert, detail: str, *also: AnyEvent) -> None:
        """Store the alert together with the events that belong to it."""
        _log.error("%s: %s", alert.value, detail)
        self._ledger.append(*also, MessageQueued(alert_text(alert, detail), alert=alert.name))

    def _freeze(self, alert: Alert, detail: str) -> None:
        self._alert(alert, f"{detail}\nEverything is frozen.", Frozen(f"{alert.value}: {detail}"))

    def _freeze_after(self, error: Exception) -> None:
        detail = f"{type(error).__name__}: {error}"
        try:
            self._freeze(Alert.SOFTWARE_ERROR, detail)
            self._deliver()
        except Exception:
            # Not even the ledger works. Without it no order can be sent, but Konrad must know.
            self._chat.send(alert_text(Alert.SOFTWARE_ERROR, f"{detail}\nThe ledger failed too."))
            raise

    # The day

    def _start(self, day: date) -> None:
        state = self._ledger.state()
        known = [*state.started, *state.missed]
        missed = (
            self._trading_days(max(known) + timedelta(days=1), day - timedelta(days=1))
            if known and max(known) < day - timedelta(days=1)
            else []
        )
        self._ledger.append(DayStarted(day), *(DayMissed(m) for m in missed))
        if missed:
            self._alert(Alert.DAY_MISSED, ", ".join(str(m) for m in missed))
        if state.frozen:
            self._say(f"Still frozen: {state.frozen.reason}\nSend /resume when it is solved.")

    def _trade(self, now: datetime, day: date) -> None:
        try:
            self._step(now, day)
        except ConnectionError as error:
            self._broker_unreachable(day, error)

    def _broker_unreachable(self, day: date, error: ConnectionError) -> None:
        _log.warning("broker: %s", error)
        already = any(
            name == Alert.BROKER_UNREACHABLE.name and time.astimezone(BERLIN).date() == day
            for time, name in self._ledger.state().alerts
        )
        if not already:
            self._alert(Alert.BROKER_UNREACHABLE, "No orders until it answers. Still trying.")

    def _step(self, now: datetime, day: date) -> None:
        """The next thing that is due. What happened to earlier orders always comes first."""
        if not self._settle():
            return
        state = self._ledger.state()
        if day not in state.reconciled:
            if self._broker_agrees():
                self._ledger.append(Reconciled(day))
        elif day not in state.decisions:
            if now < self._schedule.last_exit(day):
                self._decide(now, day)
        else:
            for name, entry in state.proposals.items():
                if entry.proposal.day == day and entry.result is None:
                    self._advance(name, entry, now)

    def _settle(self) -> bool:
        """Ask about open orders. False if the broker does not know one of them."""
        before = set(self._ledger.state().closed_orders)
        unknown = self._sender.settle()
        for name, closed in self._ledger.state().closed_orders.items():
            if name not in before and closed is OrderState.REJECTED:
                self._alert(Alert.REJECTED, f"Order {name}")
        if unknown:
            self._freeze(Alert.ORDER_UNKNOWN, f"The broker has no record of {', '.join(unknown)}.")
        return not unknown

    def _broker_agrees(self) -> bool:
        """Compare ledger and broker, and freeze if they differ."""
        found = differences(self._ledger.state(), self._broker)
        if found:
            # An order may have been filled between the two questions, so ask once more.
            if not self._settle():
                return False
            found = differences(self._ledger.state(), self._broker)
        if found:
            self._freeze(Alert.MISMATCH, "\n".join(found))
        return not found

    def _decide(self, now: datetime, day: date) -> None:
        state = self._ledger.state()
        data = self._feed.closes(day)
        name = self._rules.traded
        held = state.positions.get(name, 0)
        cash, capital = state.cash(self._cap), state.capital(self._cap)
        equity = cash + held * Decimal(str(data.closes[name][-1]))
        valued = AccountValued(day, equity, capital)
        restricted = self._restrictions([*state.valuations, valued], state.drawdown_hit)
        if data.problems and not restricted.block_entries:
            restricted = replace(restricted, block_entries="data_check")

        decision = decide_day(self._rules, data.closes, held=held, cash=cash, restricted=restricted)
        events: list[AnyEvent] = [
            valued,
            Decided(
                day=day,
                data_id=data.data_id,
                instrument=name,
                held=held,
                quantity=decision.quantity,
                reason=decision.reason,
                rule=decision.rule,
                outcome=decision.outcome.value,
                blocked_by=restricted.block_entries,
            ),
        ]
        if data.problems:
            detail = "\n".join([*data.problems[:10], "Entries are blocked today."])
            events.append(_alert_event(Alert.DATA_CHECK, detail))
        if restricted.exit_all and not state.drawdown_hit:
            detail = f"Equity {equity} EUR. Everything is sold, entries are blocked."
            events += [DrawdownHit(day), _alert_event(Alert.DRAWDOWN, detail)]
        if restricted.block_entries == "daily_loss_block":
            detail = f"Equity {equity} EUR. Entries are blocked today."
            events.append(_alert_event(Alert.DAILY_LOSS, detail))
        if decision.quantity:
            asked = self._approval.approve_entries
            if not decision.is_entry:
                asked = self._approval.approve_exits and not restricted.exit_all
            proposal = Proposal(
                day=day,
                instrument=name,
                quantity=decision.quantity,
                held=held,
                is_entry=decision.is_entry,
                can_reject=asked,
                limit_price=decision.limit_price,
                last_close=decision.last_close,
                reason=f"{decision.reason}; risk: {decision.rule}",
            )
            events += self._propose(proposal, equity, now)
        # All together: after a crash the day is either decided completely or not at all.
        self._ledger.append(*events)

    def _restrictions(self, valued: Sequence[AccountValued], already_hit: bool) -> Restrictions:
        values = [
            AccountValue(new.equity_eur, new.capital_eur - old.capital_eur)
            for old, new in zip([valued[0], *valued], valued, strict=False)
        ]
        return restrictions(
            measure_losses(values), self._rules.limits, drawdown_already_hit=already_hit
        )

    def _propose(self, proposal: Proposal, equity: Decimal, now: datetime) -> list[AnyEvent]:
        order_time = self._schedule.order(proposal.day)
        if proposal.is_entry and now >= order_time:
            return [MessageQueued(f"{order_line(proposal)}\nSkipped: the run started too late.")]
        name = proposal_id(proposal)
        text = proposal_text(
            proposal,
            equity=equity,
            leverage=self._rules.leverage,
            cost=self._rules.cost,
            order_time=f"{order_time:%H:%M}",
        )
        buttons = name if proposal.can_reject and now < order_time else None
        return [Proposed(name, proposal), MessageQueued(text, proposal_id=buttons)]

    # One proposal

    def _advance(self, name: str, entry: ProposalState, now: datetime) -> None:
        state = self._ledger.state()
        proposal = entry.proposal
        orders = [state.orders[order_id] for order_id in entry.order_ids]
        for order in orders:
            if order.order_id in state.open_orders:
                if now >= order.expires_at:
                    self._broker.cancel(order.order_id)
                return
        remaining = proposal.quantity - sum(state.filled(order.order_id) for order in orders)
        filled = f"{abs(proposal.quantity - remaining)} of {abs(proposal.quantity)} filled"
        last_exit = self._schedule.last_exit(proposal.day)

        if not orders:
            action = next_action(proposal, entry.approved, now, self._schedule, self._approval)
            if action is Action.SEND:
                self._send(name, proposal, remaining, now, limit=True)
            elif action is Action.EXPIRE:
                result = "expired" if entry.approved is not False else "rejected"
                self._ledger.append(ProposalClosed(name, result))
            else:
                self._remind(name, entry, now)
        elif remaining == 0 or proposal.is_entry:
            self._ledger.append(ProposalClosed(name, filled))
        elif len(orders) == 1 and now < last_exit:
            # The limit order ended early if it was rejected. The market order still waits.
            if now >= orders[0].expires_at:
                self._send(name, proposal, remaining, now, limit=False)
        else:
            self._alert(
                Alert.EXIT_UNFILLED,
                f"{order_line(proposal)}\n{filled}. You are asked again on the next trading day.",
                ProposalClosed(name, filled),
            )

    def _remind(self, name: str, entry: ProposalState, now: datetime) -> None:
        proposal = entry.proposal
        if proposal.is_entry or not proposal.can_reject or entry.approved is not None:
            return
        due = sum(now >= moment for moment in self._schedule.reminders(proposal.day))
        if due > entry.reminders:
            text = f"Reminder {due}: no answer yet\n{order_line(proposal)}"
            self._ledger.append(Reminded(name, due), MessageQueued(text, proposal_id=name))

    def _send(
        self, name: str, proposal: Proposal, quantity: int, now: datetime, *, limit: bool
    ) -> None:
        """The last checks, then the order. The risk check is repeated with the present state."""
        if not self._broker_agrees():
            return
        state = self._ledger.state()
        held = state.positions.get(proposal.instrument, 0)
        checked = check_order(
            self._rules,
            held + quantity,
            held=held,
            close=proposal.last_close,
            cash=state.cash(self._cap),
            restricted=Restrictions(
                exit_all=state.drawdown_hit,
                block_entries=state.decisions[proposal.day].blocked_by,
            ),
        )
        if checked.shares != held + quantity:
            self._alert(
                Alert.RISK_CHECK,
                f"{order_line(proposal)}\nRule: {checked.rule}",
                ProposalClosed(name, f"refused by {checked.rule}"),
            )
            return
        expires_at = self._schedule.last_exit(proposal.day)
        if limit:
            expires_at = self._schedule.cancel(proposal.day)
            if not proposal.is_entry:
                # A late exit gets as much time as a punctual one.
                window = expires_at - self._schedule.order(proposal.day)
                expires_at = max(expires_at, now + window)
        order = Order(
            order_id=f"{name}-{'limit' if limit else 'market'}",
            instrument=proposal.instrument,
            quantity=quantity,
            limit_price=proposal.limit_price if limit else None,
            expires_at=expires_at,
        )
        self._sender.send(order, name)

    def _cancel_open_orders(self, day: date) -> None:
        """After /stop: orders that already wait at the broker must not fill any more."""
        try:
            self._sender.settle()
            for order_id in self._ledger.state().open_orders:
                self._broker.cancel(order_id)
            self._sender.settle()
        except ConnectionError as error:
            self._broker_unreachable(day, error)

    # The end

    def _finish(self, now: datetime, day: date) -> bool:
        if now < self._schedule.summary(day):
            return False
        state = self._ledger.state()
        if state.frozen is None:
            is_last_chance = now >= self._schedule.last_exit(day) + timedelta(minutes=5)
            active = any(
                entry.proposal.day == day and entry.result is None
                for entry in state.proposals.values()
            )
            if (state.open_orders or active or day not in state.decisions) and not is_last_chance:
                return False
            if state.open_orders:
                names = ", ".join(state.open_orders)
                self._freeze(Alert.ORDER_UNKNOWN, f"Still open at the end of the day: {names}.")
            else:
                try:
                    self._broker_agrees()
                except ConnectionError as error:
                    self._broker_unreachable(day, error)
                    if not is_last_chance:
                        return False
        text = summary_text(self._ledger.state(), day, self._cap)
        self._ledger.append(DayFinished(day), MessageQueued(text))
        return True


def _alert_event(alert: Alert, detail: str) -> MessageQueued:
    return MessageQueued(alert_text(alert, detail), alert=alert.name)
