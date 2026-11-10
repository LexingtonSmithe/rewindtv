"""The owner's upload excludes, set and lifted from the back office (upload-excludes spec, design 4). No command: the
back office calls it per save, as it does `link_request` and `title_values`.

- `copies_of(identifier)`: the upload's live copies, for the prompt to list before anything is marked.
- `exclude(identifier, reason, note)`: one transaction. The exclude is written, and every live copy of the upload is
  marked wrong with its spot revived, so the pick re-chooses the best copy left (the same store calls
  `viewer_reports.mark_copy_wrong` makes; services don't import each other, principle 7).
- `lift(identifier)`: the exclude goes, so later searches may find the upload again. No copy changes: one marked wrong
  stays wrong (R4.3).

The upload is named by identifier and may never have been fetched: an exclude needs nothing stored.
"""
from ..store import copies, upload_excludes
from ..store.connect import transaction

WRONG = "hand: excluded upload: {}"


def copies_of(identifier):
    """The upload's live copies: [{id, title_key, title_name, kind, season, episode, episode_title, file_name}]."""
    return [{k: v for k, v in c.items() if k not in ("episode_id", "title_id")}
            for c in copies.live_copies_of_item(identifier)]


def exclude(identifier, reason, note=None):
    """Exclude an upload, and mark its live copies wrong with their spots revived, all or nothing. Raises ValueError
    for a blank identifier or reason. Returns {"marked": [copy ids], "revived": [copy ids]}."""
    marked, revived = [], []
    with transaction() as conn:
        upload_excludes.put(conn, identifier, reason, "hand", note)
        identifier = identifier.strip()
        own = copies.copy_ids_of_item(conn, identifier)   # (never revived: they're this upload's)
        for c in copies.live_copies_of_item(identifier, conn):
            copies._set_wrong(conn, c["id"], WRONG.format(reason.strip()))
            marked.append(c["id"])
            spot = {"episode_id": c["episode_id"]} if c["episode_id"] is not None else {"title_id": c["title_id"]}
            revived += copies.revive_spot(conn, **spot, exclude_ids=own)
    return {"marked": marked, "revived": sorted(set(revived))}


def lift(identifier):
    """Take the exclude away. Whether there was one."""
    with transaction() as conn:
        return upload_excludes.lift(conn, identifier)
