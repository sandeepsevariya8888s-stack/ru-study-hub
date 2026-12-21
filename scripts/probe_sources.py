"""Connectivity probe for official sources from the current runner. Writes data/source_probe.json and a job summary."""
import json, os, time
import requests
from common import DATA, now_iso, save_json, sources_cfg
out = {"at": now_iso(), "runner": os.getenv("RUNNER_NAME", "local"), "results": {}}
for s in sources_cfg()["sources"]:
    for page in s["pages"]:
        t = time.time()
        try:
            r = requests.get(page, timeout=45, headers={"User-Agent": sources_cfg()["user_agent"]})
            body = r.text[:20000].lower()
            wall = "challenges.cloudflare.com" in body or "<title>just a moment" in body
            res = f"HTTP {r.status_code}" + (" (bot check, skipped)" if wall else "") + f", {len(r.content)} bytes"
        except Exception as e:
            res = f"{type(e).__name__}"
        out["results"][page] = f"{res}, {round(time.time() - t, 1)}s"
save_json(DATA / "source_probe.json", out)
lines = ["### Source connectivity from this runner", ""] + [f"- {k}: {v}" for k, v in out["results"].items()]
print("\n".join(lines))
if os.getenv("GITHUB_STEP_SUMMARY"):
    open(os.environ["GITHUB_STEP_SUMMARY"], "a").write("\n".join(lines) + "\n")
