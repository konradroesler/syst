from trading.data.synthetic import random_walk


def test_random_walk_is_reproducible_and_on_weekdays() -> None:
    prices = random_walk(seed=3, days=100)
    assert prices == random_walk(seed=3, days=100)
    assert prices != random_walk(seed=4, days=100)
    assert len(prices) == 100
    assert all(p.day.weekday() < 5 and p.open > 0 and p.close > 0 for p in prices)
