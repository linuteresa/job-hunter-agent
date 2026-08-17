"""
Local Excel storage backend (openpyxl).

Writes a real .xlsx file with no Microsoft licence or subscription required —
this backend is completely free. Used when STORAGE_BACKEND=excel (the default).

A hidden "Key" column stores each job's dedupe hash so re-runs never create
duplicate rows or duplicate alerts.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter

import config
from models import Job

log = logging.getLogger(__name__)

# Visible columns requested + a few useful extras. "Key" is last (used for dedupe).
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

COLUMN_WIDTHS = [22, 40, 55, 14, 55, 24, 20, 20, 18]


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


def _ensure_workbook():
    """Open the workbook, creating it with a styled header row if needed."""
    try:
        wb = load_workbook(config.EXCEL_PATH)
        return wb, wb.active
    except FileNotFoundError:
        wb = Workbook()
        ws = wb.active
        ws.title = "Jobs"
        ws.append(HEADERS)
        for cell in ws[1]:
            cell.font = Font(bold=True)
        for i, width in enumerate(COLUMN_WIDTHS, start=1):
            ws.column_dimensions[get_column_letter(i)].width = width
        ws.freeze_panes = "A2"
        wb.save(config.EXCEL_PATH)
        log.info("Created new workbook at %s", config.EXCEL_PATH)
        return wb, ws


def load_seen_keys() -> set:
    """Return the set of dedupe keys already present in the Excel file."""
    try:
        wb = load_workbook(config.EXCEL_PATH, read_only=True)
    except FileNotFoundError:
        return set()

    ws = wb.active
    key_col = len(HEADERS)  # "Key" is the last column
    seen = set()
    for row in ws.iter_rows(min_row=2, min_col=key_col, max_col=key_col, values_only=True):
        if row and row[0]:
            seen.add(str(row[0]))
    wb.close()
    log.info("Loaded %d previously seen jobs from Excel.", len(seen))
    return seen


def append_job(job: Job) -> None:
    """Append a single matched job as a new row and save immediately."""
    wb, ws = _ensure_workbook()
    ws.append(_row_for(job))
    wb.save(config.EXCEL_PATH)
    log.info("Saved to Excel: %s @ %s", job.role, job.company)
