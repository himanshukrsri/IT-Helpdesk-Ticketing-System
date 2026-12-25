"""Local IT service desk demo: SQLite storage, SLA tracking and JSON API."""
from datetime import datetime, timedelta, timezone
import argparse
import csv
import io
import json
import re
import sqlite3
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent
CATEGORIES = ("Hardware", "Software", "Network", "Access & Identity", "Other")
PRIORITIES = {"P1 Critical": 4, "P2 High": 8, "P3 Medium": 24, "P4 Low": 48}
STATUSES = ("Open", "In Progress", "Resolved")
TRANSITIONS = {"Open": {"In Progress", "Resolved"}, "In Progress": {"Open", "Resolved"}, "Resolved": {"Open"}}


def now():
    return datetime.now(timezone.utc).replace(microsecond=0)


def db_connect(path):
    conn = sqlite3.connect(path, timeout=5)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(path):
    with db_connect(path) as con:
        con.executescript("""
        CREATE TABLE IF NOT EXISTS tickets (
            id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL,
            requester TEXT NOT NULL, category TEXT NOT NULL, priority TEXT NOT NULL,
            description TEXT NOT NULL, status TEXT NOT NULL, assignee TEXT NOT NULL,
            created_at TEXT NOT NULL, due_at TEXT NOT NULL, updated_at TEXT NOT NULL,
            resolved_at TEXT
        );
        CREATE TABLE IF NOT EXISTS activity (
            id INTEGER PRIMARY KEY AUTOINCREMENT, ticket_id INTEGER NOT NULL,
            timestamp TEXT NOT NULL, note TEXT NOT NULL,
            FOREIGN KEY(ticket_id) REFERENCES tickets(id)
        );
        """)


def required(data, name, max_len):
    value = data.get(name)
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > max_len:
        raise ValueError(f"{name} is required (1–{max_len} characters).")
    return value.strip()


def choice(data, name, options):
    value = required(data, name, 80)
    if value not in options:
        raise ValueError(f"Invalid {name}.")
    return value


def ticket_view(row, clock=None):
    ticket = dict(row)
    due = datetime.fromisoformat(ticket["due_at"])
    assessed_at = datetime.fromisoformat(ticket["resolved_at"]) if ticket["resolved_at"] else (clock or now())
    ticket["sla"] = "Breached" if assessed_at > due else (
        "Met" if ticket["status"] == "Resolved" else ("Due soon" if due - assessed_at <= timedelta(hours=2) else "On track")
    )
    ticket["reference"] = f"INC-{ticket['id']:04d}"
    ticket["resolution_hours"] = round((datetime.fromisoformat(ticket["resolved_at"]) - datetime.fromisoformat(ticket["created_at"])).total_seconds() / 3600, 2) if ticket["resolved_at"] else None
    return ticket


def list_tickets(path):
    with db_connect(path) as con:
        return [ticket_view(r) for r in con.execute("SELECT * FROM tickets ORDER BY id DESC")]


def get_ticket(path, ticket_id):
    with db_connect(path) as con:
        row = con.execute("SELECT * FROM tickets WHERE id=?", (ticket_id,)).fetchone()
        if not row:
            raise KeyError("Ticket not found.")
        item = ticket_view(row)
        item["activity"] = [dict(r) for r in con.execute(
            "SELECT timestamp, note FROM activity WHERE ticket_id=? ORDER BY id DESC", (ticket_id,))]
        return item


def create_ticket(path, data, clock=None):
    title = required(data, "title", 120)
    requester = required(data, "requester", 80)
    category = choice(data, "category", CATEGORIES)
    priority = choice(data, "priority", PRIORITIES)
    description = required(data, "description", 2000)
    assignee = required(data, "assignee", 80) if data.get("assignee") else "Unassigned"
    clock = clock or now()
    created = clock.isoformat()
    due = (clock + timedelta(hours=PRIORITIES[priority])).isoformat()
    with db_connect(path) as con:
        cur = con.execute("""INSERT INTO tickets
          (title, requester, category, priority, description, status, assignee, created_at, due_at, updated_at)
          VALUES (?, ?, ?, ?, ?, 'Open', ?, ?, ?, ?)""",
          (title, requester, category, priority, description, assignee, created, due, created))
        ticket_id = cur.lastrowid
        con.execute("INSERT INTO activity(ticket_id,timestamp,note) VALUES (?,?,?)", (ticket_id, created, "Ticket created."))
    return get_ticket(path, ticket_id)


def update_ticket(path, ticket_id, data, clock=None):
    status = choice(data, "status", STATUSES)
    assignee = required(data, "assignee", 80)
    note = required(data, "note", 1000)
    stamp = (clock or now()).isoformat()
    with db_connect(path) as con:
        row = con.execute("SELECT * FROM tickets WHERE id=?", (ticket_id,)).fetchone()
        if not row:
            raise KeyError("Ticket not found.")
        old = dict(row)
        if status != old["status"] and status not in TRANSITIONS[old["status"]]:
            raise ValueError(f"Invalid transition: {old['status']} to {status}. Reopen a resolved ticket first.")
        resolved = (old["resolved_at"] or stamp) if status == "Resolved" else None
        con.execute("UPDATE tickets SET status=?,assignee=?,updated_at=?,resolved_at=? WHERE id=?",
                    (status, assignee, stamp, resolved, ticket_id))
        changes = []
        if status != old["status"]:
            changes.append(f"Status: {old['status']} → {status}.")
        if assignee != old["assignee"]:
            changes.append(f"Assignee: {old['assignee']} → {assignee}.")
        con.execute("INSERT INTO activity(ticket_id,timestamp,note) VALUES (?,?,?)",
                    (ticket_id, stamp, " ".join(changes + [note])))
    return get_ticket(path, ticket_id)


