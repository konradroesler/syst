# Progress

**Current milestone:** 4, Risk, approval, ledger (built, waiting for acceptance)
**Next step:** Konrad runs the milestone 4 acceptance test: `just check-risk`

## Milestones

A milestone is ticked only after Konrad has run its acceptance test.

- [x] **1 Foundation:** one command runs all tests and the example backtest on the NixOS laptop
- [x] **2 Data:** corrupted test data is rejected; the simulated ETF stays within 1 percentage point a year of the real one
- [x] **3 Research:** one command produces a report with pass or fail for each criterion
- [ ] **4 Risk, approval, ledger:** every row of the spec's risk table has been triggered in a test
- [ ] **5 Paper:** two months without an unexplained mismatch, at least 10 completed round trips
- [ ] **6 Live:** a strategy has passed and Konrad has confirmed

## Current tasks

Milestone 4. In order; each is one reviewable change. Everything in `risk/`, `approval/` and `execution/` starts with a failing test. No real broker and no real money: orders go to a simulated broker.

- [x] 1. Decide how the daily run executes orders: try NautilusTrader's live node with its simulated execution, including restart, reconciliation and order queries. Use it if it covers the risk table, otherwise put a small broker interface around it. Write down the decision
- [x] 2. One shared function for a day's decision (strategy, sizing, risk), used by the backtest and the daily run. Test: replaying a day gives the same orders
- [x] 3. Ledger in SQLite: append-only events for decisions, proposals, answers, orders, fills, deposits, freezes; positions and cash are derived from them
- [x] 4. Simulated broker that can fail on request: lost connection, unknown order status, duplicate message, partial fill, wrong position
- [x] 5. Orders that cannot be sent twice: the intention is written to the ledger first, with a fixed order ID; after a restart or disconnect the broker is asked before anything else
- [x] 6. Reconciliation of ledger and broker, before and after trading. A difference freezes the system
- [x] 7. Freeze: survives restarts, stops all orders including automatic exits, and is lifted only by Konrad after reconciliation succeeds
- [x] 8. Drawdown and daily-loss limits, with deposits and withdrawals excluded; the same code in the backtest
- [x] 9. Approval rules without Telegram: expiry of entries, reminders and automatic exits, each approval valid once and only for the exact order; the risk check runs again before sending
- [x] 10. Telegram: proposals with buttons, `/stop`, `/resume`, alerts and the daily summary; accepts one account only. Tests use a fake server
- [x] 11. The daily run from 08:00 to 09:45 with an injected clock: late start, missed days, failed data check, software error. The time and approval settings of the spec
- [x] 12. Trade export in EUR
- [x] 13. One test for every row of the risk table, listed by name; a runbook entry for each alert

Acceptance: `just check-risk` lists every row of the risk table with the test that triggered it.

Not covered: IBKR, the systemd timer, backups and the weekly dummy strategy come in milestone 5.

## Open questions

Chosen while building milestone 4, not stated in the spec. Add them to it?

1. `capital_cap_eur` limits deposits, not profits: a EUR 1,000,000 paper account trades like one with EUR 1,000, and gains stay invested as in the backtest.
2. `/stop` also cancels orders that already wait at the broker. Any other freeze leaves them; they expire there at 09:30, or at 17:00 for market orders.
3. An exit in a late run (after 09:05) goes out at once, without time to reject it.
4. An order the broker has no record of freezes the system. `/resume` then closes it as never arrived.
5. After a failed data check, exits are still decided, on the last good data.

## Decisions

Newest first: date, decision, reason.

