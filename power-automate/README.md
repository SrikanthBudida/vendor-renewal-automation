# Reference design: Power Automate + SharePoint version

In a Microsoft 365 environment, the same workflow can be built without servers, using a **SharePoint list** as the vendor database and a **scheduled cloud flow** in Power Automate. This page describes that design in general terms so it can be rebuilt in any tenant. It contains no organisation-specific lists, URLs, flows or data.

## SharePoint list: `Vendor Renewals`

| Column | Type | Notes |
|---|---|---|
| Title | Single line of text | Vendor name |
| Service | Single line of text | |
| Owner | Person | Receives reminders |
| ContractValue | Currency | |
| RenewalDate | Date only | |
| TermMonths | Number | Used when marking renewed |
| AutoRenew | Yes/No | |
| Status | Choice | Active / Renewed / Cancelled |
| RemindersSent | Single line of text | e.g. `60;30`. Gives exactly-once behaviour per milestone |

## Flow: scheduled, daily at 08:00

```mermaid
flowchart TD
    T[Recurrence: daily 08:00] --> G[Get items<br/>Filter: Status eq 'Active']
    G --> L[Apply to each vendor]
    L --> D["daysLeft = div(sub(ticks(RenewalDate), ticks(utcNow())), 864000000000)"]
    D --> S{Switch on milestone<br/>daysLeft ≤ 60 / 30 / 15 / 7 and<br/>milestone not in RemindersSent}
    S -->|due| E[Send an email V2<br/>To: Owner Email]
    E --> U[Update item<br/>RemindersSent = append milestone]
    S -->|not due| N[Do nothing]
```

### Key expressions

```text
daysLeft      div(sub(ticks(items('Apply_to_each')?['RenewalDate']), ticks(startOfDay(utcNow()))), 864000000000)
alreadySent   contains(coalesce(items('Apply_to_each')?['RemindersSent'], ''), '30')
```

### Good practice

- Run the flow under a **service account** or shared connection, not a personal one.
- Reset `RemindersSent` when `RenewalDate` changes. A second flow triggered on item modification handles this.
- Add a **Scope** with *Configure run after → has failed* to notify the IT team when the flow errors.
- Keep email templates in the flow, and never put credentials in the list.

The Python project in this repository implements the same logic in a self-hosted form with tests. The rules are equivalent: the `RemindersSent` column plays the role of the `reminders` table.
