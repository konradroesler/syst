# syst

A personal, experimental trading system for daily prices: research, backtests and, later, paper
and live trading with the same strategy code. It is written in Python on
[NautilusTrader](https://nautilustrader.io) and packaged with Nix.

**It has never traded, neither with real money nor on a paper account.** There is no connection to
a broker yet.

## Status

| Part | State |
| --- | --- |
| Data download, checks and snapshots | Works, with free daily data |
| Backtests, walk-forward research and a log of every trial | Works |
| Risk limits, approval and ledger | Built, tested against a simulated broker only |
| Telegram approval | Built, never used with the real Telegram |
| Interactive Brokers, paper trading | Planned |
| Live trading | Planned, and only if a strategy passes the criteria in the spec |

[PROGRESS.md](PROGRESS.md) has the details, including what is untested.

## Who made this

Claude, an AI model by Anthropic, writes the code, tests and documentation. The repository owner
sets the goals and rules, reviews the work, runs each milestone's acceptance test and decides
whether real money is ever used. The trading engine is NautilusTrader, not part of this project.

## What is in it

```text
Market data -> Strategy -> Sizing -> Risk check -> Approval -> Execution -> Ledger
```

- A strategy only says what it wants to hold and why. The other stages are shared.
- Every order has to pass the risk check, which can reduce or block it.
- If the ledger and the broker disagree, all orders stop until a person has looked at it.
- Research rules are fixed in advance: costs are always included, every trial is counted, and the
  most recent years stay locked.

The only strategy here is a simple moving-average example. Other strategies and their results are
kept in a private repository. This one makes no claim that any strategy is profitable.

## Try it

You need Nix with flakes, on x86-64 Linux. It has only been used on one NixOS laptop.

```sh
nix develop            # development shell
just check             # format, lint, types and all tests
just backtest example  # example strategy on invented prices
```

The example's prices are a random walk, so its result says nothing about real performance.

## Documentation

- [SPEC.md](SPEC.md): what the system should do, including parts that are not built yet
- [docs/strategies.md](docs/strategies.md): how to add a strategy
- [docs/research.md](docs/research.md): how research runs work and how to read them
- [docs/settings.md](docs/settings.md): every setting
- [docs/runbook.md](docs/runbook.md): what to do for each alert
- [CLAUDE.md](CLAUDE.md): the rules Claude works under

## Disclaimer

This is a personal project, not financial advice, and it comes without any warranty. Leveraged
ETFs can lose most of their value.
