"""Optional AI wording (Phase 8) through Anthropic's official Messages API. The AI is given ONLY the signal facts as text.
It has no tools, cannot reach your account, broker or settings, and its output is shown as words only, after guard().
No key saved = this does nothing and TradeNova uses its fixed templates."""
import json

URL = "https://api.anthropic.com/v1/messages"
SYSTEM = ("You rewrite trading-signal facts as a short, plain explanation for a beginner. Rules: use ONLY the facts given; "
          "do not add numbers, prices, news or opinions that are not in the facts; do not predict the future; do not promise "
          "results; do not tell the reader to buy or sell; say what the rules found and what to be careful about. "
          "Maximum 110 words, plain text, no lists, no markdown.")


class AiError(Exception):
    pass


def _default_http(url, headers, body):
    import requests
    r = requests.post(url, headers=headers, json=body, timeout=30, allow_redirects=False)
    try:
        data = r.json()
    except ValueError:
        data = {}
    return r.status_code, data


class Ai:
    def __init__(self, api_key: str, model: str, http=_default_http):
        self._key, self.model, self._http = (api_key or "").strip(), model, http

    @property
    def configured(self) -> bool:
        return bool(self._key)

    def reword(self, facts: dict) -> str:
        if not self.configured:
            raise AiError("AI is not set up")
        body = {"model": self.model, "max_tokens": 300, "system": SYSTEM,
                "messages": [{"role": "user", "content": "Facts (JSON):\n" + json.dumps(facts, ensure_ascii=False)}]}
        try:
            code, data = self._http(URL, {"x-api-key": self._key, "anthropic-version": "2023-06-01", "content-type": "application/json"}, body)
        except Exception:
            raise AiError("Could not reach the AI service")
        if code != 200:
            msg = ((data.get("error") or {}).get("message") or f"HTTP {code}") if isinstance(data, dict) else f"HTTP {code}"
            raise AiError("The AI service refused the request: " + str(msg).replace(self._key, "***")[:160])
        parts = [b.get("text", "") for b in (data.get("content") or []) if isinstance(b, dict) and b.get("type") == "text"]
        text = " ".join(p.strip() for p in parts).strip()
        if not text:
            raise AiError("The AI service returned no text")
        return text
