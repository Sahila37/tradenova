"""Run:  python tests/test_groww.py   (from the backend folder). No network: Groww is replaced by a scripted fake."""
import hashlib
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from app.groww import BASE, Groww, GrowwError, checksum  # noqa: E402

KEY, SECRET = "key-ABC123", "secret-XYZ789"


class Fake:
    """Scripted transport. routes: path -> list of (status, json) answers, used in order (last one repeats)."""
    def __init__(self, routes):
        self.routes, self.calls = routes, []

    def __call__(self, method, url, headers, params=None, body=None):
        path = url.replace(BASE, "")
        self.calls.append({"method": method, "path": path, "headers": headers, "params": params, "body": body})
        seq = self.routes[path]
        i = sum(1 for c in self.calls if c["path"] == path) - 1
        return seq[min(i, len(seq) - 1)]


class Clock:
    def __init__(self, t=1_800_000_000.0): self.t = t
    def __call__(self): return self.t


TOKEN_OK = (200, {"token": "tok-1", "expiry": "2099-01-01T06:00:00", "isActive": True})
MARGIN = (200, {"status": "SUCCESS", "payload": {"clear_cash": 5000.5, "net_margin_used": 100, "brokerage_and_charges": 3.2, "collateral_available": 0,
          "equity_margin_details": {"cnc_balance_available": 4900, "mis_balance_available": 9800}}})


def make(routes, clock=None):
    f = Fake(routes)
    return Groww(KEY, SECRET, http=f, now=clock or Clock()), f


def test_checksum_rule():
    assert checksum("abc", "123") == hashlib.sha256(b"abc123").hexdigest()
    assert len(checksum("s", "1")) == 64
    print("ok  checksum is SHA-256 of secret + timestamp, no separator")


def test_not_configured_makes_no_calls():
    f = Fake({})
    g = Groww("", "", http=f)
    assert not g.configured and g.status()["state"] == "not_connected" and "Not Connected" in g.status()["message"]
    try:
        g.margin(); raise AssertionError("expected GrowwError")
    except GrowwError as e:
        assert "Not Connected" in str(e)
    assert f.calls == []
    print("ok  with no keys: Not Connected, and no network call is ever made")


def test_sign_in_request_and_read_only_data():
    g, f = make({"/v1/token/api/access": [TOKEN_OK], "/v1/margins/detail/user": [MARGIN]})
    m = g.margin()
    t = f.calls[0]
    assert t["method"] == "POST" and t["headers"]["Authorization"] == f"Bearer {KEY}"
    assert t["body"]["key_type"] == "approval" and t["body"]["checksum"] == checksum(SECRET, t["body"]["timestamp"]) and len(t["body"]["timestamp"]) == 10
    assert SECRET not in str(t["body"]) and SECRET not in str(t["headers"]), "the secret itself is never sent"
    d = f.calls[1]
    assert d["headers"]["Authorization"] == "Bearer tok-1" and d["headers"]["X-API-VERSION"] == "1.0" and d["method"] == "GET"
    assert m["clear_cash"] == 5000.5 and m["cnc_available"] == 4900 and m["mis_available"] == 9800 and m["charges"] == 3.2
    assert g.status()["state"] == "connected" and g.status()["last_ok"]
    print("ok  sign-in sends key + checksum (never the secret); data calls carry the token; margin parsed")


def test_token_is_cached():
    g, f = make({"/v1/token/api/access": [TOKEN_OK], "/v1/margins/detail/user": [MARGIN]})
    for _ in range(5):
        g.margin()
    assert sum(c["path"] == "/v1/token/api/access" for c in f.calls) == 1, "token endpoint allows only 150 per day"
    print("ok  one sign-in serves many calls")


def test_token_expires_and_renews():
    clk = Clock()
    g, f = make({"/v1/token/api/access": [TOKEN_OK], "/v1/margins/detail/user": [MARGIN]}, clk)
    g.margin(); clk.t += 6 * 3600 + 10; g.margin()
    assert sum(c["path"] == "/v1/token/api/access" for c in f.calls) == 2
    print("ok  a cached token is never trusted past 6 hours")


def test_401_triggers_one_resign_in():
    g, f = make({"/v1/token/api/access": [TOKEN_OK, (200, {"token": "tok-2", "expiry": "2099-01-01T06:00:00"})],
                 "/v1/margins/detail/user": [(401, {"error": {"message": "expired"}}), MARGIN]})
    assert g.margin()["clear_cash"] == 5000.5
    assert f.calls[-1]["headers"]["Authorization"] == "Bearer tok-2"
    print("ok  an expired token is replaced once, then the call is retried")


