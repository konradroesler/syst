# Progress

**Current milestone:** 3, Research (planned)
**Next step:** Konrad answers the milestone 3 questions below, then task 1

## Milestones

A milestone is ticked only after Konrad has run its acceptance test.

- [x] **1 Foundation:** one command runs all tests and the example backtest on the NixOS laptop
- [x] **2 Data:** corrupted test data is rejected; the simulated ETF stays within 1 percentage point a year of the real one
- [ ] **3 Research:** one command produces a report with pass or fail for each criterion
- [ ] **4 Risk, approval, ledger:** every row of the spec's risk table has been triggered in a test
- [ ] **5 Paper:** two months without an unexplained mismatch, at least 10 completed round trips
- [ ] **6 Live:** a strategy has passed and Konrad has confirmed

## Current tasks

Milestone 3, draft. In order; each is one reviewable change with its tests. Tasks 1 to 9 use invented prices only: no variant runs on real prices before the rules in task 10 are fixed.

- [ ] 1. Trial log in SQLite: every backtest is recorded with settings, code version, data snapshot, daily returns and result, or the error if it failed. No way to delete a trial; uncommitted code is refused on real data
- [ ] 2. Signals from one series, trades in another: the strategy sees the S&P 500 and the pipeline trades the ETF. Look-ahead test across the New York and Xetra calendars
- [ ] 3. Price history for the traded ETF: simulated and real prices joined in March 2010, with believable opening prices before that (question 2)
- [ ] 4. Volatility scaling in the sizing stage: `vol_target`, `vol_window`
- [ ] 5. RSI(2) with the optional trend filter, checked against hand-calculated values
- [ ] 6. Metrics: Sharpe above the euro overnight rate, maximum drawdown, Deflated Sharpe; checked against published examples
- [ ] 7. Benchmarks: holding the same ETF and the unleveraged index, with the same costs and account size
- [ ] 8. Walk-forward runner: settings are chosen on past years only and applied to the next year
- [ ] 9. The five pass criteria, and `just research`: one report with pass or fail for each criterion and variant. Criterion 5 shows LOCKED and counts as not passed
- [ ] 10. Fix the rules in the spec and commit them: settings grid, first test year, selection rule. Then run A to D once
- [ ] 11. Opening the locked years: allowed for one chosen variant, once, and recorded in the trial log. Built and tested with invented data, not used
- [ ] 12. Docs: how to add a strategy, how to read the report

Acceptance: `just research` states pass or fail for each criterion.

Not covered: the drawdown and daily-loss limits arrive in milestone 4 and can change results, so the chosen variant is run again then.

## Open questions

1. Where do RSI(2), its settings and the results live? `CLAUDE.md` keeps real strategies out of this repository, but the spec describes this one publicly.
2. S&P 500 opening prices on Yahoo equal the previous close until about 2007, so "fill at the next US open" would trade at the signal price. Take the overnight move from SPY, whose opens are believable since 1998?
3. What do the 1x variants A and B trade? The spec names no 1x ETF.
4. How is "real account size" applied over 20 years?
5. Settings grid and walk-forward periods?
6. Which runs count as trials for the Deflated Sharpe?

## Decisions

Newest first: date, decision, reason.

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

- 2026-12-29: Milestone 2 accepted by Konrad. Milestone 3 drafted.
- 2026-12-29: Formula corrected and committed before the repeat test. `just check-simulation` passes: gap +0.02 points a year on 2017-2023, spread 0.92%. Single years are off by up to 4 points in the test period.
- 2026-12-28: Data storage, checks, downloaders, research lock and simulation test built. `just check-simulation` fails, see open questions. Stored prices run through the engine in a test, but there is no command for it until the trial log exists (milestone 3). Untested: `--include-locked`.
- 2026-12-28: Milestone 2 planned, spec updated, data packages added. They also work with the `protobuf` version the IBKR extra needs. Untested: any real download.
- 2026-12-28: Milestone 1 accepted by Konrad.
- 2026-12-28: Flake, `just check`, example strategy and backtest on synthetic prices, with minimal sizing, risk and approval stages. Untested: more than one instrument in the engine, real data, IBKR. Trial log is still missing (milestone 3).
- 2026-12-27: Spec v0.1, `CLAUDE.md` and `PROGRESS.md` written. No code yet.
