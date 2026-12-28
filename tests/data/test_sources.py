from datetime import date

import pandas as pd
import pytest

from trading.data.sources import parse_csv, parse_yahoo


def test_yahoo_frame_keeps_the_local_trading_day() -> None:
    frame = pd.DataFrame(
        {"Open": [1.0, 2.0], "Close": [1.5, float("nan")], "Stock Splits": [0, 3]},
        index=pd.DatetimeIndex(["2015-01-05", "2015-01-06"], tz="Europe/Berlin"),
    )
    assert parse_yahoo(frame).to_pydict() == {
        "day": [date(2015, 1, 5), date(2015, 1, 6)],
        "open": [1.0, 2.0],
        "close": [1.5, None],
        "stock_splits": [0.0, 3.0],
    }


def test_csv_blank_value_becomes_null() -> None:
    table = parse_csv("K,D,V\na,2015-01-05,1.25\na,2015-01-06,\n", day="D", value="V")
    assert table.to_pydict() == {
        "day": [date(2015, 1, 5), date(2015, 1, 6)],
        "open": [None, None],
        "close": [1.25, None],
    }


@pytest.mark.parametrize("text", ["", "D,V\n", "<html>blocked</html>", "D,V\n2015-01-05,abc\n"])
def test_unexpected_answers_are_errors(text: str) -> None:
    with pytest.raises(ValueError):
        parse_csv(text, day="D", value="V")


def test_empty_yahoo_answer_is_an_error() -> None:
    with pytest.raises(ValueError, match="no rows"):
        parse_yahoo(pd.DataFrame())