def test_unapproved_key_gives_helpful_message_and_cooldown():
    clk = Clock()
    g, f = make({"/v1/token/api/access": [(403, {"error": {"code": "GA003", "message": "Key not approved"}})]}, clk)
    try:
        g.margin(); raise AssertionError("expected GrowwError")
    except GrowwError as e:
        assert "approve" in str(e).lower() and "Key not approved" in str(e)
    n = len(f.calls)
    try:
        g.margin(); raise AssertionError("expected GrowwError")
    except GrowwError:
        pass
    assert len(f.calls) == n, "no hammering Groww inside the cooldown"
    clk.t += 31
    try:
        g.margin()
    except GrowwError:
        pass
    assert len(f.calls) == n + 1
    assert g.status()["state"] == "not_verified"
    print("ok  unapproved key: clear message, 30-second cooldown, then it may retry")


def test_errors_never_leak_secrets():
    leaky = (403, {"error": {"message": f"bad key {KEY} secret {SECRET}"}})
    g, _ = make({"/v1/token/api/access": [leaky]})
    try:
        g.margin()
    except GrowwError as e:
        assert KEY not in str(e) and SECRET not in str(e)
    g2, _ = make({"/v1/token/api/access": [TOKEN_OK], "/v1/holdings/user": [(500, {"error": {"message": "oops tok-1"}})]})
    try:
        g2.holdings()
    except GrowwError as e:
        assert "tok-1" not in str(e)
    print("ok  key, secret and token are scrubbed from every error message")


def test_network_failure_is_friendly():
    def boom(*a, **k): raise OSError("no route to host https://api.groww.in secret-XYZ789")
    g = Groww(KEY, SECRET, http=boom, now=Clock())
    try:
        g.margin(); raise AssertionError("expected GrowwError")
    except GrowwError as e:
        assert "internet" in str(e).lower() and SECRET not in str(e)
    print("ok  no internet gives a plain message")


def test_holdings_positions_ltp_parsing():
    g, f = make({"/v1/token/api/access": [TOKEN_OK],
                 "/v1/holdings/user": [(200, {"status": "SUCCESS", "payload": {"holdings": [{"isin": "INE1", "trading_symbol": "TCS", "quantity": 3, "average_price": 3500.5}]}})],
                 "/v1/positions/user": [(200, {"status": "SUCCESS", "payload": {"positions": [{"trading_symbol": "ITC", "exchange": "NSE", "product": "CNC", "quantity": 10, "net_price": 400, "realised_pnl": -12.5}]}})],
                 "/v1/live-data/ltp": [(200, {"status": "SUCCESS", "payload": {"NSE_TCS": 2459.9, "NSE_ITC": {"ltp": 401.2}}})]})
    assert g.holdings() == [{"symbol": "TCS", "isin": "INE1", "qty": 3.0, "avg_price": 3500.5}]
    p = g.positions()[0]
    assert p["symbol"] == "ITC" and p["realised_pnl"] == -12.5 and p["qty"] == 10.0
    assert [c for c in f.calls if c["path"] == "/v1/positions/user"][0]["params"] == {"segment": "CASH"}
    assert g.ltp(["tcs", "ITC", "NOPE"]) == {"TCS": 2459.9, "ITC": 401.2, "NOPE": None}
    assert [c for c in f.calls if c["path"] == "/v1/live-data/ltp"][0]["params"]["exchange_symbols"] == "NSE_TCS,NSE_ITC,NSE_NOPE"
    for bad in ([], ["A"] * 51):
        try:
            g.ltp(bad); raise AssertionError("expected GrowwError")
        except GrowwError:
            pass
    print("ok  holdings, positions and prices parsed; missing price stays None (never invented)")


def test_no_order_functions_exist():
    names = [n.lower() for n in dir(Groww)]
    assert not any(w in n for n in names for w in ("order", "place", "cancel", "buy", "sell", "modify")), names
    src = open(os.path.join(os.path.dirname(__file__), "..", "app", "groww.py")).read()
    assert "/v1/order" not in src and '"POST"' in src and src.count('"POST"') == 1, "only the sign-in call is a POST"
    print("ok  this phase is read-only: no order, place, cancel, buy or sell function; the only POST is sign-in")


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
    print("all groww tests passed")
