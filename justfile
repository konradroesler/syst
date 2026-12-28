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

# Apply formatting and safe lint fixes
fix:
    ruff check --fix .
    ruff format .
