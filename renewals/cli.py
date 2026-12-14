"""CLI.

    python -m renewals.cli seed --reset          # load demo vendors
    python -m renewals.cli run                   # send reminders that are due today
    python -m renewals.cli run --today 2027-01-15
    python -m renewals.cli schedule --every 3600 # long-running loop (used by Docker)
    python -m renewals.cli serve                 # web dashboard on :8000
"""

from __future__ import annotations

import argparse
import logging
import os
import random
import time
from datetime import date, timedelta

from . import service
from .config import get_settings, setup_logging
from .db import connect
from .notifier import make_notifier

log = logging.getLogger("renewals")

DEMO = [
    ("Acme Endpoint Security", "EDR subscription", "Security", 18500, 12, False),
    ("Northwind Backup", "Cloud backup 5 TB", "Infrastructure", 6200, 12, True),
    ("Contoso Mail Filter", "Email security gateway", "Security", 4800, 12, False),
    ("Fabrikam Print Services", "Managed print contract", "Facilities", 3100, 24, True),
    ("Tailspin Password Manager", "Business licences x40", "Software", 3835, 12, False),
    ("Wingtip VPN", "Remote access licences", "Network", 7400, 12, False),
    ("Litware Design Suite", "Design licences x6", "Software", 4320, 12, True),
    ("Adatum Hardware Support", "Laptop next-business-day support", "Hardware", 9800, 36, False),
    ("Proseware SIEM Storage", "Log archive storage", "Security", 2600, 12, False),
    ("Woodgrove Domain & DNS", "Domain + managed DNS", "Network", 480, 12, True),
    ("Margie's Training", "Security awareness training", "Compliance", 5200, 12, False),
    ("Lucerne Video Conferencing", "Meeting room licences", "Software", 2950, 12, True),
]
OWNERS = [("Demo Owner A", "owner.a@example.com"), ("Demo Owner B", "owner.b@example.com"), ("Demo Owner C", "owner.c@example.com")]


def seed(conn, today: date | None = None) -> None:
    today = today or date.today()
    rng = random.Random(3)
    offsets = [5, 12, 28, 45, 58, 75, 110, 160, 220, 300, -3, 21]
    for (name, svc, cat, value, term, auto), off in zip(DEMO, offsets):
        owner = rng.choice(OWNERS)
        service.create_vendor(conn, {
            "name": name, "service": svc, "category": cat, "owner_name": owner[0], "owner_email": owner[1],
            "contract_value": value, "renewal_date": (today + timedelta(days=off)).isoformat(),
            "term_months": term, "auto_renew": auto,
        })


def main(argv: list[str] | None = None) -> int:
    s = get_settings()
    setup_logging(s.log_level)
    p = argparse.ArgumentParser(prog="renewals")
    p.add_argument("--db", default=s.db_path)
    sub = p.add_subparsers(dest="cmd", required=True)
    ps = sub.add_parser("seed"); ps.add_argument("--reset", action="store_true")
    pr = sub.add_parser("run"); pr.add_argument("--today", type=date.fromisoformat)
    pl = sub.add_parser("schedule"); pl.add_argument("--every", type=int, default=3600, help="seconds between runs")
    pv = sub.add_parser("serve"); pv.add_argument("--host", default="127.0.0.1"); pv.add_argument("--port", type=int, default=8000)
    a = p.parse_args(argv)

    if a.cmd == "serve":
        import uvicorn
        os.environ["RENEWALS_DB"] = a.db
        uvicorn.run("renewals.api:app", host=a.host, port=a.port)
        return 0

    if a.cmd == "seed" and a.reset and os.path.exists(a.db):
        os.remove(a.db)
    conn = connect(a.db)

    if a.cmd == "seed":
        if conn.execute("SELECT COUNT(*) FROM vendors").fetchone()[0]:
            print("vendors already present — use --reset to reseed")
            return 0
        seed(conn)
        print(f"seeded {len(DEMO)} demo vendors into {a.db}")
    elif a.cmd == "run":
        r = service.run_reminders(conn, make_notifier(s), s, a.today)
        mode = "DRY-RUN (emails saved to %s)" % s.outbox_dir if s.dry_run else "SMTP %s:%d" % (s.smtp_host, s.smtp_port)
        print(f"mode: {mode}\nchecked {r.checked} vendors, sent {len(r.sent)}, failed {len(r.failed)}")
        for x in r.sent:
            print(f"  ✓ {x['milestone']:>7}  {x['vendor']} ({x['days_left']}d) → {x['to']}")
        for x in r.failed:
            print(f"  ✗ {x['vendor']}: {x['error']}")
        return 1 if r.failed else 0
    elif a.cmd == "schedule":
        log.info("scheduler started, interval %ss", a.every)
        while True:
            try:
                service.run_reminders(conn, make_notifier(s), s)
            except Exception:
                log.exception("reminder run crashed; will retry next interval")
            time.sleep(a.every)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
