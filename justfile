# Run inside `nix develop`, or as `nix develop -c just check`.

export UV_LOCKED := "1"

[private]
default:
    @just --list

# Format check, lint, types and all tests (one of them runs the example backtest)
check:
    ruff format --check .
    ruff check .
    uv run mypy
    uv run pytest

# Run selected tests, e.g. `just test tests/risk`
test *args:
    uv run pytest {{ args }}

# Backtest a strategy and print a report, e.g. `just backtest example`
backtest strategy:
    @uv run python -m trading.research.backtest {{ strategy }}

# List every logged backtest
trials *args:
    @uv run python -m trading.research.trials {{ args }}

# Download and check all series up to 2023; `--include-locked` adds the years research may not use
download *args:
    @uv run python -m trading.data.download {{ args }}

# Compare the simulated 2x ETF with the real one (milestone 2 acceptance)
check-simulation *args:
    @uv run python -m trading.research.simulation {{ args }}

# Apply formatting and safe lint fixes
fix:
    ruff format .
    ruff check --fix .
    ruff format .
