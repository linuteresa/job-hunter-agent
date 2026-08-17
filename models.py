"""Shared data model used across every module."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

# Sources that hit an employer's own API directly. These are fresher and more
# accurate than aggregators, so when the SAME job shows up from several places
# we keep the direct-company copy. Higher number = higher priority.
_DIRECT_SOURCE_PREFIXES = ("amazon", "google", "greenhouse", "lever", "web")


@dataclass
class Job:
    """A single job posting, normalized across all sources."""

    company: str
    role: str
    url: str
    date_posted: str = ""          # ISO date string when available
    location: str = ""
    source: str = ""               # "JSearch", "Adzuna", "Amazon", "Greenhouse:Stripe", ...
    description: str = ""

    # Filled in later by the AI filter.
    ai_match: str = ""             # "YES" / "NO"
    ai_reason: str = ""

    @staticmethod
    def _norm(text: str) -> str:
        return " ".join((text or "").lower().split())

    def dedupe_key(self) -> str:
        """
        Content-based identity: normalized company + role. This is deliberately
        source-independent so the same posting found via JSearch, Adzuna, AND the
        company's own API collapses to ONE entry (and one alert), instead of
        three near-duplicate rows.

        Trade-off: two openings with an identical title at the same company (e.g.
        the same role posted in two cities) collapse into one alert. For a
        personal job watcher that's the desirable behavior.
        """
        basis = f"{self._norm(self.company)}|{self._norm(self.role)}"
        return hashlib.sha256(basis.encode("utf-8")).hexdigest()[:16]

    def source_priority(self) -> int:
        """2 = direct company API (preferred), 1 = aggregator (JSearch/Adzuna)."""
        s = (self.source or "").lower()
        return 2 if s.startswith(_DIRECT_SOURCE_PREFIXES) else 1
