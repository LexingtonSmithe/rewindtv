# Tagged catalogue and configurable profiles: tasks

Design: [design.md](design.md). Requirements: [requirements.md](requirements.md).

Phase 1 is broken into tasks below. Phases 2–6 are outlined, and get their own tasks when each one starts, with what
earlier phases taught.

Every task ends with the checks passing (`python -m pytest`, `python -m ruff check tools`, and for site changes
`cd web && npm run typecheck && npm run lint && npm test`). Nothing in phase 1 changes a schedule.

## Phase 1: Match (R1, R2.1, R6.1)

Shows, seasons and episodes from TVmaze and TMDB, and each upload matched to its episode. Report only.

- [x] 1. Tables for shows, seasons, episodes and matches
  - Add `shows`, `seasons`, `episodes` and `matches` to `SCHEMA` in `tools/rewind/db.py` (design 2.2), created
    alongside the existing tables, so existing databases gain them on next open.
  - Functions to replace a show with its seasons and episodes in one transaction, to load them all, and to save and
    load matches. `save_items` must leave the new tables alone.
  - Tests in `tools/tests/test_db.py`: create, replace, load; `save_items` doesn't touch them.
  - _Requirements: R1.1, R10.1_

- [x] 2. Hand corrections file for shows
  - `catalogue/shows.json` (in git), keyed by show name: `tvmaze` (an id, or `null` for "not on TVmaze"), `tmdb`,
    and room for later phases' labels. Starts with a `_help` entry like `overrides.json`.
  - A loader in a new `tools/rewind/listings_tv.py` that folds names the way `norm`/`fold` do.
  - _Requirements: R1.6, R10.3_

- [x] 3. TVmaze and TMDB lookups, cached and polite
  - In `listings_tv.py`:
    - TVmaze: search shows by name; fetch a show with its seasons and episodes, specials included.
    - TMDB: find a show by TVmaze's IMDb or TheTVDB id; search by name and first-air year; fetch content ratings.
      Search films by title and year, and fetch release certifications.
  - Each answer is cached in `web_cache` for good (like `summaries.cached`), and asked one at a time with a pause:
    0.6s for TVmaze, 0.3s for TMDB. Rate limiting (429) waits and retries; other failures aren't cached.
  - The TMDB key is read from the `TMDB_API_KEY` environment variable, and never logged or cached. Without it the TMDB
    steps are skipped, with one warning.
  - Tests use saved answers (Red Dwarf, Star Trek: TNG, The Simpsons, Gargoyles, DuckTales 1987 and 2017) in
    `tools/tests/data/`, with no network.
  - _Requirements: R1.2, R10.2_

- [x] 4. Which shows to match, and to which version
  - Collect every programme the catalogue has episodes of: an episode item's `programme` (Classic's and profile
    programmes'). Also take each one's upload years: the earliest and latest year in its items.
  - For each, choose the TVmaze show (design 3.1):
    - names match after folding;
    - it began no later than the latest upload year;
    - it's the one that began closest to the earliest upload year.
    - A `shows.json` entry wins over all of these.
  - Then TMDB by TVmaze's external ids, else by name and year.
  - Tests: DuckTales uploads from 1987–1990 pick the 1987 show and not 2017; a `shows.json` id wins; a `null` means
    unmatched.
  - _Requirements: R1.2, R1.6_

- [x] 5. Seasons, years and specials
  - From a TVmaze show, build its seasons: number, first regular episode's date, year and decade.
  - TVmaze doesn't put specials in a season 0. It gives them the season they aired in, no episode number, and the
    type `significant_special` or `insignificant_special` (checked on the recorded answers). Season 0 here holds
    them, numbered in air-date order, each keeping the season it aired in.
  - Build its episodes: season, number, title, air date, special or not, TVmaze id. The show's first and last years
    and its decades come from its seasons.
  - For an unmatched show: seasons and years come from its uploads (today's `episode_order` and the years in titles
    and descriptions), or the show's one year where there's nothing else (design 3.2).
  - Tests:
    - TNG's seasons 1–3 are 1987–1989 and 4–7 are 1990–1993; its decades are 80s and 90s.
    - Red Dwarf's specials are season 0.
    - The Simpsons' Treehouse of Horror is a regular episode.
  - _Requirements: R1.1, R2.1, R2.5, R6.1, R6.2_

