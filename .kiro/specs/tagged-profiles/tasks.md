# Tagged catalogue and configurable profiles: tasks

Design: [design.md](design.md). Requirements: [requirements.md](requirements.md).

Phases 1 and 2 are broken into tasks below, phase 2's numbered on from phase 1's. Phases 3–6 are outlined, and get
their own tasks when each one starts, with what earlier phases taught.

Every task ends with the checks passing (`python -m pytest`, `python -m ruff check tools`, and for site changes
`cd web && npm run typecheck && npm run lint && npm test`). Nothing in phase 1 changes a schedule.

## Phase 1: Match (R1, R2.1, R6.1)

Shows, seasons and episodes from TVmaze and TMDB, and each upload matched to its episode. Report only.

- [x] 1. Tables for shows, seasons, episodes and matches
  - Add `shows` (now `titles`, task 11), `seasons`, `episodes` and `matches` to `SCHEMA` in `tools/rewind/db.py` (design 2.2), created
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

## Phase 2: Tag (R3–R6, R11, R12)

Every show and film gets its genres, subjects, labels, rating and measures, worked out from the listings and today's
rules, with hand corrections in `catalogue/shows.json`. Report only: schedules still don't use them.

Decided while writing these (changes to the design):
- **Renown** (how well known, from outside sources) is TMDB's vote count, which every show and film has, with
  Wikipedia pageviews alongside where Classic's list has them. It's not called popularity: that name is kept for the
  site's own viewers' votes, if a voting system comes later.
- **Source** (off-air, VHS, DVD, HD) is worked out from an upload's title when it's needed, not stored by the crawl.
  It's cheap and needs no re-crawl.
- **TMDB keywords** ("sitcom", "christmas", "cartoon", "preschool") are a third source for genres, audience and
  seasonal, after TVmaze's genres and type and TMDB's genres.

- [x] 11. Films in the titles table
  - The `shows` table becomes `titles` (kind `show`, `film` or `segment`), and the link column in `seasons`,
    `episodes` and `matches` becomes `title_key` (design 2.2). Databases with the old tables drop them, and `match`
    rebuilds.
  - Each catalogued film becomes a `titles` row (kind `film`) matched to TMDB by title and year. That covers the film
    items that are ok, and those turned away only for an unknown genre, as Brother's film rule uses.
  - Its uploads go in `matches` with `how` = `film`.
  - The film is chosen by the same title (folded, English or original) and a year within one either way, searched
    with the year and without. `shows.json` corrects it, by "Title (Year)" or the title alone.
  - Done as: the upload's title, then cleaned of junk after the name (the copy, "★★½ CC:", a cast list) and its
    alternatives ("Hang Up, The, Sweet Trash"); "The" optional; "loose" for a TMDB title the upload's starts with;
    "far" for the one film of exactly that title up to 5 years out. Differently named uploads of one TMDB film make
    one row. First full run: 765 films, 634 on TMDB (604 exact, 18 loose, 12 far), 131 not.
  - `match` does films after shows. The match report gets a films section: matched, not found, and copies of one film.
  - Tests with recorded TMDB answers for two films: one straightforward, one with a remake of the same title.
  - _Requirements: R1.2, R2.3, R10.1_

- [x] 12. Segments: off-air tapes as titles
  - Each `tape` item that's ok becomes a `titles` row of kind `segment`, keyed from its upload, with its uploads in
    `matches` with `how` = `segment`.
  - Its year, and first shown on (the channel it was recorded from), come from the upload's title and description,
    the way the schedule reads them today. No lookups.
  - A `shows.json` entry by the upload's name can correct the year and channel.
  - The match report gets a segments section: counts by year and channel, and those with no year or no channel.
  - Tests: a tape titled with a date and channel; one with neither.
  - Done as: year from the crawl's (else its date's), channel and region as crawled; each also gets a `role` —
    `programme` (shown whole), `breaks` or `junctions` — by the schedule's own reel patterns. Rebuilt every run (no
    lookups). First run: 291 tapes (218 whole, 13 breaks, 60 junctions), every one with a year.
  - _Requirements: R1.1, R2.3, R10.1_

- [x] 13. TMDB details for every matched show and film
  - Extend `tmdb_tv` and `tmdb_movie` to keep keywords (up to 30), vote count and networks. Fetch them for every
    matched show and film: about 1,200 requests at 0.3s, around 6 minutes, cached for good.
  - A show matched to TVmaze but not TMDB is looked up on TMDB by name and first year once more.
  - Tests with the recorded Red Dwarf answer, plus a film.
  - Done as: `tmdb_tv`/`tmdb_movie` also keep the overview (and a film's runtime); `match` fetches details last, and
    the second TV search takes TMDB's first air date within a year. First run: 1,175 fetched, none skipped (about
    20 minutes: TMDB answers in about a second). Shows: 541 of 596 on TMDB (535 before), 13 on TVmaze but not
    TMDB; 374 with keywords; median 8 votes. Films: 634 on TMDB, 545 with keywords; median 31 votes.
  - _Requirements: R1.2, R5.2, R12.2_

- [x] 14. The two-level genre table, `expand` and `matches`
  - `GENRES` and `TAKES_SUBJECT` in a new `tools/rewind/tags.py` (design 4.1): every genre and sub-genre of R3.1,
    each with the summary words that suggest it, in the order the site will show them.
  - A check at import fails if:
    - a sub-genre is under two genres;
    - two entries share a folded name;
    - `TAKES_SUBJECT` names something not in the table.
  - `expand(genres)` gives the entries with their parents: `["Antiques"]` → `{"Lifestyle", "Antiques"}`.
  - `matches(show, entry)` handles `"Sport"`, `"Boxing"` and `"Quiz: Sport"`, and looks at subjects only for `X: Y`.
  - `check_entry(entry)` raises for an entry not in the table, or for `X: Y` whose `X` doesn't take a subject.
  - Phase 3's channel genres and excludes, and phase 5's `request --genre`, use these as they are.
  - Tests:
    - the import check, on a deliberately broken table;
    - expand;
    - every case in R3.7 and R3.8:
      - Sport takes Grandstand and the boxing shows;
      - Boxing takes neither Grandstand nor Football;
      - `Quiz: Sport` takes A Question of Sport but not Mastermind;
      - excluding Sport keeps A Question of Sport, and excluding `Quiz: Sport` doesn't.
  - Done as: also `most_specific` (what's stored), `name_of` (an entry as the table writes it, case and
    punctuation folded) and `qualifies(title, chosen, excluded)` for phase 3; `check_entry` returns the entry as
    the table writes it ("quiz:sport" → "Quiz: Sport"). The words get their real test in task 15.
  - _Requirements: R3.1, R3.2, R3.7, R3.8, R3.9_

