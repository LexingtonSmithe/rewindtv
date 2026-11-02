# Rewind TV: context for AI assistants

Claude Code loads this file automatically. Read the [README](../README.md) first: it covers what the project is,
the layout, how it works and the commands. This file adds what isn't obvious from the code.

## The project in brief

Five always-on channels of 1990–2005 British TV, played from archive.org. Live at https://rewindtv.pages.dev
(Cloudflare Pages, project `rewindtv`). Viewers see "Channel 1–5": 1 = BBC One, 2 = BBC Two, 3 = ITV,
4 = Channel 4, 5 = CBBC (on air 06–18 UTC). Every viewer sees the same moment: playback position comes from the
clock and a fixed EPOCH (2026-01-01 UTC), with no server.

The code is in the **private personal** GitHub repo `LexingtonSmithe/rewindtv`. Never push it anywhere connected
to the user's work accounts.

## Data flow

1. `python -I tools/catalogue.py programmes` builds `catalogue/programmes.json` from Wikipedia: decade
   categories, infobox channel and years, ranked by pageviews, plus the hand list `NEWS_PROGRAMMES`.
2. `crawl` searches archive.org (advancedsearch and metadata APIs), classifies each upload
   (`tools/rewind/classify.py`) as a tape, episode, film or reject, and link-checks it. Results go into SQLite.
3. `loudness` runs ffmpeg `ebur128` over each video in airing order (two passes: one file per upload first,
   then everything) and stores the LUFS.
4. `schedule` writes `web/public/schedule-N.json` (format v2: `{channel, number, loudness_target, version:2,
   media:[...], slots:[[m, duration, start?]]}`) plus `stats.json` and `listings.json`. None are committed.
5. The site (`web/`, Vite + strict TypeScript) loads the schedules. `Schedule.locate` binary-searches the slot
   for "now"; the player plays it.

The database is `%LOCALAPPDATA%\rewind-tv\rewind.db` (or set `REWIND_DATABASE`). It runs in WAL mode with one
connection per thread. Tables: items, state, loudness, archive_meta (zlib), web_cache. It's not in git and takes
hours to rebuild.

## Scheduling rules (`tools/rewind/schedule.py`)

- Each show loops on its own, episodes in order; it repeats when its run ends while other shows carry on. Don't
  trim shows to make the loop shorter: the user rejected that.
- Each show's airtime is proportional to its size, capped at `MAX_SHARE` 0.06. Fairness compares each show's aired
  fraction of its own share. Limits: `MAX_PER_DAY` 4 and `MIN_REPEAT_GAP` 3h.
- Dayparts (UTC): night, morning, lunch, afternoon, evening. `PART_RULES` works from Wikipedia summaries,
  `TAPE_PART_RULES` from tape titles. A daypart match is a tie-breaker, not a hard tier (as a hard tier it
  starved shows).
- Films come roughly every `FILM_GAP` (16h). Nudity and horror follow the watershed (below).
- TV watershed: the `AFTER_WATERSHED` regex on summaries plus the `AFTER_WATERSHED_PROGRAMMES` hand list. Those
  shows air only at night.
- News: a random edition every `NEWS_GAP` (36h), between 17:00 and 22:00 UTC (CBBC: its last 3 hours).
- Soaps are a hand list (`SOAP_PROGRAMMES` in `programmes.py`) because Wikipedia's decade categories miss the long
  runners. They are EastEnders and Eldorado (BBC One), Coronation Street, Emmerdale and Crossroads (ITV), and
  Brookside and Hollyoaks (C4). They're shown from 1990 only, not from their first episode, and go out in the
  evening. `distinct` names (EastEnders…) count as found with just a year in the title.
