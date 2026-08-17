"""
Direct scraping of reputable-company career sites.

Big-tech career pages (Google, Amazon, ...) are JavaScript single-page apps, so
running BeautifulSoup on the rendered HTML returns nothing useful. The robust
approach — the one recommended by every scraping guide — is to call the hidden
JSON endpoints those pages use internally (find them in the browser Network tab).

We still use BeautifulSoup here for what it is genuinely good at: turning the
HTML-formatted job descriptions those APIs return into clean plain text, and
parsing classic static HTML boards (see `scrape_static_html_board`).

These direct sources are fresher and more accurate than the aggregators, so when
the same job appears both here and in JSearch/Adzuna, the de-dupe step keeps the
copy found here (see models.Job.source_priority).
"""

from __future__ import annotations

import logging

import requests
from bs4 import BeautifulSoup

import config
from models import Job

log = logging.getLogger(__name__)

REQUEST_TIMEOUT = 25
# A normal browser UA avoids trivial blocks on these public endpoints.
UA = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    )
}


def _clean_html(html: str) -> str:
    """Strip tags from an HTML description and return readable plain text."""
    if not html:
        return ""
    return BeautifulSoup(html, "html.parser").get_text(separator=" ", strip=True)


def _title_matches(title: str) -> bool:
    """Keep only titles that contain one of our target keywords."""
    t = (title or "").lower()
    return any(kw in t for kw in config.COMPANY_ROLE_KEYWORDS)


# ---------------------------------------------------------------------------
# Amazon — https://www.amazon.jobs/en/search.json
# ---------------------------------------------------------------------------
def scrape_amazon() -> list:
    url = "https://www.amazon.jobs/en/search.json"
    jobs = []
    for keyword in ("data scientist", "machine learning", "software development engineer"):
        params = {
            "base_query": keyword,
            "loc_query": "United States",
            "country": "USA",
            "result_limit": "20",
            "sort": "recent",
        }
        try:
            resp = requests.get(url, headers=UA, params=params, timeout=REQUEST_TIMEOUT)
            resp.raise_for_status()
            items = resp.json().get("jobs", [])
        except (requests.RequestException, ValueError) as exc:
            log.warning("Amazon scrape failed for %r: %s", keyword, exc)
            continue

        for it in items:
            title = it.get("title", "")
            if not _title_matches(title):
                continue
            path = it.get("job_path", "")
            jobs.append(
                Job(
                    company="Amazon",
                    role=title,
                    url=f"https://www.amazon.jobs{path}" if path else "",
                    date_posted=(it.get("posted_date") or "")[:10],
                    location=it.get("normalized_location", "") or it.get("location", ""),
                    source="Amazon",
                    description=_clean_html(
                        it.get("description", "") or it.get("basic_qualifications", "")
                    ),
                )
            )
    log.info("Amazon -> %d matching jobs", len(jobs))
    return jobs


# ---------------------------------------------------------------------------
# Google — https://careers.google.com/api/v3/search/
# ---------------------------------------------------------------------------
def scrape_google() -> list:
    url = "https://careers.google.com/api/v3/search/"
    jobs = []
    for keyword in ("data scientist", "machine learning", "software engineer"):
        params = {
            "q": keyword,
            "location": "United States",
            "page_size": "20",
            "sort_by": "date",
        }
        try:
            resp = requests.get(url, headers=UA, params=params, timeout=REQUEST_TIMEOUT)
            resp.raise_for_status()
            items = resp.json().get("jobs", [])
        except (requests.RequestException, ValueError) as exc:
            log.warning("Google scrape failed for %r: %s", keyword, exc)
            continue

        for it in items:
            title = it.get("title", "")
            if not _title_matches(title):
                continue
            locations = it.get("locations") or []
            loc = ""
            if locations and isinstance(locations, list):
                first = locations[0]
                loc = first.get("display") if isinstance(first, dict) else str(first)
            jobs.append(
                Job(
                    company=it.get("company_name", "Google") or "Google",
                    role=title,
                    url=it.get("apply_url", "") or "",
                    date_posted=(it.get("publish_date") or "")[:10],
                    location=loc or "",
                    source="Google",
                    description=_clean_html(it.get("description", "")),
                )
            )
    log.info("Google -> %d matching jobs", len(jobs))
    return jobs


