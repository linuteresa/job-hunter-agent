"""
Job-Hunter Agent — entry point.

Pipeline per run:
  1. Collect jobs   (company APIs + JSearch + Adzuna)
  2. De-duplicate   (merge the same job across sources; prefer direct company)
  3. AI filter      (Gemini free tier by default -> YES/NO + reason)
  4. Store          (append YES jobs to Google Sheets or Excel)
  5. Alert          (email you a link; Discord optional)

It NEVER applies to anything — it only logs and notifies.

Run once:   python main.py
Automate:   see README.md (cron every 60 minutes)
"""

from __future__ import annotations

import argparse
import logging
import sys
import time

import config
import adzuna_scraper
import ai_filter
import company_scraper
import jsearch_scraper
import notifier
import storage
from models import Job


def setup_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s  %(levelname)-7s  %(name)s: %(message)s",
        handlers=[
            logging.FileHandler(config.LOG_PATH, encoding="utf-8"),
            logging.StreamHandler(sys.stdout),
        ],
    )


log = logging.getLogger("main")


def collect_jobs(force_jsearch: bool = False, skip_jsearch: bool = False,
                 skip_adzuna: bool = False, skip_company: bool = False) -> list:
    """
    Gather raw jobs from every enabled source.

    Company-direct scrapers run first so that, on a tie, the de-duplication step
    keeps the fresher employer-API copy rather than an aggregator's copy.

    JSearch self-limits to the first run of the day (see jsearch_scraper), so on
    a 4-runs-a-day schedule it stays within its tiny free tier automatically.
    """
    def _safe(label, fn):
        """Run one source; log and skip if it blows up, so others still run."""
        try:
            return fn()
        except Exception as exc:  # noqa: BLE001
            log.warning("Source %s failed, skipping: %s", label, exc)
            return []

    jobs = []
    if not skip_company:
        jobs += _safe("company", company_scraper.fetch_jobs)       # employer APIs
    if not skip_jsearch:
        jobs += _safe("jsearch", lambda: jsearch_scraper.fetch_jobs(force=force_jsearch))
    if not skip_adzuna:
        jobs += _safe("adzuna", adzuna_scraper.fetch_jobs)         # cross-check
    return jobs


def dedupe_within_run(jobs: list) -> list:
    """
    Collapse the same posting seen across multiple sources into one entry,
    keeping the highest-priority source (direct company API > aggregator).
    """
    best = {}
    for job in jobs:
        key = job.dedupe_key()
        incumbent = best.get(key)
        if incumbent is None or job.source_priority() > incumbent.source_priority():
            best[key] = job
    return list(best.values())


def run(send_heartbeat: bool = False, force_jsearch: bool = False,
        skip_jsearch: bool = False, skip_adzuna: bool = False,
        skip_company: bool = False) -> None:
    problems = config.validate()
    for p in problems:
        log.warning("CONFIG: %s", p)

    raw_jobs = collect_jobs(
        force_jsearch=force_jsearch, skip_jsearch=skip_jsearch,
        skip_adzuna=skip_adzuna, skip_company=skip_company,
    )
    unique_jobs = dedupe_within_run(raw_jobs)
    log.info("Collected %d raw jobs, %d unique.", len(raw_jobs), len(unique_jobs))

    already_seen = storage.load_seen_keys()
    new_jobs = [j for j in unique_jobs if j.dedupe_key() not in already_seen]
    log.info("%d jobs are new since last run.", len(new_jobs))

    matches = 0
    ai_calls = 0
    for job in new_jobs:
        if ai_calls >= config.MAX_AI_CALLS_PER_RUN:
            log.warning("Hit MAX_AI_CALLS_PER_RUN (%d); stopping early.",
                        config.MAX_AI_CALLS_PER_RUN)
            break

        is_match, reason = ai_filter.evaluate(job)
        ai_calls += 1
        job.ai_match = "YES" if is_match else "NO"
        job.ai_reason = reason

        if is_match:
            storage.append_job(job)
            notifier.dispatch(job)  # email (+ Discord if enabled)
            matches += 1
        else:
            log.info("Skip (NO): %s @ %s — %s", job.role, job.company, reason)

        # Stay under free-tier rate limits (e.g. Gemini ~15 req/min).
        if config.AI_CALL_DELAY_SECONDS > 0 and ai_calls < len(new_jobs):
            time.sleep(config.AI_CALL_DELAY_SECONDS)

    log.info("Run complete. %d AI calls, %d new matches saved.", ai_calls, matches)
    if send_heartbeat:
        notifier.send_summary(matches, len(new_jobs))


def parse_args():
    parser = argparse.ArgumentParser(description="AI job-hunting agent")
    parser.add_argument(
        "--heartbeat", action="store_true",
        help="Send an alert-channel summary even when there are no matches.",
    )
    parser.add_argument(
        "--force-jsearch", action="store_true",
        help="Run JSearch even if it already ran today (overrides once-per-day).",
    )
    parser.add_argument("--no-jsearch", action="store_true", help="Skip JSearch this run.")
    parser.add_argument("--no-adzuna", action="store_true", help="Skip Adzuna this run.")
    parser.add_argument("--no-company", action="store_true", help="Skip company scrapers this run.")
    return parser.parse_args()


if __name__ == "__main__":
    setup_logging()
    args = parse_args()
    try:
        run(
            send_heartbeat=args.heartbeat,
            force_jsearch=args.force_jsearch,
            skip_jsearch=args.no_jsearch,
            skip_adzuna=args.no_adzuna,
            skip_company=args.no_company,
        )
    except Exception:  # noqa: BLE001 — top-level guard so cron never dies silently
        log.exception("Fatal error during run.")
        sys.exit(1)
