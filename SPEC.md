# Trading system: specification v0.1

2026-12-27

Version 1 runs one long-only, daily strategy on leveraged ETFs through Interactive Brokers, on a core that can later support shorting, margin and other markets. Real money starts at €1,000, and only after a backtest and two months of paper trading pass.

## Scope

The goal is a system that really trades, safely and with little attention. Research, learning and portfolio value come second.

**Version 1 must**

- run the same strategy code in backtest, paper and live
- ask for approval on Telegram before each trade
- enforce risk limits that no strategy can override
- keep every setting in a documented, editable file
- record every research trial, decision, order and fill

**Version 1 will not**

- trade short, on margin, or outside ETFs (the interfaces allow it, the account settings block it)
- trade intraday
- have a dashboard
- optimize across strategies

**Who does what:** Claude writes all code, tests and documentation. The repository owner reviews each milestone, runs the system, holds all credentials and decides when real money is used.

## Architecture

A strategy only states what it wants to hold. Shared code turns that into orders, so a new strategy inherits sizing, risk limits, approval and logging.

```text
Market data -> Strategy -> Sizing -> Risk check -> Approval -> Execution -> Ledger
(checked       (target     (whole    (can cut      (you, via   (orders,     (trades,
 prices)        weights)    shares)   or block)     Telegram)   fills)       positions)
                                                                  |
                                    +-----------------------------+
                                    |              |              |
                             Simulated venue   IBKR paper     IBKR live
                               (backtest)    (simulated fills) (real money)
```

Every order passes the same risk check. Only the venue changes between backtest, paper and live.

