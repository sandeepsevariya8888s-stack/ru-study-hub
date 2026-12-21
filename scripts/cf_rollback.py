"""Cloudflare Pages: remember the last-known-good deployment and roll back to it.

  python scripts/cf_rollback.py mark-good   # after a passing health check
  python scripts/cf_rollback.py rollback    # after a failed health check

Env: CLOUDFLARE_API_TOKEN, CLOUDFLARE_ACCOUNT_ID ; project name from config/site.json
"""
from __future__ import annotations

import os
import sys

import requests

from common import DATA, load_json, log, now_iso, save_json, site_cfg

API = "https://api.cloudflare.com/client/v4"


def _h():
    return {"Authorization": f"Bearer {os.environ['CLOUDFLARE_API_TOKEN']}"}


def _proj():
    return f"{API}/accounts/{os.environ['CLOUDFLARE_ACCOUNT_ID']}/pages/projects/{site_cfg()['cf_project_name']}"


def production_deployments() -> list[dict]:
    r = requests.get(f"{_proj()}/deployments", headers=_h(), params={"env": "production", "per_page": 15}, timeout=30)
    r.raise_for_status()
    return r.json()["result"]


def mark_good() -> int:
    deps = production_deployments()
    ok = [d for d in deps if (d.get("latest_stage") or {}).get("status") == "success"]
    if not ok:
        log("no successful deployment to mark")
        return 0
    st = load_json(DATA / "deploy_state.json", {})
    st.update({"last_good_id": ok[0]["id"], "last_good_url": ok[0].get("url"), "marked_at": now_iso()})
    save_json(DATA / "deploy_state.json", st)
    log(f"last-known-good = {ok[0]['id']}")
    return 0


def rollback() -> int:
    st = load_json(DATA / "deploy_state.json", {})
    target = st.get("last_good_id")
    deps = production_deployments()
    current = deps[0]["id"] if deps else None
    if not target or target == current:
        cands = [d for d in deps[1:] if (d.get("latest_stage") or {}).get("status") == "success"]
        target = cands[0]["id"] if cands else None
    if not target:
        log("rollback: no earlier good deployment found")
        return 1
    r = requests.post(f"{_proj()}/deployments/{target}/rollback", headers=_h(), timeout=60)
    log(f"rollback to {target}: HTTP {r.status_code} {r.text[:200]}")
    st["last_rollback"] = {"at": now_iso(), "to": target, "from": current, "http": r.status_code}
    save_json(DATA / "deploy_state.json", st)
    return 0 if r.ok else 1


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    sys.exit(mark_good() if cmd == "mark-good" else rollback() if cmd == "rollback" else 2)
