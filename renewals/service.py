"""Core logic: vendors, reminder scheduling and renewals."""

from __future__ import annotations

import calendar
import logging
import sqlite3
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from typing import Any

from .config import Settings
from .notifier import Notifier, build_email

log = logging.getLogger(__name__)


class RenewalError(Exception):
    pass


def _rows(cur: sqlite3.Cursor) -> list[dict[str, Any]]:
    return [dict(r) for r in cur.fetchall()]


def add_months(d: date, months: int) -> date:
    m = d.month - 1 + months
    y, m = d.year + m // 12, m % 12 + 1
    return date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


def due_milestone(days_left: int, milestones: tuple[int, ...], already_sent: set[str]) -> str | None:
    """Return the milestone to send now, or None.

    Rules:
    * A milestone M is "reached" once days_left <= M.
    * Only the most urgent reached milestone is sent — if a vendor is added 20 days
      before renewal we send the 30-day reminder once, not 60 and 30 together.
    * If that milestone (or a more urgent one) was already sent, nothing is sent.
    * Past the renewal date a single 'overdue' notice is sent.
    """
    if days_left < 0:
        return None if "overdue" in already_sent else "overdue"
    reached = [m for m in milestones if days_left <= m]
    if not reached:
        return None
    most_urgent = str(min(reached))
    # Anything at or more urgent than this already sent? then we're done.
    if any(str(m) in already_sent for m in milestones if m <= int(most_urgent)):
        return None
    return most_urgent


def vendor_status(days_left: int, active: bool) -> str:
    if not active:
        return "cancelled"
    if days_left < 0:
        return "overdue"
    if days_left <= 15:
        return "due-soon"
    if days_left <= 60:
        return "upcoming"
    return "ok"


def list_vendors(conn: sqlite3.Connection, today: date | None = None) -> list[dict[str, Any]]:
    today = today or date.today()
    rows = _rows(conn.execute("SELECT * FROM vendors ORDER BY renewal_date"))
    sent = {}
    for r in conn.execute("SELECT vendor_id, renewal_date, GROUP_CONCAT(milestone) ms FROM reminders GROUP BY vendor_id, renewal_date"):
        sent[(r["vendor_id"], r["renewal_date"])] = r["ms"].split(",")
    for v in rows:
        v["days_left"] = (date.fromisoformat(v["renewal_date"]) - today).days
        v["state"] = vendor_status(v["days_left"], v["status"] == "active")
        v["reminders_sent"] = sent.get((v["id"], v["renewal_date"]), [])
        v["auto_renew"] = bool(v["auto_renew"])
    return rows


def create_vendor(conn: sqlite3.Connection, data: dict[str, Any]) -> int:
    try:
        cur = conn.execute(
            """INSERT INTO vendors (name, service, category, owner_name, owner_email, contract_value, currency,
                                    renewal_date, term_months, auto_renew, notes)
               VALUES (:name, :service, :category, :owner_name, :owner_email, :contract_value, :currency,
                       :renewal_date, :term_months, :auto_renew, :notes)""",
            {"category": "Software", "contract_value": 0, "currency": "USD", "term_months": 12, "auto_renew": False, "notes": "", **data},
        )
    except sqlite3.IntegrityError as exc:
        raise RenewalError(f"vendor rejected: {exc}") from exc
    conn.commit()
    log.info("vendor created: %s / %s", data["name"], data["service"])
    return cur.lastrowid


def get_vendor(conn: sqlite3.Connection, vendor_id: int) -> dict[str, Any]:
    row = conn.execute("SELECT * FROM vendors WHERE id = ?", (vendor_id,)).fetchone()
    if not row:
        raise LookupError(f"vendor {vendor_id} not found")
    return dict(row)


