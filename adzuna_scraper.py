"""
Second job source: the Adzuna API — used as an independent cross-check on
JSearch so a job missed by one aggregator can still be caught by the other.

Adzuna is a separate provider (not RapidAPI). Sign up free at
https://developer.adzuna.com to get an app_id + app_key. Its free tier is
~1,000 calls/month, which is more generous than JSearch's free tier.
"""

from __future__ import annotations

import logging
import time

import requests

import config
from models import Job

log = logging.getLogger(__name__)

REQUEST_TIMEOUT = 25

# Map our DATE_POSTED window onto Adzuna's max_days_old parameter.
_DAYS = {"today": 1, "3days": 3, "week": 7, "month": 30, "all": None}


def _endpoint(page: int) -> str:
    # country code path segment, e.g. /us/
    return f"https://api.adzuna.com/v1/api/jobs/{config.COUNTRY_CODE}/search/{page}"


def _parse_job(raw: dict) -> Job:
    company = (raw.get("company") or {}).get("display_name") or "Unknown"
    location = (raw.get("location") or {}).get("display_name") or ""
    return Job(
        company=company,
        role=raw.get("title") or "Unknown",
        url=raw.get("redirect_url") or "",
        date_posted=(raw.get("created") or "")[:10],
        location=location,
        source="Adzuna",
        description=raw.get("description") or "",
    )


def _search_once(query: str, page: int) -> list:
    params = {
        "app_id": config.ADZUNA_APP_ID,
        "app_key": config.ADZUNA_APP_KEY,
        "results_per_page": "20",
        "what": query,
        "where": config.LOCATION,
        "content-type": "application/json",
    }
    max_days = _DAYS.get(config.DATE_POSTED)
    if max_days is not None:
        params["max_days_old"] = str(max_days)
    if config.REMOTE_ONLY:
        params["what_or"] = f"{query} remote"

    try:
        resp = requests.get(_endpoint(page), params=params, timeout=REQUEST_TIMEOUT)
    except Exception as exc:  # never let one source crash the whole run
        log.warning("Adzuna request failed for %r: %s", query, exc)
        return []

    if resp.status_code == 429:
        log.warning("Adzuna rate limit hit (429) on %r.", query)
        return []
    if resp.status_code != 200:
        log.warning("Adzuna returned HTTP %s for %r", resp.status_code, query)
        return []

    results = resp.json().get("results") or []
    jobs = [_parse_job(r) for r in results if isinstance(r, dict)]
    log.info("Adzuna %r page %s -> %d jobs", query, page, len(jobs))
    return jobs


def fetch_jobs() -> list:
    """Run every configured query against Adzuna."""
    if not config.ENABLE_ADZUNA:
        return []
    if not (config.ADZUNA_APP_ID and config.ADZUNA_APP_KEY):
        log.warning("Adzuna enabled but ADZUNA_APP_ID/ADZUNA_APP_KEY missing; skipping.")
        return []

    all_jobs = []
    for query in config.SEARCH_QUERIES:
        for page in range(1, config.PAGES_PER_QUERY + 1):
            all_jobs.extend(_search_once(query, page))
            time.sleep(1.0)  # be polite to the free tier
    log.info("Adzuna collected %d raw jobs total.", len(all_jobs))
    return all_jobs
