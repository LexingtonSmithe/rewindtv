"""A local catalogue of off-air ITV recordings on the Internet Archive, and the schedule built from it.

    python -I tools/catalogue.py crawl           find new uploads, sort every known item, check links
    python -I tools/catalogue.py crawl --full    search the whole archive again, not just recent uploads
    python -I tools/catalogue.py crawl --quick   no searching or link checks: re-sort what's already known
                                                 (use after editing the filters or catalogue/overrides.json)
    python -I tools/catalogue.py schedule        catalogue -> web/public/schedule-N.json for each channel
    python -I tools/catalogue.py programmes      rebuild the list of popular programmes from Wikipedia
    python -I tools/catalogue.py loudness        measure each video's loudness, for levelling the volume

The crawl keeps every item it has seen in catalogue/catalogue.json, accepted or not, with the reason for
each rejection. Accepted tapes carry their programme listing (exact from timestamps, or estimated from
a running order), summaries from TVmaze/Wikipedia, and whether the video still loads.

Films (1960-2005, from the archive's feature_films collection) are catalogued too, with genres from
their subject tags and Wikipedia, and the channels whose genres they suit (CHANNEL_GENRES). The
schedule slots in one roughly every 16 hours.

Modules, in the order the data flows:
    config      paths, the user agent, load_json
    text        small text helpers shared by everything (norm, years_in, find_date, programme_name…)
    channels    which channel a tape is from, and the channel numbers viewers see
    archive     archive.org: search, item metadata, link checks
    listings    a tape's programme listing, from timestamps or a running order
    summaries   programme summaries from TVmaze and Wikipedia
    programmes  the popular programmes list from Wikipedia, and matching uploads to it
    films       feature films: names, cheap checks, genres
    classify    sorting one archive item into tapes, episodes, a film or a rejection
    crawl       the whole crawl: search, classify, summarise, check links, write the catalogue
    loudness    measuring each video's loudness with ffmpeg
    schedule    laying each channel's loop out
    cli         the command line
"""
