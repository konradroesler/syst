# Progress

**Current milestone:** 2, Data
**Next step:** Konrad decides on the formula of the simulated ETF (first open question), then finish task 9

## Milestones

A milestone is ticked only after Konrad has run its acceptance test.

- [x] **1 Foundation:** one command runs all tests and the example backtest on the NixOS laptop
- [ ] **2 Data:** corrupted test data is rejected; the simulated ETF stays within 1 percentage point a year of the real one
- [ ] **3 Research:** one command produces a report with pass or fail for each criterion
- [ ] **4 Risk, approval, ledger:** every row of the spec's risk table has been triggered in a test
- [ ] **5 Paper:** two months without an unexplained mismatch, at least 10 completed round trips
- [ ] **6 Live:** a strategy has passed and Konrad has confirmed

## Current tasks

Milestone 2. In order; each is one reviewable change with its tests.

- [x] 1. Dependencies: add the approved packages, and check that they resolve together with NautilusTrader's `ib` extra (it pins `protobuf`)
- [x] 2. Price types and Parquet snapshots: raw downloads are append-only, each with source, download time and content hash; a snapshot ID names an exact set of them
- [x] 3. Research lock: the research loader refuses 2024-2026 unless unlocked; tested with invented data
- [x] 4. Checks: missing days, zero or negative prices, moves above `max_daily_move_check`, stale values, changed history; one corrupted fixture per check must be rejected
- [x] 5. Downloaders behind one interface: yfinance (S&P 500 price and total return, 18MF), ECB (EUR/USD), FRED (overnight rate); tests use invented responses, never the network
- [x] 6. `just download`: fetch, check, store, print a summary without prices; a failed check exits with an error
- [x] 7. Answer from the first real download: is yfinance complete enough for 18MF?
- [x] 8. Simulated leverage: the spec's formula and EUR conversion as pure functions, tested against hand-calculated values
- [ ] 9. Fit the financing spread on 2009-2016, test the annualised gap on 2017-2023, and report each year (`just check-simulation`)
- [x] 10. Feed stored prices into the backtest engine, keeping the synthetic example
- [x] 11. Settings, `docs/settings.md` and a runbook entry for each data alert

Acceptance: `just check` rejects every corrupted fixture; `just check-simulation` passes the 1-point limit.

## Open questions

- **Blocks milestone 2:** the simulated ETF fails its test with the spec's formula (+3.37 points a year on 2017-2023, limit 1). The real fund tracks a EUR index: it doubles the return measured in EUR and borrows at the EUR overnight rate over calendar days / 360 (MSCI methodology, August 2021). On 2010-2016 its measured currency exposure is about 2, not 1. Change the formula in the spec?
- The spec fits the spread from the 2009 launch, but Yahoo has Xetra prices only from March 2010. Accept the later start?
- Konrad to confirm the entries in `config/data_review.toml`.
- Settings not in the spec's table: `max_unchanged_closes`, `max_history_change`, `research_unlocked`. Add them?
- Should the public spec include the strategy section?

## Decisions

Newest first: date, decision, reason.

- 2026-12-28: yfinance is good enough for 18MF: complete for 2017-2023; before that 59 days are missing and prices before 2013 need a split correction
- 2026-12-28: FRED and ECB are downloaded with `curl`, because FRED drops connections from Python clients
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

- 2026-12-28: Data storage, checks, downloaders, research lock and simulation test built. `just check-simulation` fails, see open questions. Stored prices run through the engine in a test, but there is no command for it until the trial log exists (milestone 3). Untested: `--include-locked`.
- 2026-12-28: Milestone 2 planned, spec updated, data packages added. They also work with the `protobuf` version the IBKR extra needs. Untested: any real download.
- 2026-12-28: Milestone 1 accepted by Konrad.
- 2026-12-28: Flake, `just check`, example strategy and backtest on synthetic prices, with minimal sizing, risk and approval stages. Untested: more than one instrument in the engine, real data, IBKR. Trial log is still missing (milestone 3).
- 2026-12-27: Spec v0.1, `CLAUDE.md` and `PROGRESS.md` written. No code yet.
