"""
Job data collection via the RapidAPI JSearch endpoint.

JSearch aggregates postings from LinkedIn, Indeed, Glassdoor, ZipRecruiter and
others, so it is a reliable primary source. It returns clean JSON, which means
we do NOT have to fight LinkedIn's anti-scraping defenses ourselves.

If you subscribed to a different "LinkedIn Jobs Scraper" on RapidAPI, you only
need to change JSEARCH_HOST in config.py and adapt `_parse_job` to that API's
field names — the rest of the pipeline stays the same.
"""

from __future__ import annotations

import logging
import time
from datetime import date

import requests

import config
from models import Job

log = logging.getLogger(__name__)

SEARCH_URL = f"https://{config.JSEARCH_HOST}/search"
REQUEST_TIMEOUT = 25


def _ran_today() -> bool:
    """True if JSearch has already made its once-per-day run today."""
    try:
        with open(config.JSEARCH_STATE_FILE, encoding="utf-8") as f:
            return f.read().strip() == date.today().isoformat()
    except FileNotFoundError:
        return False


def _mark_ran_today() -> None:
    try:
        with open(config.JSEARCH_STATE_FILE, "w", encoding="utf-8") as f:
            f.write(date.today().isoformat())
    except OSError as exc:
        log.warning("Could not write JSearch state file: %s", exc)


def _headers() -> dict:
    return {
        "X-RapidAPI-Key": config.RAPIDAPI_KEY,
        "X-RapidAPI-Host": config.JSEARCH_HOST,
    }


def _parse_job(raw: dict) -> Job:
    """Map one JSearch result object to our normalized Job."""
    city = raw.get("job_city") or ""
    state = raw.get("job_state") or ""
    country = raw.get("job_country") or ""
    location = ", ".join(p for p in (city, state, country) if p)

    return Job(
        company=raw.get("employer_name") or "Unknown",
        role=raw.get("job_title") or "Unknown",
        url=raw.get("job_apply_link") or raw.get("job_google_link") or "",
        date_posted=(raw.get("job_posted_at_datetime_utc") or "")[:10],
        location=location or ("Remote" if raw.get("job_is_remote") else ""),
        source="JSearch",
        description=raw.get("job_description") or "",
    )


def _search_once(query: str, page: int) -> list:
    """Run a single JSearch query for one page; return a list of Job objects."""
    params = {
        "query": f"{query} in {config.LOCATION}",
        "page": str(page),
        "num_pages": "1",
        "date_posted": config.DATE_POSTED,
        "country": config.COUNTRY_CODE,
    }
    if config.REMOTE_ONLY:
        params["work_from_home"] = "true"

    try:
        resp = requests.get(
            SEARCH_URL, headers=_headers(), params=params, timeout=REQUEST_TIMEOUT
        )
    except Exception as exc:  # network, bad header encoding, etc. — never fatal
        log.warning("JSearch request failed for %r (page %s): %s", query, page, exc)
        return []

    if resp.status_code == 429:
        log.warning("JSearch rate limit hit (429) on %r; backing off.", query)
        time.sleep(2)
        return []
    if resp.status_code != 200:
        log.warning("JSearch returned HTTP %s for %r", resp.status_code, query)
        return []

    data = resp.json().get("data") or []
    jobs = [_parse_job(item) for item in data if isinstance(item, dict)]
    log.info("JSearch %r page %s -> %d jobs", query, page, len(jobs))
    return jobs


def fetch_jobs(force: bool = False) -> list:
    """
    Run every configured query across the requested number of pages.

    If JSEARCH_ONCE_PER_DAY is on (default), this runs only on the first fetch of
    the calendar day and returns [] on subsequent runs — protecting the tiny free
    tier. Pass force=True (CLI: --force-jsearch) to override, e.g. if the morning
    run failed and you want to retry later in the day.
    """
    if not config.ENABLE_JSEARCH:
        return []
    if not config.RAPIDAPI_KEY:
        log.error("RAPIDAPI_KEY missing; skipping JSearch.")
        return []
    if not config.RAPIDAPI_KEY.isascii():
        log.error("RAPIDAPI_KEY has non-ASCII characters (bad copy/paste — e.g. a "
                  "Cyrillic look-alike). Re-copy it from RapidAPI. Skipping JSearch.")
        return []
    if config.JSEARCH_ONCE_PER_DAY and not force and _ran_today():
        log.info("JSearch already ran today; skipping (JSEARCH_ONCE_PER_DAY).")
        return []

    all_jobs = []
    for query in config.SEARCH_QUERIES:
        for page in range(1, config.PAGES_PER_QUERY + 1):
            all_jobs.extend(_search_once(query, page))
            # Be polite to the API and stay within free-tier rate limits.
            time.sleep(1.2)

    # Mark the day as used even if results were empty/errored, so we don't burn
    # the rest of the daily quota retrying (e.g. after a 429).
    if config.JSEARCH_ONCE_PER_DAY:
        _mark_ran_today()

    log.info("JSearch collected %d raw jobs total.", len(all_jobs))
    return all_jobs