- [x] 15. Working out genres and subjects
  - In order, as design 4.1:
    1. **hand**: `shows.json` `genres`, `genres+`, `genres-`.
    2. **listings**: TVmaze genres and type, then TMDB genres and keywords, through the mapping table. Then the
       summary's sub-genre words within each genre found.
    3. **summary** alone: today's `PART_RULES`, narrowed by sub-genre words.
  - Only the most specific entries are stored.
  - Narrowing rules:
    - a sub-genre is added only under a genre the show already has;
    - two sub-genres of one genre named in the summary keep the genre alone (Grandstand);
    - a listing genre that's already a sub-genre (TVmaze Food, Nature, Legal, Medical) is taken as it is;
    - WWF, WCW and WWE are Pro Wrestling; wrestling shown as sport is Wrestling.
  - **Subjects**, only for a sub-genre in `TAKES_SUBJECT`: the most specific entry from the whole table that the
    summary names, or failing that the title. Two sub-genres of one genre give that genre. Subjects are stored in
    `subjects`, never in `genres`.
  - News and Soap also come from the hand lists (news bulletins, soaps), so Classic's scheduling has a genre to hang
    on. Films' existing genres (`films.GENRES`) map onto the table.
  - **Segments** (task 12) get a rough guess, in order:
    1. **hand**: `shows.json` `genres` under the tape's title;
    2. **channel**: a music channel's tape (MTV, Kerrang, VH1, The Box, Q, Smash Hits) is Music Videos;
    3. **programmes**: the genres of matched shows its title or chapters name ("ITV 1994: Gladiators and ads"), the
       commonest first, at most three;
    4. **words**: the genre table's summary words in its title, description and chapter titles.
    - A tape cut into breaks or junctions has no genre: its `role` says what it is.
    - `genres_source` says which step gave them.
  - Tests, also:
    - an MTV tape is Music Videos; a Kerrang one too;
    - a tape whose chapters are two sitcoms and a quiz is Sitcom and Quiz;
    - an ad-break reel has no genre.
  - Tests, from R3:
    - Red Dwarf is Sitcom and Science Fiction;
    - The Simpsons is Sitcom, with the animation flag (task 16), not an Animation genre;
    - Coronation Street is Soap;
    - Newsround is News and Children's;
    - Grandstand is Sport alone;
    - Antiques Roadshow is Antiques, not Documentary & Factual;
    - Top Gear is Motoring;
    - WWF Superstars is Pro Wrestling, and World of Sport's wrestling is Wrestling;
    - HIGNFY is Panel Show with the subject Current Affairs, and isn't News;
    - A Question of Sport is Quiz with the subject Sport, and isn't Sport;
    - Never Mind the Buzzcocks is Panel Show with the subject Music;
    - "football" in a sitcom's summary adds nothing.
  - Done as `tools/rewind/tag.py` (`show_genres`, `film_genres`, `segment_genres`); the `tag` command (task 20)
    goes there too. Decided on the real catalogue:
    - The summaries are Wikipedia's lead (`programmes.json`), TVmaze's and TMDB's. A lead's **kind phrase** ("…is
      a British television sport programme", up to "about", "in which", a comma…) gives genres even with listings;
      a summary without "is a…" says nothing about what the programme is. **Formats** a lead names plainly (sitcom,
      quiz, antiques, motoring, soap opera…) stand without a listing.
    - **Broad kinds** (Reality, Entertainment & Variety, Documentary & Factual) give way to anything more exact:
      TVmaze types magazines as Talk Show (Grandstand, Top Gear, Match of the Day).
    - TMDB's Soap and News are loose (Casualty, Match of the Day), so not used. A panel game drops Quiz and Game
      Show, and a quiz or panel game's News, Sport or Music is its subject. A scripted comedy up to 35 minutes is a
      sitcom unless it's also drama or sketches.
    - Narrowing: a genre already narrowed isn't narrowed again; only Sport keeps the genre alone for two named.
    - First trial: 558 shows from listings, 21 from the summary, 17 with none (for hand corrections); films 81
      with none; segments 77 from programmes, 61 from words, 153 none (73 of them breaks and junctions).
  - _Requirements: R3.2–R3.6, R3.10_

- [x] 16. Countries, first shown on, format, animation, audience, dayparts, language
  - **Countries:** TVmaze's network or web channel country, else TMDB's origin countries, else GB for a Classic
    programme.
  - **First shown on:** TVmaze's network, run through one table of names:
    - BBC1 and BBC One → "BBC One", and likewise BBC Two;
    - the ITV companies (Granada, Carlton, LWT, Thames, Central, Yorkshire, Tyne Tees, Anglia, HTV, Meridian, CITV…)
      → "ITV";
    - Channel 4 and E4 kept apart; Children's BBC, CBBC and CBeebies kept apart; Fox Kids and Fox kept apart;
    - Nickelodeon, Cartoon Network and Disney Channel as they are;
    - Classic's channel where TVmaze has no network.
  - **Format:** serial (TVmaze Miniseries), one-off (one episode), short (typical episode under 15 minutes), else
    series.
  - **Animated:** TVmaze type Animation, TMDB genre Animation, or a cartoon keyword.
  - **Audience:** pre-school, children, family, teen or adult, from genre, keywords, TVmaze genres (Children, Family)
    and rating.
  - **Dayparts:** today's `parts_for`, worked out per show instead of while laying out.
  - **Language:** TVmaze's language, else English.
  - Tests for each, on the recorded shows, plus small made-up ones for the network table.
  - Done as `show_labels` and `film_labels` in `tag.py`. Decided on the real catalogue:
    - **First shown on:** a closed list of 13 (`tag.FIRST_SHOWN_ON`, design 4.2), as the owner asked, so it's easy
      to pick: sister channels and companies fold in (ITV2, Granada → ITV; E4 → Channel 4; Dave → BBC Two; FX,
      Comedy Central → Sky One; NBC, The WB → US Networks), anything else Other. Classic's channel (Wikipedia's
      lists) comes first, then TVmaze's network, then TMDB's first. TVmaze gives a show's *current* network, so a
      later home (U&Dave, iPlayer, ITVX, Cartoonito, Netflix…) gives way to TMDB's first network (Red Dwarf: BBC
      Two). Classic's CBBC gives way to TVmaze's network, since CBBC was then a strand on BBC One and Two
      (Teletubbies: BBC Two).
    - **Format:** serial from TMDB's "miniseries" keyword or a lead that says serial or "four-part"; TVmaze has no
      Miniseries type.
    - **Audience:** teen from a lead's "teen…" alone; "young children" isn't pre-school.
    - **Dayparts:** `PART_RULES` read the genres' names as well as the summary, so a show with no summary still
      gets its sitcom or children's times.
    - First trial: GB 501, US 71; BBC One 163, ITV 138, BBC Two 97, Channel 4 86, CBBC 49, US Networks 36,
      Nickelodeon 10, Cartoon Network 6, Other 4, Disney Channel 3, Sky One 1, none 3; 79 serials, 33 short;
      135 animated; 355 adult, 191 children, 22 family, 18 pre-school, 10 teen.
  - _Requirements: R4, R11_