def mark_renewed(conn: sqlite3.Connection, vendor_id: int, note: str = "", new_date: date | None = None) -> str:
    v = get_vendor(conn, vendor_id)
    if v["status"] != "active":
        raise RenewalError("cannot renew a cancelled vendor")
    old = date.fromisoformat(v["renewal_date"])
    new = new_date or add_months(old, v["term_months"])
    if new <= old:
        raise RenewalError("new renewal date must be after the current one")
    conn.execute("UPDATE vendors SET renewal_date = ? WHERE id = ?", (new.isoformat(), vendor_id))
    conn.execute(
        "INSERT INTO renewal_history (vendor_id, old_renewal_date, new_renewal_date, renewed_at, note) VALUES (?,?,?,?,?)",
        (vendor_id, old.isoformat(), new.isoformat(), datetime.now(timezone.utc).isoformat(timespec="seconds"), note),
    )
    conn.commit()
    log.info("vendor %s renewed: %s -> %s", v["name"], old, new)
    return new.isoformat()


def cancel_vendor(conn: sqlite3.Connection, vendor_id: int) -> None:
    get_vendor(conn, vendor_id)
    conn.execute("UPDATE vendors SET status = 'cancelled' WHERE id = ?", (vendor_id,))
    conn.commit()


@dataclass
class RunResult:
    checked: int = 0
    sent: list[dict[str, Any]] = field(default_factory=list)
    failed: list[dict[str, Any]] = field(default_factory=list)


def run_reminders(conn: sqlite3.Connection, notifier: Notifier, s: Settings, today: date | None = None) -> RunResult:
    """Send every reminder that is due today. Safe to run as often as you like."""
    today = today or date.today()
    result = RunResult()
    for v in list_vendors(conn, today):
        if v["status"] != "active":
            continue
        result.checked += 1
        milestone = due_milestone(v["days_left"], s.milestones, set(v["reminders_sent"]))
        if not milestone:
            continue
        msg = build_email(v, milestone, v["days_left"], s)
        try:
            notifier.send(msg)
        except Exception as exc:  # network/SMTP errors must not stop the batch
            log.error("failed to send reminder for %s: %s", v["name"], exc)
            result.failed.append({"vendor": v["name"], "milestone": milestone, "error": str(exc)})
            continue
        # Recorded only after a successful send, so failures are retried next run.
        conn.execute(
            "INSERT OR IGNORE INTO reminders (vendor_id, renewal_date, milestone, sent_at, recipient, delivery) VALUES (?,?,?,?,?,?)",
            (v["id"], v["renewal_date"], milestone, datetime.now(timezone.utc).isoformat(timespec="seconds"), v["owner_email"], notifier.name),
        )
        conn.commit()
        result.sent.append({"vendor": v["name"], "service": v["service"], "milestone": milestone, "days_left": v["days_left"], "to": v["owner_email"]})
    log.info("reminder run: checked=%d sent=%d failed=%d", result.checked, len(result.sent), len(result.failed))
    return result


def dashboard(conn: sqlite3.Connection, today: date | None = None) -> dict[str, Any]:
    vs = list_vendors(conn, today)
    active = [v for v in vs if v["status"] == "active"]
    by_month: dict[str, float] = {}
    for v in active:
        if 0 <= v["days_left"] <= 365:
            k = v["renewal_date"][:7]
            by_month[k] = by_month.get(k, 0) + v["contract_value"]
    return {
        "vendors_active": len(active),
        "overdue": sum(v["state"] == "overdue" for v in active),
        "due_15": sum(v["state"] == "due-soon" for v in active),
        "due_60": sum(v["state"] in ("due-soon", "upcoming") for v in active),
        "value_next_90": round(sum(v["contract_value"] for v in active if 0 <= v["days_left"] <= 90), 2),
        "annual_spend": round(sum(v["contract_value"] * 12 / v["term_months"] for v in active), 2),
        "reminders_sent_30d": conn.execute("SELECT COUNT(*) FROM reminders WHERE sent_at >= datetime('now','-30 days')").fetchone()[0],
        "renewals_by_month": [{"month": k, "value": round(v, 2)} for k, v in sorted(by_month.items())],
    }


def reminder_log(conn: sqlite3.Connection, limit: int = 50) -> list[dict[str, Any]]:
    return _rows(conn.execute(
        """SELECT r.*, v.name, v.service FROM reminders r JOIN vendors v ON v.id = r.vendor_id
           ORDER BY r.sent_at DESC, r.id DESC LIMIT ?""", (limit,)))
