"""Static site generator: content/ + data/ -> dist/ (HTML, sitemap, robots, llms.txt, 404, headers, search index, status)."""
from __future__ import annotations

import html
import json
import os
import shutil
import sys
from datetime import datetime

from common import CONTENT, DATA, DIST, STATIC, IST, ist_display, load_json, log, now_iso, quality_cfg, save_json, site_cfg

S = site_cfg()
Q = quality_cfg()
BASE = S["base_url"].rstrip("/")
NM_EN, NM_HI = Q["not_mentioned_text_en"], Q["not_mentioned_text_hi"]
e = html.escape
SOURCE_NAMES = {"main": "uniraj.ac.in", "exam": "univraj.org", "result": "result.uniraj.ac.in"}
OFFICIAL = S["official_portals"]

TILES = [
    ("results", "Results", "रिज़ल्ट", "result"),
    ("admit-card", "Admit Card", "एडमिट कार्ड", "admit"),
    ("time-table", "Time Table", "टाइम टेबल", "clock"),
    ("nep-2020-syllabus", "NEP-2020 Syllabus", "NEP-2020 सिलेबस", "book"),
    ("notes", "Guess Papers & Notes", "गेस पेपर और नोट्स", "notes"),
    ("exam-form", "Exam Form / Login", "परीक्षा फॉर्म / लॉगिन", "form"),
    ("revaluation-back-form", "Revaluation / Back Form", "पुनर्मूल्यांकन / बैक फॉर्म", "redo"),
    ("cgpa-to-percentage", "CGPA to % Calculator", "CGPA से % कैलकुलेटर", "calc"),
]
ICONS = {
    "result": "M4 4h16v16H4z M8 9h8 M8 13h5", "admit": "M3 6h18v12H3z M7 10h4 M7 14h6 M15 10h2v4h-2z",
    "clock": "M12 3a9 9 0 1 0 0 18a9 9 0 1 0 0-18z M12 7v5l3 2", "book": "M4 5h7v14H4z M13 5h7v14h-7z",
    "notes": "M6 3h9l3 3v15H6z M9 10h6 M9 14h6", "form": "M5 3h14v18H5z M8 8h8 M8 12h8 M8 16h4",
    "redo": "M4 12a8 8 0 1 0 3-6 M4 4v4h4", "calc": "M6 3h12v18H6z M9 7h6 M9 11h1 M14 11h1 M9 15h1 M14 15h1",
}


def bi(en: str, hi: str, tag: str = "span", cls: str = "") -> str:
    c = f" {cls}" if cls else ""
    return f'<{tag} class="lang-en{c}" lang="en">{en}</{tag}><{tag} class="lang-hi{c}" lang="hi">{hi}</{tag}>'


def icon(name: str) -> str:
    return f'<svg viewBox="0 0 24 24" aria-hidden="true"><path d="{ICONS[name]}"/></svg>'


def url_for(path: str) -> str:
    return BASE + path


def disclaimer_bar() -> str:
    return (f'<div class="disclaimer-bar" role="note">{bi("Independent student portal &middot; not the University of Rajasthan &middot; verify on official sites", "स्वतंत्र छात्र पोर्टल &middot; राजस्थान विश्वविद्यालय की आधिकारिक साइट नहीं &middot; आधिकारिक साइट पर ज़रूर जाँचें")}</div>')


def header() -> str:
    return f"""{disclaimer_bar()}
<header class="site-header"><div class="wrap">
  <a class="brand" href="/">RU <b>Study Hub</b></a>
  <nav aria-label="Main"><a href="/notices/">{bi("Latest", "ताज़ा")}</a><a href="/results/">{bi("Results", "रिज़ल्ट")}</a><a href="/nep-2020-syllabus/">{bi("Syllabus", "सिलेबस")}</a></nav>
  <div class="lang-toggle" role="group" aria-label="Language"><button type="button" data-set-lang="hi">हिंदी</button><button type="button" data-set-lang="en">EN</button></div>
</div></header>"""


