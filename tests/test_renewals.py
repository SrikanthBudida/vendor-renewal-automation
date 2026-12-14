import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from renewals import service  # noqa: E402
from renewals.cli import seed  # noqa: E402
from renewals.config import Settings  # noqa: E402
from renewals.db import connect  # noqa: E402
from renewals.notifier import DryRunNotifier  # noqa: E402

M = (60, 30, 15, 7)
TODAY = date(2027, 3, 1)


@pytest.mark.parametrize("days,sent,expected", [
    (90, set(), None),
    (60, set(), "60"),
    (45, {"60"}, None),
    (30, {"60"}, "30"),
    (20, set(), "30"),            # added late: only the most urgent reached milestone
    (14, {"60", "30"}, "15"),
    (7, {"60", "30", "15"}, "7"),
    (3, {"7"}, None),
    (0, {"60", "30", "15", "7"}, None),
    (-1, {"7"}, "overdue"),
    (-5, {"overdue"}, None),
])
def test_due_milestone(days, sent, expected):
    assert service.due_milestone(days, M, sent) == expected


def test_add_months_clamps_month_end():
    assert service.add_months(date(2027, 1, 31), 1) == date(2027, 2, 28)
    assert service.add_months(date(2027, 11, 15), 3) == date(2028, 2, 15)


def vendor(conn, days, name="V"):
    return service.create_vendor(conn, {"name": name, "service": "S", "owner_name": "Demo", "owner_email": "demo@example.com",
                                        "contract_value": 1000, "renewal_date": (TODAY + timedelta(days=days)).isoformat()})


def settings(tmp_path):
    return Settings(milestones=M, dry_run=True, outbox_dir=str(tmp_path / "outbox"))


def test_full_reminder_lifecycle_never_duplicates(tmp_path):
    conn = connect(":memory:")
    vid = vendor(conn, 65)
    s = settings(tmp_path)
    n = DryRunNotifier(s.outbox_dir)
    sent = []
    # Simulate the job running every day (twice a day) for 70 days.
    for d in range(72):
        for _ in range(2):
            r = service.run_reminders(conn, n, s, TODAY + timedelta(days=d))
            sent += [x["milestone"] for x in r.sent]
    assert sent == ["60", "30", "15", "7", "overdue"]
    assert len(list((tmp_path / "outbox").glob("*.eml"))) == 5
    # After renewal the cycle starts again for the new date.
    new = service.mark_renewed(conn, vid)
    assert new == service.add_months(TODAY + timedelta(days=65), 12).isoformat()


def test_failed_send_is_retried(tmp_path):
    conn = connect(":memory:")
    vendor(conn, 10)
    s = settings(tmp_path)

    class Broken:
        name = "smtp"
        def send(self, msg):
            raise ConnectionRefusedError("smtp down")

    r = service.run_reminders(conn, Broken(), s, TODAY)
    assert r.failed and not r.sent
    r = service.run_reminders(conn, DryRunNotifier(s.outbox_dir), s, TODAY)
    assert [x["milestone"] for x in r.sent] == ["15"]


def test_cancelled_vendor_gets_no_reminders(tmp_path):
    conn = connect(":memory:")
    vid = vendor(conn, 5)
    service.cancel_vendor(conn, vid)
    s = settings(tmp_path)
    assert service.run_reminders(conn, DryRunNotifier(s.outbox_dir), s, TODAY).sent == []
    with pytest.raises(service.RenewalError):
        service.mark_renewed(conn, vid)


def test_email_content(tmp_path):
    conn = connect(":memory:")
    vendor(conn, 7, "Acme <script>")
    s = settings(tmp_path)
    n = DryRunNotifier(s.outbox_dir)
    service.run_reminders(conn, n, s, TODAY)
    msg = n.sent[0]
    assert msg["Subject"].startswith("[Final reminder] Acme <script>")
    html = msg.get_body(("html",)).get_content()
    assert "<script>" not in html and "&lt;script&gt;" in html


def test_seed_and_dashboard():
    conn = connect(":memory:")
    seed(conn, date.today())
    d = service.dashboard(conn)
    assert d["vendors_active"] == 12 and d["overdue"] == 1 and d["due_60"] >= 4


def test_api(tmp_path, monkeypatch):
    monkeypatch.setenv("RENEWALS_OUTBOX", str(tmp_path / "out"))
    monkeypatch.setenv("RENEWALS_DRY_RUN", "true")
    from fastapi.testclient import TestClient
    from renewals.api import create_app
    c = TestClient(create_app(":memory:"))
    r = c.post("/api/vendors", json={"name": "A", "service": "B", "owner_name": "Demo", "owner_email": "d@example.com",
                                     "renewal_date": (date.today() + timedelta(days=29)).isoformat()})
    assert r.status_code == 201
    run = c.post("/api/reminders/run").json()
    assert run["dry_run"] and run["sent"][0]["milestone"] == "30"
    assert c.post("/api/reminders/run").json()["sent"] == []
    assert c.post(f"/api/vendors/{r.json()['id']}/renew", json={}).status_code == 200
    assert c.post("/api/vendors/999/renew", json={}).status_code == 404
    assert c.get("/api/reminders").json()[0]["milestone"] == "30"
