"""
Central configuration for the job-hunting agent.

All secrets are read from environment variables (see .env.example).
Everything else (roles, location, filters) is plain data you can tweak here.
"""

import os
from pathlib import Path

from dotenv import load_dotenv

# Load variables from a local .env file if present.
load_dotenv()

# Cyrillic->Latin look-alikes that commonly sneak into pasted API keys.
_HOMOGLYPHS = {"а": "a", "б": "b", "е": "e", "о": "o", "р": "p",
               "с": "c", "у": "y", "х": "x", "і": "i", "ѕ": "s"}


def _secret(name: str, default: str = "") -> str:
    """Read an env var and scrub whitespace + homoglyphs (paste-safe)."""
    v = os.getenv(name, default).strip()
    return "".join(_HOMOGLYPHS.get(ch, ch) for ch in v)

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
BASE_DIR = Path(__file__).resolve().parent
EXCEL_PATH = os.getenv("EXCEL_PATH", str(BASE_DIR / "jobs.xlsx"))
LOG_PATH = os.getenv("LOG_PATH", str(BASE_DIR / "job_agent.log"))

# ---------------------------------------------------------------------------
# Storage backend: "excel" (local .xlsx, free/offline) or
#                  "gsheets" (Google Sheets, free/cloud, phone-accessible)
# ---------------------------------------------------------------------------
STORAGE_BACKEND = os.getenv("STORAGE_BACKEND", "excel")

# Google Sheets settings (only needed when STORAGE_BACKEND=gsheets).
# Provide EITHER the sheet ID (from its URL) OR its exact name.
GOOGLE_SHEET_ID = os.getenv("GOOGLE_SHEET_ID", "")
GOOGLE_SHEET_NAME = os.getenv("GOOGLE_SHEET_NAME", "Job Hunter")
GSHEET_WORKSHEET = os.getenv("GSHEET_WORKSHEET", "Jobs")
GOOGLE_SERVICE_ACCOUNT_FILE = os.getenv(
    "GOOGLE_SERVICE_ACCOUNT_FILE", str(BASE_DIR / "service_account.json")
)

# ---------------------------------------------------------------------------
# Secrets / API credentials (set these in .env)
# ---------------------------------------------------------------------------
RAPIDAPI_KEY = _secret("RAPIDAPI_KEY")
# The RapidAPI host for JSearch. If you subscribed to a different LinkedIn
# scraper, change JSEARCH_HOST + the request logic in jsearch_scraper.py.
JSEARCH_HOST = os.getenv("JSEARCH_HOST", "jsearch.p.rapidapi.com")
ENABLE_JSEARCH = os.getenv("ENABLE_JSEARCH", "true").lower() == "true"
# JSearch's free tier is tiny (~200 calls/month). With several runs a day it
# would be exhausted in a week. This makes JSearch run only on the FIRST fetch
# of each calendar day (tracked in a small state file); the other runs of the
# day rely on Adzuna + the company scrapers, which have far more (or no) limits.
JSEARCH_ONCE_PER_DAY = os.getenv("JSEARCH_ONCE_PER_DAY", "true").lower() == "true"
JSEARCH_STATE_FILE = os.getenv("JSEARCH_STATE_FILE", str(BASE_DIR / ".jsearch_state"))

# Adzuna = second job source, used as an independent cross-check on JSearch.
# Free signup at https://developer.adzuna.com (free tier ~1,000 calls/month).
ADZUNA_APP_ID = _secret("ADZUNA_APP_ID")
ADZUNA_APP_KEY = _secret("ADZUNA_APP_KEY")
ENABLE_ADZUNA = os.getenv("ENABLE_ADZUNA", "true").lower() == "true"

# --- AI filtering provider: "gemini" (free tier, default) or "openai" ---
AI_PROVIDER = os.getenv("AI_PROVIDER", "gemini")

# Google Gemini (free API key: https://aistudio.google.com/apikey — no card).
GEMINI_API_KEY = _secret("GEMINI_API_KEY")
# gemini-2.5-flash is a solid free default. gemini-3.6-flash is newer/cheaper.
# (Note: gemini-2.0-flash was retired June 2026 — don't use it.)
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")

