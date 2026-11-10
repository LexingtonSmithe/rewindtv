"""Owner of `upload_excludes` (upload-excludes spec, design 1): the owner's "never use this upload", one row per
archive.org identifier, with why, when, its source (`hand` from the back office, `file` from migration 22's move of
catalogue/corrections/uploads.json) and a note.

Every copy search reads these before it fetches anything (`reasons`), and turns an excluded upload away. An exclude is
keyed by identifier, not by a stored item: an upload can be excluded before any search has found it.
"""
from .connect import connection, now

SOURCES = ("hand", "file")


def refusal(reason):
    """What a request naming an excluded upload is told (R4.5), wherever it's refused."""
    return f"excluded by you: {reason} (lift it on the Excluded page first)"


def reasons(conn=None):
    """{identifier: why} for every exclude."""
    return dict((conn or connection()).execute("SELECT identifier, reason FROM upload_excludes"))


def _row(r):
    identifier, reason, source, set_at, note = r
    return {"identifier": identifier, "reason": reason, "source": source, "set_at": set_at, "note": note}


def of(identifier, conn=None):
    """One exclude as {identifier, reason, source, set_at, note}, or None."""
    r = (conn or connection()).execute(
        "SELECT identifier, reason, source, set_at, note FROM upload_excludes WHERE identifier = ?",
        (identifier,)).fetchone()
    return _row(r) if r else None


def rows():
    """Every exclude, newest first."""
    return [_row(r) for r in connection().execute(
        "SELECT identifier, reason, source, set_at, note FROM upload_excludes ORDER BY set_at DESC, identifier")]


def put(conn, identifier, reason, source="hand", note=None, set_at=None):
    """Exclude an upload (or change why), on the caller's connection: a service marks its copies in the same
    transaction. The first `set_at` is kept. A blank identifier or reason is refused."""
    identifier, reason = (identifier or "").strip(), (reason or "").strip()
    if not identifier:
        raise ValueError("an exclude needs an archive.org identifier")
    if not reason:
        raise ValueError("an exclude needs a reason")
    if source not in SOURCES:
        raise ValueError(f"source must be one of {SOURCES}, not {source!r}")
    conn.execute(
        "INSERT INTO upload_excludes (identifier, reason, source, set_at, note) VALUES (?, ?, ?, ?, ?) "
        "ON CONFLICT (identifier) DO UPDATE SET reason = excluded.reason, source = excluded.source, "
        "note = excluded.note",
        (identifier, reason, source, set_at or now(), (note or "").strip() or None))


def lift(conn, identifier):
    """Take an exclude away: later searches may find the upload again. Whether there was one."""
    return conn.execute("DELETE FROM upload_excludes WHERE identifier = ?", (identifier,)).rowcount > 0
