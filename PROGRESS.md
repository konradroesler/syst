# Progress

**Current milestone:** 5, Paper (planned)
**Next step:** The user answers the milestone 5 questions below and opens the IBKR account; then task 1

## Milestones

A milestone is ticked only after the user has run its acceptance test.

- [x] **1 Foundation:** one command runs all tests and the example backtest on the NixOS laptop
- [x] **2 Data:** corrupted test data is rejected; the simulated ETF stays within 1 percentage point a year of the real one
- [x] **3 Research:** one command produces a report with pass or fail for each criterion
- [x] **4 Risk, approval, ledger:** every row of the spec's risk table has been triggered in a test
- [ ] **5 Paper:** two months without an unexplained mismatch, at least 10 completed round trips
- [ ] **6 Live:** a strategy has passed and the user has confirmed

## Current tasks

Milestone 5, draft. In order; each is one reviewable change. Changes to `risk/`, `approval/` and `execution/` start with a failing test. Paper account only; Claude never logs in anywhere and never sees a credential.

For the user, who can start now because these take time:

- [ ] A. Open and fund the IBKR account, then get the paper account
- [ ] B. Check that the account may buy the 2x ETF (18MF). If not, choose another one before task 4
- [ ] C. Create the Telegram bot with @BotFather and keep the token private

Claude:

- [ ] 1. `mode` setting. Only `paper` starts a daily run; `live` is refused until milestone 6. Paper refuses to connect to anything but a paper account
- [ ] 2. IB Gateway in a container, reachable from this laptop only, with a check whether it logs in and stays logged in without the user
- [ ] 3. Connection test that only reads: positions, cash, open orders, contract details. The user runs it against the paper account
- [ ] 4. IBKR behind the broker interface: order IDs that survive restarts, expiry at the broker, fills with their commission. Tested against a fake gateway, including every fault of the simulated broker
- [ ] 5. One paper order by hand: a command that sends one share and cancels or sells it, started by the user. Shows how paper fills, cash and commissions really arrive
- [ ] 6. Several strategies in one daily run and one ledger, each with its own instrument. The risk check sees all of them together
- [ ] 7. Weekly dummy strategy: buys one share, sells it later in the week. Impossible to run in live mode
- [ ] 8. `just paper`: the daily run with real data, IBKR and Telegram. A lock prevents two runs at once
- [ ] 9. Secrets with sops-nix and a systemd timer that catches up after the laptop was off. Built by Claude, switched on by the user
- [ ] 10. Encrypted daily backup of the ledger and the trial log, and a restore that has been tried
- [ ] 11. `just compare-day`: a paper day replayed in the backtester gives the same orders
- [ ] 12. `just paper-report`: days run and missed, mismatches, completed round trips, fills against the opening price
- [ ] 13. Setup guide from an empty machine to a running paper system
- [ ] 14. Two months of paper trading

Acceptance: `just paper-report` shows two months without an unexplained mismatch and at least 10 completed round trips.

## Open questions

1. Which strategy runs on paper?
2. How does the dummy strategy get past `min_order_eur`, which blocks a one-share entry?
3. May the IBKR part of NautilusTrader be added as a dependency (its `ib` extra, which brings IBKR's API client)?
4. Where does the backup go?
5. Do dummy trades need approval in Telegram?

## Decisions

Newest first: date, decision, reason.

- 2026-12-29: The Deflated Sharpe measures the spread of Sharpe ratios over all logged combinations, like their number. Before, the spread came only from the current batch, so small batches of similar settings could have lowered their own bar. Decided before the second batch ran
- 2026-12-29: The five choices made while building milestone 4 are in the spec: cap on deposits only, `/stop` cancels waiting orders, late exits go out at once, unknown orders freeze, exits use the last good data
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

- 2026-12-29: README added and personal name removed from all files; the ledger field is now `by_user`. No ledger file existed, so nothing had to be converted.
- 2026-12-29: Real runs export every logged trial to text files in the private repository. Strategy research continues there, next to milestone 5.
- 2026-12-29: Milestone 4 accepted by the user. Milestone 5 drafted.
- 2026-12-29: Milestone 4 built. The daily run gives the same trades as the backtest on 110 invented days. Untested: the real Telegram, a real broker, and real downloads inside the daily run. There is no command yet that starts a daily run; it comes with IBKR in milestone 5. The backtest now applies the drawdown and daily-loss limits, so a repeated research run gives other numbers than the logged one.
- 2026-12-29: Milestone 3 accepted by the user. Milestone 4 drafted.
- 2026-12-29: Milestone 2 accepted by the user. Milestone 3 planned, research rules fixed in the spec, trial log built (`just trials`). Tasks 2 to 9 done: engine, price history, metrics, walk-forward, criteria; RSI(2) and `just research` are in `syst-private`. The real run (task 10) is done; its report is in `syst-private`. Opening the locked years is built and tested with invented data, never used. Untested: `just download --include-locked`.
- 2026-12-29: Formula corrected and committed before the repeat test. `just check-simulation` passes: gap +0.02 points a year on 2017-2023, spread 0.92%. Single years are off by up to 4 points in the test period.
- 2026-12-28: Data storage, checks, downloaders, research lock and simulation test built. `just check-simulation` fails, see open questions. Stored prices run through the engine in a test, but there is no command for it until the trial log exists (milestone 3). Untested: `--include-locked`.
- 2026-12-28: Milestone 2 planned, spec updated, data packages added. They also work with the `protobuf` version the IBKR extra needs. Untested: any real download.
- 2026-12-28: Milestone 1 accepted by the user.
- 2026-12-28: Flake, `just check`, example strategy and backtest on synthetic prices, with minimal sizing, risk and approval stages. Untested: more than one instrument in the engine, real data, IBKR. Trial log is still missing (milestone 3).
- 2026-12-27: Spec v0.1, `CLAUDE.md` and `PROGRESS.md` written. No code yet.
