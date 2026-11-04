"""Owner of `viewer_reports`: viewers' reports pulled from the site's D1 database, by its row number `n`, and what was
done about each (`handled` empty until it's dealt with). A report is resolved to the file it is about (`media_file_id`)
where its `id` and `file` name one the store has. Only this module writes the table.
"""
import json

from . import archive
from .connect import connection, now, transaction


def last_report():
    """The highest report number pulled so far (0 if none): the next pull asks for those after it."""
    return connection().execute("SELECT COALESCE(MAX(n), 0) FROM viewer_reports").fetchone()[0]


def save_reports(rows):
    """Keep reports as pulled; one already kept is left as it is (with what was done about it)."""
    with transaction() as conn:
        for r in rows:
            fid = archive.file_id((r["id"], r["file"]), conn) if r.get("id") and r.get("file") else None
            conn.execute("INSERT OR IGNORE INTO viewer_reports (n, data, media_file_id) VALUES (?, ?, ?)",
                         (int(r["n"]), json.dumps(r, ensure_ascii=False), fid))


def pending_reports():
    """The reports not yet dealt with, oldest first, as pulled."""
    return [json.loads(d) for (d,) in connection().execute(
        "SELECT data FROM viewer_reports WHERE handled IS NULL ORDER BY n")]


def handle_report(n, outcome):
    """Record what was done about report `n`."""
    with transaction() as conn:
        conn.execute("UPDATE viewer_reports SET outcome = ?, handled = ? WHERE n = ?", (outcome, now(), n))


def all_reports():
    """Every report kept, each with what was done about it (`outcome`, None while pending)."""
    return [{**json.loads(d), "outcome": outcome}
            for d, outcome in connection().execute("SELECT data, outcome FROM viewer_reports ORDER BY n")]
