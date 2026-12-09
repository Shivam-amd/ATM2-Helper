"""Client for the AMD on-premises LLM gateway (OpenAI-compatible chat completions).

Settings come from .env:  LLM_BASE_URL, LLM_API_KEY, LLM_MODEL  (optional: LLM_TIMEOUT seconds).
The key is sent in the Ocp-Apim-Subscription-Key header and is never returned to the browser.
"""
from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.request
from urllib.parse import urlparse

import atm


class LlmError(Exception):
    pass


def settings() -> dict:
    env = atm.load_env()
    base = (env.get("LLM_BASE_URL") or "").rstrip("/")
    return {
        "base": base,
        "key": env.get("LLM_API_KEY") or "",
        "model": env.get("LLM_MODEL") or "",
        "timeout": int(env.get("LLM_TIMEOUT") or 480),
    }


def status() -> dict:
    s = settings()
    return {"configured": bool(s["base"] and s["key"] and s["model"]), "model": s["model"],
            "host": urlparse(s["base"]).netloc if s["base"] else ""}


def chat(messages: list[dict], max_tokens: int = 12000, temperature: float = 0.1, retries: int = 2) -> str:
    """Send chat messages and return the assistant text. Reasoning models need a generous max_tokens."""
    s = settings()
    if not (s["base"] and s["key"] and s["model"]):
        raise LlmError("LLM is not configured. Set LLM_BASE_URL, LLM_API_KEY and LLM_MODEL in .env.")
    body = json.dumps({"model": s["model"], "messages": messages, "max_tokens": max_tokens,
                       "temperature": temperature}).encode("utf-8")
    headers = {"Content-Type": "application/json", "Ocp-Apim-Subscription-Key": s["key"]}
    last: Exception | None = None
    for attempt in range(1, retries + 2):
        request = urllib.request.Request(f"{s['base']}/chat/completions", data=body, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(request, timeout=s["timeout"]) as response:
                data = json.loads(response.read().decode("utf-8"))
            choice = (data.get("choices") or [{}])[0]
            content = (choice.get("message") or {}).get("content")
            if content:
                return content
            if choice.get("finish_reason") == "length":
                raise LlmError("The LLM ran out of tokens before answering. Try a shorter request or fewer test cases.")
            raise LlmError("The LLM returned an empty answer.")
        except urllib.error.HTTPError as err:
            detail = err.read().decode("utf-8", "replace")[:200]
            last = LlmError(f"LLM gateway error {err.code}: {detail}")
            if err.code not in (429, 500, 502, 503, 504):
                raise last from None
        except (urllib.error.URLError, TimeoutError, OSError) as err:
            last = LlmError(f"Cannot reach the LLM gateway ({getattr(err, 'reason', err)}). Check VPN/network.")
        if attempt <= retries:
            time.sleep(2 ** attempt)
    raise last or LlmError("LLM request failed")


def extract_json(text: str) -> dict:
    """Parse the first JSON object in the reply (tolerates code fences and surrounding prose)."""
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip(), flags=re.I)
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start < 0 or end <= start:
        raise LlmError("The LLM did not return JSON.")
    try:
        return json.loads(cleaned[start:end + 1])
    except ValueError as err:
        if start > 0:   # prose before the object may itself contain braces: try each '{' in turn
            decoder, pos = json.JSONDecoder(), cleaned.find("{", start + 1)
            while pos >= 0:
                try:
                    obj, _ = decoder.raw_decode(cleaned[pos:])
                    if isinstance(obj, dict):
                        return obj
                except ValueError:
                    pass
                pos = cleaned.find("{", pos + 1)
        raise LlmError(f"The LLM returned malformed JSON ({err}).") from None
