"""Rewind TV's catalogue of British television on the Internet Archive, and the schedules built from it.

    python -I tools/catalogue.py crawl           find new uploads, sort every known item, check links
    python -I tools/catalogue.py crawl --full    search the whole archive again, not just recent uploads
    python -I tools/catalogue.py crawl --quick   no searching or link checks: re-sort what's already known
                                                 (use after editing the filters or catalogue/overrides.json)
    python -I tools/catalogue.py schedule        catalogue -> web/public/schedule-N.json for each channel, and each
                                                 profile's in web/public/<profile>/ (--profile for just one)
    python -I tools/catalogue.py profile alex --import alex
                                                 read a profile's lists of programmes (alex/childrens.md…) into
                                                 catalogue/profiles/alex.json
    python -I tools/catalogue.py profile alex --report 5
                                                 what was found for channel 5's programmes, as Markdown
    python -I tools/catalogue.py programmes      rebuild the list of popular programmes from Wikipedia
    python -I tools/catalogue.py loudness        measure each video's loudness, for levelling the volume
    python -I tools/catalogue.py reports         pull viewers' "Report Issue" reports from the site, act on them
                                                 and write reports/reports.html (then run `schedule`)
    python -I tools/catalogue.py migrate         import the JSON files used before the database (once)

The crawl keeps every item it has seen in an SQLite database (see db), accepted or not, with the reason
for each rejection. Accepted tapes carry their programme listing (exact from timestamps, or estimated from
a running order), summaries from TVmaze/Wikipedia, and whether the video still loads.

Films (1960-2005, from the archive's feature_films collection) are catalogued too, with genres from
their subject tags and Wikipedia, and the channels whose genres they suit (CHANNEL_GENRES). The
schedule slots in one roughly every 16 hours.

Modules, in the order the data flows:
    config      paths, where the database is, the user agent, load_json
    db          the SQLite database: catalogue, crawl state, loudness, and the caches
    text        small text helpers shared by everything (norm, years_in, find_date, programme_name…)
    channels    which channel a tape is from, and the channel numbers viewers see
    archive     archive.org: search, item metadata, link checks
    listings    a tape's programme listing, from timestamps or a running order
    summaries   programme summaries from TVmaze and Wikipedia
    programmes  the popular programmes list from Wikipedia, and matching uploads to it
    profiles    schedules other than Classic: themed channels of hand-picked programmes
    films       feature films: names, cheap checks, genres
    adverts     the advert catalogue: what each is for, who it aired to, which channels may show it
    classify    sorting one archive item into tapes, episodes, a film or a rejection
    crawl       the whole crawl: search, classify, summarise, check links, save the catalogue
    loudness    measuring each video's loudness with ffmpeg
    schedule    laying each channel's loop out
    reports     viewers' reports from the site: pulling them, checking and acting on them, the summary
    migrate     one-off import of the JSON files used before the database
    cli         the command line
"""
