# Rewind TV

Five channels of British television from the 1990s and early 2000s, on air around the clock, playing straight
from the [Internet Archive](https://archive.org). Everyone watching a channel sees the same moment: each channel's
schedule loops from a fixed start date, so "now" is worked out from the clock, with no server.

## Layout

```
tools/        Python: builds the catalogue from archive.org and Wikipedia, and writes the schedules
  catalogue.py  the command-line entry point
  rewind/       the package it runs
  tests/        pytest tests
catalogue/    the catalogue the tools build (catalogue.json), hand corrections (overrides.json),
              and the popular-programme list from Wikipedia (programmes.json)
web/          the site: Vite + TypeScript
  index.html, guide.html, about.html   the TV, the full guide, and the about page
  src/lib/      shared, tested code: schedule lookup, formatting, programme blocks
  src/tv/       the player, screen effects, volume, panels, teletext
  src/guide/, src/about/
  src/styles/   base.css shared by every page, one file per page
  public/       schedule-1.json … schedule-5.json and stats.json, written by the tools (not committed)
```

## Building the schedules

Needs Python 3.10+ and, for volume levelling, ffmpeg.

```bash
python -I tools/catalogue.py crawl            # find new uploads, sort everything, check links
python -I tools/catalogue.py crawl --quick    # re-sort what's known (after editing filters or overrides)
python -I tools/catalogue.py programmes       # rebuild the popular-programme list from Wikipedia
python -I tools/catalogue.py loudness         # measure new videos' loudness
python -I tools/catalogue.py schedule         # write web/public/schedule-N.json and stats.json
```

Crawling and measuring are slow and polite to the free services they use; everything they fetch is cached in
`tools/.cache/`, so later runs only do what's new.

## Running the site

Needs Node 20+.

```bash
cd web
npm install
npm run dev        # http://localhost:8765
npm run build      # typecheck, then build into web/dist
```

## Checks

```bash
cd web && npm run typecheck && npm run lint && npm test
python -m pytest
python -m ruff check tools
```
