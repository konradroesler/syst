# CLAUDE.md

Daily-frequency trading system: research, backtest, paper and live trading with the same strategy code.
Python on NautilusTrader, Interactive Brokers (IBKR) as broker, packaged with Nix.

This code can trade real money. When safety and convenience conflict, choose safety.

## Status

- `PROGRESS.md` holds the current milestone, tasks, open questions and decisions. Read it at the start of every session.
- Before finishing a session, update its tasks, next step and log. Keep it short, and never put private strategy results in it.
- Never tick a milestone yourself. The user does, or tells you to.
- The spec is `SPEC.md`. Read the relevant section before changing behaviour.
- If code and spec disagree, stop and ask. Do not silently change either one.

Milestones: 1 Foundation, 2 Data, 3 Research, 4 Risk/approval/ledger, 5 Paper, 6 Live.
Work only on the current one. The user runs its acceptance test and decides whether it passes.
Exception: researching new strategies is allowed at any time, because it needs only milestones 1 to 3.

## Commands

Milestone 1 creates these. Until one exists, say so instead of assuming it works.

```sh
nix develop                # development shell
just check                 # format check, lint, types, all tests: run before calling work done
just test <path>           # selected tests
just backtest <strategy>   # backtest and report
```

## Layout

```
src/trading/
  data/        download, validation, snapshots
  strategy/    strategy interface and the public example
  sizing/      target weights -> whole shares
  risk/        limits; the only path to an order
  approval/    Telegram approval
  execution/   orders, IBKR and simulated venues
  ledger/      event log, positions, trade export
  research/    trial log, metrics, reports
  config/      settings schema and loading
config/        documented example TOML files
tests/         mirrors src/trading/
docs/          settings reference, runbook
```

## Architecture rules

- Order path: data -> strategy -> sizing -> risk -> approval -> execution -> venue. Never skip a stage.
- Strategies return signed target weights and a reason. They never size positions, place orders, or know which mode they run in.
- Backtest, paper and live differ only in venue, clock and approval. No `if live:` in strategy, sizing or risk code.
- The core is generic. Long-only, ETF and leverage rules belong in settings or instrument definitions.
- Effective exposure = weight x the instrument's leverage factor. Check it as well as gross weight.
- Use NautilusTrader's own features before writing a replacement.

## Safety rules

Never weaken one of these to make a test pass or a feature work.

1. Never run live mode, connect to a live account, or place a real order. Only the user does.
2. Live needs both `mode = "live"` and a typed confirmation. Never bypass or automate the confirmation.
3. Every order passes the risk check, automatic exits included.
4. Precedence: freeze > risk limits > approval > strategy.
5. If the ledger and broker disagree, or an unexpected error occurs, freeze and alert. Do not guess or auto-correct.
6. Never resend an order whose status is unknown. Query the broker first.
7. Without an answer, entries expire and exits go out automatically, unless the system is frozen.
8. The weekly dummy strategy must be impossible to run in live mode.
9. Never swallow an exception in risk, execution or ledger code.

Changes to `risk/`, `execution/`, `approval/` or any risk default need a failing test first, and an explicit mention in your summary.

## Research rules

- No look-ahead: a decision for day *t* uses only data available before the order is sent on day *t*.
- Every backtest is logged with settings, code version and data snapshot. Never delete or skip trials.
- **Do not load, plot or evaluate 2024-2026 data in research** until the user unlocks it. It is opened once.
- Always include commission, slippage, whole shares and the real account size.
- Report failures plainly. Never tune settings or criteria until a strategy passes.

### Researching a new strategy

Read `docs/strategies.md` and `docs/research.md` first. Strategy code, grids and results belong in `syst-private`.

1. Write down the idea, its economic reason, exact rules and grid in `syst-private/notes/<batch>.md`. The user agrees, and it is committed, before any real run.
2. Build it in `syst-private` with tests, commit, and rehearse on invented prices (`just rehearse`).
3. Remind the user to back up `data/trials.sqlite`: losing it loses the trial count.
4. Do one real run (`just research`) and report pass or fail for each criterion. Do not adjust and rerun.
5. Commit the report together with the trial export in `syst-private/trials/`.

- Test few ideas, each with about 10 combinations or fewer. The trial log is shared by all strategies, and more trials generally raise the bar for the Deflated Sharpe.
- 2007-2023 is no longer unseen. Say so when an idea is inspired by earlier results: the log cannot correct for that.
- 2024-2026 opens once, for one variant across all strategies. Never suggest opening it just to look.
- Prefer strategies that trade rarely: at EUR 1,000 the minimum commission weighs heavily.
- Supported now: daily, long-only, one instrument (`INDEX_1X` or `ETF_2X`), signals from S&P 500 closes and the instrument's own closes. Strategies see no dates. Other signals, calendar rules or several instruments at once need framework changes: ask first.

## Settings

- Every tunable value lives in TOML (`system.toml`, `account.toml`, one file per strategy), not in code.
- Each setting has a type, default, unit, allowed range and a comment explaining why.
- Unknown names and out-of-range values stop the program at startup.
- The stricter value wins: a strategy may tighten an account limit, never loosen it.
- When adding or changing a setting, update the schema, example file, settings reference and tests together.

## Code conventions

- Fully typed Python. Small pure functions for signals, sizing and risk; I/O at the edges.
- `Decimal` for money, prices and quantities in orders and the ledger. Floats are fine for research statistics.
- Timezone-aware datetimes only: store UTC, schedule in `Europe/Berlin`. Take time from an injected clock, never `datetime.now()`.
- Put units in names where unclear: `min_order_eur`, `vol_window_days`.
- Raw downloads and ledger events are append-only.
- Tests never use the network, a broker or real credentials. Seed all randomness.
- Ask before adding a dependency. Pin NautilusTrader, and read the docs for the pinned version, not from memory.

## Public repository

This repository is public. Never commit:

- credentials, tokens, account numbers or Telegram IDs
- real strategies, their settings or research results (these go in the private repository)
- trade logs or ledger files (these go in neither repository)
- downloaded market data

Use obviously fake values in examples and fixtures. Never ask the user to paste a secret into the chat.

## Working with the user

- Claude writes the code, tests and docs. The user reviews, so keep changes small and explain non-obvious choices.
- The user knows probability theory well: state statistical assumptions precisely, skip the basics.
- Ask before changing the spec, a risk default, a pass criterion or a public interface.
- Finish with: what changed, what you tested, what is untested, and what the user should check.
- Commit or push only when asked.
