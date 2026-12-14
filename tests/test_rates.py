"""A taxa mostrada na tela só muda de 1 em 1 minuto e é a média dos últimos 5 minutos."""
from hunt import HuntSession


def session(start: float = 1000.0) -> HuntSession:
    return HuntSession(slug="onix", started_at=start)


def gain(s: HuntSession, xp: int, gold: int = 0) -> None:
    s.xp_ganho += xp
    s.gold_ganho += gold


def test_no_rate_before_the_first_full_minute():
    s = session()
    gain(s, 1000, 100)
    assert s.stable_rates(1059.0) is None


def test_first_minute_gives_the_hourly_rate():
    s = session()
    gain(s, 1000, 100)
    assert s.stable_rates(1060.0) == (60_000.0, 6_000.0)


def test_rate_holds_still_until_the_next_minute():
    s = session()
    gain(s, 1000)
    first = s.stable_rates(1060.0)
    gain(s, 5000)
    assert s.stable_rates(1061.0) == first
    assert s.stable_rates(1119.0) == first
    assert s.stable_rates(1120.0) == (180_000.0, 0.0)


def test_only_the_last_five_minutes_count():
    s = session()
    gain(s, 1_000_000)
    for minute in range(1, 7):
        rates = s.stable_rates(1000.0 + 60 * minute)
    assert rates == (0.0, 0.0)


def test_long_stretch_with_nobody_reading_is_averaged_over_the_whole_gap():
    s = session()
    gain(s, 1000)
    s.stable_rates(1060.0)
    gain(s, 36_000)
    assert s.stable_rates(1060.0 + 3600) == (36_000.0, 0.0)
