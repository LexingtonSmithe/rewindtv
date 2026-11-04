"""The store: everything that reads and writes the database (foundations, contract.md). Each table has one owner
here, and every insert, update and delete goes through it; nothing outside this package touches a table.

    connect         opening the database (one connection per thread, foreign keys on, schema checked) and transactions
    schema          the schema (migration 1) and its seeded lookups (seed.json); `open_new` builds a new file
    migrations      the numbered migrations after it, and `migrate-schema`
    lock            the one-writer-at-a-time lock
    lookups         the closed sets, by name
    archive         archive.org items and their media files (link state, marks, loudness_check), adverts
    loudness        each file's measured level
    titles          titles, their show/film/segment extensions, episodes and labels
    copies          where each file is placed on the catalogue, and its checks
    availability    the views: what each title has to play
    caches          answers from TVmaze, TMDB and Wikipedia
    viewer_reports  viewers' reports pulled from the site
    import_legacy   building a new database from the pre-overhaul one (read-only on it)
    bridge          today's legacy read shapes, for the readers not yet on the owners (schedule, site, data-reports)
"""