- Breaks: era adverts on ITV and C4, continuity junctions on the BBC channels.
- Adverts (`tools/rewind/adverts.py`) form one catalogue for every profile: items of kind `advert` from 1990–2008,
  British and American, searched a year at a time (the search won't page past about 10k results). Each has a
  `category` (what it's for, from brand and word lists, `general` if unknown), an `audience` (`children` from a
  kids' block or channel) and a `country`. Uploads with a timed listing get a category per chapter.
- Each channel's breaks come from `break_reels` + `suits`. Classic takes British adverts up to 2005. Themed channels
  take British and American adverts to 2008. A channel with `"adverts": "children"` (Alex 5) takes only children's
  sources or toys, sweets and the like, and never anything naming alcohol, betting, tobacco or adult content.
  Off-air tapes count as reels only if they're just breaks (`is_break_reel`): no shows in the title and no
  programme-length chapters.
- The guides show breaks as pink "Ads" (or "Continuity") blocks. Breaks inside a film fold into the film.
- Each loop runs until the longest show's run finishes, up to `MAX_LOOP_DAYS` 365.
- archive.org politeness: item metadata is fetched 4 at a time with a 0.25s pause (`METADATA_AT_ONCE`), and
  programme searches pause 1s between requests.

## The user's content rules (follow them strictly)

- No YouTube-era or modern adverts. Breaks must be authentic to the era.
- Favour popular programmes. Children's content can go back to 1984; everything else is 1990–2005.
- Film genres per channel: BBC One drama, BBC Two family and comedy, ITV action, C4 thriller, CBBC animation and
  family.
- Nudity: light nudity after 21:00, heavy after 23:00. Nothing like that ever on CBBC.
- No foreign-language films. Exclude American and Australian versions of formats. Neighbours and Home and Away
  are excluded for now (the user was offered a hand-picked list).
- News is wanted, occasionally and at random ("what was news one day in 1997, for a laugh").

## Profiles (`tools/rewind/profiles.py`, `web/src/lib/profile.ts`)

- Classic is the five channels above. Alex (`catalogue/profiles/alex.json`) has five themed channels of the user's
  own lists: 1 Primetime, 2 Sci-Fi, 3 Variety, 4 Comedy, 5 Children's. Viewers still see "Channel N".
- The user writes the lists in `alex/*.md` (gitignored, to be deleted once imported) and imports them with
  `profile alex --import alex`. Reports go in `alex/<list>_report.md` (`profile alex --report N`).
- Matching: Classic's rules first, so nothing leaves Classic. An upload Classic rejects gets a second look under the
  looser profile rules (`picked` in `classify_episode`, `title_problem`): American shows and any rip are allowed,
  5-minute cartoons count, and a title year after 2005 means a reboot. A profile-only item's `channel` is
  `"alex:N"` (`is_profile_item`), so Classic never sees it. A themed channel takes episodes from either source by
  name (`themed_programmes`).
- Themed channels run 24h, with no news and no watershed. Adverts go between every programme, padded to the next
  quarter hour if that's 30s–4min (`quarter_break`). Uploads of 70 minutes or more, and feature films named after a
  listed show, go out as films, about once a week each.
- A profile's `exclude` (id → reason) drops uploads from that profile only: films that just share a show's name,
  and duplicate uploads.
- Copies of an episode count once: by series and episode number first (`EP_NUMBER` reads S01E02, S1 EP02, 01X02,
  "Season 1 … Episode 2" and "E02"), then on themed channels by episode title (`episode_name`, with numbers left
  out but "Part 2" kept). The report (`profile alex --report 5`) compares each show with TVmaze's episode count for
  the version nearest its era (`known_episodes`, cached). It flags shows with more episodes than that, naming
  untitled uploads that are probably copies.
- Output goes to `web/public/alex/` (schedules, listings, stats). The site's profile menu sits next to Teletext and
  is stored in `localStorage`. Switching clears stars and reloads.

## Player (`web/src/tv/player.ts`)

- Two `<video>` elements: the visible one, and a standby that cues the next slot 15s ahead.
- A file loads with a `#t=` media fragment. The player measures `seekLag` and aims that far ahead.
- `keepInStep`: if the video is ahead, hold the picture. If behind by more than 0.75s, play at 1.25×. If more
  than 30s behind, seek (at most once per 30s). Don't go back to frequent re-seeks: they caused freeze loops.
- A file shorter than its listing (e.g. Robot Wars S01E06 is 28.8s, listed as 29 minutes) calls
  `fail(…, forGood)` and shows the test card.
- Volume: gain = 10^((target − lufs)/20), where target = median − 6 dB. An unmeasured video gets 0.5.
- Stars (`web/src/lib/stars.ts`, `sessionStorage`, cleared on reload): `followStars` in `main.ts` changes channel as a
  starred programme starts. The earliest-started star wins an overlap, and the viewer can change away without being
  pulled back (`followedStar`).

## Working with this user

- **Ask before committing, pushing or deploying.** Use the wrap-up question; the user usually answers "Yes,
  commit and deploy". Deploy is `cd web && npm run deploy`, after `python -I tools/catalogue.py schedule` if the
  catalogue changed.
- **Don't do browser or visual checks.** The user does those to save tokens. Build and run the unit tests only:
  - `cd web && npm run typecheck && npm run lint && npm test`
  - `python -m pytest`
  - `python -m ruff check tools`
- Commit messages end with `Co-Authored-By: AI assistant <noreply@ai.invalid>`: the user wants AI help disclosed,
  whichever tool it was.
- The user writes British English and likes plain, short UI copy in a teletext style.

## Gotchas

- **Regexes and backslashes:** heredocs in the Bash tool turned `\b` into backspace characters, and this has
  corrupted regexes before. Use the Edit tool for any code with backslashes.
- Run Python as `python -I tools/catalogue.py …`. The shim puts `tools/` on the path itself.
- archive.org is slow: a first byte can take 20s, a seek 10s more, and it returns occasional 503s. Crawls and
  loudness runs take hours. Run them in the background, and remember they share the user's connection with
  their own viewing.
- Don't start two crawls at once.
- `.gitattributes` forces LF line endings. Prettier formats TS and CSS but ignores HTML.
- TypeScript is set to `noUncheckedIndexedAccess`; ESLint is strict, with `no-non-null-assertion` off.
- Header CSS: `.nav > a` and `.menu summary` share one rule so the buttons match. The tape-info `details` styles
  are scoped to `#tapeInfo`; a generic `details` rule once restyled the header menu.
- When a wrong upload slips through, prefer a general rule in `classify.py` or `programmes.py` (e.g.
  `title_problem`, `US_GAME_SHOW`, `PUBLIC_ACCESS`) with a test. Fall back to an exclude in
  `catalogue/overrides.json`.

## Matching to TV listings (`tools/rewind/listings_tv.py`, `match.py`, `match_report.py`)

Phase 1 of the tagged-profiles change. The spec is in `.kiro/specs/tagged-profiles/` (requirements, design and
tasks, with each phase's tasks ticked off as done). Nothing reads these tables yet; schedules are unchanged.

- `python -I tools/catalogue.py match` matches each programme the items have episodes of to a TVmaze show and a TMDB
  one, reads its seasons and episodes, and matches each upload to its episode. Results go in new tables (`shows`,
  `seasons`, `episodes`, `matches`), which `save_items` leaves alone. It writes `reports/matches.md` (gitignored).
  `--show NAME` does one show, `--refresh` asks the listings again, and `--report-only` just rewrites the report.
- It only re-matches a show when its uploads, its `catalogue/shows.json` entry or `RULES_VERSION` change. Bump
  `RULES_VERSION` after changing the matching rules.
- Choosing a version:
  - same name, or the name plus a subtitle (":", " - ", "and the", "by", "with");
  - a year in brackets is ignored;
  - the version whose run covers most upload years wins, then a British one for Classic programmes, then the one
    that began nearest the earliest upload;
  - no version covering any upload year means no match.
  - Hand fixes go in `shows.json` (`{"tvmaze": id}` or `null`).
- Matching uploads, the first rule that gives one answer: numbers, then date, then title, then order (an absolute
  number or a "101"-style production code, checked against the upload's own title), then none.
  - Dates aren't title words: TVmaze titles soap episodes by date.
  - Years aren't absolute numbers.
  - "(Episode 2)" picks the second episode on a day with two.
  - A numbered upload whose title names another episode goes by the title.
- Specials: TVmaze gives them a type, not a season 0, and has no Smeg Ups for Red Dwarf. Here they're stored in
  season 0 in air-date order.
- Uploads kept as specials (`special: true`, matched as `special`):
  - a making-of of any programme;
  - anything about a favourite (`FAVOURITES` in `programmes.py`: Red Dwarf, the user's favourite). That covers Smeg
    Ups and Outs, behind the scenes, the BBC Video tapes and its whole 1988–2020 run, but never reactions, reviews,
    games or fan films (`NOT_THE_PROGRAMME`).
  - Bloopers, outtakes and behind the scenes of anything else are still turned away as extras: the user asked for
    caution there.
  - Schedules leave specials out until the tagged-profiles change gives channels a specials setting.
- Red Dwarf is in `HAND_PROGRAMMES` (BBC Two), as it isn't in Wikipedia's lists. Until Classic gets its own years
  (phase 3), Classic's BBC Two shows its later series too.
- "Red Dwarf IV: Byte One - Camille": a series number after the show's name narrows the title rule to that series, so
  a short title will do. "Byte", "volume" and "tape" aren't title words.
- Lookups are cached for good in `web_cache` (keys never include the TMDB key), one at a time with 0.6s (TVmaze) and
  0.3s (TMDB) pauses.
- The TMDB key is the `TMDB_API_KEY` user environment variable, also read from the Windows registry for shells
  started before it was set. Never put it in git or `web/.env`; that file is committed.
- Test data: real TVmaze and TMDB answers in `tools/tests/data/` (Red Dwarf, TNG, The Simpsons, Gargoyles, both
  DuckTales).
- TVmaze has gaps: Coronation Street has only about 10 episodes a year listed for 1990–2002, and Top Gear has no
  1977–2001 run. Unmatched uploads keep today's order.

## Viewer reports (`web/src/tv/report.ts`, `web/functions/api/report.ts`, `tools/rewind/reports.py`)

- "Report Issue" sits at the foot of P301 with a fixed list (`REASONS` in `web/src/lib/reports.ts`): Broken, Not as
  listed, Poor Quality, NSFW, Freezing, Too Loud. It sends id, file, profile, channel, report and video_timestamp
  (seconds into the file). One report per video per tab (`sessionStorage`); after sending, the button says
  "Reported :)".
- The site is still static: the one Pages Function `POST /api/report` stores reports in D1 (`rewind-reports`,
  `web/reports-schema.sql`, binding in `web/wrangler.toml`). It checks the Origin, a Cloudflare Turnstile token
  (site key in `web/.env`, `TURNSTILE_SECRET` as a Pages secret), the fields, per-sender limits (6 an hour, 20 a
  day, one per video), and a site-wide 1000 a day. Senders are a salted daily hash of the IP; no address is kept.
- `python -I tools/catalogue.py reports` pulls new rows with wrangler and acts on each video's reports. The
  automatic ones (Broken, NSFW, Too Loud) only go ahead once more than `AUTO_AFTER` (10) different viewers have made
  that report of that video, counted over every report kept. With fewer they're flagged "for your judgement". The
  user asked for this so single reports can't be abused to empty the catalogue; don't lower it without asking. Broken is
  checked (4xx or under 90% of its listed length) and then dropped through `"broken": {file: why}` in overrides.
  NSFW adds `"nsfw": true`: never on CBBC or Alex 5, night only elsewhere (themed channels too), never in a break.
  Too Loud is measured again around the reported moments, and the level is raised if it's 1 dB or more louder.
  Everything else is left for the user to decide. Changes go into the database at once, so a `schedule` is
  enough, without a crawl.
- The tool writes `reports/reports.html` from every report kept: uploads by total (most first), expanding to each
  reason's count and outcome, then each report (channel, video time, report time). It filters to 1, 3, 7 or all
  days. The data goes in as JSON with `<` escaped and is rendered with `textContent`: titles come from archive.org.

## Open issues and ideas

- Daytime favourites are missing from `programmes.json` (Countdown, Changing Rooms, Ground Force, Countryfile,
  Flog It!, Animal Hospital, Going for a Song). They're probably in Wikipedia categories that aren't read yet.
- The news pool is thin (about 29 editions), and there's none for CBBC (no Newsround).
- Broken-file detection could happen offline: parse ffmpeg's "Duration" during the loudness pass and drop short
  files before they air.
- Win, Lose or Draw raises a media error in the browser.
- `npm audit` reports moderate issues, in dev dependencies only.
