"""The Exit Planner (Day Trader feature 1). Pure Python: no database, no network, no AI.
It decides how a trade ends BEFORE it starts: where the setup has failed (the stop) and where to take profit (the
target). Long side only. A stop is a plan, not a guarantee: a gap or a fast market can fill past it.
Prices are NSE rupees on a 0.05 tick. The stop rounds AWAY from the entry (down); the target rounds half up."""
from dataclasses import dataclass, field
from decimal import ROUND_FLOOR, ROUND_HALF_UP, Decimal

from .risk import MAX_STOP_PCT, MIN_REWARD_RISK, MIN_STOP_PCT

TICK = Decimal("0.05")            # NSE equity tick size
MIN_RISK_PCT = Decimal("0.05")    # a stop closer than this % of the entry cannot survive the bid/ask spread
MIN_RISK_TICKS = 2                # ...and never closer than this many ticks (a one-tick spread would eat it)
MAX_R = Decimal("20")

STOP_RULES = ("or-mid", "or-low", "price", "pct", "atr")
TARGET_RULES = ("r", "price")


class PlanError(ValueError):
    """The plan was refused. The message says why and what to change; it is safe to show the person."""


def D(x) -> Decimal:
    return x if isinstance(x, Decimal) else Decimal(str(x))


def floor_tick(x: Decimal) -> Decimal:
    return (x / TICK).to_integral_value(ROUND_FLOOR) * TICK


def round_tick(x: Decimal) -> Decimal:
    return (x / TICK).to_integral_value(ROUND_HALF_UP) * TICK


def _m(x: Decimal) -> str:
    return f"{x:.2f}"


@dataclass
class ExitPlan:
    entry: Decimal
    stop: Decimal
    stop_rule: str
    stop_why: str
    target: Decimal
    target_rule: str
    target_why: str
    risk: Decimal                 # entry - stop, per share
    reward: Decimal               # target - entry, per share
    risk_pct: Decimal
    reward_pct: Decimal
    reward_risk: Decimal
    notes: list = field(default_factory=list)          # plain-words cautions; the plan itself is valid
    risk_rule_issues: list = field(default_factory=list)   # what the order-time risk rules would say about this plan

    def to_dict(self) -> dict:
        f = lambda x: float(round(x, 2))
        return {"entry": f(self.entry), "stop": f(self.stop), "stop_rule": self.stop_rule, "stop_why": self.stop_why,
                "target": f(self.target), "target_rule": self.target_rule, "target_why": self.target_why,
                "risk_per_share": f(self.risk), "reward_per_share": f(self.reward),
                "risk_pct": f(self.risk_pct), "reward_pct": f(self.reward_pct), "reward_risk": f(self.reward_risk),
                "notes": self.notes, "risk_rule_issues": self.risk_rule_issues, "ok_for_order": not self.risk_rule_issues}


def _raw_stop(entry, rule, value, or_high, or_low, atr):
    """Returns (unrounded stop, plain-words reason) for one stop rule."""
    if rule == "or-mid" or rule == "or-low":
        if or_high is None or or_low is None:
            raise PlanError("An opening-range stop needs the range high and low. Enter both, or choose a stop by price, % or ATR.")
        hi, lo = D(or_high), D(or_low)
        if lo <= 0 or hi <= lo:
            raise PlanError(f"The opening range looks wrong (high {_m(hi)}, low {_m(lo)}): the high must be above the low, and both above zero.")
        if rule == "or-low":
            return lo, f"opening-range low {_m(lo)}"
        mid = (hi + lo) / 2
        return mid, f"opening-range midpoint: ({_m(hi)} + {_m(lo)}) / 2 = {mid:.3f}"
    if rule == "price":
        if value is None or D(value) <= 0:
            raise PlanError("A custom stop needs a price above zero.")
        return D(value), f"your price {_m(D(value))}"
    if rule == "pct":
        if value is None or not (0 < D(value) < 100):
            raise PlanError("A percent stop needs a number between 0 and 100 (for example 2 for 2% under the entry).")
        v = D(value)
        return entry * (1 - v / 100), f"{v.normalize():f}% under the entry: {_m(entry)} x (1 - {v.normalize():f}/100)"
    if rule == "atr":
        if value is None or D(value) <= 0:
            raise PlanError("An ATR stop needs a multiple above zero (for example 1.5 for 1.5 x ATR).")
        if atr is None or D(atr) <= 0:
            raise PlanError("There is no ATR for this stock right now, so an ATR stop cannot be worked out. Choose another stop.")
        k, a = D(value), D(atr)
        return entry - k * a, f"{k.normalize():f} x daily ATR(14) {_m(a)} under the entry: {_m(entry)} - {_m(k * a)}"
    raise PlanError(f"Unknown stop rule '{rule}'. Use one of: {', '.join(STOP_RULES)}.")


