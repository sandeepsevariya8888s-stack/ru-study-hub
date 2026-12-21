"""Pre-publish quality gate. Exit 1 blocks the commit/deploy.

Checks: banned AI phrases, emoji walls, forbidden branding, independent-portal disclaimer, canonical,
valid JSON-LD, duplicate slugs/titles, missing/invalid numbers in fact tables, thin articles, broken internal links.

  python scripts/quality_gate.py               # check only
  python scripts/quality_gate.py --quarantine  # move failing auto-articles to data/quarantine/ (then rebuild + re-run)
"""
from __future__ import annotations

import json
import re
import shutil
import sys
from collections import Counter
from urllib.parse import urlsplit

from bs4 import BeautifulSoup

from common import CONTENT, DATA, DIST, load_json, log, normalize_text, quality_cfg, save_json

Q = quality_cfg()
BANNED = [normalize_text(b) for b in Q["banned_phrases"]]
EMOJI = re.compile("[\U0001F300-\U0001FAFF\U00002600-\U000027BF\U0001F000-\U0001F2FF]")
NM = Q["not_mentioned_text_en"]


def check_articles() -> dict[str, list[str]]:
    """Errors keyed by article slug (these are quarantinable)."""
    errs: dict[str, list[str]] = {}
    for p in (CONTENT / "articles").glob("*.json"):
        a = load_json(p)
        e = []
        f = a.get("facts", {})
        for k in ("title", "source_url", "published_date", "course", "semester", "action_required"):
            if not str(f.get(k, "")).strip():
                e.append(f"fact '{k}' empty (must be a value or '{NM}')")
        for d in f.get("key_dates", []):
            if not re.search(r"\d", d.get("date", "")):
                e.append(f"key date without a number: {d}")
        for x in f.get("fees", []):
            if not re.search(r"\d", x.get("amount", "")):
                e.append(f"fee without a number: {x}")
        words = len(" ".join(json.dumps(a.get(l, {}), ensure_ascii=False) for l in ("en", "hi")).split())
        if words < Q["min_article_words"]:
            e.append(f"thin article ({words} words)")
        if not str(f.get("source_url", "")).startswith("http"):
            e.append("missing official source URL")
        txt = normalize_text(json.dumps({k: a.get(k) for k in ("en", "hi", "title_en", "title_hi", "teaser_hi")}, ensure_ascii=False))
        hits = [b for b in BANNED if b in txt]
        if hits:
            e.append(f"banned phrases {hits}")
        if e:
            errs[a.get("slug", p.stem)] = e
    return errs


def check_dist() -> tuple[list[str], dict[str, list[str]]]:
    site_errs: list[str] = []
    page_errs: dict[str, list[str]] = {}
    titles, slugs = Counter(), Counter()
    for p in list((CONTENT / "pages").glob("*.json")) + list((CONTENT / "articles").glob("*.json")):
        slugs[p.stem] += 1
    dupe_slugs = [s for s, c in slugs.items() if c > 1]
    if dupe_slugs:
        site_errs.append(f"duplicate slugs across pages/articles: {dupe_slugs}")
    for required in ("index.html", "404.html", "sitemap.xml", "robots.txt", "llms.txt", "_headers", "search-index.json", "status.json"):
        if not (DIST / required).exists():
            site_errs.append(f"missing dist/{required}")

    for f in DIST.rglob("*.html"):
        rel = "/" + str(f.relative_to(DIST)).replace("index.html", "")
        slug = rel.strip("/").split("/")[-1]
        is_article = rel.startswith("/updates/")
        e = []
        soup = BeautifulSoup(f.read_text(encoding="utf-8"), "lxml")
        title = soup.title.get_text() if soup.title else ""
        if not title:
            e.append("missing <title>")
        titles[title] += 1
        for bad in Q["brand_forbidden"]:
            if bad in title.lower() or bad in (soup.select_one(".brand").get_text().lower() if soup.select_one(".brand") else ""):
                e.append(f"forbidden branding '{bad}' in title/brand")
        if not soup.select_one(".disclaimer-bar") or not soup.select_one(".site-footer .disc"):
            e.append("independent-portal disclaimer missing")
        if f.name != "404.html" and not soup.find("link", rel="canonical"):
            e.append("missing canonical")
        for s in soup.find_all("script", type="application/ld+json"):
            try:
                json.loads(s.string or "")
            except json.JSONDecodeError:
                e.append("invalid JSON-LD")
        main = soup.find("main")
        text = main.get_text(" ", strip=True) if main else ""
        low = normalize_text(text)
        hits = [b for b in BANNED if b in low]
        if hits:
            e.append(f"banned phrases {hits}")
        if len(EMOJI.findall(text)) > Q["max_emoji_per_page"]:
            e.append("emoji wall")
        if is_article and not soup.select_one(".source-box a[href^='http']"):
            e.append("article without official source link")
        for a in soup.find_all("a", href=True):
            href = a["href"]
            if href.startswith("/") and not href.startswith("//"):
                path = urlsplit(href).path
                target = DIST / path.lstrip("/")
                if path.endswith("/"):
                    target = target / "index.html"
                if not target.exists():
                    e.append(f"broken internal link {href}")
        if e:
            (page_errs.setdefault(slug, []) if is_article else site_errs).extend(
                e if is_article else [f"{rel}: {x}" for x in e])
    dup_titles = [t for t, c in titles.items() if c > 1 and t]
    if dup_titles:
        site_errs.append(f"duplicate <title>: {dup_titles[:5]}")
    return site_errs, page_errs


def main() -> int:
    quarantine = "--quarantine" in sys.argv
    art_errs = check_articles()
    site_errs, page_errs = check_dist() if DIST.exists() else (["dist/ missing: run build.py first"], {})
    for k, v in page_errs.items():
        art_errs.setdefault(k, []).extend(v)

    report = {"site_errors": site_errs, "article_errors": art_errs}
    save_json(DATA / "gate_report.json", report)
    if art_errs and quarantine:
        qdir = DATA / "quarantine"
        qdir.mkdir(parents=True, exist_ok=True)
        for slug in art_errs:
            src = CONTENT / "articles" / f"{slug}.json"
            if src.exists():
                shutil.move(str(src), qdir / f"{slug}.json")
                log(f"gate: quarantined {slug}: {art_errs[slug]}")
        return 3  # caller rebuilds and re-runs the gate
    for e in site_errs:
        log("GATE SITE ERROR:", e)
    for k, v in art_errs.items():
        log(f"GATE ARTICLE ERROR [{k}]:", v)
    if site_errs or art_errs:
        return 1
    log("gate: passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
