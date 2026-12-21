"""Offline test: fact lock + article validation + build + gate, with mocked notice text and mocked AI.
Run: python tests/test_pipeline.py   (uses a temp copy of the repo; your data/ is untouched)"""
import json, os, shutil, sys, tempfile, pathlib
SRC = pathlib.Path(__file__).resolve().parent.parent
tmp = pathlib.Path(tempfile.mkdtemp()) / "repo"
shutil.copytree(SRC, tmp, ignore=shutil.ignore_patterns("dist", ".git", "__pycache__"))
for f in ("seen.json", "queue.json", "pending_posts.json", "publisher_state.json"):
    (tmp / "data" / f).unlink(missing_ok=True)
for f in (tmp / "content" / "articles").glob("*.json"):
    f.unlink()
sys.path.insert(0, str(tmp / "scripts"))
os.chdir(tmp)

import factlock, publish, ai  # noqa: E402
NOTICE = """UNIVERSITY OF RAJASTHAN, JAIPUR  No. F( ) Exam/2026/1234  Dated: 30/10/2026
NOTIFICATION: The last date for submission of Supplementary Examination forms for B.A./B.Sc./B.Com. Part-II 2026
is extended up to 10/11/2026 without late fee. With late fee of Rs. 500/- forms can be submitted up to 17/11/2026.
Students must upload a self-attested copy of the previous marksheet. Forms will be accepted online only at the exam portal."""
item = {"title": "NOTIFICATION REGARDING OF SUPP. EXAM Form Date Extended -2026", "url": "https://www.univraj.org/PDF/test.pdf",
        "norm_url": "https://univraj.org/PDF/test.pdf", "source_id": "exam", "source_page": "https://www.univraj.org/",
        "kind": "exam_form", "listed_date": None, "is_pdf": True, "status": "new", "attempts": 0}
factlock.fetch_source_text = lambda it: (NOTICE, "ok")
publish.fetch_source_text = factlock.fetch_source_text

FACTS = {"published_date": "30/10/2026", "course": "B.A./B.Sc./B.Com. Part-II", "semester": "Part-II",
         "key_dates": [{"event": "Last date without late fee", "event_hi": "बिना लेट फीस अंतिम तिथि", "date_as_written": "10/11/2026"},
                       {"event": "Last date with late fee", "event_hi": "लेट फीस के साथ अंतिम तिथि", "date_as_written": "17/11/2026"},
                       {"event": "Result date", "event_hi": "रिज़ल्ट", "date_as_written": "25/12/2026"}],   # hallucinated -> must be dropped
         "fees": [{"item": "Late fee", "item_hi": "लेट फीस", "amount_as_written": "Rs. 500/-"},
                  {"item": "Exam fee", "item_hi": "परीक्षा फीस", "amount_as_written": "Rs. 1200"}],      # hallucinated -> dropped
         "documents": ["Self-attested copy of previous marksheet"], "action_required": "Submit the supplementary form online"}
para = "Supplementary form ki last date badh gayi hai aur late fee ke saath bhi ek mauka hai, isliye form bharne se pehle apna previous marksheet scan kar ke rakh lein taaki upload ke waqt dikkat na aaye."
ART = {"title_en": "RU supplementary exam form date extended to 10/11/2026", "title_hi": "RU सप्लीमेंट्री परीक्षा फॉर्म की तारीख 10/11/2026 तक बढ़ी",
       "meta_en": "Supplementary form last date extended; late fee window till 17/11/2026.", "meta_hi": "सप्लीमेंट्री फॉर्म की तारीख बढ़ी।",
       "en": {"summary": ["The last date for the Part-II supplementary form is now 10/11/2026 without late fee.", "With a late fee of Rs. 500 you can still apply until 17/11/2026.", para],
              "eligibility": ["Students eligible for the Part-II supplementary exam as per their result. " + para],
              "steps": ["Open the official exam portal.", "Fill the supplementary form carefully.", "Upload the self-attested previous marksheet.", "Pay and save the receipt."],
              "edge_cases": ["If money is deducted but the form shows unpaid, wait for bank settlement before paying again. " + para],
              "faq": [{"q": "Is there a late fee?", "a": "Yes, Rs. 500 till 17/11/2026."}, {"q": "Offline forms?", "a": "No, online only."}, {"q": "Which marksheet?", "a": "The previous marksheet, self-attested."}]},
       "hi": {"summary": ["Part-II सप्लीमेंट्री फॉर्म की आख़िरी तारीख अब बिना लेट फीस 10/11/2026 है।", "Rs. 500 लेट फीस के साथ 17/11/2026 तक फॉर्म भर सकते हैं।", "फॉर्म भरने से पहले पिछली मार्कशीट की सेल्फ़-अटेस्टेड कॉपी स्कैन करके रखें, अपलोड में यही सबसे ज़्यादा अटकता है।"],
              "eligibility": ["जिनका रिज़ल्ट Part-II सप्लीमेंट्री के लिए योग्य है।"], "steps": ["आधिकारिक परीक्षा पोर्टल खोलें।", "फॉर्म ध्यान से भरें।", "मार्कशीट अपलोड करें।", "फीस भरें और रसीद सेव करें।"],
              "edge_cases": ["पैसा कट गया पर फॉर्म अनपेड दिखे तो दोबारा भरने से पहले बैंक सेटलमेंट का इंतज़ार करें।"],
              "faq": [{"q": "लेट फीस कितनी है?", "a": "Rs. 500, 17/11/2026 तक।"}, {"q": "ऑफ़लाइन फॉर्म?", "a": "नहीं, सिर्फ़ ऑनलाइन।"}, {"q": "कौन-सी मार्कशीट?", "a": "पिछली मार्कशीट, सेल्फ़-अटेस्टेड।"}]},
       "teaser_hi": "सप्लीमेंट्री फॉर्म की तारीख बढ़ी है, पर लेट फीस वाली विंडो कब तक है?"}
