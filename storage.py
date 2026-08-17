"""
Storage dispatcher.

Chooses the backend based on config.STORAGE_BACKEND:
    "excel"   -> local .xlsx via openpyxl   (default; free, offline)
    "gsheets" -> Google Sheets via gspread  (free; cloud, phone-accessible)

The rest of the app imports only this module, so switching backends is a
one-line change in .env (STORAGE_BACKEND=gsheets). Backends are imported lazily
so you don't need gspread installed unless you actually use Google Sheets.
"""

from __future__ import annotations

import logging

import config
from models import Job

log = logging.getLogger(__name__)


def _backend():
    if config.STORAGE_BACKEND.lower() == "gsheets":
        import gsheets_storage as backend
    else:
        import excel_storage as backend
    return backend


def load_seen_keys() -> set:
    return _backend().load_seen_keys()


def append_job(job: Job) -> None:
    _backend().append_job(job)
