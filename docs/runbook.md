# Runbook

What to do for each alert.

In every case: `/stop` in Telegram halts all orders, also automatic exits. `/resume` works only if
ledger and broker agree. Both are read while the daily run is active (08:00 to 09:45, longer if an
exit is still open). Sent at another time, they are read first thing in the next run. **To stop an
order outside these hours, cancel it at IBKR.**

`just ledger <file> status` shows what the system believes it holds. Never edit the ledger file.

## Data check failed

In the daily run, entries are blocked for the day. Exits are still decided, on the last good data.

`just download` ends with `No snapshot` and exits with an error. The download is kept under
`data/raw/`, but nothing uses it: the last good snapshot stays the current one.

Look at the reported days first, for example on another exchange or website. Then:

| Check | Usual cause | What to do |
| --- | --- | --- |
| `missing_day` at the end | The source is late | Run it again later |
| `missing_day` in the past | A gap at the source, or a wrong holiday in the calendar | Accept it if the days do not matter |
| `duplicate_day`, `bad_price` | Broken data | Run it again; do not accept it |
| `daily_move` | A split that was not adjusted | Add a `[[split]]` |
| `daily_move` | A real crash or rebound | Accept it, after comparing with a second source |
| `stale` | The source stopped updating | Compare with a second source |
| `changed_history` | A new split, so all older prices were rescaled | Accept it once you have confirmed the split |
| `changed_history` | The source corrected or damaged old prices | Compare with a second source |

Accepting means adding an `[[accepted]]` entry to `config/data_review.toml` with the days, the
number of failures and what you found. Never raise a limit in `system.toml` to get past a
single bad day.

## Download failed

An error such as `download failed` or `the source sent no rows` means a source did not answer.
Run it again later. If it keeps failing, the source has probably changed its address or format.

## `was changed after it was downloaded`

A stored file no longer matches its hash, so results based on it cannot be trusted. Restore the
file from a backup, or run `just download` again for a new snapshot.

## Ledger and broker disagree

Everything is frozen. The alert lists each difference. Compare with the trades and cash
movements shown by IBKR.

| Difference | Usual cause | What to do |
| --- | --- | --- |
| Cash, by a round amount | A deposit or withdrawal | `just ledger <file> deposit 500` or `withdraw 500` |
| Cash, by a small amount | A fee, interest or dividend | Record it the same way, with a `--note` |
| Shares | A trade made by hand, or a split | Do not resume. Ask for a code change that records it |
| An order open only at the broker | An order placed by hand | Cancel it at IBKR |

Then send `/resume`.

## Order status unknown

The system wanted to send an order, and the broker has no record of it, or it was still open at
the end of the day. Nothing is sent again. Look for the order at IBKR, among open orders and
today's trades:

- **It is not there:** send `/resume`. The order is closed as never arrived. An exit then goes out
  as a new order.
- **It is there:** wait a few minutes, then send `/resume`. The system asks again and records it.

## Software error

Everything is frozen and nothing was changed. The program has ended; the full error is in its log.
Do not send `/resume` before the cause is understood. If a position is open and must be closed,
sell it at IBKR; the ledger will then disagree, which is expected.

## Stopped by you

Your `/stop` arrived. Orders that were waiting at the broker are cancelled; what was already
filled stays. Send `/resume` to continue.

## Drawdown limit hit

The account is 20% (`max_drawdown`) below its peak. Everything is sold at the order time, whatever
you answer, and entries are blocked. Take your time to decide whether to continue. To allow
entries again after the exit: `just ledger <file> reset-drawdown`. Losses are then measured from
the next run on, so another 20% can be lost.

## Daily loss limit hit

The account lost more than `daily_loss_block` in one day. Entries are blocked today and allowed
again in the next run. Nothing to do.

## Order refused before sending

The risk check is repeated just before sending, and its answer changed since the proposal. The
alert names the rule. The order is dropped. If it happens without a deposit, withdrawal or trade
by hand in between, treat it as a software error.

## Order rejected by the broker

IBKR gives the reason. Common ones: no permission for this instrument, not enough cash, a price
outside the allowed range. A rejected entry is dropped. A rejected exit is tried again as a market
order at 09:30; if that is rejected too, sell by hand.

## Exit not completed

Some shares are still held after the market order. Look at IBKR whether the exchange is closed or
trading is halted. You are asked again on the next trading day.

## Broker unreachable

No orders go out until it answers, and the system keeps trying until 17:00. Check whether IB
Gateway is running and logged in. An exit cannot go out while this lasts: sell at IBKR if it
matters.

## Telegram was unreachable

It counted as no answer: entries expired and exits went out. The message comes after the fact.
Look at the summary for what happened meanwhile.

## Trading day missed

The system did not run on these days, usually because the laptop was off. It counts towards the
decision to go live.
