"""
Candidate profile builder.

The AI matcher is only as good as what it knows about you. This module assembles
one rich profile string from up to three sources and caches it for the run:

  1. USER_PROFILE  — the hand-written summary in config.py (always included).
  2. Resume        — text extracted from a resume file you drop in the folder
                     (PDF / Word / txt / md). Tip: export your LinkedIn profile
                     to PDF and use that here.
  3. GitHub        — a summary of your public repos (top languages, notable
                     projects) pulled from GitHub's free API.

Whatever is available is merged; missing sources are simply skipped. The result
is what ai_filter sends to the model for every job.
"""

from __future__ import annotations

import logging
from collections import Counter
from pathlib import Path

import requests

import config

log = logging.getLogger(__name__)

# Keep the combined profile from ballooning token usage (total across all
# resume files, since you may have several role-targeted versions).
MAX_RESUME_CHARS = 9000
GITHUB_TIMEOUT = 20

_cache = None  # combined profile string, built once per run


# ---------------------------------------------------------------------------
# Resume
# ---------------------------------------------------------------------------
_RESUME_EXTS = (".pdf", ".docx", ".txt", ".md")
_RESUME_DIRS = ("resume", "resumes")
_RESUME_CANDIDATES = (
    "resume.pdf", "resume.docx", "resume.txt", "resume.md",
    "cv.pdf", "cv.docx", "cv.txt", "linkedin.pdf",
)


def _dir_resumes(folder: Path) -> list:
    """All resume-like files in a folder, comprehensive ones first."""
    files = [p for p in folder.iterdir()
             if p.is_file() and p.suffix.lower() in _RESUME_EXTS]

    def rank(p: Path) -> tuple:
        n = p.name.lower()
        # Read the fullest sources first so the char budget favors breadth.
        pref = 0 if "linkedin" in n else 1 if "hybrid" in n else 2
        return (pref, n)

    return sorted(files, key=rank)


def _resolve_resume_paths() -> list:
    """
    Return every resume file to read. Priority:
      1. RESUME_FILE (a single file, or a folder of resumes)
      2. a resume/ or resumes/ subfolder (read ALL files in it)
      3. single resume.*/cv.*/linkedin.pdf in the project root
    """
    if config.RESUME_FILE:
        p = Path(config.RESUME_FILE)
        if p.is_dir():
            return _dir_resumes(p)
        return [p] if p.exists() else []

    for d in _RESUME_DIRS:
        folder = config.BASE_DIR / d
        if folder.is_dir():
            files = _dir_resumes(folder)
            if files:
                return files

    return [config.BASE_DIR / n for n in _RESUME_CANDIDATES
            if (config.BASE_DIR / n).exists()]


def _read_pdf(path: Path) -> str:
    try:
        from pypdf import PdfReader
    except ImportError:
        log.warning("pypdf not installed; cannot read PDF resume. pip install pypdf")
        return ""
    try:
        reader = PdfReader(str(path))
        return "\n".join((page.extract_text() or "") for page in reader.pages)
    except Exception as exc:
        log.warning("Failed to read PDF resume %s: %s", path, exc)
        return ""


def _read_docx(path: Path) -> str:
    try:
        import docx  # python-docx
    except ImportError:
        log.warning("python-docx not installed; cannot read .docx resume.")
        return ""
    try:
        document = docx.Document(str(path))
        return "\n".join(p.text for p in document.paragraphs)
    except Exception as exc:
        log.warning("Failed to read .docx resume %s: %s", path, exc)
        return ""


def _read_one(path: Path) -> str:
    ext = path.suffix.lower()
    if ext == ".pdf":
        text = _read_pdf(path)
    elif ext == ".docx":
        text = _read_docx(path)
    elif ext in (".txt", ".md"):
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError as exc:
            log.warning("Failed to read resume %s: %s", path, exc)
            text = ""
    else:
        log.warning("Unsupported resume type %s (use pdf/docx/txt/md).", ext)
        return ""
    return " ".join(text.split())  # collapse whitespace


def _read_resume() -> str:
    """Read every resolved resume file and concatenate, up to the char budget."""
    paths = _resolve_resume_paths()
    if not paths:
        return ""

    chunks, total = [], 0
    for path in paths:
        if total >= MAX_RESUME_CHARS:
            break
        text = _read_one(path)
        if not text:
            continue
        piece = text[: MAX_RESUME_CHARS - total]
        chunks.append(f"[{path.name}]\n{piece}")
        total += len(piece)
        log.info("Loaded resume %s (%d chars).", path.name, len(piece))

    if chunks:
        log.info("Combined %d resume file(s) into profile.", len(chunks))
    return "\n\n".join(chunks)


# ---------------------------------------------------------------------------
# GitHub
# ---------------------------------------------------------------------------
def _github_summary() -> str:
    # Accept a bare handle, an @handle, or a full profile URL.
    user = config.GITHUB_USERNAME.strip().rstrip("/")
    if "github.com/" in user:
        user = user.split("github.com/")[1].split("/")[0]
    user = user.lstrip("@")
    if not user:
        return ""

    headers = {"Accept": "application/vnd.github+json"}
    if config.GITHUB_TOKEN:
        headers["Authorization"] = f"Bearer {config.GITHUB_TOKEN}"

    url = f"https://api.github.com/users/{user}/repos"
    try:
        resp = requests.get(
            url, headers=headers,
            params={"per_page": "100", "sort": "pushed", "type": "owner"},
            timeout=GITHUB_TIMEOUT,
        )
        resp.raise_for_status()
        repos = resp.json()
    except (requests.RequestException, ValueError) as exc:
        log.warning("GitHub fetch failed for @%s: %s", user, exc)
        return ""

    if not isinstance(repos, list) or not repos:
        return ""

    # Language distribution across repos (primary language per repo).
    langs = Counter(r.get("language") for r in repos if r.get("language"))
    top_langs = ", ".join(lang for lang, _ in langs.most_common(8)) or "N/A"

    # Notable repos: most-starred, skipping forks.
    own = [r for r in repos if not r.get("fork")]
    own.sort(key=lambda r: r.get("stargazers_count", 0), reverse=True)
    lines = []
    for r in own[:12]:
        name = r.get("name", "")
        desc = (r.get("description") or "").strip()
        lang = r.get("language") or "?"
        stars = r.get("stargazers_count", 0)
        topics = ", ".join(r.get("topics", [])[:5])
        bit = f"- {name} ({lang}, {stars}★)"
        if desc:
            bit += f": {desc[:140]}"
        if topics:
            bit += f" [topics: {topics}]"
        lines.append(bit)

    log.info("Loaded GitHub profile @%s (%d repos).", user, len(repos))
    return (
        f"GitHub @{user}: {len(repos)} public repos.\n"
        f"Primary languages: {top_langs}.\n"
        f"Notable repositories:\n" + "\n".join(lines)
    )


# ---------------------------------------------------------------------------
# Combined
# ---------------------------------------------------------------------------
def get_profile() -> str:
    """Return the merged candidate profile (built once, then cached)."""
    global _cache
    if _cache is not None:
        return _cache

    parts = [config.USER_PROFILE]

    resume = _read_resume()
    if resume:
        parts.append("RESUME (extracted text):\n" + resume)

    github = _github_summary()
    if github:
        parts.append(github)

    _cache = "\n\n".join(parts)
    log.info("Candidate profile assembled from %d source(s).", len(parts))
    return _cache
