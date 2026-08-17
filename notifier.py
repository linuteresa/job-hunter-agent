"""
Alerts: email (SMTP) + optional Discord webhook.

`dispatch(job)` fans a matched job out to every channel that is enabled and
configured. By default only email is on. Turn channels on/off with
ENABLE_EMAIL_ALERTS / ENABLE_DISCORD_ALERTS in .env.
"""

from __future__ import annotations

import logging
import smtplib
import ssl
from email.message import EmailMessage

import requests

import config
from models import Job

log = logging.getLogger(__name__)

REQUEST_TIMEOUT = 15


# ---------------------------------------------------------------------------
# Email (SMTP) — the default channel
# ---------------------------------------------------------------------------
def _build_email(job: Job) -> EmailMessage:
    msg = EmailMessage()
    msg["Subject"] = f"[Job Match] {job.role} @ {job.company}"
    msg["From"] = config.EMAIL_FROM
    msg["To"] = config.EMAIL_TO

    text = (
        f"New job match found by your Job-Hunter Agent\n\n"
        f"Role:        {job.role}\n"
        f"Company:     {job.company}\n"
        f"Location:    {job.location or 'N/A'}\n"
        f"Date Posted: {job.date_posted or 'N/A'}\n"
        f"Source:      {job.source or 'N/A'}\n\n"
        f"Why it matches:\n{job.ai_reason or 'N/A'}\n\n"
        f"Apply here:\n{job.url or 'N/A'}\n"
    )
    msg.set_content(text)

    # A lightweight HTML version so the link is clickable in most mail clients.
    html = f"""\
    <html><body style="font-family:Arial,sans-serif;">
      <h2 style="margin:0 0 4px;">\U0001F3AF {job.role}</h2>
      <p style="margin:0 0 12px;color:#555;"><strong>{job.company}</strong>
         &middot; {job.location or 'N/A'} &middot; {job.date_posted or 'N/A'}</p>
      <p><strong>Why it matches:</strong><br>{job.ai_reason or 'N/A'}</p>
      <p><a href="{job.url or '#'}"
            style="background:#2ecc71;color:#fff;padding:10px 16px;
                   text-decoration:none;border-radius:6px;">View &amp; Apply</a></p>
      <p style="color:#999;font-size:12px;">Source: {job.source or 'N/A'} &middot; Job-Hunter Agent</p>
    </body></html>"""
    msg.add_alternative(html, subtype="html")
    return msg


def _smtp_send(msg: EmailMessage) -> bool:
    context = ssl.create_default_context()
    with smtplib.SMTP(config.SMTP_HOST, config.SMTP_PORT, timeout=REQUEST_TIMEOUT) as server:
        server.starttls(context=context)
        server.login(config.SMTP_USER, config.SMTP_PASSWORD)
        server.send_message(msg)
    return True


def send_email_alert(job: Job) -> bool:
    if not config.ENABLE_EMAIL_ALERTS:
        return False
    if not (config.SMTP_USER and config.SMTP_PASSWORD):
        log.warning("Email alerts on but SMTP_USER/SMTP_PASSWORD missing; skipping.")
        return False
    try:
        _smtp_send(_build_email(job))
        log.info("Email alert sent: %s @ %s -> %s", job.role, job.company, config.EMAIL_TO)
        return True
    except Exception as exc:  # smtplib raises several distinct exception types
        log.warning("Email alert failed: %s", exc)
        return False


# ---------------------------------------------------------------------------
# Discord (optional)
# ---------------------------------------------------------------------------
def send_discord_alert(job: Job) -> bool:
    if not (config.ENABLE_DISCORD_ALERTS and config.DISCORD_WEBHOOK_URL):
        return False

    embed = {
        "title": f"{job.role} @ {job.company}"[:256],
        "url": job.url or None,
        "color": 0x2ECC71,
        "fields": [
            {"name": "Company", "value": job.company or "N/A", "inline": True},
            {"name": "Location", "value": job.location or "N/A", "inline": True},
            {"name": "Source", "value": job.source or "N/A", "inline": True},
            {"name": "Date Posted", "value": job.date_posted or "N/A", "inline": True},
            {"name": "Why it matches", "value": (job.ai_reason or "N/A")[:1024], "inline": False},
        ],
        "footer": {"text": "Job-Hunter Agent"},
    }
    payload = {"content": f"New match: **{job.role}** at **{job.company}**", "embeds": [embed]}
    try:
        resp = requests.post(config.DISCORD_WEBHOOK_URL, json=payload, timeout=REQUEST_TIMEOUT)
        if resp.status_code in (200, 204):
            log.info("Discord alert sent: %s @ %s", job.role, job.company)
            return True
        log.warning("Discord returned HTTP %s: %s", resp.status_code, resp.text[:200])
        return False
    except requests.RequestException as exc:
        log.warning("Discord alert failed: %s", exc)
        return False


# ---------------------------------------------------------------------------
# Unified dispatch
# ---------------------------------------------------------------------------
def dispatch(job: Job) -> bool:
    """Send a matched job to all enabled channels. True if any succeeded."""
    sent_email = send_email_alert(job)
    sent_discord = send_discord_alert(job)
    if not (sent_email or sent_discord):
        log.warning("No alert channel delivered for %s @ %s", job.role, job.company)
    return sent_email or sent_discord


def send_summary(count: int, scanned: int) -> None:
    """Optional heartbeat so you know the agent ran even on a zero-match run."""
    text = f"Job-Hunter run complete — {count} new match(es) from {scanned} scanned."

    if config.ENABLE_EMAIL_ALERTS and config.SMTP_USER and config.SMTP_PASSWORD:
        try:
            msg = EmailMessage()
            msg["Subject"] = "[Job-Hunter] Run summary"
            msg["From"] = config.EMAIL_FROM
            msg["To"] = config.EMAIL_TO
            msg.set_content(text)
            _smtp_send(msg)
        except Exception:
            pass

    if config.ENABLE_DISCORD_ALERTS and config.DISCORD_WEBHOOK_URL:
        try:
            requests.post(config.DISCORD_WEBHOOK_URL, json={"content": text},
                          timeout=REQUEST_TIMEOUT)
        except requests.RequestException:
            pass
