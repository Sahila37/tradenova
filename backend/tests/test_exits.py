"""Run:  python tests/test_exits.py   (from the backend folder)."""
import os
import sys
from datetime import date

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from app.exits import check_exit  # noqa: E402

D0, D1 = date(2026, 10, 19), date(2026, 10, 20)


def ck(price, pdate=D1, entry=100.0, stop=97.0, target=106.0, opened=D0):
    return check_exit(entry, stop, target, price, pdate, opened)


def test_hold_between_stop_and_target():
    assert ck(100).action == "hold" and ck(97.01).action == "hold" and ck(105.99).action == "hold"
    print("ok  between stop and target: hold")


def test_exit_at_or_beyond_levels():
    v = ck(97.0); assert (v.action, v.reason, v.price) == ("exit", "stop", 97.0)
    v = ck(106.0); assert (v.action, v.reason) == ("exit", "target")
    v = ck(94.5); assert (v.action, v.reason, v.price) == ("exit", "stop", 94.5), "a gap below the stop fills at the price seen, not at the stop"
    v = ck(109); assert (v.action, v.reason, v.price) == ("exit", "target", 109)
    print("ok  stop and target trigger on touch; fills use the price seen (gaps are not flattered)")


def test_stale_or_missing_prices_wait():
    assert ck(110, pdate=date(2026, 10, 18)).action == "wait", "a price older than the position must never close it"
    assert ck(None).action == "wait" and ck(0).action == "wait" and ck(-5).action == "wait"
    assert check_exit(100, 97, 106, 100, None, D0).action == "wait"
    assert ck(110, pdate=D0).action == "exit", "same-day price is fresh enough"
    print("ok  old, missing or zero prices never close a position")


def test_typo_guard():
    v = ck(2459.9)                                     # the fake 100-entry test trade from earlier
    assert v.action == "skip" and "Check the entry price" in v.reason
    assert ck(130).action == "skip" and ck(74).action == "skip" and ck(125).action == "exit" and ck(75).action == "exit"
    print("ok  a price over 25% from entry is flagged, not auto-closed (catches typo entries)")


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
    print("all exit tests passed")
