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


def save_level(file_key, lufs, estimated, method_version):
    """Keep a file's level (`estimated`: taken from another file of the same upload) and mark it measured."""
    with transaction() as conn:
        fid = archive.file_id(file_key, conn)
        if fid is None:
            raise archive.UnknownFile(file_key)
        conn.execute("INSERT OR REPLACE INTO loudness (media_file_id, lufs, estimated, measured_at, method_version) "
                     "VALUES (?, ?, ?, ?, ?)", (fid, lufs, int(bool(estimated)), now(), method_version))
        archive.set_loudness_check(file_key, True)
