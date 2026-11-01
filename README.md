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
catalogue/    hand corrections (overrides.json) and the popular-programme list from Wikipedia (programmes.json)
web/          the site: Vite + TypeScript
  index.html, guide.html, catalogue.html, about.html   the TV, the full guide, the catalogue, the about page
  src/lib/      shared, tested code: schedule lookup, formatting, programme blocks
  src/tv/       the player, screen effects, volume, panels, teletext
  src/guide/, src/about/
  src/styles/   base.css shared by every page, one file per page
  public/       schedule-1.json … schedule-5.json, stats.json and listings.json, written by the tools (not committed)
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

Crawling and measuring are slow and polite to the free services they use; everything they fetch is cached, so
later runs only do what's new. A crawl and a loudness run can go at the same time.

### The data

The catalogue, crawl state, loudness measurements and the caches of what archive.org, Wikipedia and TVmaze said
are kept in one SQLite file, outside the project because it changes constantly and can be rebuilt:
`%LOCALAPPDATA%\rewind-tv\rewind.db` on Windows, `~/.local/share/rewind-tv/rewind.db` elsewhere. Set
`REWIND_DATABASE` to put it somewhere else. Every command prints where it is. Before the database, all this was
in `catalogue/catalogue.json` and `tools/.cache/`; `python -I tools/catalogue.py migrate` imports those, if an old
copy turns up.

It can be queried with any SQLite tool. Each catalogue entry is a JSON document in `items.data`, with its
kind, status and channel as columns:

```sql
-- what was turned away, and why
SELECT json_extract(data, '$.reason') AS reason, count(*) FROM items WHERE status = 'rejected' GROUP BY 1 ORDER BY 2 DESC;
-- episodes per programme on Channel 4
SELECT json_extract(data, '$.programme') AS programme, count(*) FROM items
 WHERE kind = 'episode' AND status = 'ok' AND channel = 'Channel 4' GROUP BY 1 ORDER BY 2 DESC;
```

## Running the site

Needs Node 20+.

```bash
cd web
npm install
npm run dev        # http://localhost:8765
npm run build      # typecheck, then build into web/dist
```

## Going live

The site is hosted on [Cloudflare Pages](https://pages.cloudflare.com) at rewindtv.pages.dev. The schedules are
built here from the database (which never leaves this machine) and uploaded with the built site; Cloudflare
doesn't build anything.

Once, to set up:

```bash
cd web
npx wrangler login                                                    # opens a browser to sign in
npx wrangler pages project create rewindtv --production-branch main
```

Each release:

```bash
python -I tools/catalogue.py schedule    # rebuild the schedules from the latest catalogue and loudness
cd web && npm run deploy                 # typecheck, build, upload
```

`web/public/_headers` sets caching: browsers check the schedules every few minutes and keep the built assets.

## Checks

```bash
cd web && npm run typecheck && npm run lint && npm test
python -m pytest
python -m ruff check tools
```
