"""IndexNow ping (Bing, Yandex, Seznam, Naver...) for new/changed URLs after each successful deploy. Env: INDEXNOW_KEY."""
from __future__ import annotations

import os
import sys
from urllib.parse import urlsplit

import requests

from common import DATA, DIST, load_json, log, now_iso, save_json, site_cfg


def main() -> int:
    key = os.getenv("INDEXNOW_KEY", "").strip()
    if not key:
        log("indexnow: INDEXNOW_KEY not set, skipping")
        return 0
    S = site_cfg()
    sent = load_json(DATA / "indexnow_sent.json", {})
    # lastmod per URL from sitemap
    import re
    sm = (DIST / "sitemap.xml").read_text(encoding="utf-8") if (DIST / "sitemap.xml").exists() else ""
    pairs = re.findall(r"<loc>(.*?)</loc><lastmod>(.*?)</lastmod>", sm)
    changed = [u for u, m in pairs if sent.get(u) != m]
    if not changed:
        log("indexnow: nothing changed")
        return 0
    body = {"host": urlsplit(S["base_url"]).netloc, "key": key, "keyLocation": f"{S['base_url']}/{key}.txt", "urlList": changed[:10000]}
    try:
        r = requests.post(S["indexnow_endpoint"], json=body, timeout=30)
        log(f"indexnow: {len(changed)} urls -> HTTP {r.status_code}")
        if r.status_code in (200, 202):
            for u, m in pairs:
                if u in changed:
                    sent[u] = m
            save_json(DATA / "indexnow_sent.json", sent)
            st = load_json(DATA / "publisher_state.json", {})
            st["last_indexnow"] = {"at": now_iso(), "count": len(changed), "http": r.status_code}
            save_json(DATA / "publisher_state.json", st)
    except requests.RequestException as e:
        log(f"indexnow error (non-fatal): {e}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
