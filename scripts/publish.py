"""Auto-publisher: queue -> Fact Lock -> bilingual article JSON (content/articles/) -> pending Telegram posts.

On AI failure the item stays in the queue (status "held") and is retried next run; nothing broken is published.
Writes data/publisher_state.json with run stats used by alerts and the daily report.
"""
from __future__ import annotations

import json
import re
import sys

from ai import AIUnavailable, complete_json
from common import CONTENT, DATA, load_json, log, normalize_text, now_iso, quality_cfg, save_json, sha, site_cfg, slugify
from factlock import FACTS_SYSTEM, NM, fetch_source_text, lock_facts, numbers_in

Q = quality_cfg()
SITE = site_cfg()
ART_DIR = CONTENT / "articles"
BANNED = [b.lower() for b in Q["banned_phrases"]]

KIND_LABEL = {
    "result": ("Result", "रिज़ल्ट"), "admit_card": ("Admit Card", "एडमिट कार्ड"), "timetable": ("Time Table", "टाइम टेबल"),
    "syllabus": ("Syllabus", "सिलेबस"), "exam_form": ("Exam Form", "परीक्षा फॉर्म"), "revaluation": ("Revaluation", "पुनर्मूल्यांकन"),
    "academic_calendar": ("Academic Calendar", "शैक्षणिक कैलेंडर"), "circular": ("Notice", "सूचना"),
}

ARTICLE_SYSTEM = f"""You write for RU Study Hub, an INDEPENDENT student portal (not the university). Voice: an experienced
Jaipur academic help-desk that has handled thousands of RU student queries. Plain, practical, warm, zero fluff.
Write BOTH English and natural, idiomatic Hindi (the way a Jaipur senior explains it; Hinglish words like form, fee,
roll number are fine). Hindi is NOT a word-for-word translation of the English.

HARD RULES (violations are rejected automatically):
- Use ONLY the facts given. Every date, fee, number or course name you mention must appear in FACTS or SOURCE EXCERPT.
- If something is unknown write exactly "{NM}" (English) or "{Q['not_mentioned_text_hi']}" (Hindi). Never estimate.
- Never claim to be the university, a professor, or an expert panel. No badges, no "official" claims about this site.
- Banned: {", ".join(Q['banned_phrases'][:12])}, generic intros/outros, emoji walls (max 1 emoji total).
- Add practical edge cases only when relevant: late fee slabs, name/DOB mismatch between marksheet and form,
  roll number vs enrollment number confusion, payment deducted but form not submitted, keeping the fee receipt.
  Phrase edge cases as general advice, not as facts from this notice.
- Steps must point to the official portal for any action needing login, payment or form filling.

Output JSON:
{{"title_en": str, "title_hi": str, "meta_en": str (<=155 chars), "meta_hi": str,
 "en": {{"summary": [str, str, str], "eligibility": [str], "steps": [str], "edge_cases": [str], "faq": [{{"q": str, "a": str}}]}},
 "hi": {{"summary": [str, str, str], "eligibility": [str], "steps": [str], "edge_cases": [str], "faq": [{{"q": str, "a": str}}]}},
 "teaser_hi": str (one line, curiosity without clickbait lies, no emoji)}}
FAQ: 3-5 items each language."""


def _all_text(obj) -> str:
    if isinstance(obj, dict):
        return " ".join(_all_text(v) for v in obj.values())
    if isinstance(obj, list):
        return " ".join(_all_text(v) for v in obj)
    return str(obj)


def make_article_validator(facts: dict, source_text: str, title: str):
    allowed = numbers_in(source_text + " " + title + " " + json.dumps(facts, ensure_ascii=False)) | {str(i) for i in range(0, 11)}

    def validate(out: dict):
        for lang in ("en", "hi"):
            if not isinstance(out.get(lang), dict) or not out[lang].get("summary") or not out[lang].get("steps"):
                raise ValueError(f"missing {lang} sections")
        txt = _all_text(out)
        low = normalize_text(txt)
        hit = [b for b in BANNED if b in low]
        if hit:
            raise ValueError(f"banned phrases: {hit}")
        stray = numbers_in(txt) - allowed
        if stray:
            raise ValueError(f"numbers not in notice (fact lock): {sorted(stray)[:8]}")
        if not out.get("title_en") or not out.get("title_hi"):
            raise ValueError("missing titles")
    return validate


def unique_slug(base: str, existing: set[str], url: str) -> str:
    slug = base
    if slug in existing:
        slug = f"{base}-{sha(url, 6)}"
    return slug


