"""The store: everything that writes the database (foundations R2). Each table has one owner here, and every insert,
update and delete goes through it; nothing outside this package writes to a table. Schema migrations are here too
(store.migrations, R1).

    items           items: every upload archive.org has given us, accepted or not
    loudness        loudness: each video file's measured level
    caches          archive_meta and web_cache
    viewer_reports  reports: viewers' reports pulled from the site
    titles          titles, seasons, episodes
    matches         matches: which title and episode each upload is
"""
from . import caches, items, loudness, matches, migrations, titles, viewer_reports  # noqa: F401
