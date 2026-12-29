# Settings reference

Settings live in `config/`. Every setting must be present: an unknown name, a missing name or a
value outside its range stops the program at startup. "Default" is the value in the example file.

Only settings that already do something are listed. The rest of the table in `SPEC.md` is added
together with the feature it controls.

## `system.toml`

| Setting | Default | Unit | Allowed | Why |
| --- | --- | --- | --- | --- |
| `run_time` | 08:00 | Berlin time | any | Start of the daily run |
| `order_time` | 09:05 | Berlin time | 09:00 to 17:00 | Orders go out; entries without approval expire |
| `entry_cancel_time` | 09:30 | Berlin time | after `order_time` | Unfilled entries are cancelled, unfilled exits become market orders |
| `commission_rate` | 0.0005 | fraction of order value | 0 to 0.05 | IBKR's rate for European ETFs |
| `commission_min_eur` | 1.25 | EUR per order | 0 to 100 | Dominates the cost of a small order |
| `exchange_fee_eur` | 0.20 | EUR per order | 0 to 100 | Assumed, not a published price |
| `slippage_rate` | 0.001 | fraction of order value, per side | 0 to 0.05 | Expected loss against the opening price |
| `max_daily_move_check` | 0.15 | fraction per day | 0.05 to 0.5 | Larger moves are usually bad data |
| `max_unchanged_closes` | 5 | days in a row | 2 to 20 | A longer run means a source that stopped updating |
| `max_history_change` | 0.0001 | fraction | 0 to 0.01 | Tolerates rounding, not rewritten history |
| `research_unlocked` | false | | true, false | Opens 2024 and later to research, once |

An order costs `max(commission_rate x value, commission_min_eur) + exchange_fee_eur +
slippage_rate x value`, rounded up to a cent.

## `account.toml`

| Setting | Default | Unit | Allowed | Why |
| --- | --- | --- | --- | --- |
| `capital_cap_eur` | 1000 | EUR | above 0 | Starting capital of a backtest. In paper and live trading, deposits above it are ignored |
| `allow_short` | false | | true, false | Version 1 is long-only |
| `max_gross_weight` | 1.0 | fraction of equity | 0 to 1 | Above 1 would mean borrowing |
| `max_effective_exposure` | 2.0 | fraction of equity | 0 to 3 | Gross weight times leverage factor |
| `min_order_eur` | 400 | EUR | 0 or more | Avoids entries that mostly pay commission |
| `max_drawdown` | 0.20 | fraction below the highest value | 0.01 to 0.5 | Sells everything; entries stay blocked until you reset it |
| `daily_loss_block` | 0.05 | fraction in one day | 0.01 to 0.2 | Blocks entries in the next run |
| `approve_entries` | true | | true, false | Entries need your approval |
| `approve_exits` | true | | true, false | You are asked about exits and can reject them |
| `auto_exit_on_timeout` | true | | true, false | Exits without an answer go out anyway |

`min_order_eur` applies to anything that enlarges a position, never to exits. Small daily top-ups
of an existing position are therefore skipped too.

## Every file in `strategies/`

| Setting | Default | Unit | Allowed | Why |
| --- | --- | --- | --- | --- |
| `vol_target` | 0.2 | fraction a year | 0.01 to 0.6 | Smaller positions in volatile markets, never larger ones |
| `vol_window` | 20 | trading days | 10 to 250 | Days used to measure volatility |
| `resize_open_positions` | false | | true, false | Off: small daily adjustments each cost the minimum commission |
| `entry_limit_offset` | 0.01 | fraction above the last close | 0 to 0.05 | An entry that opens above it is cancelled |
| `exit_limit_offset` | 0.03 | fraction below the last close | 0 to 0.1 | Unfilled exits become market orders. May be left out |

## `strategies/example.toml`

| Setting | Default | Unit | Allowed | Why |
| --- | --- | --- | --- | --- |
| `average_days` | 20 | trading days | 2 to 400 | Short, so the example trades often |
| `target_weight` | 0.95 | fraction of equity | 0 to 1 | Keeps some cash |

## `data_review.toml`

Not settings but decisions: known errors in downloaded data, each with a reason. Both lists may be
empty. `docs/runbook.md` explains when to add an entry.

| Entry | Fields | Effect |
| --- | --- | --- |
| `[[split]]` | `series`, `before`, `divide_by`, `reason` | Divides prices before that day, on reading |
| `[[accepted]]` | `series`, `check`, `first`, `last`, `count`, `reason` | Lets up to `count` failures of one check pass in that period; if there are more, none pass |