def build_article(item: dict, existing_slugs: set[str], fallback_log: list[str]) -> tuple[dict | None, str]:
    text, quality = fetch_source_text(item)
    if quality != "ok":
        return None, f"listed_only:{quality}"
    excerpt = text[:9000]
    facts_raw, p1, fl1 = complete_json(FACTS_SYSTEM, f"NOTICE TITLE: {item['title']}\nNOTICE TEXT:\n{excerpt}")
    fallback_log += fl1
    facts = lock_facts(facts_raw, item, text)
    user = (f"KIND: {item['kind']}\nFACTS (locked, use only these):\n{json.dumps(facts, ensure_ascii=False, indent=1)}\n\n"
            f"SOURCE EXCERPT:\n{excerpt[:5000]}")
    body, p2, fl2 = complete_json(ARTICLE_SYSTEM, user, validate=make_article_validator(facts, text, item["title"]))
    fallback_log += fl2

    existing_slug = item.get("existing_slug")
    prev = load_json(ART_DIR / f"{existing_slug}.json", None) if existing_slug else None
    slug = existing_slug if prev else unique_slug(slugify(body["title_en"]), existing_slugs, item["norm_url"])
    art = {
        "slug": slug,
        "kind": item["kind"],
        "kind_label": KIND_LABEL.get(item["kind"], KIND_LABEL["circular"]),
        "title_en": body["title_en"].strip(),
        "title_hi": body["title_hi"].strip(),
        "meta_en": body.get("meta_en", "")[:160],
        "meta_hi": body.get("meta_hi", "")[:160],
        "facts": facts,
        "en": body["en"],
        "hi": body["hi"],
        "teaser_hi": body.get("teaser_hi", ""),
        "source_page": item["source_page"],
        "first_published": prev["first_published"] if prev else now_iso(),
        "updated": now_iso(),
        "last_checked": now_iso(),
        "providers": [p1, p2],
        "update_note": None,
        "history": (prev or {}).get("history", []),
    }
    if prev:
        changed = []
        old_dates = {d["event"]: d["date"] for d in prev["facts"].get("key_dates", [])}
        for d in facts["key_dates"]:
            if d["event"] in old_dates and old_dates[d["event"]] != d["date"]:
                changed.append(f"{d['event']}: {old_dates[d['event']]} → {d['date']}")
        art["update_note"] = {
            "date": now_iso(),
            "en": "The university amended this notice. " + ("Changed: " + "; ".join(changed) if changed else "Details below reflect the latest version."),
            "hi": "यूनिवर्सिटी ने यह सूचना संशोधित की है। " + ("बदलाव: " + "; ".join(changed) if changed else "नीचे दी गई जानकारी नए संस्करण के अनुसार है।"),
        }
        art["history"].append({"date": now_iso(), "note": art["update_note"]["en"]})
    return art, "published"


def main() -> int:
    ART_DIR.mkdir(parents=True, exist_ok=True)
    queue = load_json(DATA / "queue.json", [])
    seen = load_json(DATA / "seen.json", {})
    state = load_json(DATA / "publisher_state.json", {"consecutive_failed_runs": 0, "runs": []})
    pending = load_json(DATA / "pending_posts.json", [])
    existing = {p.stem for p in ART_DIR.glob("*.json")} | {p.stem for p in (CONTENT / "pages").glob("*.json")}

    published, held, listed_only, fallback_events, published_results = [], [], [], [], []
    ai_failures = 0
    remaining = []
    limit = SITE.get("max_articles_per_run", 6)
    processed = 0
    for item in queue:
        if processed >= limit:
            remaining.append(item)
            continue
        if item.get("skip_ai"):
            # result declarations: no notice text to explain; post the verbatim title once, link to the results hub
            pending.append({"type": "result", "title": item["title"], "url": item["url"]})
            published_results.append(item["title"])
            continue
        processed += 1
        flog: list[str] = []
        try:
            art, status = build_article(item, existing, flog)
        except AIUnavailable as e:
            ai_failures += 1
            item["attempts"] = item.get("attempts", 0) + 1
            item["status"] = "held"
            item["last_error"] = str(e)[:500]
            remaining.append(item)
            held.append(item["title"])
            fallback_events.append({"title": item["title"], "log": str(e)[:300]})
            continue
        except Exception as e:  # noqa: BLE001 - parse/network surprises: hold, don't crash the run
            item["attempts"] = item.get("attempts", 0) + 1
            item["status"] = "held"
            item["last_error"] = f"{type(e).__name__}: {e}"[:500]
            if item["attempts"] < 6:
                remaining.append(item)
            held.append(item["title"])
            continue
        if [f for f in flog if "no key" not in f]:
            fallback_events.append({"title": item["title"], "log": " | ".join(flog)[:300]})
        if art is None:
            listed_only.append(item["title"])
            continue
        save_json(ART_DIR / f"{art['slug']}.json", art)
        existing.add(art["slug"])
        if item["norm_url"] in seen:
            seen[item["norm_url"]]["slug"] = art["slug"]
        published.append({"slug": art["slug"], "title": art["title_en"], "amended": bool(art["update_note"])})
        pending.append({"slug": art["slug"], "teaser_hi": art["teaser_hi"], "title_hi": art["title_hi"],
                        "title_en": art["title_en"], "amended": bool(art["update_note"])})

    # A run counts as failed only when AI was needed and every provider failed for every attempted item.
    run_failed = processed > 0 and ai_failures > 0 and not published and ai_failures == len(held)
    state["consecutive_failed_runs"] = state.get("consecutive_failed_runs", 0) + 1 if run_failed else 0
    state["last_run"] = now_iso()
    if published or published_results:
        state["last_publish"] = now_iso()
    state["runs"] = (state.get("runs", []) + [{
        "at": now_iso(), "published": len(published), "results_posted": len(published_results), "held": len(held), "listed_only": len(listed_only),
        "fallbacks": len(fallback_events), "failed": run_failed}])[-60:]
    state["last_published"] = published
    state["last_fallbacks"] = fallback_events[-10:]
    state["last_held"] = held[-10:]
    if run_failed:
        state["last_failure_reason"] = fallback_events[-1]["log"] if fallback_events else "unknown"

    save_json(DATA / "queue.json", remaining)
    save_json(DATA / "seen.json", seen)
    save_json(DATA / "publisher_state.json", state)
    save_json(DATA / "pending_posts.json", pending)
    log(f"publish: {len(published)} published, {len(held)} held, {len(listed_only)} listed-only, "
        f"consecutive_failed_runs={state['consecutive_failed_runs']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