def footer() -> str:
    eco = "".join(f'<li><a href="{e(x["url"])}" rel="noopener">{e(x["name"])}</a> &mdash; {bi(e(x["desc_en"]), e(x["desc_hi"]))}</li>'
                  for x in S["ecosystem"] if x.get("url"))
    return f"""<footer class="site-footer"><div class="wrap">
  <p class="disc">{bi(e(S["disclaimer_en"]), e(S["disclaimer_hi"]))}</p>
  <div class="cols">
    <div><h3>{bi("Official portals", "आधिकारिक पोर्टल")}</h3><ul>
      <li><a href="{OFFICIAL['main']}" rel="noopener">uniraj.ac.in</a></li>
      <li><a href="{OFFICIAL['exam']}" rel="noopener">univraj.org</a></li>
      <li><a href="{OFFICIAL['result']}" rel="noopener">result.uniraj.ac.in</a></li></ul></div>
    <div><h3>{bi("Our network", "हमारा नेटवर्क")}</h3><ul>{eco}</ul></div>
    <div><h3>RU Study Hub</h3><ul><li><a href="/about/">{bi("About & disclaimer", "हमारे बारे में")}</a></li><li><a href="/notices/">{bi("All updates", "सभी अपडेट")}</a></li><li><a href="/sitemap.xml">Sitemap</a></li></ul></div>
  </div>
  <p class="small">{bi("Compiled by", "संकलन:")} {e(S["desk_name"])} &middot; &copy; {datetime.now(IST).year} RU Study Hub</p>
</div></footer>"""


def page(path: str, title: str, desc: str, body: str, jsonld: list | None = None, noindex: bool = False) -> str:
    ld = "".join(f'<script type="application/ld+json">{json.dumps(j, ensure_ascii=False)}</script>' for j in (jsonld or []))
    robots = '<meta name="robots" content="noindex">' if noindex else '<meta name="robots" content="index,follow,max-image-preview:large">'
    return f"""<!doctype html>
<html lang="hi-IN" data-lang="{S['default_lang']}">
<head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{e(title)}</title>
<meta name="description" content="{e(desc)}">
<link rel="canonical" href="{url_for(path)}">
{robots}
<meta property="og:type" content="website"><meta property="og:title" content="{e(title)}"><meta property="og:description" content="{e(desc)}"><meta property="og:url" content="{url_for(path)}"><meta property="og:site_name" content="RU Study Hub">
<meta name="theme-color" content="#0f3d3e">
<link rel="icon" href="/assets/favicon.svg" type="image/svg+xml">
<link rel="stylesheet" href="/assets/style.css">
<script src="/assets/lang.js"></script>
{ld}
</head>
<body>
{header()}
<main id="main" class="wrap">{body}</main>
{footer()}
<script src="/assets/app.js" defer></script>
</body></html>"""


def render_blocks(items: list) -> str:
    out, ul = [], []
    def flush():
        if ul:
            out.append("<ul>" + "".join(f"<li>{x}</li>" for x in ul) + "</ul>")
            ul.clear()
    for it in items:
        if isinstance(it, dict) and "table" in it:
            flush()
            t = it["table"]
            out.append('<div class="table-wrap"><table><thead><tr>' + "".join(f"<th>{e(h)}</th>" for h in t["head"]) +
                       "</tr></thead><tbody>" + "".join("<tr>" + "".join(f"<td>{e(str(c))}</td>" for c in r) + "</tr>" for r in t["rows"]) +
                       "</tbody></table></div>")
        elif isinstance(it, str) and it.startswith("- "):
            ul.append(inline(it[2:]))
        else:
            flush()
            out.append(f"<p>{inline(str(it))}</p>")
    flush()
    return "".join(out)


def inline(s: str) -> str:
    """Escape, then allow [text](url) links and **bold**."""
    import re
    s = e(s)
    s = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", lambda m: f'<a href="{m.group(2)}"' + ('' if m.group(2).startswith('/') else ' rel="noopener"') + f'>{m.group(1)}</a>', s)
    return s


