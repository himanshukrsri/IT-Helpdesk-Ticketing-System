# IT Helpdesk Ticketing System

A local, browser-based L1 IT service desk portfolio project built with Python, SQLite, HTML, CSS and JavaScript. It models common incident-management workflows without requiring external services or paid tools.

## Features

- Raise incidents with requester, category, priority, description and assignment.
- Search and filter the incident queue by status, priority and category.
- Update ticket status and assignee; record troubleshooting notes and a timestamped activity history.
- Track an illustrative resolution SLA and display breached, due-soon, met and on-track tickets.
- Dashboard counters and CSV export with resolution hours for Excel/Power BI reporting.
- SQLite persistence; sample tickets available for a quick demonstration.

## Quick start

Requirements: Python 3.10+ and a modern browser. No third-party Python packages are required.

```bash
python helpdesk.py --demo
```

On macOS/Linux, use `python3` if `python` is unavailable. Open **http://127.0.0.1:8000**. Stop with Ctrl+C. The database is created locally as `helpdesk.db` and is excluded from Git. For a fresh database, use `python helpdesk.py --db fresh.db` (omit `--demo` for an empty queue). Change the port with `--port 8080`.

## Workflow

1. Click **New ticket** to record the incident and classify it.
2. Assign the ticket and move it to **In Progress**; document initial troubleshooting.
3. Record the diagnostic evidence, escalate to the appropriate team when necessary, and verify the fix.
4. Mark the incident **Resolved**. Reopen it if the issue recurs.
5. Export tickets to CSV for reporting.

| Illustrative priority | Resolution target |
|---|---:|
| P1 Critical | 4 hours |
| P2 High | 8 hours |
| P3 Medium | 24 hours |
| P4 Low | 48 hours |

These are invented demo targets, not an organization's SLA policy. The clock runs continuously from ticket creation (no business-hours or pause logic). Reopening retains the original due date. The breach count includes previously resolved tickets that missed their target.

## Architecture

```mermaid
flowchart LR
    A[Browser UI] <-->|JSON API| B[Python HTTP server]
    B --> C[SQLite tickets and activity]
    B --> D[CSV export]
```

| Endpoint | Method | Purpose |
|---|---|---|
| /api/tickets | GET | List tickets |
| /api/tickets | POST | Create incident |
| /api/tickets/{id} | GET | Incident and history |
| /api/tickets/{id} | PATCH | Status, assignment and note |
| /api/export | GET | Export ticket CSV |

## Tests

```bash
python -m unittest discover -s tests -v
```

Tests cover creation, SLA deadlines/breaches, validation, status transitions, history, sample-data seeding, CSV export and HTTP requests.

## Project structure

```text
helpdesk.py         Core application, API and SQLite storage
static/             Responsive dashboard (HTML/CSS/JavaScript)
tests/              Automated tests
docs/               Troubleshooting cases, reporting guide and sample CSV
```

See [sample L1 incident scenarios](docs/troubleshooting.md) and the [Excel/Power BI reporting guide](docs/reporting.md) for interview preparation. GitHub Actions is included to run the test suite on pushes and pull requests.

## Scope and limitations

Local learning project, bound to loopback only; it has no authentication, authorization, multi-agent production controls or real enterprise SLA integration. Use fictional data only. Do not expose this development server to the internet. CSV export protects against common spreadsheet formula prefixes but is not a substitute for enterprise data controls.

## Skills demonstrated

Incident management · SLA monitoring · Ticket prioritization · Escalation and documentation · Python · SQLite · REST-style APIs · Technical troubleshooting

## Portfolio talking point

"I built a helpdesk ticketing application that lets L1 support teams register incidents, assign priority, track resolution deadlines and maintain a documented troubleshooting history. I used Python and SQLite for the backend and a browser interface for the incident queue."
