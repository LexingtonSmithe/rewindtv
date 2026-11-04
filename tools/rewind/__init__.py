"""Rewind TV's catalogue of British television on the Internet Archive, and the schedules built from it.

    python -I tools/catalogue.py request LIST --source human|recheck
                                                 retrieve each named title, one at a time: resolve, find, screen,
                                                 classify (with hand corrections), place, link-check the new copies,
                                                 flag them for loudness, tag, score renown, save. recheck searches
                                                 known titles only.
    python -I tools/catalogue.py tag LIST        labels and renown of exactly these titles (--keys K..; --all only
                                                 for a confirmed correction); no reports, no site
    python -I tools/catalogue.py enrich LIST --field F
                                                 find one missing piece the panel shows for exactly these titles:
                                                 episode-summary | title-summary | wikipedia-link (--replace, only
                                                 with --confirmed, replaces a stored value). The list is normally
                                                 `data-reports enrichment-gaps --field F`'s.
    python -I tools/catalogue.py link-check [LIST]
                                                 check the due video links (never confirmed, or older than
                                                 RECHECK_DAYS); a 4xx drops one, three failures drop one
    python -I tools/catalogue.py loudness [LIST] measure files with loudness_check false (by hand; needs ffmpeg)
    python -I tools/catalogue.py viewer-reports  pull viewers' reports from the site, act on them (marks go on the
                                                 files in the database) and write reports/function_reports/reports.html
    python -I tools/catalogue.py site            the catalogue page's data (web/public/catalogue.json, titles/)
    python -I tools/catalogue.py data-reports NAME
                                                 matches | tags | missing | enrichment-gaps, from the database alone ->
                                                 reports/user_reports/NAME.md and NAME.txt (a re-feedable list)
                                                 (enrichment-gaps takes --field)
    python -I tools/catalogue.py schedule        tagged catalogue -> web/public/schedules/<id>/<id>_schedule_N.json,
                                                 a folder per profile (--profile for just one)
    python -I tools/catalogue.py import-legacy   build a new-schema database from today's (read-only on today's)
    python -I tools/catalogue.py migrate-schema  bring the database's schema up to date, after a backup
                                                 (--plan to see what data-changing ones would do; --yes to run them)
`crawl`, `match` and `programmes` are retired; what they gathered stays in the database.
The catalogue keeps every upload archive.org has given us (accepted or not, with the reason for each rejection) in
an SQLite database (see store). Accepted tapes carry their programme listing (exact from timestamps, or
estimated from a running order). The schedule slots films in roughly every 16 hours.
Inputs and outputs are kept apart. catalogue/ holds only hand-owned inputs, which tools read and never write: the
profiles, the popular-programme list, request lists, hand corrections (corrections/uploads.json for uploads,
corrections/titles.json for titles) and the content hand lists (lists/: soaps, news, favourites…). What the tools
write goes to web/public/ (the site), reports/function_reports/ (what a service wrote after it acted) and
reports/user_reports/ (what the owner asked for).

The layout (foundations R3): services import the library and the store, never each other; the library imports the
store; only cli imports services.
    config      paths, where the database is, the user agent, load_json
    store/      the database: connect, the schema and its migrations, the lock, one owner per table, the import
                from the pre-overhaul database; store/bridge.py rebuilds the legacy shapes for schedule, site and
                data-reports until they read the owners directly
    library/    no commands: what the services share
        sources/    archive.org (archive), TVmaze (tvmaze), TMDB (tmdb), Wikipedia (wikipedia), and how the
                    listings are asked and cached (fetch)
        steps/      resolve, find, screen, classify, place, link_check, tag, renown, loudness (measure), enrich
                    (find a title's episode summaries, summary and Wikipedia link)
        text, progress, timings, channels, listings, summaries, films, adverts, copies, tags, layout,
        programme_match (popular programmes and which uploads are their episodes), request_list, profiles,
        profile_v2, select, plan, the reports' writers, corrections and lists (the hand data's checking loaders)
    services/   one module per command: request, tag, enrich, link_check, loudness, viewer_reports, site,
                data_reports, schedule, import_legacy, migrate_schema; _run holds the write lock around a writer's run
    cli         the command line
"""
