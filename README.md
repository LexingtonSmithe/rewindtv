# Rewind TV

Five channels of British television from the 1990s and early 2000s, on air around the clock, playing straight
from the [Internet Archive](https://archive.org). Live at **https://rewindtv.pages.dev**.

Everyone watching a channel sees the same moment: each channel's schedule loops from a fixed start date
(1 January 2026, UTC), so "now" is worked out from the clock, with no server. The site is static; the schedules
are built on one machine from a local database and uploaded with it.

| Channel | Is really | On air | Breaks between programmes |
|---|---|---|---|
| 1 | BBC One | 24 hours | BBC continuity junctions |
| 2 | BBC Two | 24 hours | BBC continuity junctions |
| 3 | ITV | 24 hours | adverts of the era |
| 4 | Channel 4 | 24 hours | adverts of the era |
| 5 | CBBC | 06:00–18:00 UTC | BBC continuity junctions |

Viewers only ever see "Channel 1–5"; the real names are used internally to find and sort recordings.

## Layout

```
tools/          Python: builds the catalogue from archive.org and Wikipedia, and writes the schedules
  catalogue.py    the command-line entry point (a thin shim over the package)
  rewind/         the package: archive, programmes, classify, films, crawl, schedule, loudness, db, cli…
  tests/          pytest tests (no network)
catalogue/      in git: overrides.json (hand corrections) and programmes.json (the popular-programme list)
web/            the site: Vite + TypeScript, five pages
  index.html      the TV: the set, controls, P301 (what's on now) and P302 (the next three hours)
  guide.html      the full guide: every channel, a day per tab, today and the six days after
  catalogue.html  every show, film, news programme, tape and reel: search, filter, sort, next airing
  about.html      where the programmes come from (and a donate link), the numbers, how it works
  games.html      a "coming soon" placeholder: games are to link to ones hosted elsewhere
  src/lib/        shared, tested code: schedule loading and lookup, programme blocks, formatting, DOM helpers
  src/tv/         the player, screen effects (snow, test card, captions), volume, panels
  src/guide/, src/catalogue/, src/about/, src/games/
  src/styles/     base.css shared by every page, one file per page
  public/         favicon, Cloudflare _headers, and (not committed) schedule-1…5.json, stats.json, listings.json
```

## How it works

**Finding programmes.** The popular-programme list (`programmes.json`) comes from Wikipedia's 1960s–2000s
British television series, kept if their infobox says they were on in 1990–2005 (1984 for children's), ranked by
how much the articles are read today, 250 per channel; news bulletins are a short hand list. The crawl searches
archive.org for uploads named after each, and also finds off-air tapes (an evening's TV, adverts and all) and
feature films. Uploads are filtered hard: the title must start with the programme's name; clips, trailers, dubs,
other countries' versions, American game shows and public-access channels, modern rips and unrelated YouTube
re-uploads are turned away. `catalogue/overrides.json` handles what the rules can't.

**Which episodes.** A show that started in the era keeps its whole run; one that started earlier is shown from
its first series up to 2005; news is a random edition from 1990–2005.

**The schedule.** Each programme is a queue of its episodes, in order, that loops on its own (a finished run
starts again while longer ones carry on). Each gets airtime in proportion to its size, capped at 6% of a channel,
no more than 4 times a day or within 3 hours of itself. Programmes go out at times that suit them (morning,
lunch, afternoon, evening, night, from their Wikipedia summary); films roughly every 16 hours; a random news
bulletin every day or two in the early evening. A channel's loop is long enough for its biggest run to finish
(up to a year). Films with nudity or horror wait until 21:00 (23:00 for strong content); TV made for after the
watershed (from its summary, or a hand list in `schedule.py`) airs only at night. Ad breaks are picked from
adverts closest in year and ITV region.

**Volume.** Uploads were recorded at all sorts of levels, and archive.org doesn't let a web page process its
audio, so each video's loudness is measured here with ffmpeg and the player sets its volume to match.

**Profiles.** The header's profile menu switches between sets of schedules, remembered per browser. Classic is the
five channels above. Each other profile is a file in `catalogue/profiles/` (`alex.json`): five themed channels, each
a hand-written list of programmes, one per line (`Captain Planet | Captain Planet and the Planeteers` for other names
an upload might use, `(1987-1996)` at the end to limit the years). The crawl searches for every name. An upload that
Classic turns away gets a second look under looser rules: American shows and any copy are fine, but a year after 2005
in the title means a reboot and it stays out. A profile's channels are on all day with adverts of the era between
every programme, padded (up to 4 minutes) so the next starts on the quarter hour where it can. They have no news and
no watershed, and film-length uploads of a listed programme go out as films. Its schedules are written to
`web/public/<profile>/`. A new profile also needs adding to `PROFILES` in `web/src/lib/profile.ts`.

```bash
python -I tools/catalogue.py profile alex --import alex     # read alex/childrens.md… into catalogue/profiles/alex.json
python -I tools/catalogue.py profile alex --report 5        # what was found for channel 5, against TVmaze's episode
                                                            # counts: alex/childrens_report.md
```

**Stars.** A programme in either guide can be starred, and the TV changes to its channel as it starts. When stars
overlap, the one that started first is kept until it ends. The viewer can change away and isn't pulled back. Stars
are kept in `sessionStorage`, so they last while moving between pages, and a refresh clears them
(`web/src/lib/stars.ts`).

**Playback.** archive.org can take 20s to answer and 10s more to seek, so the player asks for the file from the
right point, aims ahead by how long seeks have been taking, and closes small gaps by holding the picture or
playing at 1.25×; it only seeks again when more than 30s out. A standby video element cues the next slot so cuts
are instant. A few uploads only play their first part though archive.org lists them in full; they get the test
card.

## Building the schedules

Needs Python 3.10+ and, for loudness, ffmpeg. For development: `python -m pip install -r requirements-dev.txt`.

```bash
python -I tools/catalogue.py crawl            # find new uploads, sort everything, check links
python -I tools/catalogue.py crawl --quick    # re-sort what's known (after editing filters or overrides)
python -I tools/catalogue.py crawl --full     # search the whole archive again, not just recent uploads
python -I tools/catalogue.py programmes       # rebuild the popular-programme list from Wikipedia (slow)
python -I tools/catalogue.py loudness         # measure loudness, soonest-airing first (hours; resumable)
python -I tools/catalogue.py schedule         # write web/public/schedule-N.json, stats.json, listings.json
```

Crawling and measuring are slow and polite to the free services they use; everything they fetch is cached, so
later runs only do what's new. A crawl and a loudness run can go at the same time, and both can be stopped and
rerun. They share your connection with your own viewing, so archive.org may be slower for you while they run.

### The data

The catalogue, crawl state, loudness measurements and the caches of what archive.org, Wikipedia and TVmaze said
are kept in one SQLite file, outside the project because it changes constantly and can be rebuilt:
`%LOCALAPPDATA%\rewind-tv\rewind.db` on Windows, `~/.local/share/rewind-tv/rewind.db` elsewhere. Set
`REWIND_DATABASE` to put it somewhere else. Every command prints where it is. It isn't in git: copy it somewhere
safe if you want a backup, as rebuilding it from scratch takes hours of crawling.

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
npm run dev        # http://localhost:8765 (uses the schedules in web/public)
npm run build      # typecheck, then build into web/dist
```

## Going live

The site is hosted on [Cloudflare Pages](https://pages.cloudflare.com) as the `rewindtv` project. The schedules
are built here from the database (which never leaves this machine) and uploaded with the built site; Cloudflare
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
cd web && npm run typecheck && npm run lint && npm test && npx prettier --check .
python -m pytest
python -m ruff check tools
```
