"""Email delivery: real SMTP, or dry-run (.eml files written to an outbox folder)."""

from __future__ import annotations

import html
import logging
import re
import smtplib
from datetime import datetime
from email.message import EmailMessage
from pathlib import Path
from typing import Protocol

from .config import Settings

log = logging.getLogger(__name__)


class Notifier(Protocol):
    name: str

    def send(self, msg: EmailMessage) -> None: ...


class SmtpNotifier:
    name = "smtp"

    def __init__(self, s: Settings):
        self.s = s

    def send(self, msg: EmailMessage) -> None:
        with smtplib.SMTP(self.s.smtp_host, self.s.smtp_port, timeout=20) as smtp:
            if self.s.smtp_starttls:
                smtp.starttls()
            if self.s.smtp_user:
                smtp.login(self.s.smtp_user, self.s.smtp_password)
            smtp.send_message(msg)
        log.info("email sent to %s: %s", msg["To"], msg["Subject"])


class DryRunNotifier:
    name = "dry-run"

    def __init__(self, outbox: str):
        self.outbox = Path(outbox)
        self.sent: list[EmailMessage] = []

    def send(self, msg: EmailMessage) -> None:
        self.outbox.mkdir(parents=True, exist_ok=True)
        slug = re.sub(r"[^A-Za-z0-9]+", "-", msg["Subject"]).strip("-")[:60]
        path = self.outbox / f"{datetime.now():%Y%m%d-%H%M%S}-{slug}.eml"
        path.write_bytes(bytes(msg))
        self.sent.append(msg)
        log.info("[dry-run] email to %s saved to %s", msg["To"], path)


def make_notifier(s: Settings) -> Notifier:
    return DryRunNotifier(s.outbox_dir) if s.dry_run else SmtpNotifier(s)


URGENCY = {"60": "Upcoming", "30": "Action needed", "15": "Urgent", "7": "Final reminder", "overdue": "OVERDUE"}


def build_email(vendor: dict, milestone: str, days_left: int, s: Settings) -> EmailMessage:
    label = URGENCY.get(milestone, "Reminder")
    when = "today" if days_left == 0 else (f"in {days_left} days" if days_left > 0 else f"{-days_left} days ago")
    subject = f"[{label}] {vendor['name']} – {vendor['service']} renews {when} ({vendor['renewal_date']})"
    value = f"{vendor['currency']} {vendor['contract_value']:,.2f}"
    auto = "Yes — it will renew automatically unless cancelled" if vendor["auto_renew"] else "No — action is required to renew"

    text = (
        f"Hi {vendor['owner_name']},\n\n"
        f"The contract below renews {when}.\n\n"
        f"Vendor:        {vendor['name']}\n"
        f"Service:       {vendor['service']}\n"
        f"Renewal date:  {vendor['renewal_date']}\n"
        f"Value:         {value}\n"
        f"Auto-renew:    {auto}\n\n"
        "Please confirm whether to renew, renegotiate or cancel, and update the tracker.\n\n"
        "— IT Vendor Renewal Automation\n"
    )
    e = html.escape
    rows = "".join(
        f"<tr><td style='padding:4px 12px 4px 0;color:#667'>{e(k)}</td><td style='padding:4px 0'><b>{e(v)}</b></td></tr>"
        for k, v in [("Vendor", vendor["name"]), ("Service", vendor["service"]), ("Renewal date", vendor["renewal_date"]),
                     ("Value", value), ("Auto-renew", auto)]
    )
    color = {"60": "#0e9fb8", "30": "#d97706", "15": "#ea580c", "7": "#dc2626", "overdue": "#991b1b"}.get(milestone, "#0e9fb8")
    body_html = f"""<div style="font-family:Segoe UI,Arial,sans-serif;max-width:560px">
<div style="border-left:4px solid {color};padding:8px 14px;background:#f6f7f9"><b style="color:{color}">{e(label)}</b> — renews {e(when)}</div>
<p>Hi {e(vendor['owner_name'])},</p><p>The contract below renews {e(when)}.</p>
<table style="font-size:14px">{rows}</table>
<p>Please confirm whether to <b>renew, renegotiate or cancel</b>, and update the tracker.</p>
<p style="color:#889;font-size:12px">— IT Vendor Renewal Automation</p></div>"""

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = s.mail_from
    msg["To"] = vendor["owner_email"]
    if s.mail_cc:
        msg["Cc"] = s.mail_cc
    msg.set_content(text)
    msg.add_alternative(body_html, subtype="html")
    return msg
