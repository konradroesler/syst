# Progress

**Current milestone:** 3, Research
**Next step:** Konrad answers the questions below, then task 10: the one real run

## Milestones

A milestone is ticked only after Konrad has run its acceptance test.

- [x] **1 Foundation:** one command runs all tests and the example backtest on the NixOS laptop
- [x] **2 Data:** corrupted test data is rejected; the simulated ETF stays within 1 percentage point a year of the real one
- [ ] **3 Research:** one command produces a report with pass or fail for each criterion
- [ ] **4 Risk, approval, ledger:** every row of the spec's risk table has been triggered in a test
- [ ] **5 Paper:** two months without an unexplained mismatch, at least 10 completed round trips
- [ ] **6 Live:** a strategy has passed and Konrad has confirmed

## Current tasks

Milestone 3. In order; each is one reviewable change with its tests. Tasks 1 to 9 use invented prices only: no variant runs on real prices before task 10.

- [x] 1. Trial log in SQLite: every backtest is recorded with settings, code version, data snapshot, daily returns and result, or the error if it failed. No way to delete a trial; uncommitted code is refused on real data
- [x] 2. Signals from one series, trades in another: the strategy sees the S&P 500 and the pipeline trades the ETF. Look-ahead test across the New York and Xetra calendars
- [x] 3. Price history for the traded ETF: simulated and real prices joined in March 2010, with believable opening prices before that (SPY's overnight move)
- [x] 4. Volatility scaling in the sizing stage: `vol_target`, `vol_window`
- [x] 5. RSI(2) with the optional trend filter, checked against hand-calculated values
- [x] 6. Metrics: Sharpe above the euro overnight rate, maximum drawdown, Deflated Sharpe; checked against published examples
- [x] 7. Benchmarks: holding the same ETF and the unleveraged index, with the same costs and account size
- [x] 8. Walk-forward runner: settings are chosen on past years only and applied to the next year
- [x] 9. The five pass criteria, and `just research`: one report with pass or fail for each criterion and variant. Criterion 5 shows LOCKED and counts as not passed
- [ ] 10. Run A to D once, by the rules already fixed in the spec
- [ ] 11. Opening the locked years: allowed for one chosen variant, once, and recorded in the trial log. Built and tested with invented data, not used
- [ ] 12. Docs: how to add a strategy, how to read the report

Acceptance: `just research` states pass or fail for each criterion.

Not covered: the drawdown and daily-loss limits arrive in milestone 4 and can change results, so the chosen variant is run again then.

## Open questions

To settle before the real run (task 10), because they affect results:

1. `resize_open_positions` is a new setting, off by default: position size is set at entry and then kept. Daily resizing would pay the minimum commission for small orders. Add it to the spec?
2. Entries are limit orders 1% above the last close (`entry_limit_offset`), so an entry that opens higher is cancelled. The spec's cost section only says "at the next open". Clarify it there?
3. Criterion 4 moves each grid setting to its neighbour in the grid, for all test years at once. At the edge of the grid it stays. Settings without a grid (`vol_target`, `vol_window`, `entry_limit_offset`) are not moved. Is that the intended meaning?
4. The holding benchmarks buy once in 2007 and are not restarted every year, because a yearly restart would charge them for trades a holder never makes. Agreed?

## Decisions

Newest first: date, decision, reason.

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

- 2026-12-29: Milestone 2 accepted by Konrad. Milestone 3 planned, research rules fixed in the spec, trial log built (`just trials`). Tasks 2 to 9 done: engine, price history, metrics, walk-forward, criteria; RSI(2) and `just research` are in `syst-private`. No variant has run on real prices.
- 2026-12-29: Formula corrected and committed before the repeat test. `just check-simulation` passes: gap +0.02 points a year on 2017-2023, spread 0.92%. Single years are off by up to 4 points in the test period.
- 2026-12-28: Data storage, checks, downloaders, research lock and simulation test built. `just check-simulation` fails, see open questions. Stored prices run through the engine in a test, but there is no command for it until the trial log exists (milestone 3). Untested: `--include-locked`.
- 2026-12-28: Milestone 2 planned, spec updated, data packages added. They also work with the `protobuf` version the IBKR extra needs. Untested: any real download.
- 2026-12-28: Milestone 1 accepted by Konrad.
- 2026-12-28: Flake, `just check`, example strategy and backtest on synthetic prices, with minimal sizing, risk and approval stages. Untested: more than one instrument in the engine, real data, IBKR. Trial log is still missing (milestone 3).
- 2026-12-27: Spec v0.1, `CLAUDE.md` and `PROGRESS.md` written. No code yet.
