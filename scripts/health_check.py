"""Post-deploy health check of critical routes. Exit 1 on failure (workflow then rolls back and alerts).

  python scripts/health_check.py [base_url]
"""
from __future__ import annotations

import sys
import time

import requests

from common import DATA, log, now_iso, save_json, site_cfg

CRITICAL = [
    ("/", "RU <b>Study Hub"), ("/results/", "result.uniraj.ac.in"), ("/exam-form/", "univraj.org"),
    ("/nep-2020-syllabus/", "disclaimer-bar"), ("/notices/", "disclaimer-bar"), ("/sitemap.xml", "<urlset"),
    ("/robots.txt", "Sitemap:"), ("/llms.txt", "RU Study Hub"), ("/search-index.json", "["), ("/status.json", "RU Study Hub"),
]


def check(base: str, rounds: int = 4, wait: int = 20) -> list[str]:
    base = base.rstrip("/")
    failures: list[str] = []
    for r in range(rounds):
        failures = []
        for path, marker in CRITICAL:
            try:
                resp = requests.get(base + path, timeout=30, headers={"Cache-Control": "no-cache", "User-Agent": "RUStudyHub-HealthCheck"})
                if resp.status_code != 200:
                    failures.append(f"{path} -> HTTP {resp.status_code}")
                elif marker not in resp.text:
                    failures.append(f"{path} -> 200 but marker '{marker}' missing")
            except requests.RequestException as e:
                failures.append(f"{path} -> {type(e).__name__}")
        try:
            nf = requests.get(base + "/this-should-404-xyz/", timeout=30)
            if nf.status_code != 404:
                failures.append(f"404 route returns {nf.status_code}")
        except requests.RequestException:
            pass
        if not failures:
            break
        log(f"health round {r + 1}: {failures}")
        time.sleep(wait)  # edge propagation can lag a few seconds after deploy
    return failures


def main() -> int:
    base = sys.argv[1] if len(sys.argv) > 1 else site_cfg()["base_url"]
    failures = check(base)
    save_json(DATA / "health.json", {"checked": now_iso(), "base": base, "ok": not failures, "failures": failures})
    if failures:
        log("HEALTH FAILED:", failures)
        return 1
    log(f"health ok: {base}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