calls = []
def fake_complete(system, user, validate=None, attempts_per_provider=3):
    calls.append(system[:20])
    out = FACTS if "extract facts" in system else ART
    if validate: validate(out)
    return out, "mock", []
publish.complete_json = fake_complete

# 1) validator must reject a stray number not in the notice
bad = json.loads(json.dumps(ART)); bad["en"]["summary"][0] += " Fee is Rs. 1200."
try:
    publish.make_article_validator(factlock.lock_facts(FACTS, item, NOTICE), NOTICE, item["title"])(bad); raise SystemExit("FAIL: stray number accepted")
except ValueError as e: print("ok: validator rejects stray number ->", e)
bad2 = json.loads(json.dumps(ART)); bad2["en"]["summary"][0] = "In today's digital age, " + bad2["en"]["summary"][0]
try:
    publish.make_article_validator(factlock.lock_facts(FACTS, item, NOTICE), NOTICE, item["title"])(bad2); raise SystemExit("FAIL: banned phrase accepted")
except ValueError as e: print("ok: validator rejects banned phrase ->", e)

# 2) full publish
json.dump([item], open("data/queue.json", "w"))
publish.main()
arts = list(pathlib.Path("content/articles").glob("*.json"))
assert len(arts) == 1, arts
a = json.load(open(arts[0]))
dates = [d["date"] for d in a["facts"]["key_dates"]]
assert dates == ["10/11/2026", "17/11/2026"], dates
assert [f["amount"] for f in a["facts"]["fees"]] == ["Rs. 500/-"], a["facts"]["fees"]
print("ok: fact lock kept", dates, "and dropped hallucinated result date + exam fee")

# 3) amendment -> update note
item2 = dict(item, status="amended", existing_slug=a["slug"])
NOTICE2 = NOTICE.replace("10/11/2026", "15/11/2026"); factlock.fetch_source_text = lambda it: (NOTICE2, "ok"); publish.fetch_source_text = factlock.fetch_source_text
FACTS["key_dates"][0]["date_as_written"] = "15/11/2026"
for L in ("en", "hi"):
    ART[L]["summary"][0] = ART[L]["summary"][0].replace("10/11/2026", "15/11/2026")
ART["title_en"] = ART["title_en"].replace("10/11/2026", "15/11/2026"); ART["title_hi"] = ART["title_hi"].replace("10/11/2026", "15/11/2026")
json.dump([item2], open("data/queue.json", "w"))
publish.main()
a2 = json.load(open(arts[0]))
assert a2["update_note"] and "10/11/2026 → 15/11/2026" in a2["update_note"]["en"], a2["update_note"]
print("ok: amendment ->", a2["update_note"]["en"])

# 4) build + gate
import build, quality_gate
build.main()
rc = quality_gate.main()
assert rc == 0, json.load(open("data/gate_report.json"))
print("ok: build + gate passed; article at", tmp / "dist" / "updates" / a2["slug"] / "index.html")
print("ALL TESTS PASSED")
