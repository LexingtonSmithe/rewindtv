"""Owner of `loudness`: each video file's measured level, by "id/file"; `estimated` when it was taken from another file
of the same upload. Only this module writes the table."""
from ..db import connection


def loudness(with_estimates=False):
    """"id/file" -> LUFS (None where it couldn't be measured); or -> (LUFS, estimated) with_estimates."""
    rows = connection().execute("SELECT key, lufs, estimated FROM loudness")
    return {k: (v, bool(e)) for k, v, e in rows} if with_estimates else {k: v for k, v, _ in rows}


def save_loudness(key, lufs, estimated=False):
    connection().execute("INSERT OR REPLACE INTO loudness (key, lufs, estimated) VALUES (?, ?, ?)",
                         (key, lufs, int(estimated)))
