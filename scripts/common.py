"""Shared helpers: paths, JSON state, HTTP with retries, URL normalisation, hashing."""
from __future__ import annotations

import hashlib
import json
import os
import random
import re
import time
import unicodedata
from datetime import datetime, timezone, timedelta
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode

import requests

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "config"
DATA = ROOT / "data"
CONTENT = ROOT / "content"
DIST = ROOT / "dist"
STATIC = ROOT / "static"
IST = timezone(timedelta(hours=5, minutes=30))

TRACKING_PARAMS = {"utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content", "fbclid", "gclid", "ref"}


def load_json(path: Path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return default if default is not None else {}


def save_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2, sort_keys=False)
        f.write("\n")
    os.replace(tmp, path)


def site_cfg() -> dict:
    return load_json(CONFIG / "site.json")


def sources_cfg() -> dict:
    return load_json(CONFIG / "sources.json")


def quality_cfg() -> dict:
    return load_json(CONFIG / "quality.json")


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def now_iso() -> str:
    return now_utc().replace(microsecond=0).isoformat()


def ist_display(iso: str | None = None) -> str:
    dt = datetime.fromisoformat(iso) if iso else now_utc()
    return dt.astimezone(IST).strftime("%d %b %Y, %I:%M %p IST")


def normalize_url(url: str) -> str:
    """Lowercase scheme/host, drop fragment & tracking params, sort query, collapse slashes."""
    url = url.strip().replace(" ", "%20")
    parts = urlsplit(url)
    scheme = (parts.scheme or "https").lower()
    host = parts.netloc.lower()
    if host.startswith("www."):
        host = host[4:]
    path = re.sub(r"/{2,}", "/", parts.path or "/")
    query = urlencode(sorted((k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True)
                             if k.lower() not in TRACKING_PARAMS))
    return urlunsplit((scheme, host, path, query, ""))


def normalize_text(text: str) -> str:
    text = unicodedata.normalize("NFKC", text or "")
    text = re.sub(r"\s+", " ", text).strip().lower()
    return text


def sha(text: str | bytes, n: int = 16) -> str:
    if isinstance(text, str):
        text = text.encode("utf-8")
    return hashlib.sha256(text).hexdigest()[:n]


def slugify(text: str, maxlen: int = 80) -> str:
    text = unicodedata.normalize("NFKD", text)
    text = text.encode("ascii", "ignore").decode("ascii").lower()
    text = re.sub(r"[^a-z0-9]+", "-", text).strip("-")
    return (text[:maxlen].rstrip("-")) or "notice"


_session = None


def http() -> requests.Session:
    global _session
    if _session is None:
        _session = requests.Session()
        _session.headers.update({
            "User-Agent": sources_cfg().get("user_agent", "RUStudyHubBot/1.0"),
            "Accept-Language": "en-IN,hi;q=0.8",
        })
    return _session


def get_with_retry(url: str, *, attempts: int = 4, timeout: int | None = None, stream: bool = False,
                   method: str = "GET", **kw) -> requests.Response:
    """Exponential backoff with jitter. Raises the last exception if all attempts fail."""
    timeout = timeout or sources_cfg().get("timeout_seconds", 45)
    last = None
    for i in range(attempts):
        try:
            r = http().request(method, url, timeout=timeout, stream=stream, **kw)
            if r.status_code in (429, 500, 502, 503, 504):
                raise requests.HTTPError(f"HTTP {r.status_code}", response=r)
            return r
        except requests.RequestException as e:  # noqa: PERF203
            last = e
            if i < attempts - 1:
                time.sleep(min(60, (2 ** i) * 2 + random.uniform(0, 1.5)))
    raise last  # type: ignore[misc]


def log(*a):
    print(f"[{datetime.now(IST).strftime('%H:%M:%S')}]", *a, flush=True)