# OpenAI (optional alternative — paid).
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini")

# --- Alert channels ---
# Email on by default; Discord off (enable it in .env if you ever want it).
ENABLE_EMAIL_ALERTS = os.getenv("ENABLE_EMAIL_ALERTS", "true").lower() == "true"
ENABLE_DISCORD_ALERTS = os.getenv("ENABLE_DISCORD_ALERTS", "false").lower() == "true"
DISCORD_WEBHOOK_URL = os.getenv("DISCORD_WEBHOOK_URL", "")

# --- Email alerts (SMTP) ---
SMTP_HOST = os.getenv("SMTP_HOST", "smtp.gmail.com")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USER = _secret("SMTP_USER")                # the account you send FROM
SMTP_PASSWORD = _secret("SMTP_PASSWORD")        # a Gmail *app password*, not your login
EMAIL_FROM = os.getenv("EMAIL_FROM", "") or SMTP_USER
EMAIL_TO = os.getenv("EMAIL_TO", "") or SMTP_USER  # where alerts are delivered

# ---------------------------------------------------------------------------
# What to search for
# ---------------------------------------------------------------------------
# Each query is run separately against every job API. Keep them broad but
# distinct so you cover the full range of roles that fit your background.
# 6 distinct queries keeps JSearch at ~180 calls/month (under its ~200 free cap).
# ("AI Data Scientist" was dropped as redundant with Data Scientist + AI Engineer.)
SEARCH_QUERIES = [
    "Data Scientist",
    "Data Analyst",
    "Machine Learning Engineer",
    "AI Engineer",
    "Software Engineer",
    "Backend Developer",
]

# Location targeting (aggregators understand free-text locations).
LOCATION = os.getenv("LOCATION", "United States")
COUNTRY_CODE = os.getenv("COUNTRY_CODE", "us")  # ISO-2, used by JSearch/Adzuna

# Only surface jobs posted within this window.
# Accepts: "all", "today", "3days", "week", "month".
DATE_POSTED = os.getenv("DATE_POSTED", "3days")

# How many result pages to pull per query (each API returns ~10-20 jobs/page).
PAGES_PER_QUERY = int(os.getenv("PAGES_PER_QUERY", "1"))

# Optional: restrict to remote roles only ("true"/"false").
REMOTE_ONLY = os.getenv("REMOTE_ONLY", "false").lower() == "true"

# ---------------------------------------------------------------------------
# Company career-site scrapers (BeautifulSoup / hidden JSON APIs)
# ---------------------------------------------------------------------------
# Toggle direct scraping of company career pages in addition to the APIs.
ENABLE_COMPANY_SCRAPERS = os.getenv("ENABLE_COMPANY_SCRAPERS", "true").lower() == "true"

# Keywords used to pre-filter company-site listings (title must contain one).
COMPANY_ROLE_KEYWORDS = [
    "data scientist",
    "data analyst",
    "machine learning",
    "ml engineer",
    "ai engineer",
    "software engineer",
    "software developer",
    "backend",
    "back end",
    "back-end",
]

# Greenhouse-hosted boards to scrape (board token -> display name).
# Tons of reputable companies use Greenhouse; add or remove freely.
# Find the token in the board URL: boards.greenhouse.io/<token>
# (A wrong/removed token just 404s and is skipped — verify tokens if a company
#  returns nothing; companies migrate between platforms over time.)
GREENHOUSE_BOARDS = {
    "stripe": "Stripe",
    "databricks": "Databricks",
    "airbnb": "Airbnb",
    "coinbase": "Coinbase",
    "dropbox": "Dropbox",
    "robinhood": "Robinhood",
    "reddit": "Reddit",
}

# Lever-hosted boards to scrape (token -> display name).
# Find the token in the board URL: jobs.lever.co/<token>
LEVER_BOARDS = {
    "palantir": "Palantir",
    "voleon": "Voleon",
}

# ---------------------------------------------------------------------------
# Personalize matching with your real background (see profile.py)
# ---------------------------------------------------------------------------
# Resume: leave blank to auto-detect resume.pdf/.docx/.txt/.md (or cv.*,
# linkedin.pdf) in this folder, or set an explicit path. Tip: export your
# LinkedIn profile to PDF and drop it in as linkedin.pdf.
RESUME_FILE = os.getenv("RESUME_FILE", "")

