"""Owner of `loudness`: the measured level of each video file (`lufs`; None when it couldn't be measured, which is
remembered rather than tried again). Setting a file's `loudness_check` is the archive owner's; saving a level calls it,
in one transaction.
"""
from . import archive
from .connect import connection, now, transaction


def levels(file_keys=None):
    """{file_key: (lufs, estimated)} for those with a level (all, if no keys are given)."""
    sql = ("SELECT a.identifier, f.file_name, l.lufs, l.estimated FROM loudness l "
           "JOIN media_files f ON f.id = l.media_file_id JOIN archive_items a ON a.id = f.item_id")
    out = {(i, f): (lufs, bool(est)) for i, f, lufs, est in connection().execute(sql)}
    if file_keys is None:
        return out
    wanted = set(file_keys)
    return {k: v for k, v in out.items() if k in wanted}


def save_level(file_key, lufs, estimated, method_version, seconds=None, short=None, short_mark="short:"):
    """Keep a file's level (`estimated`: taken from another file of the same upload) and mark it measured, in one
    transaction. With its measured length (`seconds`), the file's mark follows the length: `short` (the reason, from
    the library's rule) marks it broken unless a viewer's mark is there already; a length that isn't short clears a
    mark of `short_mark`'s own, never a viewer's. A level measured without a length (a viewer's report measured
    again) keeps the length and the mark as they were."""
    with transaction() as conn:
        fid = archive.file_id(file_key, conn)
        if fid is None:
            raise archive.UnknownFile(file_key)
        measured = seconds is not None
        if not measured:
            row = conn.execute("SELECT file_seconds FROM loudness WHERE media_file_id = ?", (fid,)).fetchone()
            seconds = row[0] if row else None
        conn.execute("INSERT OR REPLACE INTO loudness (media_file_id, lufs, estimated, measured_at, method_version, "
                     "file_seconds) VALUES (?, ?, ?, ?, ?, ?)",
                     (fid, lufs, int(bool(estimated)), now(), method_version, seconds))
        archive.set_loudness_check(file_key, True)
        broken = conn.execute("SELECT broken FROM media_files WHERE id = ?", (fid,)).fetchone()[0]
        if measured and short and broken is None:
            archive.mark_broken(file_key, short)
        elif measured and not short and broken and broken.startswith(short_mark):
            archive.mark_broken(file_key, None)


def unreadable_on_live_copies():
    """[(identifier, file_name)] of the files measured with neither a level nor a length (ffmpeg couldn't open them:
    archive.org out of reach, a timeout, a file gone) that a live copy plays (not marked wrong, not displaced), in key
    order. `loudness` never tries them again on its own; `loudness --files` takes them by list."""
    rows = connection().execute(
        "SELECT a.identifier, f.file_name FROM loudness l "
        "JOIN media_files f ON f.id = l.media_file_id JOIN archive_items a ON a.id = f.item_id "
        "WHERE l.lufs IS NULL AND l.file_seconds IS NULL AND l.estimated = 0 AND EXISTS ("
        "SELECT 1 FROM copies c WHERE c.media_file_id = f.id AND c.replaced_by IS NULL AND c.wrong_reason IS NULL) "
        "ORDER BY a.identifier, f.file_name")
    return [(i, f) for i, f in rows]


def levels_by_path(with_estimates=False, conn=None):
    """{"identifier/file": LUFS} (or (LUFS, estimated) `with_estimates`), as the schedule and the shop
    read them."""
    conn = conn or connection()
    rows = conn.execute("SELECT a.identifier || '/' || f.file_name, l.lufs, l.estimated FROM loudness l "
                        "JOIN media_files f ON f.id = l.media_file_id JOIN archive_items a ON a.id = f.item_id")
    return {k: (v, bool(e)) for k, v, e in rows} if with_estimates else {k: v for k, v, _ in rows}
