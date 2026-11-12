"""Outgoing e-mail (optional).

If SMTP_* is not configured the message is NOT sent: it is logged and kept in an
in-memory outbox so development and tests can still follow the flow. Nothing here
pretends that an e-mail was delivered.
"""
from __future__ import annotations

import logging
import smtplib
from collections import deque
from dataclasses import dataclass
from email.message import EmailMessage
from typing import Deque

from app.config.settings import get_settings

log = logging.getLogger(__name__)


@dataclass
class OutboxEntry:
    to: str
    subject: str
    body: str
    delivered: bool


outbox: Deque[OutboxEntry] = deque(maxlen=200)


def smtp_configured() -> bool:
    s = get_settings()
    return bool(s.smtp_host and s.smtp_from)


def send_email(to: str, subject: str, body: str) -> bool:
    """Send a plain-text e-mail. Returns True only when the SMTP server accepted it."""
    settings = get_settings()
    if not smtp_configured():
        log.info("EMAIL NOT SENT (SMTP not configured) to=%s subject=%r\n%s", to, subject, body)
        outbox.append(OutboxEntry(to, subject, body, delivered=False))
        return False
    msg = EmailMessage()
    msg["From"] = settings.smtp_from
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(body)
    try:
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as smtp:
            if settings.smtp_starttls:
                smtp.starttls()
            if settings.smtp_username:
                smtp.login(settings.smtp_username, settings.smtp_password)
            smtp.send_message(msg)
        outbox.append(OutboxEntry(to, subject, body, delivered=True))
        return True
    except (smtplib.SMTPException, OSError) as exc:
        log.error("E-mail delivery failed to=%s subject=%r: %s", to, subject, exc)
        outbox.append(OutboxEntry(to, subject, body, delivered=False))
        return False