Backtests approve automatically. NautilusTrader provides the event engine, the simulated venue and the IBKR connection; its [live trading guide](https://nautilustrader.io/docs/latest/concepts/live/) confirms that strategy code is shared between backtest and live.

## Components and interfaces

Each component has one job and a typed interface, so it can be replaced without touching the others.

| Component | Takes in | Returns |
| --- | --- | --- |
| Data | Instrument, date range | Validated daily prices with source and download time |
| Strategy | Price history, current positions, its settings | Target weight per instrument, plus a reason |
| Sizing | Target weights, equity, volatility | Whole-share target positions |
| Risk | Target positions, account state | Approved, reduced or blocked, plus the rule that decided |
| Approval | Proposed order | Approved, rejected or expired |
| Execution | Approved order | Order status and fills |
| Ledger | Every event above | Positions, performance, trade export in EUR |

**Weights are signed.** +1.0 is fully long and −0.5 is half short, both relative to equity. The first strategy only emits values from 0 to 1.

**Instruments carry their own facts:** currency, exchange, trading hours, tick size, minimum quantity and leverage factor. A new asset class adds instrument definitions and possibly a cost model, not a new pipeline.

**Leverage is visible to the risk check.** A 0.8 weight in a 2x ETF counts as 1.6 effective exposure.

## Daily run

Everything happens in one morning window, so the laptop only has to be on from about 08:00 to 09:45 on trading days. Times are Berlin time.

1. **08:00:** download the previous US and Xetra closes and check them.
2. **Reconcile:** compare the ledger with the broker. Any unexplained difference stops the run.
3. **Decide:** compute signals, size positions and apply the risk check.
4. **Ask:** send each proposed order to Telegram with its reason, size, cost and effect on exposure.
5. **09:05:** send approved orders to Xetra as limit orders.
6. **09:30:** cancel unfilled entries. Handle unfilled exits as described below.
7. **09:45:** reconcile again and send a summary, even if nothing happened.

**No answer from you**

- **Entries** expire at 09:05.
- **Exits** trigger reminders at 08:30 and 08:50, then go out automatically at 09:05. If the limit order is unfilled at 09:30, it becomes a market order.
- **You reject an exit:** the position stays, and you are asked again the next day.

**Late or missed runs**

- The run starts as soon as the laptop is on. After 09:05, entries for that day are skipped.
- Exits can still go out until 17:00. In a run that starts after 09:05 they go out at once, so there is no time to reject them.
- A missed trading day is logged and counted. The count feeds the go-live decision.

## Data

Version 1 uses free daily data only. IBKR price history is not part of the free setup, because its API [requires market data subscriptions](https://www.interactivebrokers.com/docs/third-party-integrations/general-third-party-frequently-asked-questions) for streaming and historical bars.

| Data | Source | Used for |
| --- | --- | --- |
| S&P 500 price and total-return index | yfinance | Signals, long history |
| SPY opening and closing prices | yfinance | Overnight moves before ETF data exists |
| ETF prices on Xetra | yfinance | Backtest fills, valuation |
| EUR/USD reference rate | European Central Bank | Converting index history to EUR |
| Euro overnight rate (EONIA, then €STR) | European Central Bank | Financing cost of simulated leverage |

**Checks on every download:** missing days against the exchange calendar, zero or negative prices, daily moves above 15%, stale values, and changes to already stored history. A failed check blocks new entries and sends an alert. Exits are still decided, on the last good data.

**Raw downloads are never overwritten.** Each backtest records the data snapshot it used, so results can be reproduced.

**Simulated leverage before 2009.** The first traded ETF launched on [16 June 2009](https://www.justetf.com/en/etf-profile.html?isin=FR0010755611), so 2008 has to be simulated from the index:

```math
r^{(L)}_t = L\,r_t - (L-1)\,(f_{t-1} + s)\,\frac{T}{360} - \mathrm{TER}\,\frac{T}{365}
```

Here L is the leverage factor, r the index’s total return **measured in EUR**, f the euro overnight rate, s a financing spread and T the number of calendar days since the previous trading day. The first two terms follow [MSCI’s methodology](https://www.msci.com/eqb/methodology/meth_docs/MSCI_Short_and_Leveraged_Daily_Indexes_Methodology_Aug2021.pdf) for an index calculated in EUR, which is the ETF’s benchmark. Currency moves are therefore doubled too. The overnight rate is EONIA until August 2021 and €STR from September 2021. EUR history starts in 1999, because the euro and its reference rate do not exist before then.

**Testing the simulation.** The spread is fitted to the real ETF from its first available Xetra price in March 2010 to 2016 and tested on 2017–2023, because a spread fitted on the test years would make the gap small by construction. If the simulated and real annualised returns over 2017–2023 differ by more than 1 percentage point, the simulation is not used. The gap of each single year is reported as well.

- **Index mismatch counts.** The simulation uses the S&P 500 and the ETF tracks MSCI USA. The limit includes that difference, because the backtest has it too. It is also reported separately if MSCI USA data is available.
- **2024–2026 is not used**, neither for the fit nor for the test.
- **The formula was corrected once.** The first version doubled the USD return, used the US rate and failed the test with a gap of 3.37 points. The correction follows the methodology and was fixed before the test was repeated, but 2017–2023 had been seen by then.

## Research and first strategy

The first strategy is RSI(2), a published rule that buys an index after a sharp short-term fall. It is there to test the system, and it may well fail the criteria below.

**Rule**

- **Enter** when the 2-day RSI of the S&P 500 closes below 10.
- **Exit** when the index closes above its 5-day average.
- **Trend filter, where used:** enter only if the index is above its 200-day average.

| Variant | Leverage | Trend filter | Purpose |
| --- | --- | --- | --- |
| A | 1x | Yes | Check that we reproduce the published rule |
| B | 1x | No | Effect of the filter |
| C | 2x | No | Your original idea |
| D | 2x | Yes | Leverage with crash protection |

The 2x variants trade [Amundi MSCI USA Daily (2x)](https://www.justetf.com/en/etf-profile.html?isin=FR0010755611), Xetra ticker 18MF, with a 0.50% annual fee. Its index is MSCI USA, not the S&P 500, so the backtest measures that mismatch.

The 1x variants trade the S&P 500 total return in EUR minus a yearly fee of 0.07%, an assumed ETF cost.

**Costs in every backtest**

- **Commission:** 0.05% per order, [at least €1.25](https://www.interactivebrokers.ie/en/pricing/commissions-stocks-europe.php?re=europe), plus €0.20 assumed for exchange fees.
- **Slippage:** 0.1% per side.
- **Account size:** €1,000 and whole shares, so small-account effects show up. Each test year starts again at €1,000 and the daily returns are chained, so the weight of the minimum commission does not depend on earlier gains or losses.
- **Fills:** at the next Xetra open. Before ETF data exists, at the next US open, with the overnight move taken from SPY. Yahoo's S&P 500 opening prices cannot be used: until about 2007 they equal the previous close, which is the price that triggered the signal.
- **Entry limit:** an entry that opens more than `entry_limit_offset` above the last close is cancelled, as in live trading. Exits always fill at the open.
- **Position size** is set at entry and then kept, unless `resize_open_positions` is on. Small daily adjustments would each pay the minimum commission.

**Protection against overfitting**

- Every run is logged automatically with its settings, code version and data snapshot. Runs cannot be deleted from the log.
- Settings are chosen by walk-forward testing. Each test year from 2007 to 2023 uses the settings with the best Sharpe ratio on all earlier years since 1999.
- The grid is fixed before the first run: `rsi_entry` 5, 10, 15; `exit_average` 3, 5, 8; `trend_average` 150, 200, 250 where used. That is 72 combinations over the four variants.
- The Deflated Sharpe counts every distinct combination of variant and settings that was run on real prices, whether or not the run succeeded. Repeating a combination does not count again. The spread of the Sharpe ratios in its formula is measured over the same logged combinations, from all batches, in the test years 2007–2023 and at normal costs. A combination that never ran successfully has no Sharpe ratio and enters only the count. The first 72 combinations were logged before the drawdown and daily-loss limits existed; they are used as they are.
- Backtests on real prices need committed code, so that every logged result can be reproduced.
- The years 2024–2026 stay locked until one variant is chosen, and are opened once. Only a variant that has passed criteria 1 to 4 may open them. It keeps the settings with the best Sharpe ratio on 1999–2023 for all three years, so that no other combination sees them. This is an imperfect test, because the rule was public before then.

**A strategy passes only if, after costs, it**

1. has a higher Sharpe ratio and a smaller maximum drawdown than holding the same ETF, and than holding the unleveraged index
2. stays profitable with doubled costs
3. has a Deflated Sharpe above 0.95, counting all logged trials
4. stays profitable when each setting is moved one step up or down: each setting of the grid on its own, to the next grid value, in all test years at once; at the edge of the grid it stays
5. does not lose money in the locked period

The holding benchmarks buy once, at the start of the first test year, with the same costs and account size. They are not restarted every year, because that would charge them for trades a holder never makes.

If nothing passes, the system is still finished and runs on paper. No real money is used.

## Risk and failure handling

The 20% drawdown limit triggers an exit, but it cannot guarantee a maximum loss of €200. Prices are checked once a day, and a market can open far below the previous close.

| Event | Response |
| --- | --- |
| Equity 20% below its peak | Exit everything, block entries until you reset manually |
| Equity down 5% in one day | Block new entries for the next run |
| Order would exceed an exposure limit | Reduce it, or block it if too small |
| Data check fails | Block entries, alert |
| Ledger and broker disagree | Freeze all orders, including automatic exits, alert |
| Order status unknown after a disconnect | Never resend; query the broker first |
| Partial fill | Keep it, cancel the rest of an entry, continue an exit |
| Software error | Freeze, alert, change nothing |
| You send `/stop` | Freeze all orders until `/resume` |

**Order of precedence:** a freeze beats everything, then risk limits, then your approval, then the strategy.

**A drawdown exit cannot be rejected.** You are told about it like about any exit, but it goes out at 09:05 whatever you answer. Only `/stop` halts it. In a backtest nobody can reset the block, so it lasts until the end of the test year.

**An order the broker has no record of** freezes the system. After you have looked at the broker, `/resume` closes that order as never arrived.

**`/stop` also cancels orders that already wait at the broker.** Any other freeze changes nothing there: unfilled limit orders expire by themselves at 09:30 (late exits after the same 25 minutes), market orders at 17:00.

**Deposits and withdrawals** are excluded from drawdown, so adding money cannot hide a loss. You record each one with a command. An unrecorded one is a difference between ledger and broker and freezes the system.

**Telegram** accepts commands only from your account. Each approval button works once and only for the exact order shown. If Telegram cannot be reached, that counts as no answer: entries expire and exits go out at 09:05. The failure is logged, and you are alerted once Telegram is back.

## Settings

Settings live in three TOML files: `system.toml`, `account.toml` and one file per strategy. The stricter value always wins, so a strategy can tighten an account limit but never loosen it.

| Setting | Default | Allowed | Layer |
| --- | --- | --- | --- |
| `mode` | paper | backtest, paper, live | System |
| `run_time` | 08:00 | Any time | System |
| `order_time` | 09:05 | 09:00–17:00 | System |
| `entry_cancel_time` | 09:30 | After `order_time` | System |
| `max_daily_move_check` | 15% | 5–50% | System |
| `max_unchanged_closes` | 5 days | 2–20 | System |
| `max_history_change` | 0.01% | 0–1% | System |
| `research_unlocked` | false | true, false | System |
| `commission_rate` | 0.05% of order value | 0–5% | System |
| `commission_min_eur` | 1.25 | 0–100 | System |
| `exchange_fee_eur` | 0.20 | 0–100 | System |
| `slippage_rate` | 0.1% per side | 0–5% | System |
| `capital_cap_eur` | 1,000 | Above 0 | Account |
| `allow_short` | false | true, false | Account |
| `allow_margin` | false | true, false | Account |
| `max_gross_weight` | 1.0 | 0–1.0 without margin | Account |
| `max_effective_exposure` | 2.0 | 0–3.0 | Account |
| `max_drawdown` | 20% | 1–50% | Account |
| `daily_loss_block` | 5% | 1–20% | Account |
| `min_order_eur` | 400 | 0 or more | Account |
| `approve_entries` | true | true, false | Account |
| `approve_exits` | true | true, false | Account |
| `auto_exit_on_timeout` | true | true, false | Account |
| `vol_target` | 20% a year | 1–60% | Strategy |
| `vol_window` | 20 days | 10–250 | Strategy |
| `resize_open_positions` | false | true, false | Strategy |
| `rsi_entry` | 10 | 1–50 | Strategy |
| `exit_average` | 5 days | 2–50 | Strategy |
| `trend_average` | 200 days, or off | 50–400 | Strategy |
| `entry_limit_offset` | 1% above last close | 0–5% | Strategy |
| `exit_limit_offset` | 3% below last close | 0–10% | Strategy |

- **Documentation:** each setting has a comment in the file with its unit, range and reason.
- **Validation:** an unknown name or a value outside its range stops the program at startup.
- **Switching to live** needs both `mode = "live"` and a typed confirmation, so one edit cannot start real trading.
- **`capital_cap_eur` matters on paper too:** the system must behave as if it had €1,000, whatever balance the simulator shows. The cap limits the money put in, not profits: gains stay invested, as in the backtest.
- **`min_order_eur` applies to entries only.** In very volatile markets the sized position can fall below it, and the trade is then skipped.

## Engineering

| Area | Choice |
| --- | --- |
| Language | Python, fully typed |
| Engine | NautilusTrader, version pinned |
| Market data storage | Parquet files, queried with DuckDB |
| Ledger and trial log | SQLite |
| Broker connection | IB Gateway in a container |
| Packaging | Nix flake |
| Scheduling | systemd timer that catches up after the laptop was off |
| Secrets | sops-nix, never in either repository |
| Backup | Encrypted daily copy of the ledger to a second location |

**Two repositories.** The public one holds the framework, tests, documentation and a harmless example strategy. The private one holds real strategies, settings and research results. Trade logs stay out of both.

**Tests**

- **Unit tests** for signals, sizing, costs and every risk rule.
- **Look-ahead test:** changing future prices must not change past decisions.
- **Same decisions everywhere:** replaying a paper day in the backtester must produce the same orders.
- **Failure tests:** lost connection, duplicate message, partial fill, stale data, restart in the middle of an order.

**Documentation** in the public repository: setup guide, settings reference, how to add a strategy, and a runbook for each alert.

## Milestones

Each milestone ends with a test you can run yourself. The next one starts only after it passes.

1. **Foundation.** NautilusTrader runs on your NixOS laptop from the flake.
   - *Passes when* one command runs all tests and the example backtest.
2. **Data.** Downloads, checks, snapshots and simulated leverage work.
   - *Passes when* corrupted test data is rejected, and the simulated ETF meets the 1-point limit.
3. **Research.** The four variants, cost model, trial log and pass criteria work.
   - *Passes when* one command produces a report that states pass or fail for each criterion.
4. **Risk, approval and ledger.** The full daily run works against the simulated venue.
   - *Passes when* every row of the risk table has been triggered in a test.
5. **Paper trading.** IBKR account opened and funded, gateway connected.
   - *Passes when* two months run without an unexplained mismatch, with at least 10 completed round trips.
6. **Live with €1,000.** The system moves to a server costing up to €10 a month.
   - *Starts when* a strategy has passed and you confirm. *Review* after six months.

**RSI(2) may trade too rarely to test the plumbing.** During paper trading, a second dummy strategy therefore buys and sells one share every week. It can never run in live mode.

**Pausing a live strategy.** It pauses when its return falls outside the range that 95% of simulated periods of the same length produced. It is retired if execution problems do not explain the gap.

## Open points

| Question | Settled in | If the answer is no |
| --- | --- | --- |
| Does NautilusTrader install cleanly on NixOS? | Milestone 1 | Run it in a container |
| Is yfinance complete enough for the Xetra ETF? | Milestone 2 | One month of a paid data plan |
| Can your IBKR account buy 18MF? | Milestone 5 | Choose another 2x ETF with an affordable share price |
| Can IB Gateway log in reliably without you? | Milestone 5 | Plan a regular manual login |
| Is a suitable server available for €10 a month? | Before milestone 6 | Decide again on hosting |

**Tax:** the ledger exports every trade in EUR. The export is a working aid, not a finished tax report, and the treatment of a foreign broker account should be confirmed with a tax adviser.

## Sources

- [IBKR: paper account needs an approved and funded live account](https://www.interactivebrokers.com/docs/tws-api/doc/notes-limitations/tws-api-limitations)
- [IBKR: no fractional orders through the API except crypto and forex](https://www.interactivebrokers.com/docs/general/order-types/notes-limitations/introduction)
- [IBKR: market data subscriptions for API users](https://www.interactivebrokers.com/docs/third-party-integrations/general-third-party-frequently-asked-questions)
- [IBKR Ireland: European stock and ETF commissions](https://www.interactivebrokers.ie/en/pricing/commissions-stocks-europe.php?re=europe)
- [NautilusTrader: live trading](https://nautilustrader.io/docs/latest/concepts/live/) and [Interactive Brokers adapter](https://nautilustrader.io/docs/latest/integrations/interactive_brokers/)
- [justETF: Amundi MSCI USA Daily (2x)](https://www.justetf.com/en/etf-profile.html?isin=FR0010755611)

The RSI(2) rule, the exchange-fee assumption and the tool choices without a link come from general knowledge and are checked during the milestones.
