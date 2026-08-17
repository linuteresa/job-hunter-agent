# Job-Hunter Agent

An automated agent that finds newly posted software/data jobs, uses an LLM to score each one against your résumé, logs the matches to a spreadsheet, and emails you a link — so you can apply fast. It only finds, records, and alerts; it never auto-applies.

## How it works

```
company APIs + JSearch + Adzuna  →  normalize + de-duplicate  →  LLM match filter  →  Excel/Google Sheets + email
```

- **Multi-source ingestion** — pulls postings from RapidAPI **JSearch** and **Adzuna**, plus direct company career APIs (Amazon, Google, and any **Greenhouse**/**Lever** board) scraped with `requests`/BeautifulSoup.
- **Normalization & de-duplication** — every source maps to one `Job` model; duplicates are merged by content with direct-company sources preferred over aggregators.
- **AI match filter** — each new job is scored YES/NO against your profile by **Google Gemini** (free tier) or OpenAI; only strong matches are kept.
- **Pluggable storage** — write to a local `.xlsx` (openpyxl) or **Google Sheets** (gspread) via a one-line config switch.
- **Alerts** — email (SMTP); optional Discord webhook.
- **Resilient & scheduled** — per-source rate limiting, isolated failures (one bad source can't crash a run), and a once-per-day guard for the small JSearch tier so it runs cheaply on cron.

## Setup

```bash
python3 -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env          # fill in your keys
python main.py --heartbeat    # test run
```

Keys needed (all have free tiers): RapidAPI (JSearch), Adzuna, Google Gemini, and a Gmail app password for email. Drop a résumé (`resume.pdf` / `.docx`) in the folder and set `GITHUB_USERNAME` to personalize matching.

## Automate (cron)

```cron
0 8,12,18 * * *  /path/to/job-hunter-agent/run.sh >> /path/to/job-hunter-agent/cron.log 2>&1
```

See `crontab.example`. JSearch auto-limits to the first run of the day; the other runs use Adzuna + company sites.

## Project layout

| File | Purpose |
|---|---|
| `main.py` | Orchestrator |
| `config.py` | Settings + profile |
| `jsearch_scraper.py` / `adzuna_scraper.py` / `company_scraper.py` | Job sources |
| `profile.py` | Builds match profile from résumé + GitHub |
| `ai_filter.py` | LLM YES/NO scoring |
| `storage.py` → `excel_storage.py` / `gsheets_storage.py` | Storage backends |
| `notifier.py` | Email / Discord alerts |

## Tech

Python · REST APIs · BeautifulSoup · Google Gemini / OpenAI · openpyxl · gspread · SMTP

## Notes

LinkedIn/Indeed data comes via the licensed JSearch and Adzuna aggregators rather than scraping those sites directly. Use responsibly and keep request volumes modest.