- 2026-12-29: The daily run uses a small broker interface instead of NautilusTrader's live node. Its sandbox client always reports no orders, fills and positions and forgets everything on restart, so unknown orders and reconciliation could not be tested. Its live engine can also create orders to align positions, which the spec forbids. IBKR goes behind the same interface in milestone 5
- 2026-12-29: Drawdown exits cannot be rejected; backtests stay out for the rest of the test year; deposits are recorded by command; own Telegram client on the standard library; an unreachable Telegram counts as no answer
- 2026-12-29: Only a variant that passed criteria 1 to 4 may open the locked years, with its settings from 1999-2023
- 2026-12-29: Position size is kept after entry, entries above their limit are cancelled, criterion 4 moves only grid settings, and benchmarks buy once. In the spec before the real run
- 2026-12-29: RSI(2), its settings and results live in a private repository, `syst-private`; the framework stays here
- 2026-12-29: Before 2010, opening prices use SPY's overnight move, because Yahoo's S&P 500 opens equal the previous close until about 2007
- 2026-12-29: Walk-forward grid and years, 1x cost, yearly restart at EUR 1,000 and trial counting fixed in the spec before any run
- 2026-12-29: Simulated ETF leverages the EUR return, borrows at the euro overnight rate and counts calendar days, because the fund's benchmark does. FRED is no longer needed
- 2026-12-29: The spread fit starts in March 2010, the first Xetra price on Yahoo
- 2026-12-29: Entries in `config/data_review.toml` accepted; the three data settings are in the spec
- 2026-12-28: yfinance is good enough for 18MF: complete for 2017-2023; before that 59 days are missing and prices before 2013 need a split correction
- 2026-12-28: The ECB is downloaded with `curl`, because Python's requests library timed out on it
- 2026-12-28: `just download` stops at the end of 2023 unless `--include-locked` is given, so locked years are not even stored by accident
- 2026-12-28: Simulated ETF: spread fitted on 2009-2016, 1-point limit applied to 2017-2023, so the test is out of sample and 2024-2026 stays locked
- 2026-12-28: The 1-point limit includes the S&P 500 / MSCI USA gap, because the backtest has it too
- 2026-12-28: EUR history starts in 1999, when the euro does
- 2026-12-28: `yfinance`, `duckdb` and `exchange-calendars` approved for milestone 2
- 2026-12-28: Cost settings added to the spec's settings table (system layer), because every backtest needs them
- 2026-12-28: NautilusTrader 1.231.0 runs natively on NixOS, no container; 2.0 is still a release candidate
- 2026-12-28: Nix provides Python and tools, `uv.lock` pins Python packages, because NautilusTrader is not in nixpkgs
- 2026-12-27: Free data only in version 1, because IBKR price history needs a paid subscription
- 2026-12-27: IBKR, NautilusTrader and leveraged ETFs as the starting point

## Log

Newest first, one or two lines per session: what changed, what is untested.

- 2026-12-29: Milestone 4 built. The daily run gives the same trades as the backtest on 110 invented days. Untested: the real Telegram, a real broker, and real downloads inside the daily run. There is no command yet that starts a daily run; it comes with IBKR in milestone 5. The backtest now applies the drawdown and daily-loss limits, so a repeated research run gives other numbers than the logged one.
- 2026-12-29: Milestone 3 accepted by Konrad. Milestone 4 drafted.
- 2026-12-29: Milestone 2 accepted by Konrad. Milestone 3 planned, research rules fixed in the spec, trial log built (`just trials`). Tasks 2 to 9 done: engine, price history, metrics, walk-forward, criteria; RSI(2) and `just research` are in `syst-private`. The real run (task 10) is done; its report is in `syst-private`. Opening the locked years is built and tested with invented data, never used. Untested: `just download --include-locked`.
- 2026-12-29: Formula corrected and committed before the repeat test. `just check-simulation` passes: gap +0.02 points a year on 2017-2023, spread 0.92%. Single years are off by up to 4 points in the test period.
- 2026-12-28: Data storage, checks, downloaders, research lock and simulation test built. `just check-simulation` fails, see open questions. Stored prices run through the engine in a test, but there is no command for it until the trial log exists (milestone 3). Untested: `--include-locked`.
- 2026-12-28: Milestone 2 planned, spec updated, data packages added. They also work with the `protobuf` version the IBKR extra needs. Untested: any real download.
- 2026-12-28: Milestone 1 accepted by Konrad.
- 2026-12-28: Flake, `just check`, example strategy and backtest on synthetic prices, with minimal sizing, risk and approval stages. Untested: more than one instrument in the engine, real data, IBKR. Trial log is still missing (milestone 3).
- 2026-12-27: Spec v0.1, `CLAUDE.md` and `PROGRESS.md` written. No code yet.
