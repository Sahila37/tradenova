"""Run:  python tests/test_exit_plan.py   (from the backend folder). Plain asserts."""
import os
import sys
from decimal import Decimal as D

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from app.exit_plan import PlanError, floor_tick, plan_exit, round_tick  # noqa: E402


def refused(**kw):
    try:
        plan_exit(**kw)
    except PlanError as e:
        return str(e)
    return None


def test_tick_rounding_directions():
    assert floor_tick(D("1855.675")) == D("1855.65")        # the stop rounds DOWN, never to nearest
    assert floor_tick(D("1840.29")) == D("1840.25")         # nearest would be 1840.30
    assert floor_tick(D("1855.70")) == D("1855.70")         # already on a tick: unchanged
    assert round_tick(D("100.725")) == D("100.75")          # the target rounds half UP (banker's rounding would give 100.70)
    assert round_tick(D("100.724")) == D("100.70")
    print("ok  stop rounds down to the 0.05 tick, target rounds half up")


def test_opening_range_midpoint_default_with_2r_target():
    p = plan_exit(1875, or_high=1870, or_low=1840)            # defaults: or-mid stop, 2R target
    assert p.stop == D("1855.00") and p.risk == D("20.00")
    assert p.target == D("1915.00") and p.reward == D("40.00") and p.reward_risk == D("2")
    assert "midpoint" in p.stop_why and p.target_rule == "2R"
    print("ok  default: stop at the range midpoint, target at 2R, reward:risk 2.0")


def test_midpoint_is_rounded_down_not_to_nearest():
    p = plan_exit("1875.40", or_high="1871.10", or_low="1840.25")    # midpoint 1855.675
    assert p.stop == D("1855.65") and p.risk == D("19.75")
    assert p.target == D("1914.90")                                   # 1875.40 + 2 x 19.75
    assert "rounded down" in p.stop_why
    print("ok  a midpoint between ticks goes down; risk and 2R target follow from the rounded stop")


def test_other_stop_rules():
    p = plan_exit(1875, stop_rule="or-low", or_high=1870, or_low="1840.29")
    assert p.stop == D("1840.25")
    p = plan_exit(200, stop_rule="pct", stop_value=2)
    assert p.stop == D("196.00") and p.target == D("208.00") and p.risk_pct == D("2")
    p = plan_exit(500, stop_rule="atr", stop_value=1.5, atr="8.37")   # 500 - 12.555 = 487.445 -> 487.40
    assert p.stop == D("487.40") and p.risk == D("12.60")
    p = plan_exit(1850, stop_rule="price", stop_value="1747.77")
    assert p.stop == D("1747.75")
    print("ok  range-low, percent, ATR-multiple and custom-price stops, all rounded down")


def test_target_options():
    p = plan_exit(200, stop_rule="pct", stop_value=2, target_value=1)
    assert p.target == D("204.00") and p.reward_risk == D("1") and p.target_rule == "1R"
    p = plan_exit(200, stop_rule="pct", stop_value=2, target_rule="price", target_value="209.97")
    assert p.target == D("209.95") and p.reward_risk == D("2.4875")
    p = plan_exit(100, stop_rule="price", stop_value="99.5", target_value="1.45")   # 100.725 -> 100.75
    assert p.target == D("100.75")
    print("ok  1R, custom R, and custom target price (rounded half up) all work out R correctly")


def test_refuse_stop_at_or_above_entry():
    why = refused(entry=1850, or_high=1870, or_low=1840)             # midpoint 1855 is above the 1850 entry
    assert why and "BELOW the entry" in why and "1855.00" in why
    assert refused(entry=100, stop_rule="price", stop_value=100) and refused(entry=100, stop_rule="price", stop_value=101)
    assert "BELOW" in refused(entry=100, stop_rule="price", stop_value="100.04")   # rounds down to 100.00 = the entry
    print("ok  a stop at or above the entry is refused, with the reason")