- [x] 17. Ratings
  - Worked out in order, recording which gave the answer (design 4.3):
    1. hand (`shows.json`, show or season);
    2. TMDB GB;
    3. TMDB US converted: TV-Y, TV-Y7, TV-G and G → U; TV-PG and PG → PG; TV-14 and PG-13 → 12; R → 15; TV-MA and
       NC-17 → 18;
    4. worked out.
  - Only the British rating is stored, with its source: `tmdb:GB`, `tmdb:US`, `hand` or `guess`.
  - Worked out:
    - Children's or pre-school → U;
    - Family → PG;
    - today's watershed rules (the `AFTER_WATERSHED` patterns, the `AFTER_WATERSHED_PROGRAMMES` list) → 18;
    - a film with heavy nudity → 18; light nudity or horror → 15;
    - otherwise PG for comedy, entertainment, lifestyle and factual, and 12 for drama, crime, sci-fi and thriller.
  - A season differs from its show only by hand.
  - Viewers' NSFW reports: an upload with `nsfw` in `overrides.json` makes its matched episode 18 (`episodes.data`).
    An unmatched one stays an upload-level flag, as now.
  - Tests: every conversion, each worked-out rule, a hand season rating, and an NSFW-reported episode.
  - Done as `rating_of`, `guess_rating`, `season_ratings` and `nsfw_episodes` in `tag.py`. GB 12A is 12 and R18 is
    18; Exempt says nothing. A guessed 18 needs explicit words (erotic, explicit, nudity, graphic, sex scenes,
    post-watershed) or the after-watershed list: today's bare "sex"/"sexual" is enough to send a programme to the
    night, not to rate it 18 (Blind Date's innuendo, Jeremy Kyle). Action & Adventure guesses 12 with drama.
  - First trial: shows 177 tmdb:GB, 73 tmdb:US, 346 guessed; U 209, PG 212, 12 104, 15 53, 18 18 (before the
    stricter 18). Films 129 GB, 198 US, 438 guessed. Three children's shows above PG, all TMDB GB 12: Goosebumps,
    New Captain Scarlet, Rocko's Modern Life.
  - _Requirements: R5.1–R5.4_

- [x] 18. Seasonal, completeness, renown
  - **Seasonal (episodes):**
    - Christmas: "Christmas", "Xmas" or "Noel" in the episode title, or a special aired 20–26 December;
    - Halloween: "Halloween", or aired 31 October;
    - for a whole film, from its TMDB keywords.
    - Treehouse of Horror becomes Halloween but stays a regular episode, not a special.
  - **Completeness:** for a show and each season, the regular episodes with at least one playable upload over the
    regular episodes listed. A show not on TVmaze has none.
  - **Renown:** `{"tmdb_votes": …, "wikipedia_views": …}`, the latter where `programmes.json` has them.
  - Tests on the recorded shows.
  - Done as `episode_seasonal`, `film_seasonal`, `completeness` and `renown` in `tag.py`. By air date, only a
    special is seasonal (31 October as well as 20–26 December): a regular episode that happened to air on 31
    October (Antiques Roadshow, the news) isn't Halloween. "Noel" the name (Noel Edmonds, Noel's House Party) and
    Jarred Christmas the comedian aren't Christmas.
  - First trial: 492 Christmas episodes (Halloween fell from 406 once the date rule took specials only); 7
    Christmas films and 8 Halloween ones from TMDB's keywords (some set at Christmas: Black Christmas, Cash on
    Demand). Completeness: 483 shows, median 0.08 (most long runs have a few episodes), 106 complete, 281 under a
    quarter. Renown: 541 with TMDB votes, 535 with Wikipedia views.
  - _Requirements: R11 (seasonal), R12_

- [x] 19. Hand corrections to labels
  - `shows.json` entries take any label:
    - `genres` (replaces), `genres+` and `genres-` (add and take away), and `subjects` (replaces), each checked
      against the table;
    - `rating`, and `seasons` (`{"3": {"rating": "15"}}`);
    - `first_shown_on`, `countries`, `format`, `animated`, `audience`;
    - `special` by episode (`{"0x2": true}`).
  - A hand value always wins, and the report marks it.
  - Tests: each kind of correction, and that a correction survives re-tagging.
  - Done as `apply_label_hand`, `episode_specials` and `check_hand` in `tag.py` (genres, subjects and ratings
    already took hand values in tasks 15 and 17). Values are checked and written as stored: `first_shown_on` from
    the closed list, two-letter `countries`, `format` and `audience` from theirs, `animated` true or false.
    `check_hand` lists every problem in an entry, for the `tag` command to report all at once.
  - _Requirements: R1.6, R3.6, R5.3, R10.3_

