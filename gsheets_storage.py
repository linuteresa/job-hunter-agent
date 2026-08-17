"""
Google Sheets storage backend (gspread).

Used when STORAGE_BACKEND=gsheets. The Google Sheets API is FREE for normal use
(hourly appends are far below the quota), so there is no cost — you just need a
free Google Cloud service account. See README for the 5-minute setup.

Same interface as excel_storage: load_seen_keys() and append_job(job), plus the
same columns, so the rest of the app doesn't care which backend is active.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone

import gspread
from google.oauth2.service_account import Credentials

import config
from models import Job

log = logging.getLogger(__name__)

SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]

HEADERS = [
    "Company",
    "Role",
    "URL",
    "Date Posted",
    "AI Reason",
    "Location",
    "Source",
    "Found At (UTC)",
    "Key",
]

# Cached worksheet handle so we authenticate only once per run.
_ws = None


def _row_for(job: Job) -> list:
    return [
        job.company,
        job.role,
        job.url,
        job.date_posted,
        job.ai_reason,
        job.location,
        job.source,
        datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M"),
        job.dedupe_key(),
    ]


def _get_worksheet():
    """Authenticate, open the sheet/tab, and ensure the header row exists."""
    global _ws
    if _ws is not None:
        return _ws

    creds = Credentials.from_service_account_file(
        config.GOOGLE_SERVICE_ACCOUNT_FILE, scopes=SCOPES
    )
    client = gspread.authorize(creds)

    if config.GOOGLE_SHEET_ID:
        spreadsheet = client.open_by_key(config.GOOGLE_SHEET_ID)
    else:
        spreadsheet = client.open(config.GOOGLE_SHEET_NAME)

    try:
        ws = spreadsheet.worksheet(config.GSHEET_WORKSHEET)
    except gspread.WorksheetNotFound:
        ws = spreadsheet.add_worksheet(
            title=config.GSHEET_WORKSHEET, rows=1000, cols=len(HEADERS)
        )

    # Ensure a header row exists.
    first_row = ws.row_values(1)
    if first_row != HEADERS:
        if not first_row:
            ws.append_row(HEADERS, value_input_option="RAW")
        else:
            ws.update("A1", [HEADERS])

    _ws = ws
    return _ws


def load_seen_keys() -> set:
    """Return the set of dedupe keys already present in the sheet."""
    try:
        ws = _get_worksheet()
    except Exception as exc:  # auth / permission / not-found
        log.error("Could not open Google Sheet: %s", exc)
        return set()

    key_col = len(HEADERS)  # "Key" is the last column
    values = ws.col_values(key_col)[1:]  # drop header
    seen = {v for v in values if v}
    log.info("Loaded %d previously seen jobs from Google Sheets.", len(seen))
    return seen


def append_job(job: Job) -> None:
    """Append a single matched job as a new row."""
    try:
        ws = _get_worksheet()
        ws.append_row(_row_for(job), value_input_option="USER_ENTERED")
        log.info("Saved to Google Sheets: %s @ %s", job.role, job.company)
    except Exception as exc:
        log.error("Failed to append to Google Sheets (%s @ %s): %s",
                  job.role, job.company, exc)