# ---------------------------------------------------------------------------
# Greenhouse — public board API used by many reputable companies
# https://boards-api.greenhouse.io/v1/boards/<token>/jobs?content=true
# ---------------------------------------------------------------------------
def scrape_greenhouse(token: str, display_name: str) -> list:
    url = f"https://boards-api.greenhouse.io/v1/boards/{token}/jobs?content=true"
    try:
        resp = requests.get(url, headers=UA, timeout=REQUEST_TIMEOUT)
        resp.raise_for_status()
        items = resp.json().get("jobs", [])
    except (requests.RequestException, ValueError) as exc:
        log.warning("Greenhouse scrape failed for %s: %s", display_name, exc)
        return []

    jobs = []
    for it in items:
        title = it.get("title", "")
        if not _title_matches(title):
            continue
        loc = (it.get("location") or {}).get("name", "")
        # Greenhouse only serves US-friendly filtering client-side; keep US-ish.
        if loc and not any(k in loc.lower() for k in ("united states", "us", "remote")):
            continue
        jobs.append(
            Job(
                company=display_name,
                role=title,
                url=it.get("absolute_url", "") or "",
                date_posted=(it.get("updated_at") or "")[:10],
                location=loc,
                source=f"Greenhouse:{display_name}",
                description=_clean_html(it.get("content", "")),
            )
        )
    log.info("Greenhouse/%s -> %d matching jobs", display_name, len(jobs))
    return jobs


# ---------------------------------------------------------------------------
# Lever — public postings API used by many reputable companies
# https://api.lever.co/v0/postings/<token>?mode=json
# ---------------------------------------------------------------------------
def scrape_lever(token: str, display_name: str) -> list:
    url = f"https://api.lever.co/v0/postings/{token}?mode=json"
    try:
        resp = requests.get(url, headers=UA, timeout=REQUEST_TIMEOUT)
        resp.raise_for_status()
        items = resp.json()
    except (requests.RequestException, ValueError) as exc:
        log.warning("Lever scrape failed for %s: %s", display_name, exc)
        return []

    jobs = []
    for it in items:
        title = it.get("text", "")
        if not _title_matches(title):
            continue
        cats = it.get("categories") or {}
        loc = cats.get("location", "") or ""
        if loc and not any(k in loc.lower() for k in ("united states", "us", "remote")):
            continue
        jobs.append(
            Job(
                company=display_name,
                role=title,
                url=it.get("hostedUrl", "") or it.get("applyUrl", "") or "",
                date_posted="",  # Lever gives createdAt as epoch ms; left blank for simplicity
                location=loc,
                source=f"Lever:{display_name}",
                description=it.get("descriptionPlain", "") or _clean_html(it.get("description", "")),
            )
        )
    log.info("Lever/%s -> %d matching jobs", display_name, len(jobs))
    return jobs


# ---------------------------------------------------------------------------
# Generic static-HTML board (pure BeautifulSoup example / template)
# ---------------------------------------------------------------------------
def scrape_static_html_board(page_url: str, company: str) -> list:
    """
    Template for scraping a classic server-rendered career page with
    BeautifulSoup. Selectors WILL differ per site — inspect the page and adjust
    `select(...)`. Provided as a working starting point, not a universal parser.
    """
    try:
        resp = requests.get(page_url, headers=UA, timeout=REQUEST_TIMEOUT)
        resp.raise_for_status()
    except requests.RequestException as exc:
        log.warning("Static board scrape failed for %s: %s", company, exc)
        return []

    soup = BeautifulSoup(resp.text, "html.parser")
    jobs = []
    # Example selector — adapt to the target site's markup.
    for link in soup.select("a.job-listing, a.posting-title, a[data-job]"):
        title = link.get_text(strip=True)
        href = link.get("href", "")
        if not title or not _title_matches(title):
            continue
        if href and href.startswith("/"):
            base = "/".join(page_url.split("/")[:3])
            href = base + href
        jobs.append(
            Job(company=company, role=title, url=href, source=f"Web:{company}")
        )
    log.info("Static board/%s -> %d matching jobs", company, len(jobs))
    return jobs


def fetch_jobs() -> list:
    """Aggregate every enabled company-site source."""
    if not config.ENABLE_COMPANY_SCRAPERS:
        return []

    jobs = []
    jobs += scrape_amazon()
    jobs += scrape_google()
    for token, name in config.GREENHOUSE_BOARDS.items():
        jobs += scrape_greenhouse(token, name)
    for token, name in config.LEVER_BOARDS.items():
        jobs += scrape_lever(token, name)
    log.info("Company scrapers collected %d raw jobs total.", len(jobs))
    return jobs
