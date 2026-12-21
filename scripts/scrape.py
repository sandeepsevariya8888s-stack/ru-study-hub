"""Monitor official RU portals, extract public notice links, dedupe by normalized URL + content hash.

Outputs
  data/seen.json           every notice ever seen (url -> hash, title, kind, first/last seen, slug)
  data/notices.json        latest public notices for the /notices/ page and search
  data/queue.json          NEW or AMENDED items waiting for the publisher
  data/source_health.json  per-source last success / last error (feeds 48h layout-change alert)

Never logs in, never solves CAPTCHAs, respects robots.txt, downloads nothing it re-hosts.
"""
from __future__ import annotations

import re
import sys
from urllib.parse import urljoin, urlsplit
from urllib import robotparser

from bs4 import BeautifulSoup

from common import (DATA, get_with_retry, load_json, log, normalize_text, normalize_url, now_iso,
                    save_json, sha, sources_cfg)

CFG = sources_cfg()
ALLOWED = {d.lower() for d in CFG["allowed_domains"]}
_robots: dict[str, robotparser.RobotFileParser | None] = {}


def robots_ok(url: str) -> bool:
    p = urlsplit(url)
    base = f"{p.scheme}://{p.netloc}"
    if base not in _robots:
        rp = robotparser.RobotFileParser()
        try:
            r = get_with_retry(base + "/robots.txt", attempts=2, timeout=20)
            if r.status_code == 200:
                rp.parse(r.text.splitlines())
                _robots[base] = rp
            else:
                _robots[base] = None  # no robots.txt -> allowed
        except Exception:  # noqa: BLE001
            _robots[base] = None
    rp = _robots[base]
    return True if rp is None else rp.can_fetch(CFG["user_agent"], url)


def classify(text: str, href: str) -> str | None:
    sp = urlsplit(href)
    t = normalize_text(text + " " + sp.path + " " + sp.query)  # host excluded: "result.uniraj.ac.in" must not tag everything
    for kind in ["result", "admit_card", "timetable", "syllabus", "revaluation", "exam_form", "academic_calendar", "circular"]:
        if any(k in t for k in CFG["keywords"][kind]):
            return kind
    if href.lower().endswith(".pdf"):
        return "circular"
    return None


def looks_like_login_or_captcha(html: str) -> bool:
    """Bot challenges (Cloudflare 'Just a moment'), CAPTCHAs and login walls are skipped, never bypassed."""
    h = html.lower()
    if "challenges.cloudflare.com" in h or "<title>just a moment" in h or "cf-chl" in h:
        return True
    return len(h) < 6000 and ("g-recaptcha" in h or ("captcha" in h and "<form" in h))


def extract_links(page_url: str, html: str, source_id: str, src: dict | None = None) -> list[dict]:
    src = src or {}
    must = src.get("link_must_contain") or []
    soup = BeautifulSoup(html, "lxml")
    for bad in soup(["script", "style", "noscript", "nav", "footer"]):
        bad.decompose()
    items, seen_local = [], set()
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        if href.startswith(("javascript:", "mailto:", "tel:", "#")):
            continue
        absu = urljoin(page_url, href)
        host = urlsplit(absu).netloc.lower()
        if host not in ALLOWED:
            continue
        text = re.sub(r"\s+", " ", a.get_text(" ", strip=True))
        if not text:
            text = a.get("title", "") or href.rsplit("/", 1)[-1]
        if len(text) < 6 or any(normalize_text(text) == ig or normalize_text(text).startswith(ig)
                                for ig in CFG["ignore_link_text"]):
            continue
        if must and not any(m in absu for m in must):
            continue
        kind = src.get("kind_override") or classify(text, absu)
        if not kind:
            continue
        nu = normalize_url(absu)
        if src.get("dedupe") == "title":
            nu = f"title://{source_id}/{sha(normalize_text(text))}"
        if nu in seen_local:
            continue
        seen_local.add(nu)
        # look for a date written next to the link (common on RU pages: "Dated 30/10/2026")
        ctx = a.find_parent(["li", "tr", "p"])
        ctx_text = re.sub(r"\s+", " ", ctx.get_text(" ", strip=True)) if ctx else text
        if len(ctx_text) > 500:  # container too big: a date in it may belong to another notice
            ctx_text = text
        m = re.search(r"\b(\d{1,2})[./-](\d{1,2})[./-](20\d{2})\b", ctx_text)
        listed_date = f"{m.group(3)}-{int(m.group(2)):02d}-{int(m.group(1)):02d}" if m else None
        items.append({
            "title": text[:300],
            "url": absu,
            "norm_url": nu,
            "source_id": source_id,
            "source_page": page_url,
            "kind": kind,
            "listed_date": listed_date,
            "is_pdf": absu.lower().split("?")[0].endswith(".pdf"),
            "skip_ai": src.get("kind_override") == "result",
        })
    return items


