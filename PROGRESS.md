# Progress

**Current milestone:** 2, Data
**Next step:** milestone 2, task 2: price types and Parquet snapshots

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
- [ ] 2. Price types and Parquet snapshots: raw downloads are append-only, each with source, download time and content hash; a snapshot ID names an exact set of them
- [ ] 3. Research lock: the research loader refuses 2024-2026 unless unlocked; tested with invented data
- [ ] 4. Checks: missing days, zero or negative prices, moves above `max_daily_move_check`, stale values, changed history; one corrupted fixture per check must be rejected
- [ ] 5. Downloaders behind one interface: yfinance (S&P 500 price and total return, 18MF), ECB (EUR/USD), FRED (overnight rate); tests use invented responses, never the network
- [ ] 6. `just download`: fetch, check, store, print a summary without prices; a failed check exits with an error
- [ ] 7. Answer from the first real download: is yfinance complete enough for 18MF?
- [ ] 8. Simulated leverage: the spec's formula and EUR conversion as pure functions, tested against hand-calculated values
- [ ] 9. Fit the financing spread on 2009-2016, test the annualised gap on 2017-2023, and report each year (`just check-simulation`)
- [ ] 10. Feed stored prices into the backtest engine, keeping the synthetic example
- [ ] 11. Settings, `docs/settings.md` and a runbook entry for each data alert

Acceptance: `just check` rejects every corrupted fixture; `just check-simulation` passes the 1-point limit.

## Open questions

- Should the public spec include the strategy section?

## Decisions

Newest first: date, decision, reason.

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

- 2026-12-28: Milestone 2 planned, spec updated, data packages added. They also work with the `protobuf` version the IBKR extra needs. Untested: any real download.
- 2026-12-28: Milestone 1 accepted by Konrad.
- 2026-12-28: Flake, `just check`, example strategy and backtest on synthetic prices, with minimal sizing, risk and approval stages. Untested: more than one instrument in the engine, real data, IBKR. Trial log is still missing (milestone 3).
- 2026-12-27: Spec v0.1, `CLAUDE.md` and `PROGRESS.md` written. No code yet.
