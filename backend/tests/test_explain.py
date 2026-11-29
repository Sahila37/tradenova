"""Run:  python tests/test_explain.py   (from the backend folder). No network: the AI is replaced by a scripted fake."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from app.ai import Ai, AiError  # noqa: E402
from app.explain import facts_for_signal, guard, template_signal  # noqa: E402

BUY = {"as_of": "2026-10-20", "version": "v1.0", "action": "BUY", "strength": "Strong", "confidence": 85, "price": 2459.9,
       "entry": 2460.0, "stop_loss": 2386.0, "target": 2608.0, "risk_reward": 2.0,
       "reasons": [{"ok": True, "text": "20-day average (2410.5) is above the 50-day (2380.2): short-term trend is up"},
                   {"ok": True, "text": "RSI 61.2 is inside the bullish range 50 to 70"},
                   {"ok": False, "text": "Volume 900000 is not above 1.2 times the average"}],
       "against": ["Price is more than 2 ATR above its 20-day average: the move may be extended"]}
HOLD = {"as_of": "2026-10-20", "version": "v1.0", "action": "HOLD", "strength": "Ignore", "confidence": 40, "price": 100.0,
        "entry": None, "stop_loss": None, "target": None, "risk_reward": None, "reasons": [], "against": []}


def test_template_buy_contains_the_facts_and_a_disclaimer():
    t = template_signal(facts_for_signal("tcs", BUY))
    for s in ("TCS", "BUY", "Strong", "85", "2 of 3 conditions", "2460.0", "2386.0", "2608.0", "RSI 61.2", "Not agreeing", "Watch out", "does not predict"):
        assert s in t, s
    assert t == template_signal(facts_for_signal("TCS", BUY)), "same facts, same words"
    print("ok  template text states the signal, the plan, what disagreed and the warnings")


def test_template_sell_gives_no_entry_plan():
    sell = {**BUY, "action": "SELL", "entry": 904.95, "stop_loss": 963.45, "target": 787.95}
    t = template_signal(facts_for_signal("SHRIRAMFIN", sell))
    assert "SELL" in t and "long-only" in t and "avoid" in t
    assert "Plan if you take it" not in t and "enter near" not in t, "a long-only app must not present a short entry plan"
    print("ok  a SELL says avoid or exit, never an entry plan")


def test_template_hold_and_no_history():
    t = template_signal(facts_for_signal("ITC", HOLD))
    assert "no trade today" in t and "Plan if you take it" not in t
    print("ok  a HOLD explains why there is no trade and offers no trade plan")


def test_guard_accepts_faithful_wording():
    f = facts_for_signal("TCS", BUY)
    ok, why = guard("TCS looks strong: the 20-day average of 2410.5 is above the 50-day, and RSI is 61. The plan is entry 2460, stop 2386, target 2608. Volume was weak, so be careful.", f)
    assert ok, why
    ok, why = guard("Two of three conditions agree.", f); assert ok, why
    print("ok  faithful wording passes (rounding like RSI 61 for 61.2 is fine)")


def test_guard_rejects_invented_numbers_and_promises():
    f = facts_for_signal("TCS", BUY)
    for bad, key in (("The target is 2700.", "number"), ("RSI is 75 which is high.", "number"), ("Price will rise to a new high.", "promise"),
                     ("This is guaranteed to work.", "promise"), ("You should buy now.", "promise"), ("", "empty"), ("   ", "empty")):
        ok, why = guard(bad, f)
        assert not ok, bad
    print("ok  invented numbers, promises, advice and empty text are all rejected")


def test_guard_rounding_limits():
    f = facts_for_signal("TCS", BUY)
    assert guard("Entry about 2461.", f)[0], "within 0.6% of 2460"
    assert not guard("Entry about 2500.", f)[0]
    assert not guard("RSI is 62.", f)[0], "62 is not within 0.5 of 61.2"
    print("ok  rounding tolerance is tight")


class FakeHttp:
    def __init__(self, resp): self.resp, self.calls = resp, []
    def __call__(self, url, headers, body):
        self.calls.append((url, headers, body)); return self.resp


def test_ai_request_shape_and_no_key_no_call():
    f = FakeHttp((200, {"content": [{"type": "text", "text": "Hello 61."}]}))
    ai = Ai("sk-secret", "claude-haiku-5-5", http=f)
    assert ai.reword({"a": 1}) == "Hello 61."
    url, h, b = f.calls[0]
    assert url == "https://api.anthropic.com/v1/messages" and h["x-api-key"] == "sk-secret" and h["anthropic-version"] == "2023-06-01"
    assert "tools" not in b and b["model"] == "claude-haiku-5-5" and len(b["messages"]) == 1, "no tools: the AI can only write words"
    assert "sk-secret" not in str(b), "the key is never part of the prompt"
    g = FakeHttp((200, {})); nokey = Ai("", "m", http=g)
    assert not nokey.configured
    try:
        nokey.reword({}); raise AssertionError("expected AiError")
    except AiError:
        assert g.calls == []
    print("ok  AI call carries only the facts, has no tools, never includes the key; with no key nothing is sent")


def test_ai_errors_are_clean():
    for resp in ((401, {"error": {"message": "invalid x-api-key sk-secret"}}), (500, {}), (200, {"content": []})):
        try:
            Ai("sk-secret", "m", http=FakeHttp(resp)).reword({}); raise AssertionError("expected AiError")
        except AiError as e:
            assert "sk-secret" not in str(e)
    def boom(*a): raise OSError("net sk-secret")
    try:
        Ai("sk-secret", "m", http=boom).reword({}); raise AssertionError("expected AiError")
    except AiError as e:
        assert "sk-secret" not in str(e) and "reach" in str(e)
    print("ok  AI failures give plain messages and never leak the key")


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
    print("all explain tests passed")
