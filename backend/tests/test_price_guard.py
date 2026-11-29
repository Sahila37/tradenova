"""Run:  python tests/test_price_guard.py   (from the backend folder). Plain asserts."""
import os
import sys
from datetime import datetime
from decimal import Decimal as D

import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from app.market_data import IST, completed_only  # noqa: E402
from app.price_guard import PriceGuardError, check_near_market  # noqa: E402


def refused(fn):
    try:
        fn()
    except PriceGuardError as e:
        return str(e)
    return None


def test_fake_entry_is_refused():
    # the loophole: market 120, typed entry 100 and target 110 would book an instant +20 profit
    why = refused(lambda: check_near_market(100, D("120"), "Entry price"))
    assert why and "16.7% away" in why and "120.00" in why
    print("ok  an entry far from the market is refused, with the real price in the message")


def test_near_entry_is_accepted():
    assert check_near_market(D("119.50"), D("120")) == D("119.50")
    assert check_near_market(D("122.40"), D("120")) == D("122.40")      # exactly 2% above
    assert refused(lambda: check_near_market(D("122.50"), D("120")))     # just over 2%
    assert refused(lambda: check_near_market(D("117.50"), D("120")))     # just over 2% below
    print("ok  within 2% of the latest price is accepted, just outside is refused")


def test_no_market_price_means_no_paper_trade():
    for m in (None, 0, D("0"), -5):
        assert "No market price" in (refused(lambda m=m: check_near_market(100, m)) or "")
    print("ok  no market price: refused, never guessed")


def test_float_prices_are_handled():
    assert check_near_market(2450.5, 2455.25) == D("2450.5")
    print("ok  float and Decimal inputs both work")


def _df(last_day):
    idx = pd.to_datetime(["2026-10-29", "2026-10-30", last_day])
    return pd.DataFrame({"close": [1.0, 2.0, 3.0]}, index=idx)


def at(y, mo, d, h, mi):
    return datetime(y, mo, d, h, mi, tzinfo=IST)


def test_today_bar_dropped_during_session():
    df = _df("2026-11-02")                                               # Monday
    assert len(completed_only(df, at(2026, 11, 2, 11, 0))) == 2          # mid-session: unfinished bar dropped
    assert len(completed_only(df, at(2026, 11, 2, 15, 59))) == 2         # still before 16:00
    assert len(completed_only(df, at(2026, 11, 2, 16, 0))) == 3          # final from 16:00
    print("ok  today's unfinished bar is ignored until 16:00 IST")


def test_other_days_untouched():
    df = _df("2026-10-30")                                               # last bar is an older day
    df = df.iloc[[0, 1]]
    assert len(completed_only(df, at(2026, 11, 2, 11, 0))) == 2          # market holiday / pre-open: nothing dropped
    df2 = _df("2026-11-01")                                              # Sunday bar can't exist; never dropped on weekends
    assert len(completed_only(df2, at(2026, 11, 1, 11, 0))) == 3
    assert len(completed_only(df.iloc[0:0], at(2026, 11, 2, 11, 0))) == 0
    print("ok  older bars, weekends and empty frames are left alone")


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
    print("all price-guard tests passed")
