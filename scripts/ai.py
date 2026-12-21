"""Multi-provider AI chain with retries, exponential backoff and quota tracking.

Order (each optional; skipped when its key is absent):
  1. Google Gemini free tier      GEMINI_API_KEY      (model: GEMINI_MODEL)
  2. OpenRouter ':free' models    OPENROUTER_API_KEY  (model: OPENROUTER_MODEL, comma list tried in order)
  3. Groq free tier               GROQ_API_KEY        (model: GROQ_MODEL)

Daily call counts are written to data/quota.json so monitor.py can warn at ~85% of the configured limit.
"""
from __future__ import annotations

import json
import os
import random
import re
import time
from datetime import datetime

import requests

from common import DATA, IST, load_json, log, save_json

DAILY_LIMITS = {  # conservative free-tier assumptions; override with env AI_LIMIT_<PROVIDER>
    "gemini": int(os.getenv("AI_LIMIT_GEMINI", "1000")),
    "openrouter": int(os.getenv("AI_LIMIT_OPENROUTER", "50")),
    "groq": int(os.getenv("AI_LIMIT_GROQ", "1000")),
}


class AIUnavailable(Exception):
    pass


def _bump_quota(provider: str, ok: bool) -> None:
    q = load_json(DATA / "quota.json", {})
    day = datetime.now(IST).strftime("%Y-%m-%d")
    d = q.setdefault(day, {})
    p = d.setdefault(provider, {"calls": 0, "ok": 0, "fail": 0, "limit": DAILY_LIMITS[provider]})
    p["calls"] += 1
    p["ok" if ok else "fail"] += 1
    p["limit"] = DAILY_LIMITS[provider]
    for k in sorted(q)[:-7]:  # keep a week
        q.pop(k)
    save_json(DATA / "quota.json", q)


def _gemini(system: str, user: str) -> str:
    key = os.environ["GEMINI_API_KEY"]
    model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}"
    body = {
        "systemInstruction": {"parts": [{"text": system}]},
        "contents": [{"role": "user", "parts": [{"text": user}]}],
        "generationConfig": {"temperature": 0.4, "responseMimeType": "application/json", "maxOutputTokens": 8192},
    }
    r = requests.post(url, json=body, timeout=120)
    if r.status_code != 200:
        raise RuntimeError(f"gemini HTTP {r.status_code}: {r.text[:200]}")
    return r.json()["candidates"][0]["content"]["parts"][0]["text"]


def _openai_compatible(base: str, key: str, model: str, system: str, user: str, extra_headers=None) -> str:
    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json", **(extra_headers or {})}
    body = {"model": model, "temperature": 0.4,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "response_format": {"type": "json_object"}}
    r = requests.post(base, headers=headers, json=body, timeout=120)
    if r.status_code == 400 and "response_format" in r.text:
        body.pop("response_format")
        r = requests.post(base, headers=headers, json=body, timeout=120)
    if r.status_code != 200:
        raise RuntimeError(f"{model} HTTP {r.status_code}: {r.text[:200]}")
    return r.json()["choices"][0]["message"]["content"]


def _openrouter(system: str, user: str) -> str:
    key = os.environ["OPENROUTER_API_KEY"]
    models = [m.strip() for m in os.getenv("OPENROUTER_MODEL", "meta-llama/llama-3.3-70b-instruct:free,deepseek/deepseek-chat-v3-0324:free").split(",") if m.strip()]
    last = None
    for m in models:
        if not m.endswith(":free"):
            log(f"openrouter: skipping non-free model {m}")
            continue
        try:
            return _openai_compatible("https://openrouter.ai/api/v1/chat/completions", key, m, system, user,
                                      {"HTTP-Referer": "https://ru-study-hub.pages.dev", "X-Title": "RU Study Hub"})
        except Exception as e:  # noqa: BLE001
            last = e
    raise RuntimeError(f"openrouter all free models failed: {last}")


def _groq(system: str, user: str) -> str:
    return _openai_compatible("https://api.groq.com/openai/v1/chat/completions", os.environ["GROQ_API_KEY"],
                              os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile"), system, user)


PROVIDERS = [("gemini", "GEMINI_API_KEY", _gemini), ("openrouter", "OPENROUTER_API_KEY", _openrouter),
             ("groq", "GROQ_API_KEY", _groq)]


def parse_json(text: str) -> dict:
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", text, re.S)
        if not m:
            raise
        return json.loads(m.group(0))


def complete_json(system: str, user: str, validate=None, attempts_per_provider: int = 3) -> tuple[dict, str, list[str]]:
    """Returns (json, provider_used, fallback_log). `validate(obj)` may raise ValueError to force a retry/fallback."""
    fallback_log: list[str] = []
    for name, env, fn in PROVIDERS:
        if not os.getenv(env):
            fallback_log.append(f"{name}: no key")
            continue
        for i in range(attempts_per_provider):
            try:
                out = parse_json(fn(system, user))
                if validate:
                    validate(out)
                _bump_quota(name, True)
                return out, name, fallback_log
            except Exception as e:  # noqa: BLE001
                _bump_quota(name, False)
                msg = f"{name} try {i + 1}: {type(e).__name__}: {str(e)[:180]}"
                fallback_log.append(msg)
                log(msg)
                if "HTTP 401" in str(e) or "HTTP 403" in str(e):
                    break  # bad key: no point retrying this provider
                time.sleep(min(45, 2 ** (i + 1) + random.uniform(0, 2)))
    raise AIUnavailable(" | ".join(fallback_log))
