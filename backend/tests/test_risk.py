"""Run:  python tests/test_risk.py   (from the backend folder). Plain asserts."""
import os
import sys
from decimal import Decimal as D

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from app.risk import Limits, State, evaluate  # noqa: E402

LIM = Limits(D(100000), D(1), 5, 10, D(3000), D(25000))


def ev(lim=LIM, st=State(), sym="TCS", entry=100, stop=97, target=106, mode="paper"):
    return evaluate(lim, st, sym, entry, stop, target, mode)


def failed(r):
    return {c["id"] for c in r.checks if not c["ok"]}


def test_good_order_approved_and_sized():
    r = ev()
    assert r.approved and not failed(r)
    assert r.qty == 250 and r.value == D(25000) and r.risk_amount == D(750)     # capped by max order value 25000 / 100
    print("ok  a good order is approved; size = risk-based, capped by max order value")


def test_price_sanity():
    for kw in (dict(stop=100), dict(stop=101), dict(target=100), dict(target=99), dict(entry=0)):
        r = ev(**kw)
        assert not r.approved and "prices" in failed(r), kw
    print("ok  stop must be below entry, target above, all positive")


def test_stop_distance_and_reward_risk():
    assert "stop_distance" in failed(ev(stop=99.8, target=100.5))      # 0.2% stop: noise
    assert "stop_distance" in failed(ev(stop=80, target=140))          # 20% stop
    assert "stop_distance" not in failed(ev(stop=99.5, target=101.5))  # exactly 0.5% allowed
    r = ev(stop=97, target=103)                                        # reward/risk 1.0
    assert not r.approved and "reward_risk" in failed(r)
    assert ev(stop=97, target=104.5).approved                          # exactly 1.5 allowed
    print("ok  stop distance 0.5%-15% and reward/risk >= 1.5 (edges inclusive)")


def test_limits():
    assert "positions" in failed(ev(st=State(open_symbols=("A", "B", "C", "D", "E"))))
    assert "positions" not in failed(ev(st=State(open_symbols=("A", "B", "C", "D"))))
    assert "duplicate" in failed(ev(st=State(open_symbols=("TCS",)))) and "duplicate" in failed(ev(sym=" tcs ", st=State(open_symbols=("TCS",))))
    assert "trades_today" in failed(ev(st=State(trades_today=10))) and "trades_today" not in failed(ev(st=State(trades_today=9)))
    assert "daily_loss" in failed(ev(st=State(pnl_today=D(-3000)))) and "daily_loss" not in failed(ev(st=State(pnl_today=D(-2999))))
    assert "daily_loss" not in failed(ev(st=State(pnl_today=D(5000))))          # profits never block
    print("ok  position, duplicate, trade-count and daily-loss limits (edges exact; profit never blocks)")


def test_all_failures_reported_together():
    r = ev(st=State(open_symbols=("TCS",) * 5, trades_today=10, pnl_today=D(-4000)))
    assert not r.approved and {"positions", "duplicate", "trades_today", "daily_loss"} <= failed(r)
    assert len(r.blocked_reasons()) >= 4
    print("ok  every failing rule is listed, not just the first")


def test_exposure_blocks_but_worst_case_only_warns():
    r = ev(st=State(open_symbols=("A",), exposure=D(90000)))
    assert not r.approved and "exposure" in failed(r)
    r = ev(st=State(open_symbols=("A", "B", "C"), open_risk=D(2500), exposure=D(30000)))   # 2500 + 750 > 3000
    assert r.approved and "worst_case" in failed(r) and r.warnings(), "worst-case is a warning, not a block"
    r = ev(st=State(open_risk=D(2000), pnl_today=D(-500)))                                  # 500 + 2000 + 750 > 3000
    assert "worst_case" in failed(r) and r.approved
    print("ok  borrowed-money check blocks; worst-case-today warns without blocking")


def test_too_small_for_one_share():
    r = ev(lim=Limits(D(1000), D(1), 5, 10, D(3000), D(25000)), entry=5000, stop=4900, target=5200)
    assert not r.approved and "size" in failed(r)
    print("ok  an order too small for one share is blocked")


def test_live_gate():
    assert ev(mode="live").approved is False and "live_gate" in failed(ev(mode="live"))
    assert "live_gate" in failed(ev(lim=Limits(D(100000), D(1), 5, 10, D(3000), D(25000), master_switch=True), mode="live"))
    both = Limits(D(100000), D(1), 5, 10, D(3000), D(25000), master_switch=True, live_mode=True)
    assert ev(lim=both, mode="live").approved
    assert ev().approved and not any(c["id"] == "live_gate" for c in ev().checks)
    print("ok  live orders need live mode AND the master switch; paper orders ignore the gate")


def test_matches_backtester_sizing():
    from app.sizing import size_position
    assert ev(entry=250, stop=240, target=275).qty == size_position(100000, 1, 250, 240, 25000)
    print("ok  engine sizing equals the shared sizing function the backtester uses")


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
    print("all risk tests passed")
