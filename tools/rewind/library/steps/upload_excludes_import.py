"""Moving catalogue/corrections/uploads.json's excludes into `upload_excludes` (upload-excludes spec, design 3): the
evidence half of migration 22, supplied to the store as a hook by services/migrate_schema (the store can't import the
library). This is the one place left that reads uploads.json.

- Each entry's `exclude` goes in as source `file`, its `_why` (if any) as the note.
- An identifier already in the table is left as it is, so a second run changes nothing.
- An entry's other keys (field fixes, nudity, channels…) aren't moved (requirements R5): the plan lists each, with why.
- A file that fails its checks stops the move, as a wrong uploads.json stopped every search.

Nothing here reaches the network. It writes through the owner (`store.upload_excludes.put`).
"""
from ...config import ROOT
from ...store import upload_excludes as store
from ..corrections import check_entries, read_entries

UPLOADS_JSON = ROOT / "catalogue" / "corrections" / "uploads.json"


def _is_str(v):
    return isinstance(v, str) and bool(v.strip())


def _str_list(v):
    return isinstance(v, list) and all(_is_str(x) for x in v)


# What each key of an uploads.json entry may be (the file's own checks, as its loader made them).
ENTRY_KEYS = {
    "exclude": (_is_str, "a reason, as text"),
    "include": (lambda v: isinstance(v, bool), "true or false"),
    "title": (_is_str, "text"), "channel": (_is_str, "text"), "description": (_is_str, "text"),
    "date": (_is_str, "text"), "region": (_is_str, "text"), "timing": (_is_str, "text"),
    "channels": (_str_list, "a list of channel names"),
    "nudity": (lambda v: v in ("light", "heavy"), '"light" or "heavy"'),
    "nsfw": (lambda v: isinstance(v, bool), "true or false"),
    "broken": (lambda v: isinstance(v, dict), "an object of file name: reason"),
    "chapters": (lambda v: isinstance(v, (list, dict)), "a list of chapters, or an object of chapter number: fields"),
}

# Why a key that isn't moved needn't be (requirements R5).
NOT_MOVED = {
    "nudity": "a file's nudity is stored on the file",
    "nsfw": "viewers' NSFW marks are stored on the file",
    "broken": "viewers' broken marks are stored on the file",
    "channels": "read by nothing since the version 1 profiles went",
}
FIELD_FIX = "field fixes retire with the file: fix the title, or Replace the copy"


def load_entries(path=None):
    """uploads.json's entries, checked, as {identifier: entry}. {} when the file has gone. Raises BadCorrections."""
    path = path or UPLOADS_JSON
    return check_entries(path, read_entries(path), ENTRY_KEYS)


def decide(conn, entries=None):
    """What the move would do: {"moves": [(identifier, reason, note)], "held": [identifier already in the table],
    "not_moved": [(identifier, key, why)]}."""
    entries = load_entries() if entries is None else entries
    made = conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'upload_excludes'").fetchone()
    held = store.reasons(conn) if made else {}   # (the plan is shown before migration 21 has made the table)
    d = {"moves": [], "held": [], "not_moved": []}
    for identifier, entry in entries.items():
        for key in sorted(k for k in entry if k != "exclude" and not k.startswith("_")):
            d["not_moved"].append((identifier, key, NOT_MOVED.get(key, FIELD_FIX)))
        if not entry.get("exclude"):
            continue
        if identifier in held:
            d["held"].append(identifier)
        else:
            d["moves"].append((identifier, entry["exclude"].strip(), (entry.get("_why") or "").strip() or None))
    return d


def _report(d):
    lines = [f"{len(d['moves'])} excludes to move into upload_excludes (source: file)."]
    lines += [f"  {i}: {why}" for i, why, _ in d["moves"][:5]]
    if len(d["moves"]) > 5:
        lines.append(f"  ... and {len(d['moves']) - 5} more")
    if d["held"]:
        lines.append(f"{len(d['held'])} already in the table, left as they are.")
    if d["not_moved"]:
        lines.append(f"Not moved ({len(d['not_moved'])}):")
        lines += [f"  {i}: {key}: {why}" for i, key, why in d["not_moved"]]
    lines.append("No title, copy or item changes: searches turn away the same uploads as before.")
    lines.append("Afterwards, delete catalogue/corrections/uploads.json: nothing reads it once this has run.")
    return "\n".join(lines)


def plan_move(conn):
    """Migration 22's plan, without writing: the count, a sample, and what isn't moved."""
    if not UPLOADS_JSON.exists():
        return "No uploads.json: nothing to move (the migration records itself and stops)."
    return _report(decide(conn))


def apply_move(conn):
    """Migration 22: write every exclude not yet held. Returns how many were written."""
    if not UPLOADS_JSON.exists():
        return 0
    d = decide(conn)
    for identifier, reason, note in d["moves"]:
        store.put(conn, identifier, reason, "file", note)
    return len(d["moves"])
