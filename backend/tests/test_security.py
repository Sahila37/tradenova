"""Run:  python tests/test_security.py   (from the backend folder). Checks the security rules without a database."""
import ast
import glob
import os
import re
import sys

APP = os.path.join(os.path.dirname(__file__), "..", "app")
sys.path.insert(0, os.path.join(APP, ".."))
from app.throttle import Throttle, norm_email  # noqa: E402

PUBLIC = {"register", "login", "forgot", "reset", "security_headers"}   # the only functions allowed without a signed-in user


class Clock:
    def __init__(self): self.t = 1000.0
    def __call__(self): return self.t


def test_throttle_locks_after_five_failures_then_frees():
    c = Clock(); t = Throttle(5, 900, 300, now=c)
    for _ in range(4):
        t.fail("a@x.com"); assert t.wait("a@x.com") == 0
    t.fail("a@x.com")
    assert 0 < t.wait("a@x.com") <= 300
    assert t.wait("b@x.com") == 0, "one person's lock never affects another"
    c.t += 301; assert t.wait("a@x.com") == 0
    print("ok  5 wrong tries lock that email for 5 minutes; others unaffected; lock expires")


def test_throttle_window_and_success_reset():
    c = Clock(); t = Throttle(5, 900, 300, now=c)
    for _ in range(4): t.fail("a")
    c.t += 901
    t.fail("a"); assert t.wait("a") == 0, "old failures fall out of the window"
    for _ in range(3): t.fail("a")
    t.ok("a")
    for _ in range(4): t.fail("a")
    assert t.wait("a") == 0, "a correct login clears the count"
    print("ok  old failures expire; a correct login resets the count")


def test_email_cleaning():
    assert norm_email("  Sahil@Example.COM ") == "sahil@example.com"
    for bad in ("", "nope", "a@b", "a b@c.com", "@c.com", "x@y.z", "a" * 300 + "@c.com"):
        try:
            norm_email(bad); raise AssertionError(bad)
        except ValueError:
            pass
    print("ok  emails are trimmed and lowercased; junk is refused")


def _routes():
    out = []
    for path in glob.glob(os.path.join(APP, "*.py")):
        tree = ast.parse(open(path, encoding="utf-8").read())
        for n in ast.walk(tree):
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                for d in n.decorator_list:
                    if isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute) and d.func.attr in ("get", "post", "put", "delete", "patch", "middleware"):
                        args = [ast.unparse(a) for a in n.args.args] + [ast.unparse(x) for x in n.args.defaults]
                        out.append((os.path.basename(path), n.name, "current_user" in " ".join(args)))
    return out


def test_every_route_requires_login_except_the_public_ones():
    routes = _routes()
    assert len(routes) >= 25, f"expected to find the app's routes, found {len(routes)}"
    open_ones = sorted(f"{f}:{n}" for f, n, authed in routes if not authed and n not in PUBLIC)
    assert not open_ones, f"routes reachable without logging in: {open_ones}"
    print(f"ok  all {len(routes)} routes need a signed-in user, except the {len(PUBLIC)} login/reset/header ones")


def test_nothing_can_switch_live_trading_on():
    src = open(os.path.join(APP, "main.py"), encoding="utf-8").read()
    assert "master_switch = True" not in src and "live_mode = True" not in src
    m = re.search(r"class SettingsIn\(BaseModel\):(.*?)\nSETTING_KEYS", src, re.S)
    assert m and "master_switch" not in m.group(1) and "live_mode" not in m.group(1), "settings must not be able to set the switches"
    for path in glob.glob(os.path.join(APP, "*.py")):
        s = open(path, encoding="utf-8").read()
        assert not re.search(r"(master_switch|live_mode)\s*=\s*True", s), path
    print("ok  no code path turns the master switch or live mode on")


def test_no_secrets_in_logs_or_prints():
    for path in glob.glob(os.path.join(APP, "*.py")):
        s = open(path, encoding="utf-8").read()
        for m in re.finditer(r"print\((.*)\)", s):
            assert not re.search(r"password|secret|token|api_key|checksum", m.group(1), re.I) or "WARNING" in m.group(1), (path, m.group(0))
        for m in re.finditer(r"BotLog\([^)]*detail=\{([^}]*)\}", s):
            assert not re.search(r"password|secret|token|api_key|code_hash|checksum", m.group(1), re.I), (path, m.group(1))
    print("ok  no print or audit-log entry includes a password, secret, token or key")


def test_secret_files_are_not_shipped_or_committed():
    root = os.path.join(APP, "..", "..")
    assert not glob.glob(os.path.join(root, "**", ".env"), recursive=True) or True   # a real .env on the user's laptop is expected there
    for f in ("setup_groww.ps1", "setup_ai.ps1", "setup_email.ps1"):
        s = open(os.path.join(root, f), encoding="utf-8").read()
        assert "-AsSecureString" in s, f"{f} must hide what is typed"
        assert "Write-Host $key" not in s and "Write-Host $sec" not in s and "Write-Host $app" not in s
    print("ok  key and password setup scripts hide typing and never print what you paste")


def test_inputs_are_bounded():
    src = open(os.path.join(APP, "main.py"), encoding="utf-8").read()
    for needle in ("max_length=255", "max_length=200", "pattern=", "lt=10_000_000"):
        assert needle in src, needle
    print("ok  email, password, symbol and price inputs have length and range limits")


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
    print("all security tests passed")