def demo_seed(path):
    if list_tickets(path):
        return
    rows = [
        ("VPN connection fails after password reset", "Demo User A", "Access & Identity", "P2 High", "VPN authentication fails. Verify account lockout, MFA and credentials without asking for the password.", "Service Desk", 3, "In Progress"),
        ("Office printer not responding", "Demo User B", "Hardware", "P3 Medium", "Check power, print queue, printer address and connectivity.", "Desktop Support", 28, "Open"),
        ("No DNS resolution on workstation", "Demo User C", "Network", "P1 Critical", "IP connectivity works but domain names do not resolve. Check DNS configuration and escalate if needed.", "Network Team", 3, "In Progress"),
        ("Unable to open shared drive", "Demo User D", "Access & Identity", "P3 Medium", "Verify mapped path, permissions and connectivity using approved access workflow.", "Service Desk", 8, "Open"),
        ("Software update completed successfully", "Demo User E", "Software", "P4 Low", "Approved application update installed and verified.", "Desktop Support", 18, "Resolved"),
        ("Ethernet link disconnected", "Demo User F", "Network", "P2 High", "Check cable and link indicators; confirm adapter enabled.", "Network Team", 2, "Open"),
    ]
    for title, requester, cat, priority, desc, assignee, hours, status in rows:
        clock = now() - timedelta(hours=hours)
        t = create_ticket(path, dict(title=title, requester=requester, category=cat, priority=priority,
                                     description=desc, assignee=assignee), clock)
        if status != "Open":
            update_ticket(path, t["id"], dict(status=status, assignee=assignee, note="Demo: troubleshooting documented."), clock + timedelta(hours=1))


def tickets_csv(path):
    output = io.StringIO(newline="")
    fields = ["reference", "title", "requester", "category", "priority", "status", "assignee", "created_at", "due_at", "resolved_at", "resolution_hours", "sla"]
    writer = csv.DictWriter(output, fieldnames=fields, extrasaction="ignore")
    writer.writeheader()
    for row in list_tickets(path):
        # Avoid formula interpretation when opening user-entered text in a spreadsheet.
        writer.writerow({k: "'" + v if isinstance(v, str) and v.lstrip().startswith(("=", "+", "-", "@")) else v for k, v in row.items()})
    return output.getvalue()


def make_handler(path):
    class Handler(BaseHTTPRequestHandler):
        def response(self, code, body, content_type="application/json; charset=utf-8", headers=None):
            raw = json.dumps(body, ensure_ascii=False).encode() if content_type.startswith("application/json") else body
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self'; script-src 'self'; base-uri 'none'; frame-ancestors 'none'")
            for k, v in (headers or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(raw)

        def route(self):
            return urlparse(self.path).path

        def do_GET(self):
            try:
                route = self.route()
                assets = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"), "/style.css": ("style.css", "text/css")}
                if route in assets:
                    file, mime = assets[route]
                    self.response(200, (ROOT / "static" / file).read_bytes(), mime + "; charset=utf-8")
                elif route == "/api/tickets":
                    self.response(200, list_tickets(path))
                elif route == "/api/export":
                    self.response(200, tickets_csv(path).encode(), "text/csv; charset=utf-8",
                                  {"Content-Disposition": 'attachment; filename="tickets.csv"'})
                elif match := re.fullmatch(r"/api/tickets/(\d+)", route):
                    self.response(200, get_ticket(path, int(match[1])))
                else:
                    self.response(404, {"error": "Not found."})
            except KeyError:
                self.response(404, {"error": "Ticket not found."})

        def write_request(self):
            try:
                origin = self.headers.get("Origin")
                if origin and origin not in (f"http://127.0.0.1:{self.server.server_port}", f"http://localhost:{self.server.server_port}"):
                    self.response(403, {"error": "Cross-origin writes are not allowed."})
                    return
                if self.headers.get_content_type() != "application/json":
                    raise ValueError("Send application/json.")
                size = int(self.headers.get("Content-Length", "0"))
                if not 0 < size <= 15000:
                    raise ValueError("Invalid request size.")
                data = json.loads(self.rfile.read(size))
                if not isinstance(data, dict):
                    raise ValueError("Expected a JSON object.")
                route = self.route()
                if self.command == "POST" and route == "/api/tickets":
                    self.response(201, create_ticket(path, data))
                elif self.command == "PATCH" and (match := re.fullmatch(r"/api/tickets/(\d+)", route)):
                    self.response(200, update_ticket(path, int(match[1]), data))
                else:
                    self.response(404, {"error": "Not found."})
            except (ValueError, UnicodeError) as exc:
                self.response(400, {"error": str(exc)})
            except KeyError:
                self.response(404, {"error": "Ticket not found."})

        do_POST = write_request
        do_PATCH = write_request
    return Handler


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--db", default=str(ROOT / "helpdesk.db"), help="SQLite database path")
    p.add_argument("--port", type=int, default=8000)
    p.add_argument("--demo", action="store_true", help="Add sample tickets to an empty database")
    args = p.parse_args()
    init_db(args.db)
    if args.demo:
        demo_seed(args.db)
    server = ThreadingHTTPServer(("127.0.0.1", args.port), make_handler(args.db))
    print(f"Service desk: http://127.0.0.1:{server.server_port} (Ctrl+C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
