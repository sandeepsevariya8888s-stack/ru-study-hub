"""Print a one-line summary of the last quality-gate report (used in alerts)."""
import json
import os

p = os.path.join(os.path.dirname(__file__), "..", "data", "gate_report.json")
if os.path.exists(p):
    r = json.load(open(p, encoding="utf-8"))
    parts = r.get("site_errors", [])[:3] + [f"{k}: {v[0]}" for k, v in list(r.get("article_errors", {}).items())[:3]]
    print(("; ".join(parts) or "gate failed without details")[:600])
else:
    print("build.py crashed before the gate ran (see run log)")