def official_note(src_url: str, checked: str) -> str:
    return (f'<aside class="source-box"><p>{bi("Compiled by", "संकलन:")} <b>{e(S["desk_name"])}</b> &middot; '
            f'{bi("Last checked", "आख़िरी जाँच")}: <time datetime="{checked}">{ist_display(checked)}</time></p>'
            f'<p>{bi("Official source", "आधिकारिक स्रोत")}: <a href="{e(src_url)}" rel="noopener">{e(src_url)}</a></p>'
            f'<p class="small">{bi(e(S["disclaimer_en"]), e(S["disclaimer_hi"]))}</p></aside>')


def breadcrumb_ld(trail: list[tuple[str, str]]) -> dict:
    return {"@context": "https://schema.org", "@type": "BreadcrumbList",
            "itemListElement": [{"@type": "ListItem", "position": i + 1, "name": n, "item": url_for(p)} for i, (n, p) in enumerate(trail)]}


def faq_ld(pairs: list[tuple[str, str]]) -> dict | None:
    if not pairs:
        return None
    return {"@context": "https://schema.org", "@type": "FAQPage",
            "mainEntity": [{"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in pairs]}


def article_ld(path, headline, desc, published, modified, lang="hi-IN") -> dict:
    org = {"@type": "Organization", "name": S["desk_name"], "url": BASE + "/about/"}
    return {"@context": "https://schema.org", "@type": "Article", "headline": headline[:110], "description": desc,
            "inLanguage": ["hi-IN", "en-IN"], "datePublished": published, "dateModified": modified,
            "author": org, "publisher": {"@type": "Organization", "name": "RU Study Hub", "url": BASE},
            "mainEntityOfPage": url_for(path), "isAccessibleForFree": True}


def faq_html(faq_en, faq_hi) -> str:
    def block(faq, lang):
        return "".join(f'<details><summary>{e(f["q"])}</summary><p>{inline(f["a"])}</p></details>' for f in faq)
    return f'<section class="faq"><h2>{bi("FAQ", "अक्सर पूछे जाने वाले सवाल")}</h2>{bi(block(faq_en, "en"), block(faq_hi, "hi"), "div")}</section>'


def related_list(kind: str | None, articles: list, notices: list, limit=8) -> str:
    arts = [a for a in articles if not kind or a["kind"] == kind][:limit]
    nots = [n for n in notices if not kind or n["kind"] == kind][:limit]
    if not arts and not nots:
        return f'<p class="muted">{bi("No new notices in this section yet. This list refreshes automatically every few hours.", "इस सेक्शन में अभी नई सूचना नहीं है। यह लिस्ट हर कुछ घंटों में अपने-आप अपडेट होती है।")}</p>'
    li = "".join(f'<li><a href="/updates/{a["slug"]}/">{bi(e(a["title_en"]), e(a["title_hi"]))}</a> <span class="tag">{bi("Explained", "विस्तार से")}</span></li>' for a in arts)
    li += "".join(f'<li><a href="{e(n["url"])}" rel="noopener">{e(n["title"])}</a> <span class="tag ext">{e(SOURCE_NAMES.get(n["source_id"], ""))} &#8599;</span>'
                  f'{" <small>" + e(n["listed_date"]) + "</small>" if n.get("listed_date") else ""}</li>' for n in nots)
    return f'<ul class="updates">{li}</ul>'


def render_static_page(p: dict, articles, notices) -> str:
    path = f"/{p['slug']}/"
    secs = "".join(f'<section><h2>{bi(e(s["h_en"]), e(s["h_hi"]))}</h2>{bi(render_blocks(s["en"]), render_blocks(s["hi"]), "div")}</section>'
                   for s in p["sections"])
    action = ""
    if p.get("official_action"):
        a = p["official_action"]
        action = (f'<a class="btn-official" href="{e(a["url"])}" rel="noopener">{bi(e(a["label_en"]), e(a["label_hi"]))} &#8599;</a>'
                  f'<p class="small muted">{bi("Opens the official portal. Login, payment and form filling happen only there.", "आधिकारिक पोर्टल खुलेगा। लॉगिन, फीस और फॉर्म सिर्फ़ वहीं भरे जाते हैं।")}</p>')
    tool = p.get("tool_html", "")
    rel = ""
    if p.get("list_kind") is not None:
        rel = f'<section><h2>{bi("Latest updates", "ताज़ा अपडेट")}</h2>{related_list(p["list_kind"] or None, articles, notices)}</section>'
    faq_pairs_en = [(f["q_en"], f["a_en"]) for f in p.get("faq", [])]
    faq_pairs_hi = [(f["q_hi"], f["a_hi"]) for f in p.get("faq", [])]
    faq = faq_html([{"q": q, "a": a} for q, a in faq_pairs_en], [{"q": q, "a": a} for q, a in faq_pairs_hi]) if faq_pairs_en else ""
    body = f"""<nav class="crumbs"><a href="/">Home</a> / <span>{e(p['title_en'])}</span></nav>
<article class="doc">
<h1>{bi(e(p['title_en']), e(p['title_hi']))}</h1>
<p class="lead">{bi(e(p['meta_en']), e(p['meta_hi']))}</p>
{action}{tool}{rel}{secs}{faq}
{official_note(p.get('source_url', OFFICIAL['main']), p.get('updated', now_iso()))}
</article>"""
    ld = [article_ld(path, p["title_en"], p["meta_en"], p.get("published", p.get("updated")), p.get("updated")),
          breadcrumb_ld([("Home", "/"), (p["title_en"], path)])]
    f = faq_ld(faq_pairs_en + faq_pairs_hi)
    if f:
        ld.append(f)
    return page(path, f"{p['title_en']} | {p['title_hi']} – RU Study Hub", p["meta_en"], body, ld)


def facts_table(f: dict) -> str:
    rows = "".join(f'<tr><td>{bi(e(d["event"]), e(d.get("event_hi", d["event"])))}</td><td><b>{e(d["date"])}</b></td></tr>' for d in f["key_dates"]) \
        or f'<tr><td colspan="2">{bi(NM_EN, NM_HI)}</td></tr>'
    fees = "".join(f'<tr><td>{bi(e(x["item"]), e(x.get("item_hi", x["item"])))}</td><td><b>{e(x["amount"])}</b></td></tr>' for x in f["fees"])
    def val(v):
        return bi(NM_EN, NM_HI) if v == NM_EN else e(v)
    meta = (f'<table class="facts"><tbody>'
            f'<tr><th>{bi("Course", "कोर्स")}</th><td>{val(f["course"])}</td></tr>'
            f'<tr><th>{bi("Semester / Year", "सेमेस्टर / वर्ष")}</th><td>{val(f["semester"])}</td></tr>'
            f'<tr><th>{bi("Notice date", "सूचना की तारीख")}</th><td>{val(f["published_date"])}</td></tr>'
            f'<tr><th>{bi("What you must do", "आपको क्या करना है")}</th><td>{val(f["action_required"])}</td></tr>'
            f'<tr><th>{bi("Documents", "दस्तावेज़")}</th><td>{e(", ".join(f["documents"])) if f["documents"] else bi(NM_EN, NM_HI)}</td></tr>'
            f'</tbody></table>')
    out = f'<section><h2>{bi("Key dates", "ज़रूरी तारीखें")}</h2><div class="table-wrap"><table><thead><tr><th>{bi("Event", "काम")}</th><th>{bi("Date (as in notice)", "तारीख (सूचना अनुसार)")}</th></tr></thead><tbody>{rows}</tbody></table></div></section>'
    if fees:
        out += f'<section><h2>{bi("Fees", "फीस")}</h2><div class="table-wrap"><table><thead><tr><th>{bi("Item", "मद")}</th><th>{bi("Amount (as in notice)", "राशि (सूचना अनुसार)")}</th></tr></thead><tbody>{fees}</tbody></table></div></section>'
    return f'<section><h2>{bi("At a glance", "एक नज़र में")}</h2>{meta}</section>' + out


def lst(items):
    return "<ul>" + "".join(f"<li>{inline(x)}</li>" for x in items) + "</ul>" if items else ""


def render_article(a: dict) -> str:
    path = f"/updates/{a['slug']}/"
    upd = ""
    if a.get("update_note"):
        u = a["update_note"]
        upd = f'<aside class="update-note" role="status"><b>{bi("Update note", "अपडेट नोट")}</b> &middot; {ist_display(u["date"])}<br>{bi(e(u["en"]), e(u["hi"]))}</aside>'
    kind_hub = {"result": "results", "admit_card": "admit-card", "timetable": "time-table", "syllabus": "nep-2020-syllabus",
                "exam_form": "exam-form", "revaluation": "revaluation-back-form"}.get(a["kind"], "notices")
    def sec(h_en, h_hi, key, fn=lst):
        en, hi = a["en"].get(key) or [], a["hi"].get(key) or []
        if not en and not hi:
            return ""
        return f'<section><h2>{bi(h_en, h_hi)}</h2>{bi(fn(en), fn(hi), "div")}</section>'
    steps = lambda xs: "<ol>" + "".join(f"<li>{inline(x)}</li>" for x in xs) + "</ol>"
    body = f"""<nav class="crumbs"><a href="/">Home</a> / <a href="/{kind_hub}/">{bi(e(a['kind_label'][0]), e(a['kind_label'][1]))}</a></nav>
<article class="doc">
<p class="kicker">{bi(e(a['kind_label'][0]), e(a['kind_label'][1]))}</p>
<h1>{bi(e(a['title_en']), e(a['title_hi']))}</h1>
{upd}
<section class="summary"><h2>{bi("Quick summary", "फटाफट सार")}</h2>{bi(lst(a['en']['summary']), lst(a['hi']['summary']), "div")}</section>
{facts_table(a['facts'])}
{sec("Eligibility & rules", "पात्रता और नियम", "eligibility")}
{sec("Step-by-step", "स्टेप-बाय-स्टेप", "steps", steps)}
{sec("Watch out for", "इन बातों का ध्यान रखें", "edge_cases")}
<p><a class="btn-official" href="{e(a['facts']['source_url'])}" rel="noopener">{bi("Open the official notice", "आधिकारिक सूचना खोलें")} &#8599;</a></p>
{faq_html(a['en'].get('faq', []), a['hi'].get('faq', []))}
{official_note(a['facts']['source_url'], a['last_checked'])}
</article>"""
    pairs = [(f["q"], f["a"]) for f in a["en"].get("faq", []) + a["hi"].get("faq", [])]
    ld = [article_ld(path, a["title_en"], a["meta_en"], a["first_published"], a["updated"]),
          breadcrumb_ld([("Home", "/"), (a["kind_label"][0], f"/{kind_hub}/"), (a["title_en"], path)])]
    if faq_ld(pairs):
        ld.append(faq_ld(pairs))
    return page(path, f"{a['title_en']} – RU Study Hub", a["meta_en"] or a["title_en"], body, ld)


def render_home(pages, articles, notices) -> str:
    tiles = "".join(f'<a class="tile" href="/{slug}/">{icon(ic)}{bi(e(en), e(hi))}</a>' for slug, en, hi, ic in TILES)
    guides = "".join(f'<li><a href="/{p["slug"]}/">{bi(e(p["title_en"]), e(p["title_hi"]))}</a></li>' for p in pages)
    body = f"""<section class="hero">
<h1>{bi("Rajasthan University updates, explained simply", "राजस्थान यूनिवर्सिटी की हर अपडेट, आसान भाषा में")}</h1>
<p class="lead">{bi(e(S["tagline_en"]) + ". Notices, dates and syllabus in one place, with a link to the official source every time.", e(S["tagline_hi"]) + "। सूचना, तारीखें और सिलेबस एक जगह, हर बार आधिकारिक लिंक के साथ।")}</p>
<div class="search" role="search"><label for="q" class="sr">Search</label>
<input id="q" type="search" autocomplete="off" placeholder="BA Sem 3 result, B.Com syllabus, exam form last date…" aria-controls="results">
<ul id="results" class="search-results" role="listbox"></ul></div>
</section>
<section class="tiles" aria-label="Quick actions">{tiles}</section>
<section class="official-row" aria-label="Official portals"><p class="small muted">{bi("Need to fill, pay or log in? Go straight to the official portal:", "फॉर्म भरना, फीस देना या लॉगिन करना है? सीधे आधिकारिक पोर्टल पर जाएँ:")}</p>
<a class="btn-official" href="{OFFICIAL['exam']}" rel="noopener">{bi("Exam Form", "परीक्षा फॉर्म")} &#8599;</a>
<a class="btn-official" href="{OFFICIAL['exam']}" rel="noopener">{bi("Admit Card", "एडमिट कार्ड")} &#8599;</a>
<a class="btn-official" href="{OFFICIAL['result']}" rel="noopener">{bi("Result by roll no.", "रोल नंबर से रिज़ल्ट")} &#8599;</a></section>
<section><h2>{bi("Latest from the official portals", "आधिकारिक पोर्टल से ताज़ा")}</h2>{related_list(None, articles, notices, 10)}
<p><a href="/notices/">{bi("All updates", "सभी अपडेट")} &rarr;</a></p></section>
<section><h2>{bi("Student guides", "छात्र गाइड")}</h2><ul class="guides">{guides}</ul></section>
<section class="when-official"><h2>{bi("When do you need the official site?", "आधिकारिक साइट कब ज़रूरी है?")}</h2>
{bi("<p>Only for actions: filling or paying for the exam form, downloading an admit card with login, and checking your result by roll number. Everything else (dates, rules, syllabus, step-by-step help) is right here.</p>",
    "<p>सिर्फ़ इन कामों के लिए: परीक्षा फॉर्म भरना या फीस जमा करना, लॉगिन से एडमिट कार्ड डाउनलोड करना और रोल नंबर से रिज़ल्ट देखना। बाक़ी सब (तारीखें, नियम, सिलेबस, स्टेप-बाय-स्टेप मदद) यहीं मिलेगा।</p>", "div")}</section>"""
    ld = [{"@context": "https://schema.org", "@type": "WebSite", "name": "RU Study Hub", "url": BASE + "/",
           "inLanguage": ["hi-IN", "en-IN"], "potentialAction": {"@type": "SearchAction", "target": BASE + "/?q={search_term_string}", "query-input": "required name=search_term_string"}},
          {"@context": "https://schema.org", "@type": "Organization", "name": "RU Study Hub", "url": BASE, "description": S["disclaimer_en"]}]
    return page("/", "RU Study Hub – Rajasthan University results, syllabus, exam form updates (independent)",
                "Independent student portal for Rajasthan University: results, admit card, time table, NEP-2020 syllabus, exam form dates, explained in Hindi and English.", body, ld)


def render_notices(articles, notices) -> str:
    body = f"""<h1>{bi("All updates", "सभी अपडेट")}</h1>
<p class="lead">{bi("Collected automatically from uniraj.ac.in, univraj.org and result.uniraj.ac.in. Items marked ↗ open the official notice.", "uniraj.ac.in, univraj.org और result.uniraj.ac.in से अपने-आप जुटाई गई सूचनाएँ। ↗ वाले लिंक आधिकारिक सूचना खोलते हैं।")}</p>
{related_list(None, articles, notices, 300)}"""
    return page("/notices/", "Latest Rajasthan University notices – RU Study Hub", "Latest public notices, circulars, time tables and result announcements from the official Rajasthan University portals.", body,
                [breadcrumb_ld([("Home", "/"), ("Updates", "/notices/")])])


def render_about() -> str:
    body = f"""<article class="doc"><h1>{bi("About RU Study Hub", "RU Study Hub के बारे में")}</h1>
{bi(f"<p>{e(S['disclaimer_en'])}</p><p>Pages are compiled by the {e(S['desk_name'])}. Notice pages are generated from the official notice text under a strict fact lock: if a date, fee or number is not written in the notice, we say so instead of guessing. Official PDFs are never re-hosted; we always link to the source.</p><p>Spotted a mistake? The official notice always wins. Tell us through our Telegram channel and we will fix it.</p>",
    f"<p>{e(S['disclaimer_hi'])}</p><p>पेज {e(S['desk_name'])} द्वारा संकलित हैं। सूचना वाले पेज आधिकारिक सूचना के टेक्स्ट से सख़्त फ़ैक्ट-लॉक के साथ बनते हैं: जो तारीख, फीस या संख्या सूचना में नहीं लिखी, उसे हम अंदाज़े से नहीं भरते। आधिकारिक PDF हम अपने सर्वर पर नहीं रखते, हमेशा मूल स्रोत का लिंक देते हैं।</p><p>कोई गलती दिखी? आधिकारिक सूचना ही अंतिम है। हमारे Telegram चैनल पर बताएँ, हम ठीक करेंगे।</p>", "div")}
</article>"""
    return page("/about/", "About & disclaimer – RU Study Hub", "RU Study Hub is an independent student portal, not affiliated with the University of Rajasthan.", body)


def render_404() -> str:
    body = f"""<h1>{bi("Page not found", "पेज नहीं मिला")}</h1><p>{bi("This page may have moved. Try the search on the home page or check the latest updates.", "यह पेज हट गया होगा। होम पेज पर सर्च करें या ताज़ा अपडेट देखें।")}</p>
<p><a href="/">{bi("Home", "होम")}</a> &middot; <a href="/notices/">{bi("Latest updates", "ताज़ा अपडेट")}</a></p>"""
    return page("/404.html", "Page not found – RU Study Hub", "Page not found", body, noindex=True)


def write(path: str, content: str) -> None:
    p = DIST / path.lstrip("/")
    if path.endswith("/"):
        p = p / "index.html"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")


def main() -> int:
    if DIST.exists():
        shutil.rmtree(DIST)
    DIST.mkdir(parents=True)
    shutil.copytree(STATIC / "assets", DIST / "assets")
    if (STATIC / "root").exists():  # verification files, ads.txt, etc. -> site root
        for f in (STATIC / "root").iterdir():
            if f.is_file() and not f.name.startswith("."):
                shutil.copy2(f, DIST / f.name)

    pages = sorted((load_json(p) for p in (CONTENT / "pages").glob("*.json")), key=lambda x: x.get("order", 99))
    articles = sorted((load_json(p) for p in (CONTENT / "articles").glob("*.json")), key=lambda x: x["updated"], reverse=True)
    seen = load_json(DATA / "seen.json", {})
    by_url = {v["url"]: v for v in seen.values()}
    for a in articles:  # "Last checked" = latest time the scraper saw the official notice still listed
        ls = by_url.get(a["facts"]["source_url"], {}).get("last_seen")
        if ls and ls > a.get("last_checked", ""):
            a["last_checked"] = ls
    linked = {a["facts"]["source_url"] for a in articles}
    notices = [n for n in load_json(DATA / "notices.json", []) if n["url"] not in linked]

    urls: list[tuple[str, str]] = [("/", now_iso()), ("/notices/", now_iso()), ("/about/", "2026-12-21T00:00:00+00:00")]
    write("/", render_home(pages, articles, notices))
    write("/notices/", render_notices(articles, notices))
    write("/about/", render_about())
    write("/404.html", render_404())
    for p in pages:
        write(f"/{p['slug']}/", render_static_page(p, articles, notices))
        urls.append((f"/{p['slug']}/", p.get("updated", now_iso())))
    for a in articles:
        write(f"/updates/{a['slug']}/", render_article(a))
        urls.append((f"/updates/{a['slug']}/", a["updated"]))

    # search index
    idx = [{"t": p["title_en"], "h": p["title_hi"], "k": " ".join(p.get("keywords", [])), "u": f"/{p['slug']}/", "g": "guide"} for p in pages]
    idx += [{"t": a["title_en"], "h": a["title_hi"], "k": f"{a['kind']} {a['facts'].get('course', '')} {a['facts'].get('semester', '')}", "u": f"/updates/{a['slug']}/", "g": a["kind"]} for a in articles]
    idx += [{"t": n["title"], "h": "", "k": n["kind"], "u": n["url"], "g": "official"} for n in notices[:200]]
    (DIST / "search-index.json").write_text(json.dumps(idx, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    # sitemap / robots / llms
    sm = "".join(f"<url><loc>{url_for(u)}</loc><lastmod>{m[:10]}</lastmod></url>" for u, m in urls)
    (DIST / "sitemap.xml").write_text(f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{sm}</urlset>\n', encoding="utf-8")
    (DIST / "robots.txt").write_text(f"User-agent: *\nAllow: /\nDisallow: /status.json\n\nSitemap: {BASE}/sitemap.xml\n", encoding="utf-8")
    llms = [f"# RU Study Hub", "", f"> {S['disclaimer_en']}", "",
            "Independent, bilingual (Hindi/English) explainers of public Rajasthan University notices. Every notice page links the official source and marks unknown facts as 'Not mentioned in notice'.", "",
            "## Guides"] + [f"- [{p['title_en']}]({url_for('/' + p['slug'] + '/')}): {p['meta_en']}" for p in pages] + \
           ["", "## Latest notice explainers"] + [f"- [{a['title_en']}]({url_for('/updates/' + a['slug'] + '/')})" for a in articles[:50]] + \
           ["", "## Official sources", f"- {OFFICIAL['main']}", f"- {OFFICIAL['exam']}", f"- {OFFICIAL['result']}", ""]
    (DIST / "llms.txt").write_text("\n".join(llms), encoding="utf-8")

    # Cloudflare Pages headers & redirects
    (DIST / "_headers").write_text("""/*
  X-Content-Type-Options: nosniff
  X-Frame-Options: DENY
  Referrer-Policy: strict-origin-when-cross-origin
  Permissions-Policy: camera=(), microphone=(), geolocation=(), interest-cohort=()
  Strict-Transport-Security: max-age=31536000; includeSubDomains
  Content-Security-Policy: default-src 'self'; script-src 'self' https://static.cloudflareinsights.com; style-src 'self'; img-src 'self' data:; connect-src 'self' https://cloudflareinsights.com; frame-ancestors 'none'; base-uri 'self'; form-action 'self'
/assets/*
  Cache-Control: public, max-age=604800
/search-index.json
  Cache-Control: public, max-age=900
/status.json
  Cache-Control: no-store
  Access-Control-Allow-Origin: *
""", encoding="utf-8")
    (DIST / "_redirects").write_text("/home / 301\n/syllabus /nep-2020-syllabus/ 301\n/result /results/ 301\n/timetable /time-table/ 301\n", encoding="utf-8")

    key = os.getenv("INDEXNOW_KEY", "").strip()
    if key:
        (DIST / f"{key}.txt").write_text(key, encoding="utf-8")

    # public status feed for the combined daily report (no secrets, no internals)
    ps = load_json(DATA / "publisher_state.json", {})
    sh = load_json(DATA / "source_health.json", {})
    status = {"site": "RU Study Hub", "generated": now_iso(), "pages": len(pages), "articles": len(articles),
              "last_publish": ps.get("last_publish"), "runs_24h": [r for r in ps.get("runs", []) if r["at"] >= _hours_ago(24)],
              "sources": {k: {"last_success": v.get("last_success"), "ok": not v.get("last_error")} for k, v in sh.items()}}
    (DIST / "status.json").write_text(json.dumps(status, ensure_ascii=False, indent=1), encoding="utf-8")
    save_json(DATA / "sitemap_urls.json", [url_for(u) for u, _ in urls])
    log(f"build: {len(pages)} pages, {len(articles)} articles, {len(notices)} notices -> dist/")
    return 0


def _hours_ago(h: int) -> str:
    from datetime import timedelta
    from common import now_utc
    return (now_utc() - timedelta(hours=h)).replace(microsecond=0).isoformat()


if __name__ == "__main__":
    sys.exit(main())
