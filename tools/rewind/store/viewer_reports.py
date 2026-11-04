"""Owner of `reports`: viewers' reports pulled from the site's D1 database, by its row number `n`, and what was done
about each (`handled` empty until it's dealt with). Only this module writes the table."""
import json

from ..db import connection


def last_report():
    """The highest report number pulled so far (0 if none): the next pull asks for those after it."""
    return connection().execute("SELECT COALESCE(MAX(n), 0) FROM reports").fetchone()[0]


def save_reports(rows):
    """Keep reports as pulled; one already kept is left as it is (with what was done about it)."""
    connection().executemany("INSERT OR IGNORE INTO reports (n, data) VALUES (?, ?)",
                             [(int(r["n"]), json.dumps(r, ensure_ascii=False)) for r in rows])


def pending_reports():
    return [json.loads(d) for (d,) in connection().execute("SELECT data FROM reports WHERE handled IS NULL ORDER BY n")]


def handle_report(n, outcome):
    connection().execute("UPDATE reports SET outcome = ?, handled = CURRENT_TIMESTAMP WHERE n = ?", (outcome, n))


def all_reports():
    """Every report kept, each with what was done about it (`outcome`, None while pending)."""
    rows = connection().execute("SELECT data, outcome FROM reports ORDER BY n")
    return [{**json.loads(d), "outcome": outcome} for d, outcome in rows]