# GitHub: your username enables a summary of your public repos/languages.
# GITHUB_TOKEN is optional (raises the API rate limit; not required for public data).
GITHUB_USERNAME = os.getenv("GITHUB_USERNAME", "")
GITHUB_TOKEN = os.getenv("GITHUB_TOKEN", "")

# ---------------------------------------------------------------------------
# Your profile (base text) — combined with your resume + GitHub by profile.py
# and fed to the AI so it can judge fit. Edit freely.
# ---------------------------------------------------------------------------
USER_PROFILE = """
This section states job PREFERENCES only. The candidate's actual skills and
experience come from their resume(s), included separately below — judge fit
primarily against that resume content, using these preferences as guardrails.

Target roles: Data Scientist, Data Analyst, Machine Learning Engineer, AI Engineer,
Software Engineer / Backend Developer, and closely associated roles across AI, ML,
data, and computer science.

Seniority: entry-level to mid-level (junior / associate / mid). Reject senior,
staff, principal, lead, or management roles, and anything requiring 5+ years of
experience or a PhD.

Location: United States (remote or on-site).
""".strip()

# ---------------------------------------------------------------------------
# Guard rails
# ---------------------------------------------------------------------------
# Cap AI calls per run so a bad config can't burn quota/credits.
MAX_AI_CALLS_PER_RUN = int(os.getenv("MAX_AI_CALLS_PER_RUN", "60"))
# Pause between AI calls to stay under free-tier rate limits (Gemini free tier
# is ~15 requests/min, so ~4s keeps you safely under). Set to 0 for paid tiers.
AI_CALL_DELAY_SECONDS = float(os.getenv("AI_CALL_DELAY_SECONDS", "4"))


def validate() -> list:
    """Return a list of human-readable problems with the current config."""
    problems = []
    if not RAPIDAPI_KEY:
        problems.append("RAPIDAPI_KEY is not set (needed for JSearch).")

    # AI provider check.
    if AI_PROVIDER.lower() == "gemini" and not GEMINI_API_KEY:
        problems.append("GEMINI_API_KEY is not set (needed for AI filtering).")
    if AI_PROVIDER.lower() == "openai" and not OPENAI_API_KEY:
        problems.append("OPENAI_API_KEY is not set (needed for AI filtering).")

    # At least one alert channel must be usable.
    discord_ok = ENABLE_DISCORD_ALERTS and DISCORD_WEBHOOK_URL
    email_ok = ENABLE_EMAIL_ALERTS and SMTP_USER and SMTP_PASSWORD
    if not discord_ok and not email_ok:
        problems.append(
            "No working alert channel: set SMTP_USER + SMTP_PASSWORD (email) "
            "and/or DISCORD_WEBHOOK_URL."
        )
    if ENABLE_EMAIL_ALERTS and not (SMTP_USER and SMTP_PASSWORD):
        problems.append("Email alerts on but SMTP_USER / SMTP_PASSWORD is empty.")
    if ENABLE_DISCORD_ALERTS and not DISCORD_WEBHOOK_URL:
        problems.append("Discord alerts on but DISCORD_WEBHOOK_URL is empty.")

    # Storage backend sanity.
    if STORAGE_BACKEND.lower() == "gsheets":
        if not os.path.exists(GOOGLE_SERVICE_ACCOUNT_FILE):
            problems.append(
                f"STORAGE_BACKEND=gsheets but service account file not found: "
                f"{GOOGLE_SERVICE_ACCOUNT_FILE}"
            )
        if not (GOOGLE_SHEET_ID or GOOGLE_SHEET_NAME):
            problems.append("STORAGE_BACKEND=gsheets but no GOOGLE_SHEET_ID/NAME set.")

    # Adzuna is optional; warn only if switched on without keys.
    if ENABLE_ADZUNA and not (ADZUNA_APP_ID and ADZUNA_APP_KEY):
        problems.append("Adzuna enabled but ADZUNA_APP_ID / ADZUNA_APP_KEY is empty "
                        "(set them or ENABLE_ADZUNA=false).")
    return problems
