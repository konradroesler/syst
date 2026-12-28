# Runbook

What to do for each alert.

## Data check failed

`just download` ends with `No snapshot` and exits with an error. The download is kept under
`data/raw/`, but nothing uses it: the last good snapshot stays the current one.

Look at the reported days first, for example on another exchange or website. Then:

| Check | Usual cause | What to do |
| --- | --- | --- |
| `missing_day` at the end | The source is late | Run it again later |
| `missing_day` in the past | A gap at the source, or a wrong holiday in the calendar | Accept it if the days do not matter |
| `duplicate_day`, `bad_price` | Broken data | Run it again; do not accept it |
| `daily_move` | A split that was not adjusted | Add a `[[split]]` |
| `daily_move` | A real crash or rebound | Accept it, after comparing with a second source |
| `stale` | The source stopped updating | Compare with a second source |
| `changed_history` | A new split, so all older prices were rescaled | Accept it once you have confirmed the split |
| `changed_history` | The source corrected or damaged old prices | Compare with a second source |

Accepting means adding an `[[accepted]]` entry to `config/data_review.toml` with the days, the
number of failures and what you found. Never raise a limit in `system.toml` to get past a
single bad day.

## Download failed

An error such as `download failed` or `the source sent no rows` means a source did not answer.
Run it again later. If it keeps failing, the source has probably changed its address or format.

## `was changed after it was downloaded`

A stored file no longer matches its hash, so results based on it cannot be trusted. Restore the
file from a backup, or run `just download` again for a new snapshot.