def test_refuse_target_at_or_below_entry():
    why = refused(entry=200, stop_rule="pct", stop_value=2, target_rule="price", target_value=200)
    assert why and "at or below the entry" in why
    assert refused(entry=200, stop_rule="pct", stop_value=2, target_rule="price", target_value=190)
    assert "at or below the entry" in refused(entry=200, stop_rule="pct", stop_value=2, target_value="0.005")   # 0.02 above the entry rounds back to the entry
    print("ok  a target at or below the entry is refused")


def test_refuse_stop_too_tight_for_the_spread():
    why = refused(entry=1000, stop_rule="price", stop_value="999.95")      # risk 0.05, needs 0.50 (0.05% of 1000)
    assert why and "too tight" in why and "999.50" in why
    assert refused(entry=1000, stop_rule="price", stop_value="999.55") is not None   # risk 0.45
    assert refused(entry=1000, stop_rule="price", stop_value="999.50") is None       # risk 0.50: just enough
    assert refused(entry=20, stop_rule="price", stop_value="19.95") is not None      # a 1-tick stop on a cheap share: under 2 ticks
    assert refused(entry=20, stop_rule="price", stop_value="19.90") is None          # exactly 2 ticks
    print("ok  risk under 0.05% of the entry (or under 2 ticks) is refused, and the message names the stop that works")


def test_missing_or_bad_inputs_are_refused_not_guessed():
    assert "range high and low" in refused(entry=1875)                                  # or-mid with no range
    assert refused(entry=1875, or_high=1840, or_low=1870)                               # high below low
    assert "no ATR" in refused(entry=500, stop_rule="atr", stop_value=1.5)
    assert refused(entry=500, stop_rule="pct", stop_value=0) and refused(entry=500, stop_rule="pct", stop_value=100)
    assert refused(entry=500, stop_rule="price") and refused(entry=0, stop_rule="pct", stop_value=2)
    assert refused(entry=500, stop_rule="pct", stop_value=2, target_value=0)
    assert refused(entry=500, stop_rule="pct", stop_value=2, target_value=21)
    assert refused(entry=500, stop_rule="magic") and refused(entry=500, stop_rule="pct", stop_value=2, target_rule="magic")
    print("ok  missing range, missing ATR, bad percent, bad R and unknown rules are all refused")


def test_risk_rule_flags_do_not_block_the_plan_but_say_so():
    p = plan_exit(200, stop_rule="pct", stop_value=2, target_value=1)                  # valid plan, but 1R is under the 1.5 rule
    assert not p.to_dict()["ok_for_order"] and any("Reward:risk is 1.00" in s for s in p.risk_rule_issues)
    p = plan_exit(200, stop_rule="pct", stop_value=0.3)                                 # 0.3% stop: inside price noise for the risk rules
    assert any("at least 0.5%" in s for s in p.risk_rule_issues)
    p = plan_exit(200, stop_rule="pct", stop_value=20)
    assert any("at most 15%" in s for s in p.risk_rule_issues)
    p = plan_exit(200, stop_rule="pct", stop_value=2)
    assert p.risk_rule_issues == [] and p.to_dict()["ok_for_order"]
    print("ok  plans the order-time risk rules would block are flagged (1R, stop too near or too far); 2R at 2% is clean")


def test_output_shape_and_cautions():
    d = plan_exit(1875, or_high=1870, or_low=1840).to_dict()
    for k in ("entry", "stop", "target", "risk_per_share", "reward_per_share", "risk_pct", "reward_pct", "reward_risk", "stop_why", "target_why", "notes"):
        assert k in d, k
    assert all(isinstance(d[k], float) for k in ("entry", "stop", "target", "reward_risk"))
    assert any("not a guarantee" in n for n in d["notes"])
    assert d["risk_pct"] == 1.07 and d["reward_pct"] == 2.13
    print("ok  output has plain numbers and the 'a stop is not a guarantee' caution")


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
    print("all exit-plan tests passed")
