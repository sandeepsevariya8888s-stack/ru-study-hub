"""Telegram: public channel posts (after successful deploy) + low-noise admin alerts with 24h dedupe.

Usage
  python scripts/notify.py post                       # post pending articles to TELEGRAM_CHAT_ID
  python scripts/notify.py alert <issue_id> <component> "<reason>" "<fix>"
  python scripts/notify.py resolve <issue_id>
"""
from __future__ import annotations

import os
import random
import sys
from datetime import datetime, timedelta

import requests

from common import DATA, load_json, log, now_iso, now_utc, save_json, site_cfg

S = site_cfg()


def tg_send(chat_id: str, text: str, disable_preview: bool = False) -> bool:
    token = os.getenv("TELEGRAM_BOT_TOKEN", "")
    if not token or not chat_id:
        log("telegram: token/chat not configured, skipping")
        return False
    for i in range(3):
        try:
            r = requests.post(f"https://api.telegram.org/bot{token}/sendMessage", timeout=30,
                              json={"chat_id": chat_id, "text": text, "parse_mode": "HTML",
                                    "disable_web_page_preview": disable_preview})
            if r.status_code == 200:
                return True
            if r.status_code == 429:
                import time
                time.sleep(int(r.json().get("parameters", {}).get("retry_after", 5)) + 1)
                continue
            log(f"telegram HTTP {r.status_code}: {r.text[:200]}")
            return False
        except requests.RequestException as e:
            log(f"telegram error: {e}")
    return False


OPENERS_NEW = ["", "ध्यान दें: ", "काम की खबर: "]
OPENERS_AMENDED = ["सूचना में बदलाव: ", "अपडेट: "]


def teaser(p: dict) -> str:
    import html
    if p.get("type") == "result":
        return (f"रिज़ल्ट जारी: <b>{html.escape(p['title'])}</b>\n"
                f"रोल नंबर से अपना रिज़ल्ट आधिकारिक पोर्टल पर देखें। रिज़ल्ट के बाद क्या करें, यहाँ पढ़ें:\n{S['base_url']}/results/")
    base = (p.get("teaser_hi") or p["title_hi"]).strip()
    opener = random.choice(OPENERS_AMENDED if p.get("amended") else OPENERS_NEW)
    url = f"{S['base_url']}/updates/{p['slug']}/"
    return f"{html.escape(opener + base)}\n\n<b>{html.escape(p['title_hi'])}</b>\n{url}"


def cmd_post() -> int:
    pending = load_json(DATA / "pending_posts.json", [])
    chat = os.getenv("TELEGRAM_CHAT_ID", "")
    left = []
    results = [p for p in pending if p.get("type") == "result"]
    pending = [p for p in pending if p.get("type") != "result"]
    if results:  # one digest message per run instead of one post per result
        import html
        lines = "\n".join(f"• {html.escape(r['title'])}" for r in results[:15])
        more = f"\n…और {len(results) - 15} रिज़ल्ट" if len(results) > 15 else ""
        msg = f"<b>नए रिज़ल्ट जारी</b>\n{lines}{more}\n\nरोल नंबर से रिज़ल्ट आधिकारिक पोर्टल पर देखें। आगे क्या करें:\n{S['base_url']}/results/"
        if not tg_send(chat, msg):
            left += results
    for p in pending:
        if not tg_send(chat, teaser(p)):
            p["post_attempts"] = p.get("post_attempts", 0) + 1
            if p["post_attempts"] < 5:
                left.append(p)
    save_json(DATA / "pending_posts.json", left)
    log(f"telegram: posted {len(pending) - len(left)}, left {len(left)}")
    return 0


def cmd_alert(issue: str, component: str, reason: str, fix: str) -> int:
    alerts = load_json(DATA / "alerts.json", {})
    a = alerts.get(issue, {})
    last = a.get("last_sent")
    if a.get("active") and last and now_utc() - datetime.fromisoformat(last) < timedelta(hours=24):
        log(f"alert {issue}: deduped (sent {last})")
        a["suppressed"] = a.get("suppressed", 0) + 1
        alerts[issue] = a
        save_json(DATA / "alerts.json", alerts)
        return 0
    text = (f"<b>RU Study Hub alert</b>\n"
            f"<b>Issue:</b> {issue}\n<b>Component:</b> {component}\n<b>Reason:</b> {reason[:700]}\n"
            f"<b>Suggested fix:</b> {fix}\n<i>{now_iso()}</i>")
    sent = tg_send(os.getenv("ADMIN_TELEGRAM_CHAT_ID", ""), text, disable_preview=True)
    alerts[issue] = {"active": True, "last_sent": now_iso() if sent else last, "component": component,
                     "reason": reason[:500], "first_seen": a.get("first_seen") or now_iso(), "suppressed": 0}
    save_json(DATA / "alerts.json", alerts)
    return 0


def cmd_resolve(issue: str) -> int:
    alerts = load_json(DATA / "alerts.json", {})
    if issue in alerts and alerts[issue].get("active"):
        alerts[issue]["active"] = False
        alerts[issue]["resolved_at"] = now_iso()
        save_json(DATA / "alerts.json", alerts)
    return 0


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "post":
        sys.exit(cmd_post())
    if cmd == "alert" and len(sys.argv) >= 6:
        sys.exit(cmd_alert(*sys.argv[2:6]))
    if cmd == "resolve" and len(sys.argv) >= 3:
        sys.exit(cmd_resolve(sys.argv[2]))
    print(__doc__)
    sys.exit(2)
