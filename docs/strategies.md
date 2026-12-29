# How to add a strategy

A strategy only says what it wants to hold and why. Sizing, risk limits, approval, orders and
logging are shared. Real strategies belong in a private repository that depends on this one;
`src/trading/strategy/example.py` is the public example.

## 1. Settings

Subclass `StrategySettings`, which already has the volatility target, the entry limit and
`resize_open_positions`. Give every field a type and a range.

```python
class MySettings(StrategySettings, frozen=True):
    lookback_days: Annotated[int, Meta(ge=2, le=250)]
```

Write one TOML file with a value and a comment for every field. Unknown names, missing names and
values outside the range stop the program.

## 2. The decision

```python
class MyStrategy:
    def __init__(self, settings: MySettings) -> None:
        self._settings = settings

    def decide(
        self, closes: Mapping[str, Sequence[float]], positions: Mapping[str, int]
    ) -> Decision:
        ((name, held),) = positions.items()
        index = closes[SP500]
        if len(index) <= self._settings.lookback_days:
            return Decision({name: 0.0}, "not enough history")
        rising = index[-1] > index[-1 - self._settings.lookback_days]
        return Decision({name: 1.0 if rising else 0.0}, "rising" if rising else "not rising")
```

- `closes` has the completed days of every series, oldest first: the signals and the traded
  instrument. Today's opening price is never in it.
- `positions` has the instrument to trade and the shares held. Return a weight for that one only.
- Weights are fractions of equity: 1.0 is fully invested, 0.0 is flat.
- The same input must give the same answer. Do not read the clock, files or the mode, and do not
  remember anything between calls: use `positions` to know whether something is held.
- Return 0.0 when there is not enough history.

## 3. Tests

Test the decision with short, hand-made price lists: entry, no entry, hold, exit, exactly at a
threshold, and too little history. The engine's own look-ahead tests cover the rest.

## 4. Research

Describe what to try as `Variant`s: a name, the instrument (`INDEX_1X` or `ETF_2X`), the starting
settings, and a grid with the values of each setting **in ascending order**. Pass them to
`research_command`, together with every repository that holds code involved in the result.

Fix the grid before the first real run. Every combination counts in the Deflated Sharpe forever,
so a large grid makes the test harder to pass. Then follow [research.md](research.md).
