"""Hourly watchdog. Sends an admin alert ONLY for actionable problems (deduped 24h per issue by notify.py).

 (a) live site non-200 / broken critical routes
 (b) auto-publisher failed 2+ consecutive scheduled runs (all AI fallbacks exhausted)
 (c) an official source returned empty/parse error for 48h+ (likely layout change or bot wall)
 (d) early warnings: AI quota >= 85%, Cloudflare token / SSL / domain expiry within 14 days,
     Telegram bot token invalid, zero-post streak during active season
Resolved issues are marked resolved so a recurrence alerts again.
"""
from __future__ import annotations

import os
import socket
import ssl
import sys
from datetime import datetime, timedelta
from urllib.parse import urlsplit

import requests

from common import DATA, IST, load_json, log, now_utc, site_cfg
from health_check import check as health
from notify import cmd_alert, cmd_resolve

S = site_cfg()


def alert_or_resolve(cond: bool, issue: str, component: str, reason: str, fix: str) -> None:
    if cond:
        cmd_alert(issue, component, reason, fix)
    else:
        cmd_resolve(issue)


def age_hours(iso: str | None) -> float:
    if not iso:
        return 1e9
    return (now_utc() - datetime.fromisoformat(iso)).total_seconds() / 3600


def ssl_days_left(host: str) -> float | None:
    try:
        ctx = ssl.create_default_context()
        with socket.create_connection((host, 443), timeout=15) as sock, ctx.wrap_socket(sock, server_hostname=host) as s:
            exp = datetime.strptime(s.getpeercert()["notAfter"], "%b %d %H:%M:%S %Y %Z")
        return (exp - datetime.utcnow()).total_seconds() / 86400
    except Exception:  # noqa: BLE001
        return None


def domain_days_left(host: str) -> float | None:
    if host.endswith(".pages.dev"):
        return None  # Cloudflare-owned; nothing for us to renew
    apex = ".".join(host.split(".")[-2:])
    try:
        r = requests.get(f"https://rdap.org/domain/{apex}", timeout=20)
        for ev in r.json().get("events", []):
            if ev.get("eventAction") == "expiration":
                exp = datetime.fromisoformat(ev["eventDate"].replace("Z", "+00:00"))
                return (exp - now_utc()).total_seconds() / 86400
    except Exception:  # noqa: BLE001
        return None
    return None


