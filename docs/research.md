# How to run and read research

`research_command` in `src/trading/research/command.py` does a whole run. The commands below are
in the `justfile` of the repository that holds the strategies.

| Command | Prices | Trial log |
| --- | --- | --- |
| `just rehearse` | invented | `data/rehearsal.sqlite`, never counts |
| `just research` | real, up to 2023 | `data/trials.sqlite`, every combination counts |
| `just open-locked "<variant>"` | real, 2024-2026 as well | the same, and the opening is used up |

Rehearse first. A real run needs committed code in all repositories, and stops otherwise.

**Back up `data/trials.sqlite`.** It is not in git. Without it the number of trials is lost, and
the Deflated Sharpe would look better than it is. `just trials` lists its content.

With `--trial-export <folder>`, every real run also copies each trial to a text file: settings, code
version, data, result and daily returns. Keep the folder in the private repository and commit it
with the report. Before each real run the files are compared with the log, so a run stops if the
log was lost or changed.

## How a run works

1. Every combination of the grid runs through every year since 1999. Each year starts with the
   full account and no position.
2. Each test year (2007-2023) uses the settings with the best Sharpe ratio on all earlier years.
3. The test years are joined, and the five criteria are checked on the result.

## The table

| Column | Meaning |
| --- | --- |
| Return/yr | Yearly growth after all costs |
| Sharpe | Yearly, above the euro overnight rate. Uninvested cash earns nothing |
| Max DD | Largest fall from an earlier peak, on daily closes |
| Orders | Filled orders in the test years. A round trip is two |
| Unfilled | Entries cancelled because the price opened above the limit |

`hold ...` is buying once at the start of the test years and keeping it.

## The criteria

| Criterion | Read it as |
| --- | --- |
| 1 better than holding | Higher Sharpe **and** smaller drawdown than holding the same ETF and the index |
| 2 doubled costs | Still profitable if every cost is twice as high |
| 3 Deflated Sharpe | Probability that the true Sharpe is above what the best of that many worthless strategies would reach by luck. It must be above 0.95 |
| 4 settings moved | Still profitable with each grid setting one value up or down. The worst case is shown |
| 5 locked years | LOCKED until opened, which counts as not passed |

How high luck alone reaches depends on the number of trials and on how much their Sharpe ratios
differ. Both are taken from every combination in the log, not only from the current batch, so that
splitting research into small batches does not make passing easier.

The Deflated Sharpe assumes independent daily returns and independent trials. Neighbouring
settings are strongly correlated, so counting them all is strict.

If nothing passes, do not change the grid until something does. Every new attempt is counted, and
the test years have been seen.

## Opening the locked years

Possible for one variant, once. Only the user does this.

1. The variant has passed criteria 1 to 4.
2. Run `just download --include-locked` after the last trading day of 2026. Review failed checks
   as usual; the entries go in `config/data_review.toml`.
3. Set `research_unlocked = true` in `config/system.toml` and commit it.
4. Run `just open-locked "<variant>"` with the exact name from the report.

The variant uses the settings with the best Sharpe ratio on all years to 2023, unchanged for
2024-2026. The choice is written to the trial log before any locked price is loaded. From then on
every other variant and every other setting is refused. Repeating the same one is allowed, so a
crash does not waste the opening.