- [x] 6. Matching uploads to episodes
  - For each episode item of a matched show, try the rules in order: numbers, date, title, order, none (design 3.3).
    Record which one matched in `matches.how`.
  - The order rule counts absolute numbers through the regular episodes ("Episode 47", "047.mp4", "Gargoyles -
    101"). It's checked against the upload's episode title where there is one, and a mismatch falls through to none.
  - Two uploads matched to the same episode are copies. Record that; choosing between copies comes in phase 3.
  - Reuse `EP_NUMBER`, `find_date` and `episode_name` rather than writing new parsers.
  - Tests, using upload names seen in the reports: "S01E02", "01X08", "S1 EP03", "Season 3 - Episode 4", an air date,
    "Gargoyles - 101 - Awakening", "The Sylvester & Tweety Mysteries - 01" (order), "01.mp4" with a wrong title
    (none). Plus two copies of one episode.
  - _Requirements: R1.3, R1.4, R1.5_

- [x] 7. The `match` command
  - `python -I tools/catalogue.py match` matches every show not matched yet, and re-matches those whose uploads or
    `shows.json` entry changed.
  - `--show NAME` does just one show. `--refresh` asks TVmaze and TMDB again instead of using cached answers.
  - It prints how far it has got (every 50 shows) and can be stopped and run again. Each show is saved as it's done.
  - _Requirements: R1, R10.2_

- [x] 8. The match report
  - `match` writes `reports/matches.md`. The folder `reports/` is new and gitignored, like `alex/`. The report has:
    - **Summary:** shows matched to TVmaze, matched to TMDB, unmatched; uploads matched by each rule; copies found.
    - **To check:** shows whose matched version began more than 3 years after or 10 years before their uploads;
      shows where more than a third of uploads matched none; shows where two uploads disagree about an episode's
      title.
    - **Every show:** a table with its TVmaze and TMDB links and years, seasons, episodes listed, episodes with an
      upload, uploads matched by rule, specials.
    - **Unmatched:** the shows with no TVmaze match, with their upload counts, so they can be fixed in `shows.json`.
  - _Requirements: R1.5, R9.6_

- [x] 9. Run it for real and review
  - Run `match` on the full catalogue (about 1,500 shows: roughly 6,000 requests, about an hour, in the background).
    Check the report.
  - Fix systematic problems in the code. Put one-off corrections in `shows.json`.
  - Go through the "To check" list with the owner.
  - _Requirements: R1_

- [x] 10. Documentation and commit
  - CLAUDE.md:
    - the new tables;
    - `match` and its report;
    - `shows.json`;
    - `TMDB_API_KEY`;
    - the request pauses.
  - README: a short "Matching to TVmaze and TMDB" section, plus the command in the list.
  - Ask before committing, as always.

## Phase 2: Tag (R3–R6, R11, R12) — outline

- The two-level `GENRES` table (genres and sub-genres, R3.1) and `expand`; genres from the mapping table, narrowed to
  sub-genres by the summary (design 4.1); subjects for quizzes and panel shows (`TAKES_SUBJECT`); `matches`;
  `genres`, `genres+`, `genres-` and `subjects` in `shows.json`. Then the further labels (4.2).
- Ratings: hand, TMDB GB, TMDB US converted, worked out (4.3). NSFW reports set an episode to 18.
- Specials, seasonal, completeness, popularity (4.4, 4.5). `source` on uploads at crawl time.
- A `tag` command and a tag report: every show's labels and rating, with guessed ratings highlighted. You review it,
  and corrections go in `shows.json`.

## Phase 3: Select (R2, R5, R7, R8, R9.1) — outline

- Profile version 2, with version 1 read for Alex.
- `select.py` builds channel plans (design 6), and `schedule()` takes a plan. Channel `genres` and `exclude_genres`
  go through `matches` (design 4.1), with unknown entries an error.
- The watershed as a rating constraint, specials, films yes/no/only, includes and excludes, and the four year modes.
- Classic rewritten as a version 2 preset (1990–2005 inclusive-pre), with the comparison against today's programme
  lists per channel. Classic switches over once you've agreed the differences.

## Phase 4: Brother and the presets (R9) — outline

- `alex` becomes `brother` (file, folder, stored choice), and the site reads its profile list from `profiles.json`.
- Starting files for Mum, Dad, Sister and Child.

## Phase 5: Requests (R13) — outline

- `wanted.json`, with the news and soap lists moved in from the code.
- The `request` command (title, person, network and genre; `--to`; `--yes`), `crawl --new`, and the request report.

## Phase 6: Crawl settings (R10.5) — outline

- The year limits move into `catalogue/crawl.json`, with today's values. Widening them is a later step.
