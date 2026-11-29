"""Groww connection (Phase 6): READ-ONLY. Uses Groww's official Trading API (https://api.groww.in) and nothing else:
no scraping, no browser automation, no passwords, PINs or OTPs. It signs in with the API key + secret you generate on
Groww Cloud (the "approval" flow, which Groww asks you to approve once a day). The key and secret live only in
backend\\.env on your computer; the access token lives only in memory and is never written anywhere.
This module has NO order functions on purpose. Placing orders arrives in Phase 7, behind the master switch."""
import hashlib
import threading
import time
from datetime import datetime, timedelta, timezone

BASE = "https://api.groww.in"
TOKEN_URL = BASE + "/v1/token/api/access"
FAIL_COOLDOWN = 30          # seconds to wait after a failed sign-in (the token endpoint allows only 150 per day)
MAX_TOKEN_LIFE = 6 * 3600   # never trust a cached token longer than this, whatever the expiry says


class GrowwError(Exception):
    """Message is safe to show the person: it never contains the key, secret or token."""


def checksum(secret: str, timestamp: str) -> str:
    """Groww's rule: SHA-256 (hex) of the secret and the epoch-seconds timestamp joined directly, no separator."""
    return hashlib.sha256((secret + timestamp).encode("utf-8")).hexdigest()


def _default_http(method, url, headers, params=None, body=None):
    import requests          # imported here so tests (which pass their own transport) need no network library
    r = requests.request(method, url, headers=headers, params=params, json=body, timeout=15, allow_redirects=False)
    try:
        data = r.json()
    except ValueError:
        data = {}
    return r.status_code, data


def _clean(text, *secrets) -> str:
    t = str(text or "")[:200]
    for s in secrets:
        if s:
            t = t.replace(s, "***")
    return t


def _parse_expiry(v) -> float | None:
    if not v:
        return None
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        if d.tzinfo is None:
            d = d.replace(tzinfo=timezone(timedelta(hours=5, minutes=30)))   # Groww times are IST
        return d.timestamp()
    except ValueError:
        return None


def _num(v):
    try:
        return None if v is None else float(v)
    except (TypeError, ValueError):
        return None


