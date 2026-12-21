"""Fact Lock: read the official notice text and keep only facts that literally appear in it.

Every value the AI returns is checked against the source text. A value that cannot be found verbatim
(dates, fees, numbers) is replaced with "Not mentioned in notice". Nothing is guessed.
"""
from __future__ import annotations

import io
import re

from bs4 import BeautifulSoup
from pypdf import PdfReader

from common import get_with_retry, normalize_text, quality_cfg, sources_cfg

NM = quality_cfg()["not_mentioned_text_en"]
DEV_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")
FACT_FIELDS = ["title", "source_site", "source_url", "published_date", "course", "semester",
               "key_dates", "fees", "documents", "action_required"]


def fetch_source_text(item: dict) -> tuple[str, str]:
    """Returns (text, quality) where quality is ok | unreadable | unavailable. Nothing is stored or re-hosted."""
    try:
        r = get_with_retry(item["url"], stream=True, timeout=60)
        if r.status_code != 200:
            return "", "unavailable"
        cap = sources_cfg()["max_pdf_bytes"]
        buf = io.BytesIO()
        for chunk in r.iter_content(65536):
            buf.write(chunk)
            if buf.tell() > cap:
                return "", "unavailable"
        raw = buf.getvalue()
        ctype = r.headers.get("Content-Type", "").lower()
        if item.get("is_pdf") or raw[:4] == b"%PDF" or "pdf" in ctype:
            reader = PdfReader(io.BytesIO(raw))
            text = "\n".join((p.extract_text() or "") for p in reader.pages[:15])
        else:
            soup = BeautifulSoup(raw, "lxml")
            for t in soup(["script", "style", "nav", "header", "footer"]):
                t.decompose()
            text = soup.get_text("\n", strip=True)
    except Exception:  # noqa: BLE001
        return "", "unavailable"
    text = re.sub(r"[ \t]+", " ", text)
    return text[:30000], text_quality(text)


def text_quality(text: str) -> str:
    """Scanned PDFs give no text; legacy Kruti Dev Hindi fonts give Latin gibberish like 'jktLFkku fo'ofo|ky;'."""
    t = text.strip()
    if len(t) < 120:
        return "unreadable"
    words = re.findall(r"[A-Za-z]{3,}", t)
    if words:
        vowel_less = sum(1 for w in words if not re.search(r"[aeiouAEIOU]", w))
        krutidev_marks = len(re.findall(r"[;\|\]\[]\w|\w[;\|]", t))
        if vowel_less / len(words) > 0.35 or krutidev_marks > len(words) * 0.25:
            return "unreadable"
    return "ok"


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", normalize_text(str(s)).translate(DEV_DIGITS))


def in_source(value: str, source_norm: str) -> bool:
    v = _norm(value).strip(" .,:;-")
    if not v:
        return False
    if v in source_norm:
        return True
    # tolerate separators: 30/10/2026 vs 30-10-2026 vs 30.10.2026
    v2 = re.sub(r"[./-]", "/", v)
    s2 = re.sub(r"(\d)[./-](?=\d)", r"\1/", source_norm)
    return v2 in s2


def numbers_in(text: str) -> set[str]:
    return set(re.findall(r"\d+", str(text).translate(DEV_DIGITS)))


def lock_facts(ai_facts: dict, item: dict, source_text: str) -> dict:
    src = _norm(source_text + " " + item["title"])
    src_numbers = numbers_in(source_text + " " + item["title"])
    out = {
        "title": item["title"],
        "source_site": item["source_id"],
        "source_url": item["url"],
        "published_date": NM,
        "course": NM,
        "semester": NM,
        "key_dates": [],
        "fees": [],
        "documents": [],
        "action_required": NM,
    }
    pd = str(ai_facts.get("published_date") or "")
    if pd and in_source(pd, src):
        out["published_date"] = pd.strip()
    elif item.get("listed_date"):
        out["published_date"] = item["listed_date"] + " (date shown on official listing)"

    for f in ("course", "semester", "action_required"):
        v = str(ai_facts.get(f) or "").strip()
        if v and v.lower() not in ("null", "none", "n/a", NM.lower()):
            # free-text fields: every number in them must exist in the notice, and they must be short
            if numbers_in(v) <= src_numbers and len(v) <= 300:
                out[f] = v

    for kd in ai_facts.get("key_dates") or []:
        d = str(kd.get("date_as_written") or "").strip()
        ev = str(kd.get("event") or "").strip()
        if d and ev and in_source(d, src) and numbers_in(ev) <= src_numbers:
            out["key_dates"].append({"event": ev[:160], "event_hi": str(kd.get("event_hi") or ev)[:160], "date": d})

    for fee in ai_facts.get("fees") or []:
        amt = str(fee.get("amount_as_written") or "").strip()
        lab = str(fee.get("item") or "").strip()
        if amt and lab and numbers_in(amt) and numbers_in(amt) <= src_numbers and in_source(re.sub(r"[^\d]", "", amt) or "x", src):
            out["fees"].append({"item": lab[:160], "item_hi": str(fee.get("item_hi") or lab)[:160], "amount": amt})

    for doc in ai_facts.get("documents") or []:
        d = str(doc).strip()
        if d and numbers_in(d) <= src_numbers and len(d) < 200:
            out["documents"].append(d)
    return out


FACTS_SYSTEM = """You extract facts from an official University of Rajasthan notice. Output JSON only.
Rules:
- Copy dates and money amounts EXACTLY as written in the notice text (field *_as_written). Do not convert, compute or infer.
- If a field is not present in the text, use null (or [] for lists). Never guess.
- event / item labels: short English; event_hi / item_hi: natural Hindi.
Schema:
{"published_date": str|null, "course": str|null, "semester": str|null,
 "key_dates": [{"event": str, "event_hi": str, "date_as_written": str}],
 "fees": [{"item": str, "item_hi": str, "amount_as_written": str}],
 "documents": [str], "action_required": str|null}"""