- [x] 20. The `tag` command
  - `python -I tools/catalogue.py tag` works out every show's and film's genres, subjects, labels, rating and
    measures from what `match` stored and the cached TMDB details. It saves them into `titles`, `seasons` and
    `episodes`.
  - It makes no requests of its own beyond task 13's, which it runs first for anything not yet fetched. Re-running
    is cheap, so it simply redoes everything every time.
  - `match` runs `tag` at the end, so the two stay in step.
  - Done as `tag.run` (`tag_show`, `tag_film`, `tag_segment`). It stops first if `shows.json` has a wrong value,
    listing every one. It saves into each title's data (genres, subjects, genres_source, the labels, rating and
    rating_source, completeness, renown, and `hand`: the keys set by hand), each season's (completeness, and a
    rating only where set by hand) and each episode's (seasonal; special, with TVmaze's kept as `special_listed`
    so taking a hand correction away goes back to it; 18 from viewers' NSFW reports). Matches are left alone.
    Segments get a guessed rating (18 if reported). Takes about 4 seconds for 596 shows, 765 films and 291 segments.
  - On the real run: audience takes "family" from a U rating only (a PG panel game isn't family viewing:
    HIGNFY), and the hand lists' 0 Wikipedia views count as not known.
  - _Requirements: R3–R6, R11, R12_

- [x] 21. The tag report
  - `tag` writes `reports/tags.md`:
    - **Counts:**
      - shows, films and segments per genre and sub-genre, as a two-level table with "genre alone" counts;
      - subjects;
      - ratings, and how each was decided;
      - country, first shown on, format, audience, and animated or not.
    - **To check:**
      - guessed ratings of 15 or 18;
      - anything Children's or pre-school rated above PG;
      - anything with no genre;
      - sub-genres from the summary only, with no listing behind them;
      - quizzes and panel shows with no subject;
      - networks the table doesn't know;
      - films whose TMDB year is far from the upload's.
    - **Every show and film:** a table of genres, subjects, labels, rating with its source, completeness and
      renown, sorted by name, with hand values marked.
  - Done as `tools/rewind/tag_report.py`, written at the end of every `tag`. Genres show as `Comedy › Sitcom`, the
    genre table counts shows, films and tapes (parents with their sub-genres, plus "alone"), and ✋ marks a hand
    value. First run's "To check": 170 guessed 15 or 18 (mostly horror films, and films the crawl found heavy
    nudity in), 3 children's above PG, 98 with no genre (mostly films TMDB doesn't have), 21 from the summary
    alone, 7 quizzes or panel shows with no subject, 4 on Other networks (Japanese anime and the like), 12 far films.
  - _Requirements: R9.6_

