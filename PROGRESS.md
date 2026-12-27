# Progress

**Current milestone:** 1, Foundation (not started)
**Next step:** create the repository and the Nix flake

## Milestones

A milestone is ticked only after Konrad has run its acceptance test.

- [ ] **1 Foundation:** one command runs all tests and the example backtest on the NixOS laptop
- [ ] **2 Data:** corrupted test data is rejected; the simulated ETF stays within 1 percentage point a year of the real one
- [ ] **3 Research:** one command produces a report with pass or fail for each criterion
- [ ] **4 Risk, approval, ledger:** every row of the spec's risk table has been triggered in a test
- [ ] **5 Paper:** two months without an unexplained mismatch, at least 10 completed round trips
- [ ] **6 Live:** a strategy has passed and Konrad has confirmed

## Current tasks

- [ ] Create the repository; add `CLAUDE.md`, `PROGRESS.md` and `SPEC.md`
- [ ] Nix flake with development shell
- [ ] NautilusTrader installs and imports on NixOS (fallback: container)
- [ ] `just check`: format, lint, types, tests
- [ ] Example strategy and `just backtest`

## Open questions

- Does NautilusTrader install cleanly on NixOS?
- Should the public spec include the strategy section?

## Decisions

Newest first: date, decision, reason.

- 2026-12-27: Free data only in version 1, because IBKR price history needs a paid subscription
- 2026-12-27: IBKR, NautilusTrader and leveraged ETFs as the starting point

## Log

Newest first, one or two lines per session: what changed, what is untested.

- 2026-12-27: Spec v0.1, `CLAUDE.md` and `PROGRESS.md` written. No code yet.
