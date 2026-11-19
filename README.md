# Rewind TV

Five channels of British television from the 1990s and early 2000s, on air around the clock, playing straight
from the [Internet Archive](https://archive.org). Live at **https://rewindtv.pages.dev**.

Everyone watching a channel sees the same moment: each channel's schedule loops from a fixed start date
(1 January 2026, UTC), so "now" is worked out from the clock, with no server. The site is static; the schedules
are built on one machine from a local database and uploaded with it. The one exception is viewers' "Report
Issue" reports, which a single Cloudflare Pages Function stores in a D1 database (see [Viewer reports](#viewer-reports)).

| Channel | Is really | On air | Breaks between programmes |
|---|---|---|---|
| 1 | BBC One | 24 hours | BBC continuity junctions |
| 2 | BBC Two | 24 hours | BBC continuity junctions |
| 3 | ITV | 24 hours | adverts of the era |
| 4 | Channel 4 | 24 hours | adverts of the era |
| 5 | CBBC | 24 hours | BBC continuity junctions |

Viewers only ever see "Channel 1–5"; the real names are used internally to find and sort recordings.

## Layout

```
tools/          Python: builds the catalogue from archive.org and Wikipedia, and writes the schedules
  catalogue.py    the command-line entry point (a thin shim over the package)
  rewind/         the package: store/ (the table owners), library/ (sources/, steps/ and shared helpers), services/
                  (one module per command), backoffice/ (the back office's server and API), cli; services import the
                  library and the store, never each other; only the front doors (cli, backoffice) import services
  tests/          pytest tests (no network), in store/, library/, services/ and backoffice/ after the package;
                  conftest.py, the shared fixtures, data/ (recorded answers) and the whole-package checks at the top
assets/originals/ the owner's source files (the VCR's WAVs, before trimming into web/src/assets/sounds/; popcorn.png)
catalogue/      in git, hand-owned inputs only (tools never write here): lists/ (favourites and the
                hand programmes), profiles/ (each profile's version 2 channels: preset_0_profile.json … preset_5_profile.json, preset_0
                being Classic), requests.txt and request_recurring.txt (the request command's acquisition lists)
reports/        (not committed) function_reports/ (what a service wrote after it acted: the request
                timings, unresolved and resolved-check names, the import report) and user_reports/ (matches.md,
                tags.md and missing.md)
web/            the site: Vite + TypeScript
  index.html      the TV: the set, controls, P301 (what's on now, and Report Issue) and P302 (the next three hours)
  guide.html      the full guide: every channel, a day per tab, today and the six days after
  catalogue.html  every show, film, event and segment wanted or found: type, tags, completeness, next airing
  title.html      one title: what it is, and its episodes a series (a soap's a year) at a time, ticked where found
  about.html, stats.html, customise.html   About (P196–199), Stats (P200), Customise (P400)
  games.html, quiz.html, first.html, hangman.html   Games (P500) and its three games (P501–503)
  video.html, vhs.html   Rewind Video: the shop and the VCR
  pc.html         Rewind PC (P600)
  partials/, build/   the header, head and footer written into every page, and the list of pages
  src/lib/        code shared by more than one page: schedules, programme blocks, formatting, DOM helpers,
                  storage, profiles, favourites, teletext page numbers, the tapes and rentals
  src/tv/         the player, screen effects (snow, test card, captions), volume, panels
  src/guide/, src/catalogue/, src/title/, src/about/, src/stats/, src/customise/, src/games/, src/video/,
  src/vhs/, src/pc/   one folder per page (or game), each page's own code and tests beside it
  src/styles/     base.css shared by every page, themes.css, one file per page
  public/         favicon, Cloudflare _headers, and (not committed) schedules/<id>/ (a folder per profile:
                  <id>_schedule_1…5.json, <id>_stats.json, <id>_listings.json), catalogue.json and titles/
  functions/      the one Pages Function: api/report.ts, POST /api/report, storing viewer reports in D1
  tests/          tests for the function (not in functions/, where Pages would take them for routes) and the build
  e2e/            Playwright end-to-end tests (npm run e2e), with their own small fixtures in e2e/fixtures/
  backoffice/     the back office's page (its own Vite build into backoffice-dist/, not committed, never deployed)
  wrangler.toml   the Pages project and its D1 binding; reports-schema.sql makes the D1 table
  .env            the public Turnstile site key for Report Issue
```

## How it works

**Finding programmes.** The popular-programme list came from Wikipedia's 1960s–2000s British television series,
kept if their infobox says they were on in 1990–2005 (1984 for children's), ranked by how much the articles are read
today, 250 per channel. It was built once, and now lives in the database
(`wikipedia_entries`, one row per show), where `tag` reads each show's channel, summary and page views from it. The crawl searches
archive.org for uploads named after each, and also finds off-air tapes (an evening's TV, adverts and all) and
feature films. Uploads are filtered hard: the title must start with the programme's name; clips, trailers, dubs,
other countries' versions, American game shows and public-access channels, modern rips and unrelated YouTube
re-uploads are turned away. What the rules can't catch, the owner excludes on the back office's Excluded page.

**Requesting programmes.** The `request` command acquires named titles from a flat list (`catalogue/requests.txt`,
one programme or film per line). For each it resolves the data (TVmaze for a show, TMDB for a film, tried together),
tags it, and searches archive.org for a copy — committing the title whether or not a copy is found, marked as
`requested` (as opposed to `discovered`, how the crawl brings titles in). It only commits a name that resolves to a
single confident match; ambiguous names (several series, or UK/US versions) go to `reports/function_reports/requests_unresolved.txt`
for you to disambiguate and feed back, and a name where it picked the stronger of a same-named show and film is noted
in `reports/function_reports/requests_resolved_check.txt`. `--source recheck` re-searches already-known titles for copies without
re-resolving. `catalogue/request_recurring.txt` holds whole channels and recurring competitions, which need their
own process rather than this one-name-one-lookup command.

**The back office.** A small website on this machine for adding titles by hand, started when needed with
`python -I tools/catalogue.py backoffice` (it builds its page, serves it on 127.0.0.1 at any free port and opens the
browser; Ctrl+C stops it). Its page starts from **finding the title**: one search over TVmaze and TMDB, titles already
held marked, and "No results for your title, would you like to add manually?" only when nothing comes back.
- **A listed show or film:** its labels are worked out and shown (any can be overridden; Save asks "are you sure?"
  first). "Add TV/Film information to the database and search for copies?" saves it as a request and searches
  archive.org for its copies in the background, as `request` does, showing how far it has got. When it finds
  nothing, it asks for a link to attach.
- **An event** (a match, a fight, a stand-up special, a concert), or anything added by hand: the archive.org link is
  part of the form; the page shows the item's videos, plays the chosen one and checks it plays and is in English.
  Name an event after the competition or promotion, and each night after who played or what it was called, as the
  listings do: **FA Cup Final** / "Arsenal vs Chelsea", **Formula One** / "Monaco Grand Prix", **WWF** / "SummerSlam
  2001" (WWF up to its rename on 6 May 2002, **WWE** after). The event is the title and the night its episode; the
  channel's cards and the guide show both, and a night given to an event already held joins it.
- **A title already held:** "Search for more copies?", or "Wrong title?" to replace it with the right one, and
  "Edit" to open it on the **Titles** page.

**The Titles page** lists every held title (searchable and sortable, like the site's catalogue page). Editing one
shows its labels beside what the rules work out, its Wikipedia link, and its episodes series by series, each with its
copies: **Delete** (marked wrong, reversible), **Replace** (another archive.org link, checked), and **Add a link** for an
episode with none. **Add a whole item** takes an archive.org item holding a whole series: each video is placed on its
episode as the copy search would, you check and adjust the list, and the chosen ones are checked and saved together.

Before saving, the page shows what the schedule still lacks and which channels of every profile would take the
title (and why the rest wouldn't). Every choice comes from the database, and every value is checked again by the
server. Requests made here are rows in the database (`owner_requests`), so the database is backed up with
`backup` (see [The data](#the-data)). `catalogue/requests.txt` and `request` still work for any request.

**Which episodes.** Each channel is chosen from the tagged catalogue by its version 2 settings (see Profiles).
Classic's channels take the shows, films and segments first shown on their network from 1990–2005 (CBBC children's
content from 1984), keeping later series of shows that began in the era (inclusive-pre). The counts are of
**playable copies only**: an episode is in a channel's queue when a copy of it has been found and plays.

**The schedule.** Each programme is a queue of its episodes, in order, that loops on its own (a finished run
starts again while longer ones carry on). Each gets airtime in proportion to its size, capped at 6% of a channel,
no more than 4 times a day or within 3 hours of itself. Programmes go out at times that suit them (morning,
lunch, afternoon, evening, night, from their Wikipedia summary); films roughly every 16 hours; a random news
bulletin every day or two in the early evening. A channel's loop is long enough for its biggest run to finish
(up to a year). Breaks come from one catalogue of adverts shared by every profile: uploads of adverts from 1990–2008, British and
American. Each is tagged with what it's for (toys, cars, insurance, food… or `general`) and whether it aired around
children's television. Classic keeps to British ones up to 2005, and a children's channel only takes adverts that
suit children. The guides show each break as a pink "Ads" bar. Films with nudity or horror wait until 21:00 (23:00 for strong content); TV made for after the
watershed (from its summary, or marked so in the back office) airs only at night. Ad breaks are picked from
adverts closest in year and ITV region.

**Volume.** Uploads were recorded at all sorts of levels, and archive.org doesn't let a web page process its
audio, so each video's loudness is measured here with ffmpeg and the player sets its volume to match.

**Profiles.** The header's profile menu switches between sets of schedules, remembered per browser. Every profile
is a **version 2** file in `catalogue/profiles/` (`preset_0_profile.json` … `preset_5_profile.json`, preset_0 being
Classic) — read by `tools/rewind/profile_v2.py` and built from the tagged catalogue by `tools/rewind/select.py`. A profile is five
channels, each a set of settings over the catalogue's tags (design 5.1): `first_shown_on`, `genres` and
`exclude_genres`, `year_from`/`year_to` with a `years_mode` (exclusive, inclusive, inclusive-pre, inclusive-post),
`countries`, `format`, `audience`, `animated`, `max_rating`, `min_completeness`, `min_renown`, `watershed`,
`nsfw`, `films` (yes/no/only), `breaks`, `junctions`, `segments`, `specials`, `hours`, and
`include`/`exclude` lists by name. The profile's `settings` block holds the shared layout knobs (`max_share`,
`films_per_day`, `min_film_gap`, `max_loop_days`, `news_every`, `repeat_gap`, `max_per_day`), which each channel
inherits and may override. `select.py` turns a channel's settings into the titles it takes (and which of their
episodes); `plan.py` gathers those into a **plan** (queues, film/news/segment pools, break pieces and the layout
knobs) and one layout in `schedule.py` lays any plan out. Each profile's schedules go in a folder of its own,
`web/public/schedules/<id>/` (`<id>_schedule_1…5.json`, `<id>_listings.json`, `<id>_stats.json`). A new profile is
a `catalogue/profiles/<id>_profile.json` file; the site's menu lists them in `web/src/lib/profile.ts`.

**The profiles.** They are numbered neutrally: `preset_0` is **Classic** (the five real channels), and
`preset_1`–`preset_5` are persona profiles (a channel set tailored to an imagined viewer). preset_0 (Classic) is a
version 2 preset like any other: each channel built from the tagged catalogue by its network and years rather than
a hand list — the first four take their network and exclude the Children's genre, and children's content routes to
channel 5 (CBBC) by that genre, so nothing is listed twice. It counts **playable copies only**. The old hard-coded
Classic scheduling path (`window()`/programmes) has been removed, along with **Alex** and the whole version 1
profile path: there is one route now, and every profile schedules through it.

**Stars.** A programme in either guide can be starred, and the TV changes to its channel as it starts. When stars
overlap, the one that started first is kept until it ends. The viewer can change away and isn't pulled back. Stars
are kept in `sessionStorage`, so they last while moving between pages, and a refresh clears them
(`web/src/lib/stars.ts`).

**Reports.** Under P301, "Report Issue" offers five reasons, each opening to what exactly: Broken (no video, no
sound, freezes, never loads, errors), Incorrect data (title, description, tags, rating), Quality (sound, image,
data), NSFW (nudity, swearing, gore, horror) and Site (player, controls, navigation, profiles). Each tab can
report a video once, and the button then says "Reported :)". Reports don't change anything
on the site by themselves: they're pulled and resolved by hand on the back office's Reports page (see
[Viewer reports](#viewer-reports)), and changes go out with the next schedule.

**Playback.** archive.org can take 20s to answer and 10s more to seek, so the player asks for the file from the
right point, aims ahead by how long seeks have been taking, and closes small gaps by holding the picture or
playing at 1.25×; it only seeks again when more than 30s out. A standby video element cues the next slot so cuts
are instant. A few uploads only play their first part though archive.org lists them in full; they get the test
card.

## Building the schedules

Needs Python 3.10+ (standard library only) and, for loudness and the reports tool's checks, ffmpeg and ffprobe.
`viewer-reports` also needs web/'s packages installed and wrangler logged in. For development:
`python -m pip install -r requirements-dev.txt`.

```bash
python -I tools/catalogue.py request catalogue/requests.txt --source human   # retrieve each named title, whole (see below)
python -I tools/catalogue.py request LIST --source recheck                   # search known titles for fresh copies
python -I tools/catalogue.py tag LIST                    # labels and renown of exactly these titles (or --keys K...)
python -I tools/catalogue.py enrich LIST --field F       # find episode-summary | title-summary | wikipedia-link for these titles
python -I tools/catalogue.py link-check [LIST]           # check due video links (a list's titles', or all that are due)
python -I tools/catalogue.py loudness [LIST]             # measure files not yet measured (hand-run; needs ffmpeg)
python -I tools/catalogue.py site                        # write the catalogue page's data (web/public/catalogue.json)
python -I tools/catalogue.py data-reports NAME           # matches | tags | missing | enrichment-gaps (--field) -> reports/user_reports/NAME.md and .txt
python -I tools/catalogue.py schedule                    # write web/public/schedules/<id>/ for every profile
python -I tools/catalogue.py viewer-reports              # pull viewer reports and keep them (resolve them on the back office's Reports page)
python -I tools/catalogue.py backoffice                  # the back office: add a title by name or by link (see How it works)
python -I tools/catalogue.py backup [--keep N]           # a checked copy of the whole database (REWIND_BACKUP_DIR)
python -I tools/catalogue.py vhs-schedule               # plan Rewind Video's weekly shelves, write web/public/vhs/
python -I tools/catalogue.py trailers --years 1985-2010  # find era trailers for films TMDB knows (hours; see Rewind Video)
python -I tools/catalogue.py trailers --recheck [--yes]  # judge held trailers again by today's rules; --yes applies the plan
```

`crawl`, `match` and `programmes` are retired: titles come in by `request`, one at a time, each finished (resolved,
placed, link-checked, tagged, scored) when it is saved. What they gathered before is still in the database.

Crawling and measuring are slow and polite to the free services they use; everything they fetch is cached, so
later runs only do what's new. A crawl and a loudness run can go at the same time, and both can be stopped and
rerun. They share your connection with your own viewing, so archive.org may be slower for you while they run.

### The data

The catalogue, crawl state, loudness measurements and the caches of what archive.org, Wikipedia and TVmaze said
are kept in one SQLite file, outside the project because it changes constantly and can be rebuilt:
`%LOCALAPPDATA%\rewind-tv\rewind.db` on Windows, `~/.local/share/rewind-tv/rewind.db` elsewhere. Set
`REWIND_DATABASE` to put it somewhere else. Every command prints where it is. It isn't in git, and it holds what
was asked for in the back office, so back it up: `python -I tools/catalogue.py backup` copies it (SQLite's online
backup, so other commands can carry on), checks the copy, and keeps the newest seven in `REWIND_BACKUP_DIR` (else a
"Rewind TV backups" folder in OneDrive). To restore one, stop everything that uses the database, delete any
`rewind.db-wal` and `rewind.db-shm`, and copy the backup over `rewind.db` (or point `REWIND_DATABASE` at it). `migrate-schema` also backs the database up beside it
before changing anything, keeping the newest three.

It can be queried with any SQLite tool. Each catalogue entry is a JSON document in `items.data`, with its
kind, status and channel as columns:

```sql
-- what was turned away, and why
SELECT json_extract(data, '$.reason') AS reason, count(*) FROM items WHERE status = 'rejected' GROUP BY 1 ORDER BY 2 DESC;
-- episodes per programme on Channel 4
SELECT json_extract(data, '$.programme') AS programme, count(*) FROM items
 WHERE kind = 'episode' AND status = 'ok' AND channel = 'Channel 4' GROUP BY 1 ORDER BY 2 DESC;
```

### The catalogue: titles, copies and tags

The catalogue is its own data, not a list of uploads. Every programme that's **wanted** (Classic's list, with the
news, soap and hand lists, and every profile's lists) is a **title**, whether or not anything has been found; films
and off-air tapes are titles too. Each upload found on archive.org is a **copy** of a title, and of one of its
episodes where that can be worked out. So the catalogue knows what's missing as well as what's there, and a
title's tags and corrections stay put when its uploads come and go. The schedules are built from it: every
channel, Classic's included, is chosen from these tagged titles and their playable copies (see Profiles).

`match` looks each title up on [TVmaze](https://www.tvmaze.com) (seasons, episodes, air dates, specials) and
[TMDB](https://www.themoviedb.org) (ratings, genres, keywords, votes), and works out which episode each upload is:
by its episode numbers, its air date, the episode's own title, or its place in the run. TMDB needs a free API key in
the `TMDB_API_KEY` environment variable; without one those lookups are skipped. Answers are cached in the database,
so each title is only asked about once. `match` then runs `tag`.

`tag` works out, for every title:

- **Genres**, from one two-level table in `tools/rewind/tags.py` (`GENRES`): 17 genres, most with sub-genres
  (Comedy › Sitcom, Lifestyle › Antiques, Sport › Football…). A title keeps the most specific that fit; a channel
  choosing Sport takes all of them, choosing Boxing takes only boxing. To add a genre or sub-genre, add one line to
  `GENRES` with the words that suggest it. Quizzes and panel shows also get a **subject**, what they're about (A
  Question of Sport is a Quiz about Sport, and isn't a Sport show); a channel can ask for `"Quiz: Sport"`.
- **Labels**: countries, first shown on (one of a short list: BBC One, BBC Two, ITV, Channel 4, Channel 5, CBBC,
  Sky One, Nickelodeon, Cartoon Network, Disney Channel, Fox Kids, US Networks, Other), format, animated or not,
  audience, times of day, language, and Christmas or Halloween episodes.
- **A rating**, British only (U, PG, 12, 15, 18): set by hand, else TMDB's British one, else its American one
  converted, else worked out from the genres and summary. Then as it would be rated today: old horror rated 18 is
  15, and nudity outside horror is 18. A worked-out rating is shown with an asterisk, `18*`, and the note "Any data
  with this symbol is not guaranteed to reflect actual value, viewer discretion is advised."
- **Completeness** (episodes with a copy that plays, of those listed) and **renown** (TMDB's votes and Wikipedia's
  pageviews).

It writes three reports to check: `reports/user_reports/matches.md`, `reports/user_reports/tags.md` (genre counts, a "To check" list, every
show and film) and `reports/user_reports/missing.md` (what's wanted and not found, and each show's missing episodes). It also
writes the catalogue page's data, `web/public/catalogue.json` and `web/public/titles/`, which go out with the next
deploy.

Corrections are made on the back office's **Titles** page (`titles.html`, linked from its header and from
each held title). Each label shows what the rules work out beside your value, if you've set one: change it, clear it
(the worked-out value comes back) or add a note saying why. A series can be rated as a whole, and an episode made a
special or a regular. Save lists each change and asks first; the title is tagged again as it's saved. Your values are
rows in the database (`title_values`), backed up with it, and every one is checked against its list.

Which listing a name means (when TVmaze or TMDB has the wrong show first) is a **name pin** (`name_pins`), read when
the name is requested. `catalogue/corrections/titles.json` is retired: migration 18 moves its values and pins into
the database.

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
python -I tools/catalogue.py publish     # site, schedule and vhs-schedule, then typecheck, build, upload
```

`publish` stops at the first step that fails, before anything is uploaded; `--no-deploy` rebuilds without
uploading. It names any files `loudness` hasn't measured yet (they play at the default volume) but doesn't run it.
A change to the site's code alone needs only `cd web && npm run deploy`.

Everything in `web/public/` that's generated (schedules, listings, catalogue and title pages) is built here and
uploaded as it is, so a deploy publishes whatever the last `schedule` and `tag` wrote.

`web/public/_headers` sets caching: browsers check the schedules every few minutes and keep the built assets.

## Rewind Video

A video shop beside the TV (`video.html`), separate from the profiles. Every Friday at 00:00 UK time the shelf
changes: 15 films, three each of U, PG, 12, 15 and 18, the same for everyone. Each rating's films are a shuffled
queue worked through three a week, so every film comes round once a cycle. A viewer rents one tape and plays it on the
VCR (`vhs.html`) at their own pace: "You Wouldn't Steal a Car", then the warning card, then pre-roll chosen at rent
time (trailers of the film's era rated no higher than it, else a Looney Tunes cartoon, and adverts before a U or PG),
then the film. The rental is kept in the browser (`localStorage`); there's one tape out at a time.

```bash
python -I tools/catalogue.py trailers --years 1985-2010  # occasionally: new trailers (hours, in the background)
python -I tools/catalogue.py loudness                    # measure the new trailers
python -I tools/catalogue.py vhs-schedule                # plan the weeks into vhs_shelves, write web/public/vhs/
cd web && npm run deploy
```

`vhs-schedule` never changes a week that has begun, and plans later weeks again on each run: new films join the end
of their queue, and a film with no playable copy leaves (one on a week already begun shows "Out of stock"). It plans to
the end of the longest rating's current cycle and at least eight weeks ahead, so a site left undeployed still has
shelves. Its report is
`reports/function_reports/vhs_schedule.txt`; the trailer search's is `trailers.txt`.

## Viewer reports

"Report Issue" on the TV page posts to `/api/report` (`web/functions/api/report.ts`), which Pages deploys with the
site. It stores id, file, profile, channel, report, video_timestamp and report_timestamp in the D1 database
`rewind-reports`. Against bots and mass reporting, each report needs:

- a Cloudflare Turnstile token, which is invisible to most people
- to come from the site's own pages, as small JSON with only the expected fields
- to be within the sender's allowance: one report per video, 6 an hour, 20 a day
- to be within the site's allowance of 1000 a day

Senders are told apart by a salted hash of their IP and the day. No address is stored.

Once, to set up (in `web/`):

```bash
npx wrangler d1 create rewind-reports                                 # put its database_id in wrangler.toml
npx wrangler d1 execute rewind-reports --remote --file reports-schema.sql
# Create a Turnstile widget for rewindtv.pages.dev in the Cloudflare dashboard; its site key goes in web/.env
npx wrangler pages secret put TURNSTILE_SECRET --project-name rewindtv    # the widget's secret key
npx wrangler pages secret put REPORT_SALT --project-name rewindtv         # optional: any long random string
```

Nothing changes because of a report on its own (owner, 12 Nov 2026: the automatic actions after ten viewers are
gone). `python -I tools/catalogue.py viewer-reports`, or **Get new reports** on the back office's **Reports** page,
pulls the new ones with wrangler and keeps them, open. The Reports page lists every upload reported, open ones first,
by reason (Broken, Incorrect data, Quality, NSFW, Site), each report with its channel, a link to the moment in the
video, and when; filters Open, Resolved or All, and a search. For each upload you can first:

- **Check the file**: does archive.org serve it, and is it at least 90% of its listed length? (Nothing is written.)
- **Measure the sound**: the loudest of samples around the moments reported. (Nothing is written until you set it.)

Then resolve one upload's open reports of one reason, asked first (Y/N), the change and the reports' outcome in one
transaction:

| Resolution | What it does |
|---|---|
| Remove the file | Marked broken in the database: every copy of it stops playing |
| Mark NSFW | Never on a children's channel (`nsfw: false`, e.g. CBBC), night only elsewhere, never in a break |
| Set the level | Keeps the level just measured, so the player turns it down |
| Mark the copy wrong | One copy of the file (you choose which, if it plays for several titles) is wrong for its title; its spot's displaced copies are revived |
| Dismiss | Nothing changes; the reports are closed with your note |

Run `schedule` then deploy for a change to go out.

## Reports

Everything here is written under `reports/`, which isn't in git. The `user_reports/` folder holds what you ask for, and
the tools never read it back. The `function_reports/` folder holds what a command wrote about what it just did. Files
marked *re-feedable* are request lists: edit them, then pass them to a command again.

### `reports/user_reports/`: written by `data-reports NAME`, each as `NAME.md` and `NAME.txt`

| Report | What it's for |
|---|---|
| `matches` | How each title was matched to TVmaze and TMDB, and where its copies were placed |
| `tags` | Each title's labels, and the ones the rules are least sure of |
| `missing` | Shows with nothing found, and the episodes missing from those with some |
| `low-confidence` | Copies whose checks are weak or disagree, and episodes held by only one copy |
| `language` | Files whose text points to a different language than archive.org's field says |
| `enrichment-gaps` | Titles shown on the site with no summary or Wikipedia link (`--field` lists them, re-feedable) |

### `reports/function_reports/`: written as a command runs

| Report | What it's for | Written by |
|---|---|---|
| `requests_unresolved.txt` | Names that matched several titles or none, with the candidates (re-feedable) | `request`, rewritten each run |
| `requests_resolved_check.txt` | Picks worth a second look: a same-name show or film passed over, a franchise auto-pick, uploads that look like a sibling (re-feedable) | `request` |
| `requests_retired.txt` | Earlier titles retired because their line now resolves to another, with the line to restore each | `request` |
| `request_screened.tsv` | Uploads turned away, and why: another series, a hand exclude, the film checks, corroboration, a kind clash | `request`, a row per upload per run |
| `request_searches.tsv` | The extra searches a thinly covered show got, and what each one found | `request` |
| `request_timings.tsv` | How long each name took | `request` |
| `link_check_lost.txt` | Titles left with nothing that plays (re-feedable to `request --source recheck`) | `link-check` |
| `link_check_timings.tsv` | How long each title took | `link-check` |
| `enrich_not_found.txt` | Titles a field couldn't be found for, and why (re-feedable) | `enrich`, after every run, a stopped one too |
| `enrich_held.txt` | Titles that already had the field: the stored value, which is kept, shown beside the one found | `enrich` |
| `enrich_timings.tsv` | How long each title took | `enrich` |
| `loudness.md` | A summary of the last loudness run | `loudness` |
| `copy_revives.tsv` | Copies brought back when a copy was marked wrong, so each revive can be undone by id | `mark-wrong`, and the Reports page's "Mark the copy wrong" |

## Checks

```bash
cd web && npm run typecheck && npm run lint && npm test && npx prettier --check .
python -m pytest
python -m ruff check tools
```

The back office's page is covered by the same `typecheck`, `lint` and `test` (its tests drive the page's model with a
fake server, and its steps in jsdom); `npm run build:backoffice` builds it.

The end-to-end tests drive the site in headless Chromium. They serve their own fixtures from `web/e2e/fixtures/`
(written by `node e2e/fixtures/make.ts`, one preset per awkward profile shape) instead of `web/public/`, fix the
clock, and never reach archive.org, Turnstile or the live site. Install the browser once, then run them:

```bash
cd web && npx playwright install chromium
```

```bash
cd web && npm run e2e
```

Tests marked `test.fail()` are known bugs: each passes while the bug is there, and its comment says which line to
remove once it's fixed.