def plan_exit(entry, stop_rule: str = "or-mid", stop_value=None, or_high=None, or_low=None, atr=None,
              target_rule: str = "r", target_value=2) -> ExitPlan:
    """Long side only. Raises PlanError (with the reason and the fix) instead of loosening anything on its own."""
    entry = D(entry)
    if entry <= 0:
        raise PlanError("The entry price must be above zero.")

    raw, why = _raw_stop(entry, stop_rule, stop_value, or_high, or_low, atr)
    stop = floor_tick(raw)
    if stop <= 0:
        raise PlanError(f"That stop works out at {_m(stop)} or less, which is not a usable price. Choose a stop closer to the entry.")
    if stop >= entry:
        raise PlanError(f"The stop {_m(stop)} is at or above the entry {_m(entry)}. A long trade needs the stop BELOW the entry. "
                        f"If the price has fallen back inside the opening range, the breakout is not on: wait, or choose a stop by % or ATR.")
    why += f", rounded down to the {TICK} tick = {_m(stop)}" if stop != raw else f" = {_m(stop)}"

    risk = entry - stop
    min_risk = max(entry * MIN_RISK_PCT / 100, MIN_RISK_TICKS * TICK)
    if risk < min_risk:
        widest = floor_tick(entry - min_risk)
        raise PlanError(f"The risk is only {_m(risk)} a share ({_m(risk / entry * 100)}% of the entry): too tight to survive the spread, "
                        f"so ordinary price wiggle would stop you out. Put the stop at {_m(widest)} or lower.")

    if target_rule == "r":
        m = D(target_value)
        if m <= 0 or m > MAX_R:
            raise PlanError(f"The reward multiple must be above 0 and at most {MAX_R} (for example 2 for a 2R target).")
        target = round_tick(entry + m * risk)
        t_why = f"{m.normalize():f}R: entry + {m.normalize():f} x risk = {_m(entry)} + {m.normalize():f} x {_m(risk)} = {entry + m * risk:.3f}" + \
                (f", rounded to the {TICK} tick = {_m(target)}" if target != entry + m * risk else f" = {_m(target)}")
    elif target_rule == "price":
        if target_value is None or D(target_value) <= 0:
            raise PlanError("A custom target needs a price above zero.")
        target = round_tick(D(target_value))
        t_why = f"your price {_m(D(target_value))}" + (f", rounded to the {TICK} tick = {_m(target)}" if target != D(target_value) else "")
    else:
        raise PlanError(f"Unknown target rule '{target_rule}'. Use 'r' (a multiple of the risk) or 'price'.")
    if target <= entry:
        raise PlanError(f"The target {_m(target)} is at or below the entry {_m(entry)}: there is nothing to gain. "
                        f"Choose a larger reward multiple, or a target price above the entry.")

    reward = target - entry
    rr = reward / risk
    risk_pct, reward_pct = risk / entry * 100, reward / entry * 100

    issues = []
    if risk_pct < MIN_STOP_PCT:
        issues.append(f"Stop is {risk_pct:.2f}% below the entry; the risk rules need at least {MIN_STOP_PCT}% (inside normal price noise).")
    if risk_pct > MAX_STOP_PCT:
        issues.append(f"Stop is {risk_pct:.2f}% below the entry; the risk rules allow at most {MAX_STOP_PCT}%.")
    if rr < MIN_REWARD_RISK:
        issues.append(f"Reward:risk is {rr:.2f}; the risk rules need at least {MIN_REWARD_RISK}. Use a bigger target (2R passes).")
    notes = ["A stop is a plan, not a guarantee: a gap or a fast market can fill past it.",
             "A target is where you take profit, not a prediction that the price gets there."]
    t_label = f"{D(target_value).normalize():f}R" if target_rule == "r" else "price"
    return ExitPlan(entry, stop, stop_rule, why, target, t_label, t_why, risk, reward, risk_pct, reward_pct, rr, notes, issues)