def content_fingerprint(item: dict) -> str:
    """Cheap fingerprint: HEAD validators for PDFs, else title. Amended PDFs at same URL change size/etag."""
    base = normalize_text(item["title"])
    if not item["is_pdf"] or item["norm_url"].startswith("title://"):
        return sha(base)
    try:
        r = get_with_retry(item["url"], method="HEAD", attempts=2, timeout=25, allow_redirects=True)
        validators = "|".join(r.headers.get(h, "") for h in ("ETag", "Content-Length", "Last-Modified"))
        if validators.strip("|"):
            return sha(base + "|" + validators)
    except Exception:  # noqa: BLE001
        pass
    return sha(base)


def main() -> int:
    seen = load_json(DATA / "seen.json", {})
    health = load_json(DATA / "source_health.json", {})
    queue = load_json(DATA / "queue.json", [])
    queued_urls = {q["norm_url"] for q in queue}
    run_items: list[dict] = []

    for src in CFG["sources"]:
        sid = src["id"]
        h = health.setdefault(sid, {"name": src["name"]})
        src_items, errors = [], []
        for page in src["pages"]:
            if not robots_ok(page):
                errors.append(f"robots.txt disallows {page}")
                continue
            try:
                r = get_with_retry(page)
                if r.status_code == 403 and looks_like_login_or_captcha(r.text):
                    errors.append(f"bot-check/login wall on {page} (skipped by policy)")
                    h["wall"] = "bot_check"
                    continue
                if r.status_code != 200:
                    errors.append(f"HTTP {r.status_code} on {page}")
                    continue
                r.encoding = r.apparent_encoding or r.encoding
                if looks_like_login_or_captcha(r.text):
                    errors.append(f"bot-check/login wall on {page} (skipped by policy)")
                    h["wall"] = "bot_check"
                    continue
                src_items += extract_links(page, r.text, sid, src)
            except Exception as e:  # noqa: BLE001
                errors.append(f"{type(e).__name__}: {str(e)[:160]} on {page}")
        h["last_run"] = now_iso()
        if src_items:
            h["last_success"] = now_iso()
            h["last_count"] = len(src_items)
            h["consecutive_empty"] = 0
            h.pop("last_error", None)
            h.pop("wall", None)
        else:
            h["consecutive_empty"] = h.get("consecutive_empty", 0) + 1
            h["last_error"] = "; ".join(errors) or "Page fetched but 0 notice links parsed (layout change?)"
            if "first_failure" not in h:
                h["first_failure"] = now_iso()
        if src_items:
            h.pop("first_failure", None)
        log(f"{sid}: {len(src_items)} links, errors={errors}")
        run_items += src_items

    known_sources = {v.get("source_id") for v in seen.values()}
    new_count = amended = 0
    bootstrap_new: dict[str, int] = {}
    for it in run_items:
        nu = it["norm_url"]
        prev = seen.get(nu)
        if prev and prev.get("last_checked_fp_at") and prev.get("kind") == it["kind"] and not it["is_pdf"]:
            fp = prev["hash"]
        else:
            fp = content_fingerprint(it)
        it["hash"] = fp
        if prev is None:
            seen[nu] = {**{k: it[k] for k in ("title", "url", "source_id", "kind", "listed_date")},
                        "hash": fp, "first_seen": now_iso(), "last_seen": now_iso(), "last_checked_fp_at": now_iso()}
            bootstrapping = it["source_id"] not in known_sources
            if bootstrapping:
                # first time we see this source: archive goes straight to "seen"; only a few newest
                # non-result notices get explainers, results get none (avoids a Telegram flood)
                n = bootstrap_new.get(it["source_id"], 0)
                if it.get("skip_ai") or n >= 3:
                    continue
                bootstrap_new[it["source_id"]] = n + 1
            if nu not in queued_urls:
                queue.append({**it, "status": "new", "attempts": 0, "queued_at": now_iso()})
                new_count += 1
        else:
            prev["last_seen"] = now_iso()
            prev["last_checked_fp_at"] = now_iso()
            if fp != prev["hash"] or normalize_text(it["title"]) != normalize_text(prev["title"]):
                prev["previous_hash"], prev["hash"] = prev["hash"], fp
                prev["previous_title"], prev["title"] = prev["title"], it["title"]
                prev["amended_at"] = now_iso()
                if nu not in queued_urls:
                    queue.append({**it, "status": "amended", "attempts": 0, "queued_at": now_iso(),
                                  "existing_slug": prev.get("slug")})
                    amended += 1

    notices = sorted(seen.values(), key=lambda x: (x.get("listed_date") or x["first_seen"][:10], x["first_seen"]), reverse=True)[:300]
    save_json(DATA / "notices.json", notices)
    save_json(DATA / "seen.json", seen)
    save_json(DATA / "queue.json", queue)
    save_json(DATA / "source_health.json", health)
    log(f"scrape done: {len(run_items)} links, {new_count} new, {amended} amended, queue={len(queue)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
