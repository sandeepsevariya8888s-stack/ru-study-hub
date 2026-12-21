# RU Study Hub

Independent, bilingual (Hindi + English) study portal for Rajasthan University students.
**Not affiliated with the University of Rajasthan.** Live target: https://ru-study-hub.pages.dev

Static site (Python generator → `dist/`) on Cloudflare Pages, kept fresh by GitHub Actions.

## How it runs

| Workflow | When | What |
|---|---|---|
| `publish.yml` | every 4 h | scrape 3 official portals → dedupe (normalized URL + content hash) → Fact Lock → AI chain → build → quality gate (auto-quarantine) → deploy → health check → auto-rollback / Telegram post / IndexNow → commit state |
| `deploy.yml` | push to `main` | offline tests → build → gate → deploy → health → rollback on failure |
| `monitor.yml` | hourly | actionable admin alerts only (site down, 2+ failed publisher runs, source empty 48 h, quota ≥85 %, token/SSL/domain ≤14 days, zero-post streak) — 1 alert per issue per 24 h |
| `daily-report.yml` | 10:00 IST | combined network report to admin chat |
| `rollback.yml` | manual | roll Cloudflare Pages back to last-known-good |

### Pipeline guarantees
- **Fact Lock** (`scripts/factlock.py`): every date/fee/number the AI returns must appear verbatim in the official notice text, otherwise it becomes `Not mentioned in notice`. Article prose is rejected if it contains any number not in the notice.
- **No re-hosting**: official PDFs are read in memory for facts only; pages always link to the official URL.
- **Never bypasses** logins, CAPTCHAs or bot challenges (Cloudflare "Just a moment" pages are skipped and reported). Respects robots.txt.
- **Graceful degradation**: if every AI provider fails, the item is held in `data/queue.json` and retried; nothing half-written is published.
- **Unreadable PDFs** (scans, Kruti Dev legacy Hindi font) are listed on `/notices/` with the official link but get no explainer.
- **Results**: deduped by title (result links carry rotating tokens); posted to Telegram as one digest per run linking to `/results/`.
- **First run per source** marks the archive as seen and explains only the 3 newest notices (no flood).

## GitHub Secrets (Settings → Secrets and variables → Actions)

| Secret | Required | Notes |
|---|---|---|
| `CLOUDFLARE_API_TOKEN` | yes | Custom token with **Account → Cloudflare Pages → Edit** (+ **Account Analytics → Read** for views in daily report) |
| `CLOUDFLARE_ACCOUNT_ID` | yes | Cloudflare dashboard → right sidebar |
| `TELEGRAM_BOT_TOKEN` | yes | from @BotFather; add the bot as admin of your channel |
| `TELEGRAM_CHAT_ID` | yes | public channel, e.g. `@rustudyhub` or `-100…` |
| `ADMIN_TELEGRAM_CHAT_ID` | yes | your private chat/group id for alerts + daily report |
| `GEMINI_API_KEY` | at least one AI key | Google AI Studio free tier (primary) |
| `OPENROUTER_API_KEY` | recommended | only `:free` models are ever called |
| `GROQ_API_KEY` | recommended | secondary free fallback |
| `INDEXNOW_KEY` | recommended | any 32-char hex string; the key file is generated automatically |

Optional **Variables**: `GEMINI_MODEL` (default `gemini-2.5-flash`), `OPENROUTER_MODEL` (comma list of `:free` models), `GROQ_MODEL`, `CF_ANALYTICS_SITE_TAGS` (`RU Study Hub=<siteTag>,SSC Roadmap Hub=<siteTag>`).

## One-time setup
1. Push this repo to GitHub (default branch `main`), add the secrets above.
2. Actions tab → enable workflows → run **Deploy** once, then **Publish** once.
3. Cloudflare → Pages → `ru-study-hub` → enable **Web Analytics** (copy the site tag into `CF_ANALYTICS_SITE_TAGS`).
4. Fill `BharatNiyukti` / `Pulse Tools` URLs and `status_url`s in `config/site.json` (empty links are hidden automatically).

## Google Search Console (manual, ~5 min)
1. search.google.com/search-console → Add property → **URL prefix** → `https://ru-study-hub.pages.dev/`.
2. Choose **HTML file** verification, download `googleXXXX.html`, commit it to `static/root/`, push (Deploy runs automatically), then click **Verify**.
3. Sitemaps → submit `https://ru-study-hub.pages.dev/sitemap.xml`.
4. Bing Webmaster Tools → Import from Google Search Console (IndexNow already pings Bing).

> Files in `static/root/` are copied to the site root on every build (verification files, ads.txt, etc.).

## Monthly maintenance (15 min)
- [ ] Read the last daily reports: any source with errors, held items, or rising fallback counts?
- [ ] Open 2 recent explainers and compare against the official PDF (spot-check the Fact Lock).
- [ ] Search Console → Pages / Coverage: fix any "Not found" or "Duplicate" issues.
- [ ] Check AI providers still offer the configured free models; update `OPENROUTER_MODEL` if one was retired.
- [ ] Cloudflare token expiry date (monitor warns at 14 days) and GitHub Actions minutes usage.
- [ ] Glance at `data/queue.json` and `data/quarantine/` for stuck items; delete or fix.
- [ ] Before exam season: add any new official listing pages to `config/sources.json`.

## Local
```bash
pip install -r requirements.txt
python tests/test_pipeline.py      # offline end-to-end test with mocked AI
python scripts/build.py && python scripts/quality_gate.py
python -m http.server -d dist 8000
```
