# rewind[box]: context for AI assistants

> [!CAUTION]
> ## ⚠️ OVERRIDDEN BY KIRO — READ THESE FIRST ⚠️
>
> **The old MVP batch pipeline (`programmes` → `crawl` → `match` → `tag` → `schedule`) is retired**: titles come in
> by request, one at a time, through small services (below). Where anything here conflicts with these documents,
> **they win**.
>
> - **`.kiro/steering/architecture-principles.md`**: the rules every change must follow. These are the principles,
>   the decisions already made, the questions to answer before implementing, and the red flags.
> - **`.kiro/steering/historic-data-changes.md`**: any change that affects data already in the catalogue needs a
>   warning first, then a targeted correction proposal, and waits for the owner's go-ahead.
> - **`.kiro/specs/architecture/architecture.md`**: the architecture as it is: the layers, who writes what, how each
>   piece works, a flow diagram for each scenario, the decisions, and what's still open.
> - **`.kiro/specs/`**: the specs still open (teletext-games, phase 2 to come; rewind-video, finished, kept as the shop's record).
>   Finished specs are deleted once this file and the architecture doc describe them (owner, 16 Nov 2026), so a
>   citation such as "back-office R7" in the code may name a spec that's gone: this file is the record.
>
> In particular: `crawl`, `match` and `programmes` are gone; don't bring them back. Don't add jobs onto existing
> commands. Tools never write into `catalogue/`. The user's content rules and preferences below always hold.

Claude Code loads this file automatically. Read the [README](../README.md) first: it covers what the project is,
the layout, how it works and the commands. This file adds what isn't obvious from the code. Python paths here are
under `tools/rewind/` (`store/` the database owners, `library/` the shared rules and `steps/`, `services/` one per
command, `backoffice/`); `web/`, `catalogue/` and `reports/` are from the project root.

## The project in brief

Five always-on channels of 1990–2005 British TV, played from archive.org. Live at https://rewindtv.pages.dev
(Cloudflare Pages, project `rewindtv`). Viewers see "Channel 1–5": 1 = BBC One, 2 = BBC Two, 3 = ITV,
4 = Channel 4, 5 = CBBC. Every viewer sees the same moment: playback position comes from the
clock and a fixed EPOCH (2026-01-01 UTC), with no server.

The code is in the **public personal** GitHub repo `LexingtonSmithe/rewindtv` (public since 23 Dec 2026, so commit no secrets or
personal details). Never push it anywhere connected
to the user's work accounts.

## Data flow

1. Wikipedia's popular-programme list (decade categories, infobox channel and years, ranked by pageviews) was built
   once by the retired `programmes` command into `catalogue/programmes.json`. It now lives in the database:
   `wikipedia_entries`, one row per show, owned by `store/wikipedia.py` and read through `library/listed.entry_of`
   (retire-programmes-json, Nov 2026). The file is gone.
2. `request` (a list, or the back office's add page) resolves each name to a TVmaze show or TMDB film
   (`library/steps/resolve.py`), searches archive.org for it (`find`), screens and classifies each upload
   (`screen`, `classify`), places it on an episode (`place`), link-checks it, then tags and scores the title, saved
   title by title. The back office also adds by link (`services/link_request.save_one`) and by whole item. Data
   corrections are migrations (`store/migrations.py`, `migrate-schema --plan`, then `--yes`).
3. `loudness` runs ffmpeg `ebur128` over each video in airing order (two passes: one file per upload first,
   then everything) and stores the LUFS, and the file's real length from the same run (`file_seconds`, migration
   31). A file running under half its listed length (`library/steps/loudness.short_by`; Robot Wars S01E06, 28.8s
   listed as 29 minutes) is marked broken as it's saved, `short: measured 29s of 1740s listed`, so the view, the
   pick and the schedule skip it, and it's listed under "Too short to air" in `loudness.md`. A viewer's mark is never
   overwritten; a later measurement at full length clears only a `short:` mark.
4. `schedule` writes a folder per profile under `web/public/schedules/<id>/`: `<id>_schedule_N.json` (format v2:
   `{channel, number, loudness_target, version:2, media:[...], slots:[[m, duration, start?]]}`) plus `<id>_stats.json`
   and `<id>_listings.json`. None are committed. Every profile — preset_0 (Classic) included — is built from the
   tagged catalogue (titles + copies) through `library/select.py`/`plan.py` (see "Profiles").
5. `site` writes `web/public/catalogue.json` and `web/public/titles/` for the catalogue and title pages
   (`library/site_catalogue.py`). Not committed either. `publish` runs `site`, `schedule` and `vhs-schedule`, then
   deploys.
6. The site (`web/`, Vite + strict TypeScript) loads the schedules. `Schedule.locate` binary-searches the slot
   for "now"; the player plays it.

`schedule`, `site`, `vhs-schedule` and the data reports read the whole catalogue through `library/catalogue.py`:
`files_by_key()` (`store.archive.catalogue_files`: every file with a live copy, and adverts), `copies.placements()`
and `titles(completeness=…)` (`store.titles.catalogue_titles`, measured from the copies here, in the library). These
replaced `store/bridge.py` (retired 17 Nov 2026), proved byte-identical on a copy of the database.

The database is `%LOCALAPPDATA%\rewindbox\rewind.db` (or set `REWIND_DATABASE`). It runs in WAL mode with one
connection per thread. It's not in git and can't be rebuilt quickly: `backup` copies it to OneDrive. One module in
`store/` owns each table and is the only writer (the architecture doc's "who writes what"): uploads and files
(`archive.py`: `archive_items` with the raw metadata, `media_files`, `adverts`), `copies.py` (each file placed on a
title or episode, with its checks), `titles.py` (titles, shows, films, segments, events, episodes and the label
tables), `loudness.py`, `title_values.py`, `upload_excludes.py`, `viewer_reports.py`, `caches.py` (`web_cache`) and
the rest. The schema's history is `store/migrations.py`; `connect` refuses a database behind the code.
`titles.save` carries provenance forward: `origin` never reverts from `requested`, and `requested_at`, `requested_as`
and `links_checked_at`, like what `enrich` found, keep their stored values when a save leaves them out. Don't break
these guards.

## Scheduling rules (`library/select.py`, `library/plan.py`, `library/layout.py`, `services/schedule.py`)

Each channel is a version 2 profile channel (`profile_v2`). `select.select` picks the titles it takes from the
tagged catalogue and `select.episodes_for` which of their episodes (playable copies only); `plan.build_plan`
gathers those into one plan (queues, film/news/segment pools, break pieces, the layout flags and the profile's
layout knobs); `schedule.schedule` lays any plan out. There is one route: the old legacy route (Classic's
hard-coded channel string and Alex's version 1 themed path) is gone (task 34).

- Each show loops on its own, episodes in order; it repeats when its run ends while other shows carry on. Don't
  trim shows to make the loop shorter: the user rejected that.
- Films are shuffled afresh on every `schedule` run (a new film seed, printed as `--film-seed N`, plus the channel's
  number, so channels differ; the pool is reshuffled each time round), while shows keep their run order on the
  fixed `--seed` (1997). Pass `--film-seed` to repeat a run's film order.
- The layout knobs are per-profile settings now (`profile_v2.GLOBAL_SETTINGS`, in the profile's `settings` block,
  inherited per channel): `max_share` (0.06; airtime per show, floored at an equal split), `max_per_day` (4),
  `repeat_gap` (3h), `films_per_day` (1.5) with `min_film_gap` (the hard floor; the gap wins over the target),
  `news_every` (36h), `max_loop_days` (365, a ceiling — the loop length is an output), `double_bills` (0; the
  chance, see below), and the long-programme pacing: anything of `long_from` (90 min) or more (a match, a
  pay-per-view) keeps `long_per_day` (2, soft) and `min_long_gap` (6h, the floor) from the last one's start while
  anything else will do (a channel of nothing else still runs them), and is never half of a double bill.
  `schedule.FILM_GAP` (16h)
  is only a fallback when a channel sets no `films_per_day`.
- Dayparts (UTC): night, morning, lunch, afternoon, evening. Each title's tagged dayparts (`tag.dayparts`, hand
  corrections included) are carried onto the plan's media and read by `schedule.parts_for`; `PART_RULES` on the
  summary (or a tape's title) is only the fallback. A daypart match is a soft target, never a filter (as a hard
  tier it starved shows). The channel-level `dayparts` setting is retired (Nov 2026): `hours` says when a channel
  is on air, and `profile_v2` refuses `dayparts` with that message.
- Watershed, generalised: with a channel's `watershed` on, anything rated 18 (episode → season → show, via
  `select.effective_rating`, stamped onto the media `plan._rating_18` reads) airs only at night, as do shows the
  `AFTER_WATERSHED` summary regex catches or the owner marks **After the watershed** (`after_watershed`, a title value
  ticked on the Titles page; it also makes a guessed rating 18). With `watershed` off, only
  uploads viewers reported NSFW are held to the night (`schedule.no_watershed`).
- News comes from titles with the News genre, pooled and shown a random edition every `news_every`, between 17:00
  and 22:00 UTC (or a channel's last 3 hours if it has limited `hours`).
- Soaps are soaps by their **Soap** genre, and news bulletins by **News**: the soaps and news hand lists, and the
  after-watershed list, moved into the owner's title values (migration 24, retire-hand-lists:
  `genres+`, `first_shown_on`, `countries` where the list was what gave them) and their files are gone; so is
  `distinct_names.json`, which decided nothing once every copy search went by request. A soap goes out in the
  evening. Only `favourites.json` and `hand_programmes.json` are left in `catalogue/lists/`.
- Breaks: a channel with `breaks` cuts era adverts (ITV, Channel 4); a non-commercial channel with `junctions`
  cuts continuity reels (`segment` titles tagged `junctions`) into the gaps (the BBC channels, CBBC).
- Adverts (`library/adverts.py`) form one catalogue for every profile: items of kind `advert` from 1990–2008,
  British and American, searched a year at a time (the search won't page past about 10k results). Each has a
  `category` (what it's for, from brand and word lists, `general` if unknown), an `audience` (`children` from a
  kids' block or channel) and a `country`. Uploads with a timed listing get a category per chapter.
- A commercial channel's breaks come from `break_reels` + `suits`. Classic takes British adverts up to 2005. A
  channel with `children_adverts` on takes only children's sources or toys, sweets and the like, and never
  anything naming alcohol, betting, tobacco or adult content. Off-air tapes count as reels only if they're just
  breaks (`is_break_reel`): no shows in the title and no programme-length chapters.
- The guides show breaks as pink "Ads" (or "Continuity") blocks. Breaks inside a film fold into the film.
- Each loop runs until the longest show's run finishes, up to the profile's `max_loop_days` (365).
- Double bills: a show with at least twice the channel's median episode count
  (`DOUBLE_BILL_FROM`; never a soap, tape, film or news) goes out as two episodes back to back by the `double_bills`
  chance. The second is the next in run order (never the finale then episode 1), at most one a show a day, only if it
  fits and may air then. The pair is one showing for `max_per_day`/`repeat_gap`, and the second episode is free under
  the share: left out of the show's airtime **and** the total (counting it in the total alone starved small shows).
  The loop estimate allows for both sides: long-runners finish sooner, and the free episodes take real airtime.
  Long-runner-driven loops shorten (ITV 357 → 282 days at 0.4); loops set by total airtime don't, and grow a little.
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

## Profiles (`library/profile_v2.py`, `select.py`, `plan.py`, `web/src/lib/profile.ts`)

- Every scheduled profile is a **version 2** file in `catalogue/profiles/`, read by `profile_v2.read` (which
  checks every value and fails the build on a bad one) and built from the tagged catalogue by `select.py`. There
  is no version 1 / hand-list path any more (task 34): **Alex has been removed entirely** (its file, the old
  second-look "picked" scheduling, `profile --import`/`--report`, the `to_v2` converter, and the themed layout),
  and Classic's old hard-coded `window()`/programmes route is gone with it.
- A channel is a set of settings over the tags (`profile_v2.SETTINGS`): `first_shown_on`, `genres`,
  `exclude_genres`, `year_from`/`year_to` + `years_mode` (exclusive/inclusive/inclusive-pre/inclusive-post),
  `countries`, `format`, `audience`, `animated`, `max_rating`, `min_completeness`, `min_renown`,
  `weight_by_renown`, `watershed`, `nsfw` (false = children's, keeps NSFW uploads off), `specials`, `films`
  (yes/no/only), `breaks`, `advert_categories`, `children_adverts`, `segments`, `junctions`, `hours`,
  `soap_hours`, and `include`/`exclude` name lists. The profile's `settings` block holds the shared layout knobs
  (`GLOBAL_SETTINGS`), inherited per channel and overridable.
- `select.select(channel, titles)` returns the titles a channel takes (candidates → label filters → excludes →
  includes); `select.episodes_for` which of their episodes, by `years_mode`, dropping anything over `max_rating`
  and specials unless `specials`, **playable copies only**. `plan.build_plan` resolves each chosen copy to its
  file (by the copy's `item` key) and emits one plan; `schedule.schedule` lays it out.
- **Profiles are numbered neutrally**: `catalogue/profiles/preset_0_profile.json` … `preset_5_profile.json`. The id
  is the file stem without the `_profile` suffix (so `preset_0`); `profiles.all_profile_ids`/`profile_path` derive
  it, there is no `CLASSIC` constant any more. `preset_0` is **Classic**; `preset_1`–`preset_5` are persona profiles
  (a channel set for an imagined viewer — mixes of genre/year/audience filters and `include` lists). The display
  name is each file's `name` field ("Classic", "Preset 1"…), decoupled from the id.
- **preset_0 (Classic)** is a preset like any other, built from the tagged catalogue. Channels 1–4 take their
  network and `exclude_genres` Children's; children's content routes to channel 5 (CBBC) by `genres: ["Children's"]`
  with an empty `first_shown_on`. Years 1990–2005 inclusive-pre (CBBC 1984–2005), `min_renown: 0` floor; BBC channels
  carry continuity junctions, ITV and Channel 4 carry era adverts; CBBC is `nsfw: false`. The counts are playable
  copies only. There is no `wanted` setting: a title is in the catalogue because it was requested.
- `library/profiles.py` still reads any hand-picked programme lists a future profile might carry
  (`load_profile_programmes`, `channel_programmes`); with none present it yields nothing. `library/copies.episode_order`
  orders an upload's copies and numbers; it isn't a scheduling parser.
- Every profile's schedules go in a folder of its own, `web/public/schedules/<id>/` (`<id>_schedule_N.json`,
  `<id>_listings.json`, `<id>_stats.json`) — no more Classic-at-root special case. The site's profile menu sits
  next to Teletext, is stored in `localStorage`; switching reloads (each preset keeps its own favourites). A new profile needs adding to
  `PROFILES` in `web/src/lib/profile.ts` (`{id, name}`; `dataUrl` builds `schedules/<id>/<id>_<file>`).

## Player (`web/src/tv/player.ts`)

- Two `<video>` elements: the visible one, and a standby that cues the next slot 15s ahead.
- A file loads with a `#t=` media fragment. The player measures `seekLag` and aims that far ahead.
- `keepInStep`: if the video is ahead, hold the picture. If behind by more than 0.75s, play at 1.25×. If more
  than 30s behind, seek (at most once per 30s). Don't go back to frequent re-seeks: they caused freeze loops.
- A file shorter than its listing (e.g. Robot Wars S01E06 is 28.8s, listed as 29 minutes) calls
  `fail(…, forGood)` and shows the test card.
- Volume: gain = 10^((target − lufs)/20), where target = median − 6 dB. An unmeasured video gets 0.5.
- **Favourites** (`web/src/lib/stars.ts`; they replaced the old per-airing stars): the star is the toggle, and a
  favourite is a **title** (a show or film, which takes in all its episodes) or **one episode**, never an airing. Kept
  in `localStorage` under `favourites:<presetId>`, one set per preset: they survive reloads and profile switches and
  never cross presets. Set from the catalogue (its Favourite column, off for a title this preset doesn't carry; filters
  **In this preset** and **Favourites only**), the title page (the show, and each episode), and both guides (a guide's
  star favourites **that episode**, `chapterEpKey`). The scheduler writes a build stamp (`built`) into each preset's
  schedule files; a new `schedule` run changes it and the page wipes that preset's favourites (`ensureFreshFavs`), as
  they key onto a loop that's gone.
- **The TV on its device** (`tv/device.ts`, 17 Nov 2026): once tuned in, the tab's title says what's on ("▶ 3 ·
  Bergerac · rewind[tv]"); the Media Session puts the programme and channel in the system's media controls, where next
  and previous track change channel and pause/play mute and unmute (live TV can't pause); and a screen Wake Lock keeps a
  phone awake, taken again whenever the tab comes back into view. Each does nothing where a browser lacks it.
- **Who's watching** (`tv/watching.ts`, `lib/watching.ts`, `functions/api/watching.ts`, 19 Nov 2026): while tuned in
  and in view, the TV beats `POST /api/watching` once settled on a channel (`SETTLE`, 3s) and every `BEAT_EVERY` (60s);
  the answer is how many are watching each channel of that preset, and P301's bar shows this channel's ("JUST YOU",
  "12 WATCHING"; nothing when unknown). D1 table `watching` (`web/watching-schema.sql`, in `rewind-reports`): a row is
  hashes only (salted daily IP hash, and it with the tab's random session id), counted for `COUNTS_FOR` (150s),
  cleared after 10 minutes; at most 5 viewers an address. A hidden tab stops beating. Each beat is one D1 write.
- **Following favourites** (`tv/main.ts` `followFavourites`): if what's on isn't a favourite and a favourite begins on
  another channel, the TV changes to it; if what's on is a favourite, it stays. On load or a profile change it moves to
  a favourite on air now (`moveToOnAirFavourite`).

## The site's pages (`web/`)

- **One frame** (`styles/base.css`): every page is `--frame` wide (1440px at most), with the scrollbar's room kept
  (`scrollbar-gutter: stable`), so moving between pages doesn't jump. Page stylesheets don't set `.page` or `body`
  widths, and don't style bare elements (`p`, `table`…): About's rules are scoped to `.prose`, the
  catalogue's to `#table` (the table itself is base.css's). Panels take their inner margin from base; the full guide opts out with `.panel.flush`.
- **The names** (owner, 23 Dec 2026): the project is **rewind[box]**, and the brackets hold what's on: the logo reads
  rewind[tv] on the TV, rewind[teletext] on the Teletext menu's pages (and a title's page, and each game's), rewind[VHS]
  (capitals, owner's choice) on the shop and the VCR, rewind[pc] on the PC (`build/partials.brand`). Folders, the GitHub
  repo and packages are `rewindbox`, without brackets. `rewindtv` is left only where it names the Cloudflare project or
  its address, which can't be renamed (a new project would lose viewers' saved favourites).
- **One header and footer, written once**: `web/partials/head.html`, `header.html` and `footer.html`, put into every
  page at build time and by the dev server (`build/partials.ts`, wired in `vite.config.ts`; the `<!-- rewind:head -->` / `header` / `footer` markers;
  pages are listed in `build/pages.ts`). The header is sticky everywhere and marks the current page
  (`aria-current="page"`, from the file name, no script). A new page needs its markers and a line in `pages.ts`.
  **The preset menu is on only for the TV and the Teletext menu's pages** (`build/partials.presetsOff`, read from the
  header itself): elsewhere (the video shop, the VCR, any tab added later) it shows the preset dimmed and won't open
  (`aria-disabled`, `.menu.off`). Putting a page in the Teletext menu is what gives it presets (owner, 17 Nov 2026).
- **Teletext page numbers** (`lib/teletext.ts`, installed by `headerMenu` on every page): type a page's three digits
  to go there (`PAGES`: 100 and 301 the TV, 303 guide, 304 catalogue, 200 Stats, 400 Customise, 500 Games, 501 Quickfire, 502 Which came first?, 503 No Signal, 600 the PC, 196–199
  About's sections, `about.html#p197`…); on the TV, where digits change channel, press **T** first. A box top right
  shows "P30-" as it's typed, "NOT FOUND" for a number with no page; Escape cancels. The TV's own keys stand aside while
  a number is typed (`typingPage`).
- **The TV's keys** (`tv/main.ts`): as before, plus **0**/Backspace back to the last channel (a remote's recall),
  **G** the full guide on this channel, and **?** the key list over the set (`#keysHelp`; ? or Escape closes it).
  On a phone, **swiping the picture** changes channel (`tv/swipe.ts`): left for the next, right for the previous; only a
  quick, clearly sideways flick of 50px or more counts, so a tap or a page scroll never does.
- **Teletext bars** all run: page number (`.pg`), service name, spacer, the page's extras, then date and clock.
- **Type sizes and colours are tokens** in base.css: `--fs-tiny` 15, `--fs-small` 18, `--fs-body` 20, `--fs-lead` 22,
  `--fs-head` 26, `--fs-title` 34 (one step down below 600px, the one narrow breakpoint), and role colours (`--bg`,
  `--text`, `--accent`, `--button-bg`…; `--tt-*` is the teletext palette). A theme is one block in `themes.css`, put on
  as `<html data-theme>` from Customise (`lib/customise.ts`); the default teletext look is `:root`. Write new rules
  with these tokens, not literals.
- **The guides say what P301 says** (`lib/programmeDetails.ts`, through `panelView`, so they never disagree):
  P302's picked programme shows P301's details in its order and wording. The full guide's boxes read "S03 E02 ·
  Marooned" (a film "Film · 1964 · PG"; a tape's programme, its upload label) with the rating in the hover title, and
  its details box adds a facts line and **Also on**, the next two airings of the same show or film in the coming week.
  A programme cut from an off-air tape has no `info`: its label, summary "via Wikipedia" or "From: <tape>".
- **The catalogue's view is in its address** (`catalogue/address.ts`): search, type, completeness floor, letter, sort and
  the two toggles, only what differs from the defaults (`?q=dwarf&type=show&letter=R`), kept up to date with
  `replaceState`, so Back from a title's page returns to the same list and a filtered list can be linked to. Anything
  unknown in an address is ignored.
- **The full guide's view is in its address too** (`guide/address.ts`): the day (`day=2026-11-20`, left out for today)
  and the programme picked (`ch=3&at=<start>`, the guide's own airing key), so a link opens Friday's line-up or one
  programme's details; the old `?ch=N` still lists that channel at phone width.
- **The site dresses for the season** (`lib/season.ts`, owner 19 Nov 2026): `headerMenu` sets `<html data-season>` on
  every page, worked out in the page from today's UK date (`Intl`, Europe/London) by the shop's windows a day at a time:
  Valentine's (14 Feb), Easter (Good Friday to Easter Monday, `easterSunday` matching `vhs.easter`), Spooktober (October),
  Christmas (December). The shop's summer has none (owner's choice). What a page gets follows what's on it (`dress`):
  a prop on the logo's mosaic; a Santa hat, pumpkin, heart or chick on the TV set and the VCR (`#player`, hidden in full
  screen); a faint motif on the PC's desktop and a hat on its monitor at Christmas; and on every other page but the shop
  (which has its own) the season's shapes falling behind the panels (`.site-falling`, `PAGE_FLAKES`). All our own SVGs,
  coloured by base.css's `--prop-*` and `--season` tokens; still, and nothing falls, with less motion. Customise's
  **Seasonal touches** (`seasonal`, on by default) turns it off; `?season=christmas` (valentines, easter, spooktober,
  `none`) previews one on any page, over the date and the switch.
- **Less motion** (`prefers-reduced-motion`): one rule in base.css stops every page's loops (the CRT's flicker, hum bar
  and grain, the VCR's scan lines, Games' flashing) after one play and makes switching a cut; the static is one still
  frame and nothing glides (`lib/dom.prefersLessMotion`).
- **Slow tuning** (`tv/screen.ts` `slowNote`): static lasting `SLOW_TUNING` (8) seconds once tuned in shows the set's
  own green display where the channel number sits, "3  SEARCHING" with its dots stepping on (still with less motion),
  gone as soon as the picture comes. The owner wanted it in keeping with the set, not an explanation.
- **Stats** (`stats.html`, P200, Teletext menu): the current preset's numbers from `<id>_stats.json` (tiles, a table
  per channel, the biggest shows), reloaded with the preset. About keeps prose only, and its "How the schedule works"
  names no preset or channel number.

## Working with this user

- **Ask before committing, pushing or deploying.** Use the wrap-up question; the user usually answers "Yes,
  commit and deploy". **`python -I tools/catalogue.py publish`** rebuilds everything the site shows (`site`, `quiz`,
  `schedule`, `vhs-schedule`, in that order, each under its own guard), stops at the first that fails, and deploys
  (`npm run deploy` in `web/`); `--no-deploy` rebuilds only. Run it in the background (a deploy was once cut off in
  the foreground). A change to the site's code alone needs only `cd web && npm run deploy`. Either way the deploy
  publishes whatever is in `web/public/`, none of which is in git. `publish` names files still waiting for
  `loudness` (they play at the default volume) but never runs it: that's hours, and the owner's call.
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
- **Run guards, not a database lock** (write-lock spec): each writing command holds a guard for its own name, so a
  second run of the same command is refused, naming the holder, while different commands run together; each save
  is one short transaction, SQLite queueing the rest (`connect.Busy` after 60s). `migrate-schema` runs
  alone. Never ask a source or run ffmpeg inside `connect.transaction()`: the test suite
  fails it (`connect.no_transaction`). A save that reads a title, waits, then writes it reads it again inside the
  save (as `tag_stored` and `save_one` do).
- **Python tests mirror the package** (`tools/tests/store/`, `library/`, `services/`, `backoffice/`; conftest, the
  shared fixtures, `data/` and the whole-package checks at the top). A test that imports another test module (`from
  test_request import world`) must sit in the same folder: pytest puts only the test's own folder and `tools/tests/`
  on the path. Data paths are `Path(__file__).parent.parent / "data"`.
- `web/src/lib/` is for code more than one page uses; a page's own code lives in its folder. The localStorage guard
  is `lib/storage.ts` (`browserStore`), not the rentals module.
- `.gitattributes` forces LF line endings. Prettier formats TS and CSS but ignores HTML.
- TypeScript is set to `noUncheckedIndexedAccess`; ESLint is strict, with `no-non-null-assertion` off.
- Header CSS: `.nav > a` and `.menu summary` share one rule so the buttons match. The tape-info `details` styles
  are scoped to `#tapeInfo`; a generic `details` rule once restyled the header menu.
- When a wrong upload slips through, prefer a general rule in `library/steps/classify.py` or
  `library/programme_match.py` (e.g. `PUBLIC_ACCESS`, `title_problem`, `US_GAME_SHOW`) with a test. Fall back to excluding the upload in the back
  office (the Excluded page, or Delete's "Never use this upload"): a row in `upload_excludes`, not a file.

## The catalogue: titles, copies, tags (`store/titles.py`, `store/copies.py`, `library/steps/tag.py`, `library/tags.py`)

Every channel, Classic's included, is chosen from these tagged titles and their playable copies.

The user's principle: the catalogue is *our* data (titles, their episodes, tags, ratings, what's missing), and the
uploads are **copies** found of it, one source among others. Don't go back to building the catalogue from uploads.

- **Titles** (`titles`, `kind` show | film | segment | event): one row each, with episodes for shows and events,
  and labels in their own tables (`title_genres`, `title_countries`, `title_dayparts`, `title_seasonal`). A title
  is created by a request (or the back office) and kept even with no copy; `requested_via` says how (name, link,
  item).
- **Copies** (`copies`): each upload's file placed on a title and episode, with its checks and confidence; a copy
  marked wrong or displaced (`replaced_by`) doesn't play. `library/copies.pick` chooses a spot's one copy for the
  schedule and the site alike. An episode is **available** when a copy may play; completeness counts available
  regular episodes over those listed.
- **Films** are matched to TMDB by name and year (`resolve.choose_tmdb_film`, and the request's resolve): exact, then
  "loose" (a TMDB title the name starts with), then "far" (the one film of that title up to 5 years out); a name
  pin overrides. One TMDB film is one title.
- **Segments** are off-air tapes, one title each, with a `role`: programme (shown whole), breaks or junctions.
- A request fetches TMDB's details for the title (keywords, votes, networks, overview), cached for good, and tags it.

`python -I tools/catalogue.py tag LIST` (or `--keys K…`; `--all` only for a confirmed correction) works the labels
out again for exactly those titles and saves them, with the owner's values (below) laid over what the rules work
out.

- **Genres** (`tags.py`): one two-level table, `GENRES` (18 genres; Romance added 19 Nov 2026 with migration 35, from
  TMDB's film genre and keywords and the summary, not TVmaze's, which tags soaps; each with its sub-genres and the summary words
  for each) and `TAKES_SUBJECT` (Quiz, Panel Show). **To add a genre or sub-genre**, add one line to `GENRES` and a migration putting it in the `genres` table (as 35 did; `test_romance_joins_the_genre_table_after_drama` checks the two agree);
  nothing else names them, and a check at import refuses a sub-genre under two genres, two names that fold alike,
  or words that don't compile. A title stores its most specific entries (`["Antiques"]`, not Lifestyle too);
  `expand` adds parents when read. Channels, excludes and requests name an entry as a genre, a sub-genre, or
  `"Quiz: Sport"`, through `matches` and `qualifies` (R3.7, R3.8: Sport takes Grandstand and boxing; excluding
  Sport keeps A Question of Sport; excluding `Quiz: Sport` doesn't).
- **Working genres out** (`tag.show_genres`): by hand first; else the listings (TVmaze's genres and type, TMDB's
  genres and keywords, through `TVMAZE_GENRES`, `TVMAZE_TYPES`, `TMDB_TV_GENRES`, `TMDB_KEYWORDS`), plus what the
  lead of a summary says the programme **is** (the "kind phrase": "…is a British television sport programme", up to
  "about", "in which" or a comma) and **formats** it names plainly (sitcom, quiz, antiques, soap opera…); else the
  summary alone. Sub-genre words only narrow a genre the title already has ("football" in a sitcom adds nothing).
  Broad kinds (Reality, Entertainment & Variety, Documentary & Factual) give way to anything more exact: TVmaze
  types magazines as Talk Show. TMDB's Soap and News aren't used (too loose). A panel game is neither quiz nor
  game show, and a quiz's or panel game's News, Sport or Music is its **subject**, not its genre.
- **Labels:** countries; **first shown on**, a closed list of 13 (`tags.FIRST_SHOWN_ON`: BBC One, BBC Two, ITV,
  Channel 4, Channel 5, CBBC, Sky One, Nickelodeon, Cartoon Network, Disney Channel, Fox Kids, US Networks, Other),
  networks folding in through `NETWORK_NAMES` (ITV2 and Granada are ITV; Dave is BBC Two; FX is Sky One). The user
  wants it kept tight, so add to the table rather than the list. Classic's channel first, then TVmaze's network
  unless it's a later home (U&Dave, iPlayer…), then TMDB's first. Also format, animated, audience, dayparts,
  language, seasonal episodes (Christmas, Halloween; by date only for specials), completeness and renown (TMDB
  votes and Wikipedia views, kept apart; "popularity" is saved for the site's own votes later).
- **Ratings**, British only (U, PG, 12, 15, 18), in order: by hand; TMDB's GB rating; TMDB's US one converted
  (TV-Y, TV-Y7, TV-G, G → U; TV-PG, PG → PG; TV-14, PG-13 → 12; R → 15; TV-MA, NC-17 → 18); else guessed
  (`guess_rating`). Then, unless by hand, **as rated today** (the user's call): horror before 2000 rated 18 is 15
  (unless heavy nudity), and a non-horror film with nudity is 18. A guessed value is shown with `*`
  (`tags.ESTIMATE_MARK`) and the user's note `tags.ESTIMATE_NOTE`, wherever ratings or guessed completeness are
  shown; keep that when tags and ratings go into the site's descriptions. Viewers' NSFW reports rate the matched
  episode 18.
- **The owner's values** (the title-values change): rows in `title_values` (owner
  `store/title_values.py`), one per title and field: `genres` (replaces), `genres+`, `genres-`, `subjects`, `rating`,
  `seasons` (`{"3": {"rating": "15"}}`), `special` (`{"0x2": true}`), `first_shown_on`, `countries`, `format`,
  `animated`, `audience`, each with its source (`hand`, or `hand-link` for an unlisted title's or event's own values),
  when it was set, the request it came with and a note. Every value is checked (`library/title_values.check`) before
  it's written. They're set on the back office's **Titles** page, or by a request's labels (`save_one`,
  `request_one`). Tag reads only this table (`tag_stored` inside its transaction; `tag.worked_out` tags a title in
  memory with none, for what clearing a value puts back).
- **Name pins** (`name_pins`): which TVmaze or TMDB listing a **name** means (or that it's on neither), read by
  `request`'s resolve before any title exists (`title_values.pins(name_key)`).
- **titles.json is retired.** Migration 18 moved its entries and the earlier requests' values into these tables
  (`tvmaze`/`tmdb` became pins), and the file is gone.
- **Reports** (gitignored `reports/`): `data-reports NAME` writes `reports/user_reports/NAME.md` and a re-feedable
  `.txt`: `matches`, `tags` (genre counts, the "To check" lists, ✋ for hand values, ↕ for "as rated today"),
  `missing`, `low-confidence`, `language`, `enrichment-gaps`. Services write what they did to
  `reports/function_reports/`.
- **The catalogue page's data** (gitignored, like the schedules): `web/public/catalogue.json` (one line per title)
  and `web/public/titles/<slug>.json` (one title's page), written by `site` (`library/site_catalogue.py`). Completeness there:
  0% (greyed) is nothing to watch; measured percentages round normally; with nothing to measure against (no episode
  list, or copies that couldn't be put to episodes) it's a point per copy to watch, 100 from 100 up, marked `*`.
- Tests write their reports and page data to their own folders (an autouse fixture in `tools/tests/conftest.py`);
  keep it that way, as a test once overwrote the real reports.

## Resolving and placing (`library/steps/resolve.py`, `library/steps/place.py`)

- A rule change reaches only what's retrieved after it; stored copies keep their placing (steering:
  historic-data-changes). `RESOLVE_VERSION` and `PLACE_VERSION` stamp what made each title and copy.
- Names compare folded, without apostrophes ("The Queens Nose" is The Queen's Nose), with "The" optional, and
  without what uploaders add and the listings leave off (": The Animated Series").
- Choosing a version (`resolve.match_one`, `choose_tvmaze`):
  - same name, or the name plus a subtitle (":", " - ", "and the", "by", "with");
  - a year in brackets is ignored;
  - the version whose run covers most upload years wins, then a British one for Classic programmes, then the one
    that began nearest the earliest upload;
  - no version covering any upload year means no match.
  - Hand fixes are name pins (`name_pins`: a TVmaze or TMDB id, or none).
- Placing uploads (`place.match_uploads`), the first rule that gives one answer: numbers, then date, then title,
  then order (an absolute number or a "101"-style production code, checked against the upload's own title), then
  none. The show's name is taken off an upload's title wherever it appears (`place.words`).
  - Dates aren't title words: TVmaze titles soap episodes by date.
  - Years aren't absolute numbers.
  - "(Episode 2)" picks the second episode on a day with two.
  - A numbered upload whose title names another episode goes by the title.
- Specials: TVmaze gives them a type, not a season 0, and has no Smeg Ups for Red Dwarf. Here they're stored in
  season 0 in air-date order.
- Uploads kept as specials (`special: true`, placed as `special`; `programme_match.kept_as_special`):
  - a making-of of any programme;
  - anything about a favourite (`catalogue/lists/favourites.json`: Red Dwarf, the user's favourite). That covers Smeg
    Ups and Outs, behind the scenes, the BBC Video tapes and its whole 1988–2020 run, but never reactions, reviews,
    games or fan films (`NOT_THE_PROGRAMME`).
  - Bloopers, outtakes and behind the scenes of anything else are still turned away as extras: the user asked for
    caution there.
  - A channel shows specials only with its `specials` setting on (a v2 channel setting now); off by default.
- Red Dwarf is in `catalogue/lists/hand_programmes.json` (BBC Two), as it isn't in Wikipedia's lists. Classic now takes a show by its
  tagged network and years (1990–2005 inclusive-pre), so BBC Two keeps Red Dwarf's in-era and earlier series.
- "Red Dwarf IV: Byte One - Camille": a series number after the show's name narrows the title rule to that series, so
  a short title will do. "Byte", "volume" and "tape" aren't title words.
- Lookups are cached for good in `web_cache` (keys never include the TMDB key), one at a time with 0.6s (TVmaze) and
  0.3s (TMDB) pauses.
- The TMDB key is the `TMDB_API_KEY` user environment variable, also read from the Windows registry for shells
  started before it was set. Never put it in git or `web/.env`; that file is committed.
- Test data: real TVmaze and TMDB answers in `tools/tests/data/` (Red Dwarf, TNG, The Simpsons, Gargoyles, both
  DuckTales).
- TVmaze has gaps: Coronation Street has only about 10 episodes a year listed for 1990–2002, and Top Gear has no
  1977–2001 run. An upload that fits no episode stays unplaced (not scheduled), counted as a guess in completeness.

## Requesting programmes (`services/request.py`)

`python -I tools/catalogue.py request <list> --source human|recheck` acquires named titles from a flat list — only
the lines in that list (a strict allow-list; it never queries the DB for "what to do"). `requests.txt` is the
human wishlist. For each name it resolves show (TVmaze) and film (TMDB) independently, in parallel, and commits
only a single confident match: an **exact** name match beats a **loose** one across kinds (so "Red Dwarf" the show
beats "The Red Dwarf" the film), the passed-over one logged to `reports/function_reports/requests_resolved_check.txt`; a genuine
exact/exact tie, several in-era series, or UK/US versions divert to `reports/function_reports/requests_unresolved.txt` (nothing
committed — the owner edits and re-feeds). A line may end in a kind tag, `[TV]` or `[FILM]` (any case, e.g.
`Zulu (1964) [FILM]`): both services are still searched, but only that kind is
decided on, so a show/film tie resolves; within the kind the usual diverts hold, and nothing of that kind diverts
`unresolved` (never falls back to the other kind). On a `[FILM]` line a lone year is the release year (`(1995)` =
1995 only, and an exact-name film of that very year beats namesakes a year either side); elsewhere a lone year is a
run to 2005. Diverted lines go back as written (years, aliases, tag); the other kind's exact match is
noted in the check file with a line to request it too; a tagged line retires only its own kind (a wrong-kind earlier
title is noted, not removed); a hand id of the other kind is ignored. A list keeps a name once per kind, so
`Fargo [TV]` and `Fargo [FILM]` can sit side by side. Recheck and `keys_for` (tag, enrich, link-check, loudness)
honour the tag too. A resolved name is created/tagged/searched and marked `origin=requested`
even with no copy. `--source human` tags only the titles it touched (not the whole catalogue). `--source recheck`
takes a list of already-known titles and does the archive search only, stamping `links_checked_at`, leaving origin.
`catalogue/request_recurring.txt` (channels, recurring competitions) is out of scope — its own process later. Both
output files and `.agents/` are gitignored. Built from the library's retrieval steps (resolve, find, screen,
classify, place, link-check, tag, renown), one title at a time.

## Requesting by link (`services/link_request.py`; the link-request spec, finished and deleted 19 Nov 2026: this section is the record)

The owner can add a title by pasting an archive.org link, **from the back office only**: there's no list file and no
command (owner, 8 Nov 2026). `save_one(request, hand_map)` saves one request, or refuses it with a reason and writes
nothing.

- **The request** (`library/link_requests.py`): `LinkRequest(link, identifier, file, kind, listing, title, spot,
  labels, overrides, wikipedia)`. Kinds are show (a TVmaze listing and a series/episode), film (a TMDB id) and
  **event** (a match, a fight, a stand-up special, a concert). `check` tests every field offline against the lookups;
  first shown on folds through tag's network table ("Sky Box Office" is Sky One).
- **Events** (migration 15): kind `event`, an `events` row (listing ids, format), one season of episodes found by
  who and the date (`titles.event_fold`), never by number, so an earlier match renumbers the rest and the copies
  follow. A listed event (TMDB lists most stand-up specials as films: the owner overrides the kind) is tagged from
  its details; an unlisted one from the owner's values, rating `U*` and audience family guessed unless given.
  `library/kinds.py` `episodic` is "has episodes" (show or event); `kind == "show"` still means "a TV series with a
  TVmaze listing".
- **The file** (`steps/find_links.py`, `steps/files.py`): a link may name the file; an item of one playable video
  takes it; several ask for the file. It must play and be in English.
- **The title** (`library/link_titles.py`): built in memory (a held title loaded, not rebuilt, keeping its
  provenance), labelled by the tag rules, scored, Wikipedia best-effort, and checked by `library/schedulable.py`:
  anything the scheduler reads that's missing refuses the save.
- **One transaction:** item and file, link state, title, one copy with method `hand-link`, `loudness_check =
  false`, and an `owner_requests` row (the request as made, its labels as stored, its overrides). A repeat is `held`
  and changes nothing; a second upload of the same match adds a copy, not an episode.
- **The owner's values win:** the request's labels are written to `title_values` in the same transaction, naming the
  request (`hand-link` for an unlisted title's or event's own values, `hand` for an override), so a later `tag` keeps
  them.
- It never runs `retire`, `request`, `schedule` or `site`; the next `schedule` picks the title up.

## The back office (`backoffice/`, `web/backoffice/`)

A small website on the owner's machine for managing the catalogue. Its first page adds a title: by name, with its
copies searched for, or by link. (`catalogue/requests.txt` and `request` still work for any request, single or bulk.)

- **Start it when needed:** `python -I tools/catalogue.py backoffice` (`--no-browser` to just print the address). It
  builds the page if its build is missing or stale (`npm run build:backoffice` in `web/`, into `web/backoffice-dist/`,
  gitignored and never deployed), serves on 127.0.0.1 at any free port, and opens the browser. Ctrl+C stops it.
- **Safe on this machine only:** it binds to the loopback address; every request's `Host`, and every POST's `Origin`,
  must be its own address, and POSTs must be JSON. No login.
- **Nothing it does blocks a command:** a save takes no guard (one at a time in the server, one transaction each),
  and a copy search holds only `back office search` (one search at a time). Only `migrate-schema` running
  refuses them (409 naming it), and the form keeps what was typed.
- **Every choice comes from the database** (`/api/lookups`); the server checks every value again (the page's
  `rules.ts` and the server's `forms.py` share `web/backoffice/rules-cases.json`, so they can't drift).
- **The page's steps (back-office R7):** **find the title** first (one box over TVmaze and TMDB, `/api/find`; each
  candidate with its kind; held titles and events marked; "No results for your title, would you like to add
  manually?" only after a search that found nothing) → the form (the kind from the listing, which the owner may change;
  the labels worked out) → review (what's missing, linked to its field; every profile's channels and why each that
  won't take it says no, its films setting included; the button off while anything is missing).
- **A listed show or film:** "Add TV/Film information to the database and search for copies?" saves the title as a
  name request (`requested_via = name`, kept with no copy) and runs the request search for it
  (`services/request.request_one`, the same `retrieve`/`save_title` as the command) as a **background job**
  (`backoffice/jobs.py`: one at a time, under the `back office search` guard; the page asks `/api/jobs` once a second and
  shows its progress, then the episodes now with a copy by series). **A search asked for while one runs waits in a
  queue** (R7.10; every job: name requests, rechecks, item saves) and runs in the order asked, each taking the guard
  for its own run; the add page lists the searches under way with Cancel for a waiting one (`POST /api/job-cancel`),
  and "Add another title" moves on while this one waits. The same search again is the one already there; at most 50
  wait; the queue lives in the server, so stopping the back office drops the searches not yet run. Nothing found: "Unable to find copies, do you
  have a link you would like to attach to this programme data?" opens the link box for the now-held title.
- **The link is part of the form** for an event, a title added by hand (any kind: an unlisted show is
  `name:<name_key>` with its series and episode typed, a film `film:<slug>-<year>`), and a replace: the item, its
  videos, a player, "Plays" and "Language", then where the copy goes. One save through `save_one`.
- **A held title** opens "Already held": "Search for more copies?" (`request.recheck_one` as a job, as `--source
  recheck` does) and, for one from a listing, "Wrong title?".
- **Overrides:** a changed worked-out field is marked, with "worked out: …" and "Put back". Save with overrides opens
  a prompt listing each ("Rating has been overridden: 15, worked out as PG."): **Y** saves; **N** or Escape sends
  nothing and puts every overridden field back. For a listed title only the overridden labels are sent, so the
  listing's values are never stored as the owner's.
- **Replacing a wrong title:** "Wrong title?" on a held candidate, then pick the right listing; Save becomes "Replace
  and save" and its prompt says what goes (the title, its episodes and copies; files and archive items stay). The
  delete and the save are one transaction (`save_one(..., replacing=key)`).
- **The import rule:** the back office is a second front door: it may import services (it calls `save_one`), and
  only `cli.py` imports it (`test_import_graph`).

### Titles (`titles.html`; title-values spec)

The back office's second page, reached from the add page's header and each held title's "Edit" link
(`titles.html?key=…`). It opens on a report of every held title, after the site's catalogue page
(`values/report.ts`: one `GET /api/titles` load, then a search over names, genres and subjects, kind chips, "With your
values", "Guessed ratings" and "No first channel" chips, sortable columns, a tab per letter over 150 rows; **Added** (when
requested, else its first copy placed: worked out, not stored) and **Last copy** sort newest first and show the 150
newest across every letter, for reviewing what's just come in); Edit opens a
title, "Back to results" returns. Each label shows the rules' value, the owner's (with when it was set and "Clear") and
a note box; series ratings, and specials marked by episode (`1x3`). Save opens the same prompt, a line per
change ("Rating: cleared, back to PG as worked out."): **Y** sends, **N** or Escape puts every change back.
`GET /api/title` gives the labels, the worked-out ones and the values; `POST /api/title-values` (`{key, set, clear,
notes}`) checks each value (422 by field), then writes and tags the title again in one transaction
(`services/title_values.save`). Like a save it takes no run guard, refused only while a schema command runs.

- **Episodes** are one collapsible block per series (drawn only when opened: soaps): the series rated as a whole, and
  each episode special, regular or as listed, with its **copies** (each archive.org upload, linked, with its state).
  **Delete** marks a copy wrong after a prompt (warning when it's the spot's last copy that plays; reversible, and a
  displaced sibling is revived: `viewer_reports.mark_copy_wrong`, via `POST /api/copy-wrong`). **Replace** takes
  another archive.org link (its item looked up, the video chosen if several), saves it through `save_one` to the same
  spot (`POST /api/copy-replace`: `replacement_form` builds the request from the held title), then marks the old copy
  wrong; a refusal changes nothing. Copies on no episode (and a film's) are listed apart.
- **Add a link** (item-links R1): an episode (or a film) with no usable copy offers it, the same box as Replace;
  `POST /api/copy-add` saves it through `save_one` on that spot (`spot_form`, which `replacement_form` uses too).
- **Add a whole item** (item-links R2, R3; shows and films): paste an archive.org item and `request.item_preview`
  reads it as the copy search does (`classify_found`, `place.placements`, `place.plan_copies`, nothing written, no
  link checks): a row per video with where it goes, how it was placed, and add / replace (a weaker copy outranked) /
  kept (a usable copy already there) / held / unplaced. Kept and unplaced rows start skipped; the owner moves a row to
  another episode (`hand-link`), skips it, or picks "use this instead" on a kept one; two on one episode clash and hold
  Save back (`values/item.ts`). Save runs `request.item_save` as a job (`POST /api/item-save`, the "back office search"
  guard): each video link-checked, then one transaction (the item, every row's file and link state, a copy per row that
  plays and is in English, an `owner_requests` row `via` item, migration 20, and the title tagged), what failed left out
  with why; the API then marks wrong the copies chosen "instead". Events keep one link per night.
  **Link-request stage 2** (`library/steps/whole_item.py`, 16 Nov 2026): a whole item is placed and checked without its
  description or a date found in it (`for_placing`), so a bundle described "aired from 27 December 1988" doesn't put
  every file on that day or hide each file's own number (`E08` goes on episode 8; a gap stays a gap; a number past the
  run is unplaced, never shifted onto a special). Only when the copy search's classifier finds nothing in the item
  (owner's choice) is it **read as vouched for** (`vouched_entries`): a show's every video, a film's each of 40 minutes
  or more (the Batman Beyond fan edit), with no name or collection checks; plays and English are still checked on save.
  Formal archive.org collections were dropped (paste each member item). Tests: `test_whole_item.py`, on archive.org's
  real answers for the Barney bundle and the Batman edit (`tools/tests/data/archive_link_items.json`).
- **The Wikipedia link** is a value too (`wikipedia_link`, migration 19 widened the table's CHECK): set, or `""` for
  none, it's written onto `titles.wikipedia_link` (`titles.set_wikipedia_link`) and `enrich` leaves the title alone;
  cleared, it goes back to what enrich finds. Not a label: tag reads `title_values.labels_of`.
- **The save prompt warns** of every field left blank (genres, first shown on, countries, rating, audience, format,
  Wikipedia link: `blankWarnings`).

### Excluded uploads (`excluded.html`)

The owner's "never use this upload" is a row in `upload_excludes` (migration 21; owner `store/upload_excludes.py`), one
per archive.org identifier, with why, when, its source (`hand`, or `file` for the 218 moved in from
`catalogue/corrections/uploads.json` by migration 22) and a note. Every copy search reads them before it fetches
anything (`request.excluded_overrides()`, into `screen` and `classify_found`); "Add a whole item" and a request by link
refuse an excluded upload ("excluded by you: … (lift it on the Excluded page first)").

- **The Excluded page**, the back office's third: every exclude with a search, a box to exclude one by link (asked
  first, naming the copies it marks wrong), and Lift (asked first). Lifting changes no copy.
- **Delete on the Titles page** has "Never use this upload for any title" with a reason: it excludes the upload and
  marks **every** live copy of it wrong, each spot revived, in one transaction (`services/upload_excludes.exclude`,
  `POST /api/exclude`; never reviving another copy of the same upload).
- uploads.json's field fixes, `include`, `nsfw` and `broken` retired with it (none was in use); migration 22 moved
  its excludes in, and the file is gone.

### Backups (`services/backup.py`)

The owner's requests are rows in `owner_requests`, not files in git, so the whole database is backed up:
`python -I tools/catalogue.py backup [--keep N]`.

- Backups go in `REWIND_BACKUP_DIR`, else `%OneDrive%\rewindbox backups`, named `rewind-<UTC yyyymmddThhmmssZ>.db`.
  With neither, it stops and says to set `REWIND_BACKUP_DIR`.
- SQLite's online backup (`store/connect.copy_to`), so it takes no guard and other commands carry on; the copy
  is checked (`PRAGMA integrity_check`) as a `.partial` and only renamed once sound. The newest N (7) are kept.
- The back office shows when the last backup was made and how many saves have been made since.
- **Migrations** (`store/migrations.py`): a schema change runs on `migrate-schema`; a data correction shows its
  plan (`--plan`) and runs with `--yes`, after an automatic backup beside the database (the newest 3 kept). Corrections
  5–22 are **retired** (17 Nov 2026): their numbers and names stay, their code (and `import-legacy`, and the
  `compare` report) is gone. A database older than 22 is refused with what to do: restore a backup at 22 or later.
  A new database records every correction without running it.
- **To restore:** stop everything that uses the database (the back office, any command), copy a backup over
  `%LOCALAPPDATA%\rewindbox\rewind.db` (delete any `rewind.db-wal` and `rewind.db-shm` beside it first), or point
  `REWIND_DATABASE` at the backup. Then `migrate-schema` if the code has moved on since.

## Viewer reports (`web/src/tv/report.ts`, `web/functions/api/report.ts`, `services/viewer_reports.py`)

- "Report Issue" sits at the foot of P301 with a fixed list (`REASONS` in `web/src/lib/reports.ts`, mirrored in
  `services/viewer_reports.py`), sent as `"reason:detail"`. The type buttons stay visible; picking one shows its
  detail options beneath (the active type highlighted), picking another swaps them — no back button, no prompt text.
  - Broken: no video, no sound, freezes, never loads, errors
  - Incorrect data: title, description, tags, rating
  - Quality: sound, image, data
  - NSFW: nudity, swearing, gore, horror
  - Site: player, controls, navigation, profiles

  It sends id, file, profile, channel, report and video_timestamp (seconds into the file). One report per video per
  tab (`sessionStorage`); after sending, the button says "Reported :)". The user cleared the old reasons' reports
  (November 2026): there's no backward compatibility to keep.
- The site is still static: the one Pages Function `POST /api/report` stores reports in D1 (`rewind-reports`,
  `web/reports-schema.sql`, binding in `web/wrangler.toml`). It checks the Origin, a Cloudflare Turnstile token
  (site key in `web/.env`, `TURNSTILE_SECRET` as a Pages secret), the fields, per-sender limits (6 an hour, 20 a
  day, one per video), and a site-wide 1000 a day. Senders are a salted daily hash of the IP; no address is kept.
- **No report changes anything on its own** (owner, 12 Nov 2026: the old automatic actions after `AUTO_AFTER` viewers
  are gone, and so is `reports/function_reports/reports.html`). `python -I tools/catalogue.py viewer-reports` only pulls
  new rows with wrangler and keeps them, open (`services/viewer_reports.pull_reports`).
- **The back office's Reports page** (`reports.html`, `src/viewer-reports/page.ts`) is where they're reviewed and resolved:
  every upload reported, open first, by reason, with its marks (removed, NSFW, level) and the copies it plays as;
  filters Open / Resolved / All and a search. **Get new reports** (`POST /api/reports-pull`), **Check the file** and
  **Measure the sound** (`/api/report-check`, `/api/report-measure`) are background jobs in the back office's queue and
  write nothing; a measurement is kept in the server (`api._measured`) for **Set the level**. Resolving
  (`POST /api/report-resolve`, `viewer_reports.resolve`, asked first Y/N) acts on one upload's open reports of one
  reason: `remove` (file marked broken), `nsfw`, `level`, `wrong` (one chosen copy marked wrong, its spot revived,
  logged to `copy_revives.tsv`) or `dismiss`; the change and the reports' outcome are one transaction. Then `schedule`
  and deploy.

## rewind[VHS], the video shop (spec `.kiro/specs/rewind-video/`)

A video shop beside the TV: shelves of films new every Friday at 00:00 UK time, the same for everyone; a viewer rents
one and watches it on a VCR at their own pace. Separate from the profiles.

- `python -I tools/catalogue.py vhs-schedule` (`services/vhs_schedule.py`, `library/vhs.py`) plans the weeks into
  `vhs_shelves` (migration 28; owner `store/vhs_shelves.py`) and writes `web/public/vhs/` (`shelves.json`,
  `films.json`, `preroll.json`; not committed). Each rating's films are a shuffled queue, and **each rating gets a
  share of the week in proportion to its stock** (`vhs.per_week`: enough to show them all in a year, at least 2;
  owner, 19 Nov 2026: U 2, PG 3, 12 4, 15 7, 18 2 = 18 a week), so every film is shown about once a year. **The site
  carries a year** (`YEAR`, 52 weeks with the current one; it was every cycle's end, 113 weeks). **A week that has
  begun is never changed**, later weeks are planned again each run (new films join the end of their queue, a film with
  no playable copy leaves; one on a week begun shows "Out of stock"). Weeks are kept by title key, not id.
- **Seasons** (`vhs.SEASONS`, owner 19 Nov 2026): Valentine's (the week of 14 Feb, Romance), Easter (Good Friday to
  Easter Monday, Family and Fantasy, U/PG/12 only), Summer Blockbusters (20 Jul to 31 Aug, half of each shelf: Action
  & Adventure, Science Fiction, Superhero), **Spooktober** (all of October, Halloween-tagged then Horror and
  Supernatural) and Christmas (all of December, Christmas-tagged then Family). A week is in season when its Monday
  falls in the window or it holds the key day (14 Feb, Easter Sunday, 31 Oct, 25 Dec). A film tagged Christmas or
  Halloween is **held for its season** (never shown otherwise); a genre film is taken from the queue first, else the
  longest unseen, never one shown in the last 26 weeks (`SEASON_GAP`). shelves.json gives a season week its `season`
  and `picks`; the shop puts up the season's sign and stickers the picks (`video/shop.ts` `SEASON_SIGNS`), and the
  season's shapes fall behind the shelves (`lib/falling.ts`, shared with the site's seasons: snowflakes, bats, hearts, eggs, suns, our own SVGs in
  the season's colour, faded out two-thirds of the way down; none with less motion). **Preview a season** with
  `video.html?season=christmas` (valentines, easter, summer, spooktober): the sign and the shapes over this week's
  films, so no stickers. Adding a season is one `Season(...)` line, a sign, a shape and a preview name.
- UK time is worked out in `library/vhs` (`friday_start`), not `zoneinfo`: there's no `tzdata` on this machine.
- **Every tape opens with "You Wouldn't Steal a Car"** (archive.org `piac_psa`; `library/vhs.OPENER`, `opener` in
  preroll.json), before the warning card.
- **Trailers** (phase 2): `python -I tools/catalogue.py trailers --years 1985-2010` (`services/trailers.py`,
  `library/trailers.py`, `steps/find.find_trailers`) finds trailers of their era a year at a time, rates each by its
  film (held title, TMDB GB, TMDB US, else 15), link-checks and saves them (kind `trailer`, `trailers` table); it never
  touches an upload already held as something else. **A trailer is kept only for a film TMDB knows** (owner, 12 Nov
  2026: the first run's unmatched 1,575 were mostly games, demos and promotions); TMDB out of reach fails the upload,
  to be retried. A failed search or upload is noted and the run carries on; the report is written however it ends.
  Report: `reports/function_reports/trailers.txt`. Then `loudness`, `vhs-schedule`, deploy.
- `trailers --recheck` judges the trailers held again by today's rules, from the stored archive.org metadata, and
  writes a plan (`reports/function_reports/trailers_recheck.txt`); `--recheck --yes` applies it (a removed trailer's
  file goes too, so `loudness` skips it, and an emptied upload is turned away with why). Applied 12 Nov 2026: 2,704 ->
  1,152 (U 111, PG 155, 12 112, 15 678, 18 96).
- The pre-roll pool: single British adverts (10–90s, up to 40 a year), **Looney Tunes** cartoons from before 1985 of
  10 minutes or less (`PREROLL_CARTOONS`, by title key; owner's choice: Looney Tunes only), and trailers (the
  `trailers` table, owner `store/trailers.py`, filled by the `trailers` service below; reels of several trailers in
  one file are turned away: task 14 closed, none found had a timed listing). The page chooses a
  tape's pre-roll at rent time: trailers for films from the film's year to 5 years on, rated no higher than the film,
  up to 3; a cartoon when none suit; adverts suitable for children before a U or PG film.
- The pages: **`video.html`** (the shop, no teletext bar: three groups, U+PG, 12+15 and 18, each made up to whole shelves of nine boxes (a group with more films takes another shelf beneath: 12+15, at 11 a week, takes two, so four shelves) with empty
  "Rented"/"Out of stock" cases and a snack reminder; a box's back opens beneath its shelf, Rent) and
  **`vhs.html`** (the VCR: `src/vhs/deck.ts` plays the tape piece by piece with one `<video>`; ◀◀ 5m, ◀ 30s, 30s ▶,
  5m ▶▶ behind scan lines; Rewind; Eject, as big square buttons on a row of their own; Eject asks "Be kind, rewind!" and only
  takes the tape out, then **Return tape to store** at the foot of P301 takes it back). With a tape out, `video.html` goes straight to the VCR. **A tape still out when the shelves change is taken back**
  (owner, 16 Nov 2026; `rental.collectOverdue`): the shop or the VCR, whichever opens first, collects it, kept place
  and all, and the shop shows "Overdue!" once with a joke late fee (`LATE_FEE_A_DAY`, £1.50 a day; nothing is charged). The rental lives in `localStorage` (`rewind.vhs`,
  `lib/rental.ts`): one tape out, and a tape returned unrewound keeps its place for next time. A new rental may come unrewound from the
  last renter, at the credits (`unrewoundChance`: 10% a day into the week, 60% at most; "NOT REWOUND!").
- The VCR's sounds (`src/vhs/sounds.ts`, `src/assets/sounds/`, trimmed and levelled from the owner's WAVs): the tape
  going in on a new rental's first Play (`inserted` on the tape), the eject once it's confirmed, and the rewind's whirr
  (faded out when the counter reaches the start). They follow Customise's site sounds and the VCR's volume and mute.
  The VCR's controls are two rows: the deck's seven square buttons, then a row like the TV's (mute, volume, V−/V+,
  the counter, and the TV's Standard / Large / Full screen through `tv/size.ts`; S and F keys).
- Report Issue on the VCR sends **profile `vhs`, channel 0** (no D1 change); `parseReport` only allows the two
  together, and `viewer-reports` names them "VHS".

## Games: Quickfire, Which came first? and No Signal (`games.html` P500, `quiz.html` P501, `first.html` P502, `hangman.html` P503; spec `.kiro/specs/teletext-games/`)

P500 lists the teletext games; P501 is **Quickfire**, an original teletext quiz in the spirit of the 90s teletext
quizzes (not Bamboozle's name, look or characters). P502 is **Which came first?** and P503 **No Signal**, hangman for a
show, a film or an actor. All three built 17 Nov 2026.

- **Two commands, one job each.** `python -I tools/catalogue.py trivia --tags era:1990s,topic:british-tv`
  (`services/trivia.py`, `library/sources/trivia_api.py`) asks The Trivia API (no key; **CC BY-NC 4.0**, credited at the
  foot of P501) for 50 questions a tag at a time, until `--draws` (20) answers in a row bring nothing new, and keeps
  those of the era (`library/quiz.suits_era`: no `era:2010s`/`2020s` tag, no year after 2005, not niche, four answers)
  in `trivia_questions`. It's network and the owner's call. `quiz` (`services/quiz.py`) gathers the trivia held and the
  questions the catalogue makes (`library/quiz_pool.gather`), leaves out the owner's strikes, plans each UK day's ten
  into `quiz_days` from tomorrow to `--days` (28) ahead (**a day begun never changes**; nothing repeats within 60 days;
  six catalogue and four trivia, made up from the other when short), and writes `web/public/games/` (not committed):
  `quiz_days.json` (yesterday on, each day with its `starts`/`ends` UTC instants), `quiz_pool_N.json` in 250s with
  `quiz_pool.json` naming them, and `first_pool.json` for phase 2. `publish` runs `quiz` after `site`.
- **Questions from the catalogue** (`library/quiz.catalogue_questions`), made fresh each run, never stored: which
  channel first showed it (the six UK channels only), the year a show began (1984–2005), a film's year, which show had
  an episode called '…' (a distinctive title only that show has), and "Which programme is this?" from the summary's
  first sentence with the name taken out. Only shows and films with something to watch, never rated 18; wrong answers
  are alike titles (same kind, nearest in year). Every choice is seeded by the question's id
  (`cat:<kind>:<key>[:SxN]`; trivia `tta:<id>`), so the same catalogue makes the same question.
- **Tables** (migration 33, owner `store/quiz.py`): `trivia_questions`, `quiz_days` (each question kept whole, JSON),
  `quiz_strikes` (by question id, set on the back office's **Quiz** page, `services/quiz_strikes.py`, `/api/quiz`,
  `/api/quiz-strike`, `/api/quiz-lift`; a strike reaches the next `quiz`).
- **UK days** come from `library/uk_time.py` (BST without `zoneinfo`; the video shop uses it too). The page never works
  out time zones: it picks the day whose `starts`/`ends` hold now (`games/quiz/game.dayAt`).
- **The game** (`src/games/quiz/game.ts`, pure; `store.ts`; `main.ts` draws): four answers on the colour keys (red A,
  green B, yellow C, blue D; the keys A–D, a click or a tap; digits stay teletext page numbers), three lives, 10 points
  × the run of right answers, **R** reveals a hint for half, no timer. Today's quiz is one go a day, saved after each
  answer (`quiz:today`, so a game left halfway counts), with a result line to copy; practice runs until the lives are
  gone, not repeating the last 200 asked (`quiz:seen`), best score `quiz:best`. Its main button uses the theme's button
  colours (a colour of its own failed contrast on some themes).
- **Which came first?** (`src/games/first/`): two titles from `first_pool.json` (written by `quiz`), never of one year;
  pick the earlier (A/← red, B/→ green, or a tap); a right pick keeps it against a new challenger, a wrong one ends the
  run; a title isn't drawn again until 50 others have been; best run `first:best`. Both years show 1.5s after a pick
  (with less motion, NEXT moves on).
- **No Signal** (`src/games/hangman/`, `library/hangman.py`): guess a show, film or actor a letter at a time (A–Z keys or
  the on-screen keyboard; accents fold, so É is E; spaces, digits and punctuation show). Each wrong letter snows over a
  band of our own test card (`picture.ts`; not any broadcaster's), the seventh is NO SIGNAL. **?** shows the clue for
  half (R is a letter here). Scores 10 per wrong letter left. Today's five (two shows, two films, an actor; `quiz` plans
  them into `hangman_days`, migration 34, owner `store/quiz.py`, none whose answer is in that day's Quickfire), one go a
  day (`hangman:today`, saved from the start); practice until three are lost. `quiz` writes `hangman_days.json` and
  `hangman_pool_N.json` in 500s. Puzzle ids `hm:<kind>:<key or folded name>`, struck on the back office's Quiz page
  (source "No Signal") like questions. Answers: 4–30 letters, at most 5 words, A–Z once accents are off.
- **The cast, for No Signal's actors** (`cast LIST | --keys K…`, `services/cast.py`, owner `store/cast.py`:
  `title_cast`, `cast_lookups`, migration 34): a strict list in, each show's or film's top 10 cast from TMDB (a film's
  credits, a show's `aggregate_credits` across its whole run, so a revival's cast can appear: strike one that doesn't
  belong), cached for good, saved title by title; report `cast.txt`. `data-reports cast-missing` writes the list of the
  games' titles (held, something to watch, not 18) with a TMDB id and no cast looked up: feed it to `cast`. `request`
  doesn't fetch cast (no steps added to it): run `cast-missing` then `cast` after new requests. An actor is a puzzle if
  billed top 5 in two of the games' titles in the better-known half, or top 3 in one of the best-known quarter (owner,
  17 Nov 2026: the looser rule let in too many unknowns; 1,221 actors now); the clue names their two
  best-known titles.
- e2e: `e2e/games.spec.ts` against `e2e/fixtures/public/games/` (written by `make.ts`); all three games are in the a11y
  and theme checks (`support/axe.ts`). The games' days come from `src/games/days.ts` (`dayAt`, `ukDate`).

## rewind[pc] (`pc.html`, P600; the pc-tab spec, finished and deleted 17 Nov 2026: this section is the record)

A beige CRT monitor between two speakers, showing a Windows 95 desktop of our own programs, a Flash folder and MS-DOS
games. Each game
is run by **archive.org's own emulator loader** (the Emularity, GPL) in a same-origin `srcdoc` frame of ours (`pc/emulator.ts`), not archive.org's embed page. Every
file it needs has CORS: `loader.js` from `emularity-config.ux-b.archive.org`, the engine from
`emularity-engine.ux-b.archive.org`, each game's metadata and zip from `cors.archive.org/cors/<id>/…`. The embed was
dropped (17 Nov 2026) because it's always silent (the loader mutes on archive.org's host unless an `unmute` cookie is
set, and the embed's path can't read the one archive.org sets) and fixes its canvas at 640×480 (a black bar in a wider
frame). All three stages are built (17 Nov 2026), with a desktop case under the monitor.

- **The list** is `web/src/pc/games.json` (`{id, name, year, size, run, keys, keysFrom}`), kept by hand: the owner asks Claude to add
  or remove a game. Only items with `emulator: dosbox` (MS-DOS only, owner's rule, so they load in a reasonable time)
  and a small download (Fallout's 566 MB was turned away); `size` is the emulator zip's bytes from the item's
  metadata, `run` the program the cover shows. `games.test.ts` checks it. No rule for violent games.
- **Keys** (owner, 17 Nov 2026: hard to know WASD, arrows or the number pad, or what fires or opens): each game's
  `keys` (`[key, what it does]` pairs) show on the DOS cover's start screen and in a Win95 **Keys** box from the **?**
  on the game's title bar. They come from the game itself where it says (its readme, help text in its files, read from
  the zip; `keysFrom` says which), else its standard default keys. Check archive.org's description too: the Prince of
  Persia upload is modded to Enter in place of Shift. A new game needs its keys found the same way.
- **Desktop** (`pc/main.ts`): icons are `archive.org/services/img/<id>`; a click selects, a double-click, Enter or a
  touch tap opens. One game window at a time; closing removes the frame, which ends the game. The foot says "Runs on
  archive.org", linked. The window is sized for a 4:3 picture from the screen's height (container units); the canvas
  is scaled to fit with `object-fit: contain` over the loader's fixed size.
- **The DOS cover** (`pc/cover.ts`) hides the loader's splash: boot lines scroll, then the loader's own progress (read
  from its hidden splash screen) in capitals. The loader's `before_run` says the game is running: it's muted and the
  cover shows "PRESS ANY KEY TO START"; a key or a click lifts it, unmutes (resuming the audio context within the
  viewer's gesture, and again at the frame's first key or click), and focuses the game. A failed load shows the
  loader's reason and a link to play it on archive.org; after 45s still loading, a note offers that link too.
- **The case and power:** the monitor and both speakers sit on a beige 486 case, wider than them all (floppy drive,
  power and HDD lights, power button; 164px tall, 124px on a phone).
  The drive and disk lights flicker while a game loads (`.pc.busy`). Power off closes any game, the picture shrinks to
  a line (`.pc.off`, `.tube`) and the screen is made `inert`; on brings the desktop back.
- **The speakers** (owner, 19 Nov 2026; `pc/sound.ts`, `pc/speakers.ts`): a beige speaker either side of the monitor
  (under it, on their sides, below 900px); the right one has a volume knob (`role="slider"`: drag it up or right,
  scroll it, arrow keys, Page Up/Down, Home/End, 5 a step) and a Mute button with a light, M muting from the desktop.
  Kept in `localStorage` `rewind.pc.sound` (`{volume, muted}`, default 60, not muted). **How the game is turned
  down:** archive.org's loader gives DOSBox an `SDL2.audioContext` and SDL connects its sound to that context's
  `destination`; before the game starts, `gainRoute` wraps the frame's `AudioNode.prototype.connect` so anything
  connected straight to a context's speakers goes through a GainNode of ours (one per context), set to
  `gainOf` (the knob's square, 0 muted). The loader's own mute (suspending the context) still holds the sound until
  the cover's prompt. Separate from Customise's site sounds (those are the set's own noises).
- **Our own programs** (owner, 19 Nov 2026; `pc/programs.ts`): **Minefield** and **Doodle**, original versions (our
  own names, SVG icons, art and level names, not copies of Microsoft's), first on the desktop and in Start. They open
  in the same window as a game (`.window.program`: grey inside, no keyboard note; one window at a time, so opening
  one closes a game), with their keys in the ? box ("From Rewind 95"). Each is pure logic with tests plus a window:
  - **Minefield** (`mines.ts`, `minesApp.ts`): Easy 9×9/10, Medium 16×16/40, Hard 16×30/99; the first square opened
    is never a mine nor next to one; an empty square opens its neighbours; an opened number with its flags down
    clears round it; mines-left and seconds in red three-digit displays. A click or tap opens; a right click, a long
    press (450ms) or **Flag** mode flags; keys: arrows, Space/Enter, F, N. The field is a `role="grid"` with a
    roving tabindex, each square labelled ("row 2, column 3: flagged").
  - **Doodle** (`paint.ts`, `paintApp.ts`): a 320×200 picture of crisp pixels (a `Uint32Array`, put on a canvas
    scaled to fit), pencil, brush, eraser, line, box, ring and fill (edges, not corners), four pen sizes, the sixteen
    colours, Undo (30 back, Ctrl+Z), New, and Save (a PNG download, `doodle.png`). Mouse, pen or finger; or the keys:
    arrows move a cursor (Shift ten), Space puts the pen down and lifts it (a shape's two corners), Escape drops a
    shape, P B E L X O F the tools, [ ] the size, , . the colour. Nothing is kept: closing loses the picture.
- **The Flash folder** (owner, 19 Nov 2026; `pc/flash.json`, `flash.ts`, `flashCover.ts`): a folder icon of ours on
  the desktop (and in Start) opening a window of Flash cartoons, toys and games from archive.org's Flash collections
  (`softwarelibrary_flash`, about 21,000 items). They run through the **same loader**: archive.org's Flash items say
  `emulator: ruffle-swf`, and the loader's Ruffle path fetches the one `.swf` and plays it in Ruffle, which takes our
  canvas's place (keeping `id="canvas"`, so `emulator.ts` finds it again for focus). The list is kept by hand like
  `games.json` (`{id, name, year, kind: cartoon|toy|game, size, keys, keysFrom}`, 1990–2005), because the collections
  hold adult items (`softwarelibrary_mature`, adult Newgrounds uploads): check each new one (one `.swf`, its year, what
  it is). First nine: Badgers, Peanut Butter Jelly Time, Yatta, Joe Cartoon's 3 Drunk Flies, Frog in a Blender and
  Micro-Gerbil, Alien Hominid (the Newgrounds original, `59593-alien-booya`, whose description gives its keys),
  Xiao Xiao No. 4, Stick RPG (its description warns of drug use and swearing; the owner's call). Ruffle plays at once,
  so `before_run` pauses the player and the cover's start plays it. The cover is a plug-in box of the time (the name,
  a loading bar from the loader's real progress, `flash.loaded`, then CLICK TO PLAY and the keys), and the frame draws
  Flash smooth, not pixelated (`frameDoc('smooth')`). The sound goes through the speakers' gain route like DOSBox's
  (Ruffle's Web Audio is in the frame); the route also resumes any context a browser held back. Not yet seen running
  in a browser: the e2e is fenced off from archive.org, so it checks the folder, the window and the failure message.
- **Start menu:** our programs, the Flash folder, the games, then **Shut Down...**, which closes any game and shows
  "It's now safe to turn off your computer" until the power button is pressed.
- **Maximise** (the window's □, or a double-click on its title bar) fills the screen above the taskbar and stays for
  the next game. **Full screen** (the monitor chin's button, or F with no game open) puts the screen itself in the
  Fullscreen API, or `.fill` where a browser refuses it, as the TV does; Escape leaves. On a touch screen a game's
  window says "Best with a keyboard" (`.phone-note`, a `hover: none` media query).
- **The boot** (`pc/boot.ts`, owner: "a very quick microstar bios screen that quickly loads win95"): about 3s, a BIOS
  screen (our own board and BIOS names, in that style; memory counting to 16384K, the drives found, "Press DEL to enter
  SETUP"), "Starting Windows 95...", a Rewind 95 splash, then the desktop. It runs on the first visit in a tab
  (`sessionStorage` `rewind.pc.booted`) and at every power on, never with less motion; a key or a click skips it.
- **End-to-end:** `e2e/pc.spec.ts` (the boot, a game's window, its Keys box, maximise, the speakers, Minefield,
  Doodle, the Flash folder, Start, Shut Down, the power).
  The e2e fence answers archive.org's subdomains with 404s too, so a game there says its emulator didn't load.
- Presets are off here (it's not in the Teletext menu); the logo reads rewind[pc] (`build/partials.BRANDS`).
- No Report Issue on the PC.

## Open issues and ideas

- **To do: serve titles from an endpoint rather than static files, before the catalogue outgrows them.** Each
  title's page is a file (`web/public/titles/`), about 2,170 files and 18 MB now, the largest a soap's at 1.1 MB.
  Cloudflare Pages allows 20,000 files per deploy and 25 MB per file, and every `tag` changes and re-uploads them
  all. When the catalogue nears about 10,000 titles, or a page nears 5 MB, move title data into D1 (or R2) and
  serve it from Pages Functions (`/api/title?t=…`, and a paged `/api/catalogue`), as reports already are. Soaps'
  episode lists could also be loaded a year at a time.
- Wrong matches (checked 16 Nov 2026): **Doug**'s 56 live copies are all other Dougs (Doug Batchelor's sermons,
  Doug Furnas's wrestling, Doug Christie, Doug Wead), none placed; **This Week** has one American programme
  (copy 6752) among 45 genuine BBC recordings of 2010–13. Those 57 uploads were excluded (owner's go-ahead, after a
  backup): Doug has no copy now, This Week 45. **Click** is fine: its placed copies are genuine 2013–17 BBC News recordings on the right day.
  148 shows have uploads that couldn't be put to episodes (Live & Kicking's "Live & Kicking: 00"), so their
  completeness is a guess.

- The news pool is thin (about 29 editions), and there's none for CBBC (Newsround is held, with no copy found).
- Short files are caught by `loudness` now (16 Nov 2026), but only as files are measured: the 32,134 measured
  before keep no length. Files `loudness` couldn't open (no level **and** no length: ffmpeg prints a file's length
  whenever it opens it, so these are archive.org out of reach, timeouts or files gone, not short files) are never
  tried again on their own: `data-reports loudness-unreadable` lists those on live copies, one `identifier/file` a
  line, and `loudness --files LIST` measures exactly those again (owner's go-ahead, 19 Nov 2026: 2,947 files).