def main() -> int:
    host = urlsplit(S["base_url"]).netloc

    # (a) live site
    fails = health(S["base_url"], rounds=2, wait=15)
    alert_or_resolve(bool(fails), "site_down", "Cloudflare Pages / live site", "; ".join(fails)[:600],
                     "Open the Deploy workflow log; if the last deploy is bad run 'Rollback' workflow or re-run Deploy.")

    # (b) publisher
    ps = load_json(DATA / "publisher_state.json", {})
    n = ps.get("consecutive_failed_runs", 0)
    alert_or_resolve(n >= 2, "publisher_failing", "Auto-publisher (AI chain)",
                     f"{n} consecutive runs with every AI provider failing. Last: {ps.get('last_failure_reason', 'n/a')}",
                     "Check AI keys/quotas in GitHub Secrets (GEMINI/OPENROUTER/GROQ) or swap OPENROUTER_MODEL to another :free model.")

    # (c) sources stale 48h (a known, expected bot check, e.g. univraj.org, is logged but never alerted)
    from common import sources_cfg
    expected_wall = {s["id"] for s in sources_cfg()["sources"] if s.get("expected_bot_check")}
    for sid, h in load_json(DATA / "source_health.json", {}).items():
        if sid in expected_wall and h.get("wall") == "bot_check":
            log(f"source {sid}: known bot check, skipped by policy (no alert)")
            cmd_resolve(f"source_{sid}_stale")
            continue
        stale = h.get("last_error") and age_hours(h.get("last_success") or h.get("first_failure")) >= 48
        reason = h.get("last_error", "")
        wall = "captcha" in reason.lower() or "login" in reason.lower()
        alert_or_resolve(bool(stale), f"source_{sid}_stale", f"Scraper: {h.get('name', sid)}",
                         f"No notices parsed for 48h+. Last error: {reason}",
                         ("Source shows a bot/login wall; we never bypass it. Add an alternate public listing page for this source in config/sources.json."
                          if wall else "Open the page, update link filters/keywords in config/sources.json, run 'Publish' manually."))

    # (d1) AI quota
    q = load_json(DATA / "quota.json", {}).get(datetime.now(IST).strftime("%Y-%m-%d"), {})
    hot = [f"{p}: {v['calls']}/{v['limit']}" for p, v in q.items() if v.get("limit") and v["calls"] / v["limit"] >= 0.85]
    if os.getenv("OPENROUTER_API_KEY"):
        try:
            k = requests.get("https://openrouter.ai/api/v1/key", headers={"Authorization": f"Bearer {os.environ['OPENROUTER_API_KEY']}"}, timeout=20).json().get("data", {})
            if k.get("limit") and k.get("usage") is not None and k["usage"] / k["limit"] >= 0.85:
                hot.append(f"openrouter credit {k['usage']}/{k['limit']}")
        except Exception:  # noqa: BLE001
            pass
    alert_or_resolve(bool(hot), "ai_quota_high", "AI providers", "Quota at 85%+: " + ", ".join(hot),
                     "Lower max_articles_per_run in config/site.json or add another free provider key.")

    # (d2) Cloudflare token expiry / validity
    if os.getenv("CLOUDFLARE_API_TOKEN"):
        try:
            r = requests.get("https://api.cloudflare.com/client/v4/user/tokens/verify",
                             headers={"Authorization": f"Bearer {os.environ['CLOUDFLARE_API_TOKEN']}"}, timeout=20).json()
            res = r.get("result") or {}
            exp = res.get("expires_on")
            days = (datetime.fromisoformat(exp.replace("Z", "+00:00")) - now_utc()).days if exp else None
            bad = not r.get("success") or res.get("status") != "active"
            alert_or_resolve(bad or (days is not None and days <= 14), "cf_token_expiry", "Cloudflare API token",
                             "Token invalid/inactive" if bad else f"Token expires in {days} days",
                             "Create a new token (Pages:Edit) and update CLOUDFLARE_API_TOKEN secret.")
        except Exception:  # noqa: BLE001
            pass

    # (d3) Telegram bot token
    if os.getenv("TELEGRAM_BOT_TOKEN"):
        try:
            ok = requests.get(f"https://api.telegram.org/bot{os.environ['TELEGRAM_BOT_TOKEN']}/getMe", timeout=20).json().get("ok")
            if not ok:
                log("telegram token invalid (alert cannot be delivered through Telegram itself; failing job)")
                return 1
        except Exception:  # noqa: BLE001
            pass

    # (d4) SSL + domain expiry
    days = ssl_days_left(host)
    alert_or_resolve(days is not None and days <= 14, "ssl_expiry", f"SSL {host}", f"Certificate expires in {days and round(days)} days",
                     "Cloudflare auto-renews; if it hasn't, check the custom domain's DNS/CAA records in the Pages project.")
    ddays = domain_days_left(host)
    alert_or_resolve(ddays is not None and ddays <= 14, "domain_expiry", f"Domain {host}", f"Domain expires in {ddays and round(ddays)} days",
                     "Renew the domain at your registrar.")

    # (d5) zero-post streak during active season
    month = datetime.now(IST).month
    streak_days = S.get("zero_post_streak_days", 5)
    last_pub = ps.get("last_publish")
    zero = month in S.get("active_season_months", []) and ps.get("last_run") and age_hours(last_pub) >= streak_days * 24
    alert_or_resolve(bool(zero), "zero_post_streak", "Auto-publisher",
                     f"Nothing published for {streak_days}+ days during active season (last: {last_pub or 'never'}).",
                     "Check source health and the queue (data/queue.json); the portals may have changed layout silently.")
    log("monitor done")
    return 0


if __name__ == "__main__":
    sys.exit(main())
