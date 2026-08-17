"""
AI match filtering — provider-pluggable.

Default provider is **Google Gemini**, which has a genuinely free API tier
(free key from https://aistudio.google.com/apikey, no credit card). OpenAI is
kept as an alternative for anyone who prefers it.

For each job we ask the model one tightly-scoped question: is this a strong match
for the candidate's background? It must answer YES or NO with a one-sentence
reason, returned as strict JSON so we can parse it reliably.

Select the provider with AI_PROVIDER in .env: "gemini" (default) or "openai".
SDKs are imported lazily, so you only need the one for the provider you use.
"""

from __future__ import annotations

import json
import logging

import config
import profile
from models import Job

log = logging.getLogger(__name__)

SYSTEM_PROMPT = (
    "You are a precise job-matching assistant. Given a candidate profile and a "
    "job posting, decide whether the job is a STRONG match for the candidate. "
    "Favor entry-to-mid-level roles in data science, data analysis, machine "
    "learning, AI, and software/backend engineering. Reject roles requiring "
    "senior/staff/principal seniority or 5+ years, roles far outside the "
    "candidate's field, and roles not based in the target location. "
    'Respond ONLY with compact JSON: {"match": "YES"|"NO", "reason": "<=25 words"}.'
)

# Keep token usage (and cost/quota) low by trimming very long descriptions.
MAX_DESC_CHARS = 6000

# Lazily-created shared clients (built on first use, per provider).
_openai_client = None
_gemini_client = None


def _build_user_prompt(job: Job) -> str:
    desc = (job.description or "").strip()[:MAX_DESC_CHARS]
    return (
        f"CANDIDATE PROFILE:\n{profile.get_profile()}\n\n"
        f"JOB POSTING:\n"
        f"Company: {job.company}\n"
        f"Title: {job.role}\n"
        f"Location: {job.location or 'N/A'}\n"
        f"Description:\n{desc or 'N/A'}\n\n"
        "Is this a strong match? Reply with the required JSON."
    )


def _parse_response(content: str, job: Job) -> tuple:
    """Turn the model's JSON string into (is_match, reason)."""
    try:
        data = json.loads(content)
        match = str(data.get("match", "NO")).strip().upper() == "YES"
        reason = str(data.get("reason", "")).strip() or "No reason provided."
        return match, reason
    except (json.JSONDecodeError, AttributeError):
        log.warning("AI returned non-JSON for %r @ %s: %r", job.role, job.company, content[:120])
        return False, "Could not parse AI response."


# ---------------------------------------------------------------------------
# Gemini (default, free tier)
# ---------------------------------------------------------------------------
def _eval_gemini(job: Job) -> tuple:
    global _gemini_client
    if not config.GEMINI_API_KEY:
        return False, "Gemini API key not configured."

    from google import genai
    from google.genai import types

    if _gemini_client is None:
        _gemini_client = genai.Client(api_key=config.GEMINI_API_KEY)

    resp = _gemini_client.models.generate_content(
        model=config.GEMINI_MODEL,
        contents=_build_user_prompt(job),
        config=types.GenerateContentConfig(
            system_instruction=SYSTEM_PROMPT,
            temperature=0,
            max_output_tokens=120,
            response_mime_type="application/json",
        ),
    )
    return _parse_response(resp.text or "{}", job)


# ---------------------------------------------------------------------------
# OpenAI (optional alternative)
# ---------------------------------------------------------------------------
def _eval_openai(job: Job) -> tuple:
    global _openai_client
    if not config.OPENAI_API_KEY:
        return False, "OpenAI API key not configured."

    from openai import OpenAI

    if _openai_client is None:
        _openai_client = OpenAI(api_key=config.OPENAI_API_KEY)

    resp = _openai_client.chat.completions.create(
        model=config.OPENAI_MODEL,
        temperature=0,
        max_tokens=120,
        response_format={"type": "json_object"},
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": _build_user_prompt(job)},
        ],
    )
    return _parse_response(resp.choices[0].message.content or "{}", job)


def evaluate(job: Job) -> tuple:
    """
    Return (is_match: bool, reason: str) for a single job using the configured
    provider. On ANY error we return (False, <error>) so a flaky API call never
    produces a false-positive alert.
    """
    provider = config.AI_PROVIDER.lower()
    try:
        if provider == "openai":
            return _eval_openai(job)
        return _eval_gemini(job)
    except Exception as exc:  # network, auth, rate limit, bad SDK, etc.
        log.warning("AI evaluation failed (%s) for %r @ %s: %s",
                    provider, job.role, job.company, exc)
        return False, f"AI error: {exc}"
