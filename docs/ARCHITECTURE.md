# Architecture

## Reminder run

```mermaid
flowchart TD
    A[Start run] --> B[Load active vendors + reminders already sent this cycle]
    B --> C{For each vendor}
    C --> D[days_left = renewal_date − today]
    D --> E{due_milestone}
    E -- None --> C
    E -- milestone --> F[Build email]
    F --> G{Send}
    G -- error --> H[Log + add to failed list<br/>NOT recorded → retried next run]
    G -- ok --> I[INSERT reminders row<br/>UNIQUE vendor, renewal_date, milestone]
    H --> C
    I --> C
    C -- done --> J[Return checked / sent / failed]
```

## Milestone rules (`due_milestone`)

| days_left | already sent | result |
|---|---|---|
| 90 | – | nothing |
| 60 | – | **60** |
| 20 | – | **30** (vendor added late: only the most urgent reached milestone) |
| 14 | 60, 30 | **15** |
| 3 | 7 | nothing (a more urgent reminder already went out) |
| −1 | 7 | **overdue** |
| −5 | overdue | nothing |

Reminders are keyed on the **renewal date**. When a contract is marked renewed, the date moves forward and the cycle restarts cleanly.

## Data model

```mermaid
erDiagram
    VENDORS ||--o{ REMINDERS : receives
    VENDORS ||--o{ RENEWAL_HISTORY : renewed
    VENDORS { text name  text service  text owner_email  real contract_value  text renewal_date  int term_months  int auto_renew  text status }
    REMINDERS { int vendor_id  text renewal_date  text milestone  text sent_at  text delivery }
    RENEWAL_HISTORY { int vendor_id  text old_renewal_date  text new_renewal_date  text renewed_at }
```

## Notifiers

| Notifier | When | Behaviour |
|---|---|---|
| `DryRunNotifier` | `RENEWALS_DRY_RUN=true` (default) | Writes RFC 822 `.eml` files to `RENEWALS_OUTBOX`. Safe for demos and testing |
| `SmtpNotifier` | `RENEWALS_DRY_RUN=false` | Sends via SMTP with optional STARTTLS and auth. Credentials come only from environment variables |

Both implement the same `send(EmailMessage)` protocol, so adding a Teams webhook or Slack notifier means adding a class.
