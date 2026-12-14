# 📅 Vendor Renewal Automation

[![CI](https://github.com/SrikanthBudida/vendor-renewal-automation/actions/workflows/ci.yml/badge.svg)](https://github.com/SrikanthBudida/vendor-renewal-automation/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-2496ED?logo=docker&logoColor=white)
![License](https://img.shields.io/badge/license-MIT-green)

Never miss a contract renewal again. This tracks vendor contracts and emails the contract owner **60, 30, 15 and 7 days** before renewal, plus an **overdue** notice. Each reminder is sent **exactly once**, however often the job runs.

> This is a self-hosted, open-source version of a workflow I built with **Power Automate + SharePoint**. See [`power-automate/`](power-automate/README.md) for that design. **All vendors and contacts here are fictional.**

![Dashboard](docs/screenshots/dashboard-light.png)

<details><summary>Dark theme</summary>

![Dashboard (dark)](docs/screenshots/dashboard-dark.png)
</details>

## ✨ Features

- **Vendor database:** service, category, owner, contract value, term, auto-renew flag and notes.
- **Renewal date tracking:** days left and a state for each contract: `ok · upcoming · due-soon · overdue · cancelled`.
- **60/30/15/7-day reminders:** milestones are configurable. A vendor added late (say, 20 days out) gets **only** the most urgent reminder, not a burst of four.
- **Exactly-once delivery:** a `UNIQUE(vendor, renewal_date, milestone)` constraint, plus recording only *after* a successful send. A failed send is retried on the next run, and a successful one is never repeated.
- **Automated email:** plain text plus HTML via any SMTP server. The **dry-run** mode (the default) writes `.eml` files instead.
- **Renewal cycle:** "Mark renewed" rolls the date forward by the contract term and the reminder cycle restarts.
- **Status dashboard:** KPIs, renewal calendar, the reminder dots each vendor has received, contract value by month and the reminder log.

## 🏗️ Architecture

```mermaid
flowchart LR
    S[Scheduler<br/>cron · Task Scheduler · docker service] -->|hourly| R[run_reminders]
    UI[Dashboard] -->|Run now| API[FastAPI]
    API --> R
    R --> DB[(SQLite<br/>vendors · reminders · renewal_history)]
    R -->|due milestone| N{Notifier}
    N -->|dry-run| EML[.eml files in outbox/]
    N -->|SMTP| MAIL[Mail server<br/>MailHog for local testing]
```

Milestone selection is a pure function, `due_milestone(days_left, milestones, already_sent)`, so it's easy to test. See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## 🚀 Quick start

```bash
git clone https://github.com/SrikanthBudida/vendor-renewal-automation.git
cd vendor-renewal-automation
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env

python -m renewals.cli seed        # 12 demo vendors
python -m renewals.cli run         # dry-run: emails saved to data/outbox/*.eml
python -m renewals.cli serve       # dashboard on http://127.0.0.1:8000
```

### Full stack with a real (local) mail server

```bash
docker compose up --build -d
```

| URL | What |
|---|---|
| http://localhost:8000 | Dashboard |
| http://localhost:8025 | **MailHog** inbox, where you can read the reminder emails |

The `scheduler` service runs the reminder job every hour.

## ⏰ Scheduling options

| Platform | How |
|---|---|
| Docker | `scheduler` service in `docker-compose.yml` (already configured) |
| Linux cron | `0 8 * * * cd /opt/vendor-renewal-automation && .venv/bin/python -m renewals.cli run` |
| Windows Task Scheduler | Program `C:\...\.venv\Scripts\python.exe`, arguments `-m renewals.cli run`, start in the repo folder |

Because sends are idempotent, running hourly is safe and recovers automatically from mail outages.

## ⚙️ Configuration (`.env`)

| Variable | Default | Purpose |
|---|---|---|
| `RENEWALS_MILESTONES` | `60,30,15,7` | Days before renewal to remind |
| `RENEWALS_DRY_RUN` | `true` | `true` = write `.eml` files, `false` = send via SMTP |
| `SMTP_HOST` / `SMTP_PORT` | `localhost` / `1025` | Mail server |
| `SMTP_STARTTLS` | `false` | Enable STARTTLS |
| `SMTP_USER` / `SMTP_PASSWORD` | empty | SMTP auth. **Keep these in `.env` only; it's git-ignored** |
| `MAIL_FROM` / `MAIL_CC` | `it-renewals@example.com` / empty | Sender / optional team CC |

A sample generated email is in [`docs/sample-reminder.eml`](docs/sample-reminder.eml).

## 🧪 Testing

```bash
pip install -r requirements-dev.txt
pytest -v
```

The highlight of the 18 tests is a simulation that runs the job **twice a day for 72 days** against one vendor. It asserts the exact sequence `60 → 30 → 15 → 7 → overdue` with no duplicates. Other tests cover SMTP failure and retry, cancelled vendors, HTML escaping in emails, month-end date rollover and the API.

## 📁 Project structure

```text
vendor-renewal-automation/
├── renewals/
│   ├── service.py     # milestone logic, reminder run, renewals
│   ├── notifier.py    # SMTP + dry-run notifiers, email builder
│   ├── api.py · cli.py · config.py · db.py
│   └── static/        # dashboard
├── power-automate/    # reference design of the Power Automate + SharePoint version
├── tests/
├── docs/
└── Dockerfile · docker-compose.yml (web + scheduler + MailHog)
```

## 📄 License

[MIT](LICENSE) © Srikanth Budida