class Groww:
    def __init__(self, api_key: str, api_secret: str, http=_default_http, now=time.time):
        self._key, self._secret, self._http, self._now = (api_key or "").strip(), (api_secret or "").strip(), http, now
        self._token = None
        self._expires = 0.0
        self._fail_until = 0.0
        self._lock = threading.Lock()
        self.last_ok = None            # epoch seconds of the last successful call
        self.last_error = ""

    # ---- state -------------------------------------------------------------------------------------------------
    @property
    def configured(self) -> bool:
        return bool(self._key and self._secret)

    def status(self) -> dict:
        """Cheap: never touches the network. 'connected' means a sign-in worked and has not expired."""
        if not self.configured:
            return {"state": "not_connected", "message": "Not Connected: no Groww API key saved yet (run setup_groww.ps1)", "last_ok": None}
        if self._token and self._now() < self._expires:
            return {"state": "connected", "message": "Connected (read-only)", "last_ok": self.last_ok}
        return {"state": "not_verified", "message": self.last_error or "Keys saved but not checked yet. Press Connect.", "last_ok": self.last_ok}

    # ---- sign-in -----------------------------------------------------------------------------------------------
    def _sign_in(self) -> str:
        if not self.configured:
            raise GrowwError("Not Connected: no Groww API key saved yet (run setup_groww.ps1)")
        if self._now() < self._fail_until:
            raise GrowwError(self.last_error or "Groww sign-in failed a moment ago; waiting a little before trying again")
        ts = str(int(self._now()))
        try:
            code, data = self._http("POST", TOKEN_URL, {"Authorization": f"Bearer {self._key}", "Content-Type": "application/json", "Accept": "application/json"},
                                    None, {"key_type": "approval", "checksum": checksum(self._secret, ts), "timestamp": ts})
        except Exception:
            self._fail("Cannot reach Groww. Check your internet connection.")
        body = data.get("payload") if isinstance(data.get("payload"), dict) else data
        token = body.get("token") if isinstance(body, dict) else None
        if code != 200 or not token:
            err = data.get("error") if isinstance(data.get("error"), dict) else {}
            why = _clean(err.get("message") or data.get("message") or f"HTTP {code}", self._key, self._secret)
            hint = " Open the Groww Cloud API Keys page, approve today's access for this key, then press Connect again." if code in (401, 403) else ""
            self._fail(f"Groww did not give an access token ({why}).{hint}")
        exp = _parse_expiry(body.get("expiry"))
        self._token = token
        self._expires = min(exp or float("inf"), self._now() + MAX_TOKEN_LIFE) - 60
        self.last_error = ""
        return token

    def _fail(self, msg: str):
        self._token, self.last_error = None, msg
        self._fail_until = self._now() + FAIL_COOLDOWN
        raise GrowwError(msg)

    # ---- requests ----------------------------------------------------------------------------------------------
    def _get(self, path: str, params: dict | None = None):
        with self._lock:
            for attempt in (1, 2):
                if not (self._token and self._now() < self._expires):
                    self._sign_in()
                try:
                    code, data = self._http("GET", BASE + path, {"Authorization": f"Bearer {self._token}", "Accept": "application/json", "X-API-VERSION": "1.0"}, params, None)
                except Exception:
                    self.last_error = "Cannot reach Groww. Check your internet connection."
                    raise GrowwError(self.last_error)
                if code == 401 and attempt == 1:       # token expired or revoked: sign in once more
                    self._token = None
                    continue
                break
            if code == 429:
                raise GrowwError("Groww says too many requests. Wait a minute and try again.")
            if code != 200 or data.get("status") not in (None, "SUCCESS"):
                err = data.get("error") if isinstance(data.get("error"), dict) else {}
                raise GrowwError("Groww refused the request: " + _clean(err.get("message") or data.get("message") or f"HTTP {code}", self._key, self._secret, self._token))
            self.last_ok, self.last_error = self._now(), ""
            return data.get("payload") if "payload" in data else data

    # ---- read-only data ----------------------------------------------------------------------------------------
    def margin(self) -> dict:
        p = self._get("/v1/margins/detail/user") or {}
        eq = p.get("equity_margin_details") or {}
        return {"clear_cash": _num(p.get("clear_cash")), "net_margin_used": _num(p.get("net_margin_used")),
                "charges": _num(p.get("brokerage_and_charges")), "collateral_available": _num(p.get("collateral_available")),
                "cnc_available": _num(eq.get("cnc_balance_available")), "mis_available": _num(eq.get("mis_balance_available"))}

    def holdings(self) -> list:
        p = self._get("/v1/holdings/user") or {}
        return [{"symbol": h.get("trading_symbol"), "isin": h.get("isin"), "qty": _num(h.get("quantity")), "avg_price": _num(h.get("average_price"))}
                for h in (p.get("holdings") or [])]

    def positions(self) -> list:
        p = self._get("/v1/positions/user", {"segment": "CASH"}) or {}
        return [{"symbol": x.get("trading_symbol"), "exchange": x.get("exchange"), "product": x.get("product"), "qty": _num(x.get("quantity")),
                 "net_price": _num(x.get("net_price")), "realised_pnl": _num(x.get("realised_pnl"))} for x in (p.get("positions") or [])]

    def ltp(self, symbols: list) -> dict:
        """Last traded price for up to 50 NSE symbols, e.g. ["RELIANCE", "TCS"]. Returns {symbol: price or None}."""
        if not symbols or len(symbols) > 50:
            raise GrowwError("Ask for between 1 and 50 symbols")
        keys = ["NSE_" + s.strip().upper() for s in symbols]
        p = self._get("/v1/live-data/ltp", {"segment": "CASH", "exchange_symbols": ",".join(keys)}) or {}
        out = {}
        for s, k in zip(symbols, keys):
            v = p.get(k)
            out[s.strip().upper()] = _num(v.get("ltp") if isinstance(v, dict) else v)
        return out