- [x] 22. Run it for real and review
  - Run `match` (films and TMDB details) and `tag` on the full catalogue, then check the report.
  - Fix systematic problems in the rules, and put one-offs in `shows.json`.
  - Go through the genre counts and the "To check" list with the owner. This is where the genre table gets its final
    shape (a sub-genre nobody has, one that's too broad) before profiles depend on it.
  - _Requirements: R3, R5_

- [x] 23. Documentation and commit
  - CLAUDE.md and README: `tag`, the report, the genre table and how to add to it, subjects, the rating order, and
    `shows.json`'s label corrections.
  - Ask before committing.

## Phase 2b: The catalogue is ours (R1, R12)

Until now a title existed only because uploads of it were found, and lost everything (tags, hand values) when its
uploads went. From here a title exists because it's **wanted**; uploads are **copies** of it that the crawl finds and
checks, and what isn't there yet is something to show and to look for. Decided with the owner: done now, before
phase 3 reads the tables; the wanted list as a file of its own (`wanted.json`, requests) is still phase 5.

- [x] 24. A title for everything wanted
  - **Wanted** is Classic's list (`load_programmes()`: `programmes.json` with the news, soap and hand lists) and
    each profile's lists (`load_profile_programmes()`, by the name each is listed under). Each wanted programme
    gets a title from `match`, uploads or not, matched to TVmaze and TMDB by its name and the years its list gives;
    a programme with uploads but on no list keeps its title as now.
  - A title records who wants it: `wanted_by` (`classic`, profile ids).
  - `shows.json` `"wanted": false` takes a programme off (the 13 the owner turned away in task 22's review).
  - A title is deleted only when it's neither wanted nor has a copy. Losing its uploads never deletes it.
  - Tests: a wanted programme with no uploads gets a title, seasons and episodes; one losing its uploads keeps its
    title; `"wanted": false` drops it.
  - _Requirements: R1.1, R13.1_

- [x] 25. Copies
  - Each upload is a **copy** of a title (and episode): its `source` (archive.org; the crawl stamps it), `link`
    (its archive.org page), and what's known of it: playable, last checked, fails, NSFW, reported broken.
  - `copies(title)` gives a title's copies by episode (and its own, for a film or tape), from `matches` and the
    items; an episode is **available** when it has a copy not known to be unplayable.
  - Tests: an episode with two copies, one unplayable, is available; with only an unplayable one, it isn't.
  - _Requirements: R1.3, R12.1_

- [x] 26. Completeness from what's available
  - Completeness counts the regular episodes **available** over those listed (not just matched). A wanted title
    with no copies is 0 when its episodes are listed, and has none when they aren't (not on TVmaze).
  - Each title also stores its counts: `episodes_listed`, `episodes_available`, `copies`.
  - _Requirements: R12.1_

- [x] 27. What's missing
  - `tag` writes `reports/missing.md`:
    - **Wanted, not found:** titles with no copy at all, by who wants them, with their years and channel;
    - **Missing episodes:** for each show, the regular episodes with no available copy, by season, as ranges
      ("Series 3: 2–4, 6"), most-wanted shows first;
    - **Only broken copies:** episodes whose every copy is unplayable or reported.
  - The same, per title, in a form the catalogue page can read (task 28).
  - _Requirements: R12.1_

- [x] 28. The catalogue page shows what isn't available
  - The catalogue page shows, for each show, what's there and what isn't: its episodes by season, the missing
    ones marked, and the wanted titles with nothing yet. (Its design is the owner's call; the browser checks too.)
  - _Requirements: R12.1_

## Phase 3: Select (R2, R5, R7, R8, R9.1)

Channels are chosen from the tagged catalogue, not matched afresh each build. `select.py` turns a channel's
settings into a **plan** (what's in each queue and the rules for laying it out); the layout code lays a plan out,
whoever built it. Classic becomes a version 2 preset built from the same rules, switched over once its programmes
match today's. Nothing in the catalogue tables changes; this is where they're first read to build schedules.

- [x] 29. Profile version 2 and the reader
  - `load_profile` reads a version 2 file (design 5.1): per channel `number`, `name`, `years` + `years_mode`,
    `genres`, `exclude_genres`, `countries`, `first_shown_on`, `format`, `animated`, `audience`, `source`,
    `max_rating`, `watershed`, `specials`, `films`, `adverts`, `tapes`, `junctions`, `hours`, `min_completeness`,
    `min_renown`, `weight_by_renown`, `seasonal`, `dayparts`, `news_every`, `soap_hours`, `wanted`, `include`,
    `exclude`. A missing setting means no filter (or today's behaviour for a flag).
  - It's checked when read, so a mistake fails the build rather than quietly emptying a channel: every `genres` and
    `exclude_genres` entry through `tags.check_entry`; `max_rating` a real rating; `years_mode` one of the four;
    `first_shown_on`, `format`, `audience` from their lists; `include`/`exclude` lines in today's syntax (other
    names after `|`, years in brackets, an optional `series N`).
  - A **version 1** file (Alex today) is read as version 2: each channel's `programmes` become `include`, with
    Alex's settings (adverts, children's on 5, films of the shows, no news, no watershed, 24h). Alex keeps working
    unchanged until phase 4 renames it.
  - Tests: a v2 file round-trips; each wrong value is caught with a clear message; a v1 file reads as the same
    channels it makes today.
  - Done as `tools/rewind/profile_v2.py` (`read`, `read_channel`, `to_v2`, `ProfileError`). The value lists shared
    with tagging (`AUDIENCES`, `FORMATS_OF`, `RATINGS`, `FIRST_SHOWN_ON`) moved into `tags.py` so both read them
    without the heavy import chain; `tag.py` imports them. A setting left out, or present as `null`, gets its
    default (None = no filter); an unknown setting or a bad value is a `ProfileError` naming the channel.
  - Schema decided with the owner (changes from design 5.1): years are two settings, `year_from` and `year_to`
    (either may be null, kept as a `years` pair internally), clearer to hand-edit than one list; a new per-channel
    `nsfw` (show items viewers reported NSFW — default true, false on a children's channel); adverts split into
    `breaks` (a boolean: show ad breaks at all), `advert_categories` (which of the tagged categories to allow, []
    means all, checked against `adverts.CATEGORY_NAMES`) and `children_adverts` (the child-safe rule), so a channel
    can later say "only toys and sweets"; the profile's id-exclusions are `exclude_items` (the design's `exclude`,
    renamed so it doesn't clash with the per-channel `exclude` name list). Every channel carries the full schema, so
    a channel pulls shows in by genres/years/first_shown_on as well as by `include`.
  - Alex rewritten as a real v2 file (`catalogue/profiles/alex.json`): five channels with the whole schema, channel
    5 keeping its include list, `adverts: children`, `nsfw: false`, `max_rating: PG`. `load_profile` isn't switched
    to the reader yet — `schedule()` still uses the v1 path until task 32 lays out plans. `to_v2` stays for any
    stragglers.
  - _Requirements: R2.2, R7, R8.1_

- [x] 30a. A consolidated renown score (refines task 18)
  - `tag.score_renown(titles)` gives every title a `renown.score` (0–100) and `renown.confidence` (0–1), across all
    titles, from the raw sources already stored. Each source is ranked among the titles that have it (a percentile,
    so the different ranges and the long tail don't matter), then weighted by how much it rests on: Wikipedia
    pageviews full weight (a big sample), TMDB votes by sample size (`n / (n + VOTE_HALF)`, half-weight at 30). The
    score is the weighted mean; confidence is the weight carried. Raw `tmdb_votes`/`wikipedia_views` are kept.
  - `min_renown` now means "at least this score (0–100)".
  - Decided with the owner: TMDB votes alone were too thin for British shows (median 8), clustering every score at
    the bottom; combining with Wikipedia pageviews (what the popular list is already ranked by) spreads the score
    evenly 0–90 and makes `min_renown` a usable dial. Trial: of today's 260 BBC One programmes, 255 tag as
    `first_shown_on` BBC One, so the rule is sound; selection keeps fewer only because most have no matched copy
    yet (coverage, not the rule).
  - Tests: ranks and weights the sources; no data scores 0 at confidence 0.
  - _Requirements: R12_

- [x] 30. Selecting titles for a channel (`select.py`)
  - `select(channel, titles, copies)` returns the titles that qualify, by design 6.2–6.4:
    - **candidates**: all titles, or only those `wanted_by` the channel's `wanted` reasons (`popular`, `news`,
      `soap`, or a profile id);
    - **filters**: at least one of each chosen label (genres via `tags.matches`, countries, first shown on, format,
      audience), `animated` either way, at least `min_completeness` and `min_renown`; `exclude_genres` rules a
      title out even if `genres` let it in;
    - **excludes** by name, then **includes** by name added whatever the filters (with their own years).
  - A title with no copy to watch is kept only if it's an include (you may want it listed as "coming"); everything
    else needs something playable.
  - Tests, from design 6.2: Sport takes Grandstand and Boxing; Boxing takes neither; Quiz: Sport takes A Question
    of Sport; exclude_genres wins; an unknown genre entry already errored in task 29; min_completeness and
    min_renown; an include overrides the filters.
  - Done as `tools/rewind/select.py` (`select`, `passes_filters`, `wanted_candidate`, `watchable`, `named_by`).
    An include/exclude line is matched by its folded names (its other names after `|`); the years and "series N"
    are stripped here (they steer episodes, task 31). `min_completeness` compares the title's 0–1 fraction;
    `min_renown` uses `tmdb_votes`. Trial on the real catalogue: Comedy 249 (many films — the `films` setting
    decides those in the layout, task 32), Sport 7 (little sport tagged), wanted classic 284.
  - _Requirements: R3.7, R3.8, R5.5, R7.1, R8.2, R8.3_

- [x] 31. Years and episodes
  - For a channel with `years` from–to, a title qualifies if any season began in range; its seasons are kept by the
    mode (design 6.3, R2.2): exclusive none outside, inclusive both sides, inclusive-pre earlier too, inclusive-post
    later too. A film is in range by its year, a segment by its date.
  - Each kept season's episodes in TVmaze order, then its unmatched uploads in today's order. Specials (season 0)
    only if `specials`. Anything rated above `max_rating` dropped (episode, else season, else show), includes no
    exception (R8.3).
  - Soaps always take only the episodes aired in range, whatever the mode, shown from the channel's years not the
    soap's first episode (R3.10) — today's soap behaviour, now from the tags.
  - Tests: TNG 1990–1999 exclusive is seasons 4–7; inclusive-pre adds 1–3; a soap takes only its in-range episodes;
    an 18 episode is dropped under max_rating 15.
  - Done in `select.py` (`seasons_in_range`, `qualifies_by_year`, `episodes_for`, `in_years`). `passes_filters` also
    drops a title with no season begun in range. `episodes_for` gives a channel its episodes: kept seasons by the
    mode, specials only with `specials`, rated at or under `max_rating` (episode, else season, else show), only
    those with a copy. A soap takes only its in-range episodes whatever the mode. Trial on the real catalogue:
    Top Gear (years 2002–2022) keeps its 2002–2005 seasons under 1990–2005 inclusive-pre; Red Dwarf keeps 6 seasons
    inclusive-pre, 3 exclusive.
  - _Requirements: R2.2, R2.3, R5.5, R6_

- [x] 32a. Profile-global settings (follows task 29)
  - A profile has a `settings` block of the layout knobs — tuning, not identity — that every channel inherits and
    may override per channel (`profile_v2.GLOBAL_SETTINGS`, `read_settings`): `max_share` (0.06), `films_per_day`
    (1.5), `min_film_gap` (6h), `max_loop_days` (365), `news_every` (36h), `repeat_gap` (3h), `max_per_day` (4).
  - Decided with the owner, from the pitfalls below: these were constants in `schedule.py`; a 2-show channel needs
    `max_share` raised to an equal share, a kids channel can't honour dayparts, and the loop length is an output not
    an input. So they become settings with sensible defaults, and the layout (task 32) applies the floor rules.
  - Tests: defaults, inherit, override, a wrong value caught.
  - _Requirements: R7_

- [x] 32. A channel plan, and the layout reading it
  - `plan(channel, titles, copies)` gathers the lot into one plain structure (design 6.9): queues (each title's
    episodes as copies, in order, from `episodes_for`), the film pool, the news pool (titles with the News genre —
    not News-as-subject, and not a setting any more), segments, break pieces, hours, and the constraints
    (watershed, dayparts, loudness) and the channel's layout knobs.
  - `schedule()` is rewritten to lay out a plan, dropping its two branches (Classic and `themed`) for one. Today's
    behaviour is preserved where a Classic channel's plan matches today's inputs.
  - The owner's pitfalls, settled here:
    - **Fair shares:** `max_share` is a ceiling, but never below an equal split — `max(max_share, 1/shows)`, as
      `airtime_shares` already does — so a 2-show channel splits 50/50 rather than being starved by 6%.
    - **Films:** `films_per_day` is a soft target, `min_film_gap` a hard floor; where they conflict the gap wins
      (10/day with a 12h gap yields 2/day, no error). `films` "yes" (a target cadence), "no" (none), "only" (empty
      queues, films back to back honouring the gap).
    - **Dayparts:** a tie-breaker as today, never a hard tier, so an all-kids or includes-only channel that's all
      one daypart isn't starved. Only a channel that sets `dayparts` as a filter hardens it.
    - **Loop length:** an output, worked out from the runs against the shares, capped at `max_loop_days` (a ceiling,
      not a target).
    - **News:** a title with the News genre, picked like any other; `news_every` is only how often a channel that
      has news shows one. No "news on/off" flag.
    - **Segments** (off-air recordings, kind `segment`, role `programme`) are a per-channel flag like films
      (`segments`), shown whole; the breaks/junction reels stay a separate `breaks` matter. Both only make sense on
      a channel with `first_shown_on` set (a Classic-style channel), as before.
    - **Seasonal** is kept as a data point only (the Christmas/Halloween tags from task 18), not acted on in the
      layout yet — the owner wants to do something with it later. No `seasonal` channel setting.
  - Watershed generalised, hardcoded for now (the owner may revisit the timings): with `watershed` on, anything
    rated 18 starts only 21:00–end and finishes by 05:30 (not just films and the hand `late` set).
  - Tests: a plan lays out to the same shape as today for a Classic channel; a 2-show channel splits evenly; films
    "only" and the gap-vs-target conflict; the watershed holds an 18 back; news comes from the genre; segments on a
    Classic-style channel.
  - Done as a new `tools/rewind/plan.py` with `build_plan(cat, channel, seed, spec, titles, copies)` returning one
    plain plan dict (queues, film/news/segment pools, break pieces, hours, flags and the layout knobs as seconds),
    and a `schedule()` rewritten to build that plan then run a single layout loop that reads it — the Classic and
    `themed` branches are gone from the *layout*. `build_plan` has two routes behind the one shape: a **legacy**
    route (Classic's channel string, or a v1 themed `spec`) lifting today's setup verbatim so Classic and Alex
    schedule bit-for-bit, and a **select** route (a checked v2 channel) built from the tagged catalogue through
    `select.select`/`episodes_for`, resolving each chosen copy to its media item by the copy's `item` key against
    the flat crawl items. The legacy route is kept behind the interface for task 33 to remove when Classic becomes a
    preset; nothing wires the select route to a profile yet (that is task 33), so it is exercised by `test_plan.py`
    driving `schedule()` with a dict channel.
  - Pitfalls as settled: fair shares reuse `airtime_shares`' equal-split floor fed the channel's `max_share`; the
    film cadence is `max(DAY/films_per_day, min_film_gap)` so the gap wins over the target, with `films` yes/no/only
    (only empties the queues and waits out the gap between films — segments are suppressed under "only" too, so
    nothing interleaves between the films); dayparts stay a tie-breaker via `parts_for`, hard only when the channel
    sets `dayparts`; the loop length stays an output capped at `max_loop_days`; news comes from the News genre and
    is pooled, never a flag; segments are a per-channel flag shown whole as one-item queues, only on a
    `first_shown_on` channel. Watershed is generalised: with `watershed` on, any item rated `18` (and the hand
    `late` set and the summary rule) is held to the night, films by `film_fits`. The rating lives on the tagged
    title/season/episode, not the flat crawl media the layout slots, so the select route resolves each item's
    effective rating by the episode -> season -> show precedence (`select.effective_rating`) and stamps it onto a
    shallow copy of the media; the layout reads it there. Seasonal is untouched — no setting, no layout effect.
    Output format (`compact`/`SCHEDULE_FIELDS`/`version:2`) and the file destinations are unchanged.
  - _Requirements: R5.6, R6, R7, R11.2, R11.3_

- [x] 33. Classic as a version 2 preset, compared with today
  - Done as: `catalogue/profiles/classic.json` added — a version 2 preset of the five channels, each built from the
    tagged catalogue by its v2 settings (BBC One/Two/CBBC carry continuity junctions, ITV/Channel 4 carry era
    adverts; years 1990–2005 inclusive-pre, CBBC 1984–2005; `min_renown: 0` floor; watershed, films, segments on).
    No `wanted` setting (it was removed — the wanted list is only the crawl/match seed now); CBBC is `nsfw: false`
    per the owner. `plan._select_plan` grew continuity-junction pieces for a non-commercial `junctions` channel,
    cut from `role: "junctions"` segments like the legacy route. `schedule.compare_classic` + `schedule --compare`
    list, per channel, today's legacy programmes against the preset's select route (programmes only on one side and
    differing episode counts). Classic still builds from the LEGACY route by default: the switch-over waits on the
    owner's `--compare` review (task 34), so nothing in `window()`/`_legacy_plan` was removed. ruff clean;
    `python -m pytest -q` 289 passed (284 before, +5: preset reads, BBC junctions, three compare tests).
  - `catalogue/profiles/classic.json` (version 2, design 5.2): five channels, each built from the tagged catalogue
    by its v2 settings — `first_shown_on` per channel, years 1990–2005 inclusive-pre (CBBC 1984–2005), and
    `min_renown: 0` to start (an explicit floor that admits everything matching network + years, present so it can
    be tuned up once `--compare` shows what lands). No `wanted` setting: the wanted list is only the crawl/match
    seed now, not a channel filter. Watershed, films, segments and breaks
    as task 32 settled them (segments/breaks only on these `first_shown_on` channels); ITV and Channel 4 with
    adverts. It replaces the hard-coded Classic in `schedule()`/`profiles.py`, wiring the select route (task 32)
    to a profile for the first time.
  - `python -I tools/catalogue.py schedule --compare` lists, per channel, the programmes today's `window()` gives
    against the preset's: what each has that the other doesn't, so the differences can be agreed before switching.
    Expected (design 5.2): later seasons of era shows (Bargain Hunt, Doctors), the 2008 grace (The Royle Family).
  - Classic's schedules stay at `web/public/schedule-N.json`. It switches over once its list matches today's bar the
    agreed differences; the old `window()`/`programmes` scheduling path is removed then.
  - Tests: the preset reads and plans; `--compare` reports a known difference on a small catalogue.
  - _Requirements: R9.1_

- [x] 34. Run, review and commit
  - Done as: Classic switched over to build from the version 2 preset (`catalogue/profiles/classic.json`) through
    the select route by default — `schedule_all` now reads every profile (Classic included) with
    `schedule.read_profile`/`profile_v2` and builds it from the tagged catalogue (`db.load_titles` +
    `copies.copies`) through `select`/`plan`, and `schedule()` drops its `spec`/channel-string arguments. The
    **legacy route is gone**: `plan._legacy_plan`, the themed branch and `build_plan`'s two-route split; the
    schedule.py helpers that only served it (`themed_programmes`, `themed_films`, `unique_episodes`, `film_title`,
    `is_film_of`, `as_film`, `watershed`, the legacy film-of regexes, `quarter_break`, `break_slots`, and the
    `ON_AIR_HOURS`/`CLOSED_TEXT`/`QUARTER`/`FILM_LENGTH`/`FILM_REPEAT`/`MAX_SHARE`/`MAX_PER_DAY`/`MIN_REPEAT_GAP`/
    `MAX_LOOP_DAYS`/`NEWS_GAP` constants). **Alex is removed entirely**: `catalogue/profiles/alex.json`,
    `profile_v2.to_v2` (v1 conversion — `read` now rejects a non-v2 file), the v1 list machinery and `report`/
    `import_lists`/`known_episodes` in `profiles.py`, and the `profile` + `schedule --compare` CLI commands and
    `compare_classic`. `themed_watershed` became `schedule.no_watershed` (films reported NSFW on a watershed-off
    channel). The per-profile layout knobs now live in the profile's `settings` and the stats `rules` are written
    from them.
  - **Kept, and why** (shared helpers a non-legacy path still needs): `programmes.window()`/`in_window()`/
    `long_running()` — the crawl's classifier uses them, not the schedule; `schedule.episode_order` and
    `JUNCTION_REEL`/`AD_REEL`/`COMMERCIAL` — the match pipeline uses them (`match.segment_role`, season inference,
    copy ordering); `profiles.load_profile_programmes`/`channel_programmes`/`search_key`/`is_profile_item` — the
    crawl/match seed of hand-picked lists (yields nothing with no v1-list profile present). The select route now
    drops NSFW uploads from a children's channel's queues and segments too, matching the old legacy behaviour.
  - Ran the real `schedule` against the live DB: wrote `web/public/schedule-1.json … schedule-5.json` + stats.json
    (all version 2, compact). Per channel (shows / episodes, playable copies only; tapes = segments; 0 films on
    every channel, as few films are tagged to a Classic network — a later crawl concern, out of scope):
    ch1 BBC One 56/639 (50 tapes, 47-day loop); ch2 BBC Two 35/376 (29, 38d); ch3 ITV 39/781 (56, 101d);
    ch4 Channel 4 35/444 (19, 42d); ch5 CBBC 140/4503 (0 tapes, 68d). `python -m ruff check tools` clean;
    `python -m pytest -q` 285 passed (289 before: −3 compare, −2 Alex/v1, −1 watershed, +2 new, and a stale CBBC
    preset assertion corrected to the final genre-routed preset).
  - Updated CLAUDE.md and README: profile v2 and its settings, `select.py` and plans, Classic as a version 2
    preset built from the tagged catalogue (playable-copies-only), and that the legacy `window()`/programmes path
    and Alex/the v1 path are gone.
  - _Requirements: R7, R8, R9.1_

## Phase 4: The presets (R9)

Neutral numbered profiles, all built on the one v2 schema and rules (no family theme — no names implying a gender or
age). Classic stays as it is. Five new profiles `Preset 1`–`Preset 5` are added; 1, 2, 4, 5 start as valid-but-empty
scaffolds (five channels each, empty `include`, default settings) ready for the owner to fill; Preset 3 is the home
for what was Alex, built from the `alex/` notes as per-channel `include` lists (no years, no genres) — but only when
the owner says those notes are ready. The site reads its profile list from `profiles.json`.

- [x] 35. Preset profile files and the one layout
  - Add the preset profiles (v2 schema, same reader as Classic). Each has five channels (numbers 1–5) with empty
    `include` and default settings, so each reads and plans to a valid (empty) schedule. No `year_from`/`year_to`,
    no `genres` — these profiles pick by `include` only (and whatever per-channel settings the owner later sets).
  - Preset 3 is reserved for the old Alex content; it stays an empty scaffold here. Building its channels from the
    `alex/` notes is a separate task the owner triggers (task 37) — the `alex/` folder is the owner's working notes
    and must not be read or touched until then.
  - Done as (with the owner): the family theme was dropped — profiles are neutral and numbered. Classic becomes
    `preset_0`; the five new ones are `preset_1`…`preset_5`. The file naming is uniform:
    - source: `catalogue/profiles/<id>_profile.json` (e.g. `preset_0_profile.json`, name "Classic");
    - output: a folder per profile, `web/public/schedules/<id>/<id>_schedule_N.json`, plus `<id>_listings.json`
      and `<id>_stats.json`, all gitignored (rebuilt, not committed).
    The old root `web/public/schedule-N.json`/`stats.json`/`listings.json` layout and the Classic-at-root
    special-case are gone. `config.SCHEDULES` → `web/public/schedules`; `schedule.profile_folder` gives every
    profile its own folder; `profiles.all_profile_ids`/`profile_path` derive the id from the `_profile` suffix (no
    `CLASSIC` constant). `loudness` globs the new tree; `reports.channel_name` reads the profile (legacy report
    rows that stored Classic as "classic" map to `preset_0`). Tests updated to the new names; ruff clean, pytest
    285. Empty presets 1–5 are not built yet (the owner's call) — their folders fill when `schedule` runs.
  - _Requirements: R9_

- [x] 36. The site reads the profiles and the new layout
  - The site offers Classic and Preset 1–5 and loads the chosen profile's schedules.
  - Done as: `web/src/lib/profile.ts` lists `preset_0`…`preset_5` with the display name each profile carries
    ("Classic", "Preset 1"…), defaults to `preset_0`, and `dataUrl(base)` resolves to
    `schedules/<id>/<id>_<base>` so every data file is read from the profile's own folder;
    `schedule.loadSchedule` fetches `<id>_schedule_N.json`. The stale hard-coded `alex`/Classic-at-root entries are
    gone, and the old orphaned `web/public/alex/` output was removed. A separate `catalogue/profiles.json` wasn't
    needed — the list is small and lives in `profile.ts`; revisit if it grows. Loading model settled: each profile
    writes its own folder and the site loads the current profile's set (this matches the build in task 35). Web
    typecheck/lint/tests/prettier all clean.
  - _Requirements: R9_

- [ ] 37. Build Preset 3 from the Alex notes (owner-triggered)
  - When the owner says the `alex/` notes are ready: turn each `alex/*.md` file into one of Preset 3's channels as
    an `include` list (the named programmes), no years and no genres. Per-channel settings (films, breaks,
    watershed, nsfw, children's adverts on the children's channel) as the owner specifies.
  - Do not start until the owner asks; do not read or change the `alex/` folder before then.
  - Tests: Preset 3 reads and plans; a known included programme appears on its channel.
  - _Requirements: R9_

- [ ] 38. Run, review and commit
  - Build every profile's schedules, confirm Classic is unchanged and the presets produce valid (empty or filled)
    schedules. Update CLAUDE.md and README: the neutral Preset profiles, `profiles.json`, and how to fill a preset.
  - Ask before committing.
  - _Requirements: R9_

## Phase 5: Requests (R13) — outline

- `wanted.json`, with the news and soap lists moved in from the code.
- The `request` command (title, person, network and genre; `--to`; `--yes`), `crawl --new`, and the request report.
- Events (design 2.2): the crawl classifies one-off broadcasts (the Olympics, a coronation or royal wedding, Live
  Aid, cup finals) as items of kind `event`, rather than tapes or turned away; `match` makes them titles of kind
  `event` with their date, and genres as segments get theirs. A channel's `events` on or off; shown once, and on
  their anniversary where seasonal.
- Competitions (R3.11): a table keyed by sport plus multi-sport ones, worked out from titles and summaries ("FA Cup
  Final 1990"), stored as a title's `competitions`; `matches` takes `"Football: Premier League"` and
  `"Sport: Olympics"` as it does subjects.
- Music channel segments: MTV, Kerrang, VH1, The Box, Q and Smash Hits recognised in `channels.py` (as
  `first_shown_on`, never one of Classic's five), off-air tapes of them asked for by `wanted.json`, and tagged Music
  Videos (task 15).

## Phase 6: Crawl settings (R10.5) — outline

- The year limits move into `catalogue/crawl.json`, with today's values. Widening them is a later step.

## Later

- [ ] Serve titles from an endpoint, not static files, before the catalogue outgrows them
  - Now: each title's page is a file (`web/public/titles/<slug>.json`, task 28): about 2,170 files and 18 MB, the
    largest a soap's at 1.1 MB, all re-uploaded after every `tag`. Cloudflare Pages allows 20,000 files per deploy
    and 25 MB per file, so there's room for now.
  - When the catalogue nears about 10,000 titles, a page nears 5 MB, or deploys get slow: put the title data in D1
    (or R2), and serve it from Pages Functions as reports already are: `GET /api/title?t=<slug>`, a paged
    `GET /api/catalogue` (type, search, least completeness), and a soap's episodes a year at a time.
  - The site stays static otherwise: the schedules are fine as files.
