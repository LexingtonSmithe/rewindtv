# Tagged catalogue and configurable profiles: design

Requirements: [requirements.md](requirements.md). This says how they're met in the existing code (`tools/rewind/`,
`web/`), what's added, what changes and in what order. Requirement numbers are given as R1–R13.

## 1. Overview

The crawl stays as it is: it finds uploads on archive.org and sorts each into an **item** (episode, tape, film,
advert, rejection), kept in the `items` table. What's new sits between the crawl and the schedule:

```
wanted.json ──► crawl ──► items ──► match ──► shows / seasons / episodes ──► tag ──► labels, ratings, measures
 (what to look for)  (uploads, as now)    (TVmaze, TMDB)                          (+ shows.json hand corrections)
                                                                                          │
              profiles/*.json (channel settings) ──► select ──► channel plan ──► lay out (today's engine) ──► schedule-N.json
```

- **match** (new, `tools/rewind/listings_tv.py`): each programme the items name is matched to a TVmaze show (and a
  TMDB one); its seasons and episodes are read from TVmaze, and each upload is matched to the episode it is.
- **tag** (new, `tools/rewind/tags.py`): each show, season and film gets its labels (R2–R6, R11), rating and measures
  (R12), from the listings, summaries, today's rules and hand corrections.
- **select** (new, `tools/rewind/select.py`): a channel's settings (R7, R8) pick shows, seasons, episodes, films, tapes
  and breaks, and make a **channel plan**.
- **lay out**: today's `schedule()` loop, changed to take a channel plan instead of working out Classic's or a themed
  channel's content itself. Its fairness, dayparts, repeats and break logic stay as they are.

Each step can be run on its own (`match`, `tag`, `schedule`) and each is rebuilt from what came before, so a change
to a rule or a hand correction only needs that step and those after it re-run.

## 2. Data

### 2.1 What's kept where

| What | Where | In git | Rebuilt by |
|---|---|---|---|
| What to look for (R13.1) | `catalogue/wanted.json` | yes | hand, `request`, `programmes` (Wikipedia list) |
| Hand corrections to uploads (as now) | `catalogue/overrides.json` | yes | hand, `reports` |
| Hand corrections to shows, seasons, films (R1.6, R3.6, R5.3) | `catalogue/shows.json` (new) | yes | hand, `request` |
| Profiles (R7–R9) | `catalogue/profiles/*.json` | yes | hand |
| Uploads (items), crawl state, loudness, caches, reports | SQLite, as now | no | crawl |
| Titles (shows, films, segments), seasons, episodes, labels, matches | SQLite, new tables | no | `match`, `tag` |

`catalogue/programmes.json` (the Wikipedia list) stays as an input: `programmes` still writes it, and each of its
entries counts as wanted ("popular"). The hand lists in the code (`NEWS_PROGRAMMES`, `SOAP_PROGRAMMES`) move into
`wanted.json`.

### 2.2 New tables

`save_items` replaces the whole `items` table on every crawl; the new tables are separate, so it doesn't touch them,
and `match` and `tag` rebuild them. Labels that a show can have several of are JSON lists in a column (SQLite's
JSON functions can query them), not join tables: there are about 1,500 shows, and everything is read into memory to
schedule anyway.

```sql
CREATE TABLE titles (
    key        TEXT PRIMARY KEY,  -- a stable id: "tvmaze:123", "tmdb-film:456", or from the name when unmatched
    kind       TEXT NOT NULL,     -- show, film, segment or event (event: phase 5)
    name       TEXT NOT NULL,     -- as listed ("Red Dwarf"); what includes and excludes name
    year       INTEGER,           -- first aired (a film's or segment's year)
    tvmaze     INTEGER, tmdb INTEGER,
    data       TEXT NOT NULL      -- JSON: labels (below), rating and its source, measures, summary, link
);
CREATE TABLE seasons (
    title_key  TEXT NOT NULL,     -- titles.key (a show's)
    number     INTEGER NOT NULL,  -- 0 for specials outside the seasons (R6)
    first_aired TEXT,             -- the season's first episode's date
    data       TEXT NOT NULL,     -- JSON: year, decade, rating (when it differs from the show's), completeness, episodes known
    PRIMARY KEY (title_key, number)
);
CREATE TABLE episodes (
    title_key  TEXT NOT NULL, season INTEGER NOT NULL, number INTEGER NOT NULL,
    title      TEXT, aired TEXT,  -- the episode's own title
    data       TEXT NOT NULL,     -- JSON: special, seasonal, rating raised by reports, TVmaze id
    PRIMARY KEY (title_key, season, number)
);
CREATE TABLE matches (            -- which upload is which episode, film or segment
    item       TEXT PRIMARY KEY,  -- items.key
    title_key  TEXT NOT NULL, season INTEGER, number INTEGER,
    how        TEXT NOT NULL      -- numbers, date, title, order, special, film, segment, hand, none (see 3.3)
);
```

The link column is `title_key` rather than `title` because `episodes` already has a `title` (the episode's name).

A **title** is a show, a film, a segment or an event:
- a **show** has seasons and episodes;
- a **film** is a row (kind `film`) with no seasons; its uploads are matched to it in `matches` with `how` = `film`;
- a **segment** is an off-air reel block (an evening's recording, a continuity tape) kept whole, a row of kind
  `segment` with its year and first-shown-on channel taken from the recording.
- an **event** (phase 5) is a one-off broadcast, not part of a run: the Olympics, a coronation or royal wedding,
  Live Aid, a cup final. Often hours long, sometimes in parts, shown once rather than looped, and a natural fit for
  its anniversary (seasonal, 4.2). A concert is an event with the genre Live Music: performance isn't a kind of its
  own, since Live Aid is both.

One table keeps one set of tag, select and correction code for all of them.

**Kind is shape, genre is content.** The kind says how a title is scheduled (a run in order, one long piece, a
recording shown whole, a one-off); the genre says what it is, and cuts across every kind. So Sport is a genre, not a
kind: it comes as shows (Match of the Day), events (an FA Cup final), segments (World of Sport off air) and films
(Escape to Victory), and a Sport channel takes them all. Competitions (Premier League, Champions League, the
Olympics, which spans sports) are a label of their own in phase 5, like subjects, not a third genre level: a sport
title's `competitions`, from a table keyed by sport (and multi-sport ones), written `"Football: Premier League"` or
`"Sport: Olympics"` by a channel and matched as subjects are.

### 2.3 Labels on a title

`titles.data` holds:

```json
{
  "genres": ["Sitcom", "Science Fiction"],   // the most specific that fit; parents are implied (4.1)
  "subjects": [],              // only with a sub-genre that takes one: HIGNFY ["Current Affairs"] (4.1)
  "genres_source": "tvmaze",   // tvmaze | tmdb | summary | hand
  "countries": ["GB"],
  "first_shown_on": "BBC Two",
  "format": "series",          // series | serial | one-off | short
  "animated": false,
  "audience": "family",        // pre-school | children | family | teen | adult
  "dayparts": ["evening", "night"],
  "language": "en",
  "rating": "12", "rating_source": "tmdb:GB",   // always British; "tmdb:US" when converted from an American one
  "renown": {"tmdb_votes": 468, "wikipedia_views": 18234},   // how well known, by outside source (not viewers' votes)
  "completeness": 0.61,        // share of regular episodes on archive.org and playable
  "years": [1988, 2020],       // its first and last seasons began
  "decades": ["80s", "90s", "00s", "10s"],   // when its seasons began: a label, for showing
  "wanted": ["popular", "request:2026-11-02 Alan Titchmarsh"]
}
```

`source` (off-air, VHS, DVD, HD rip) belongs to an upload, so it goes on the item at crawl time, worked out from its
title and description. Seasonal belongs to an episode (`episodes.data.seasonal`) or a season.

## 3. Matching to TVmaze and TMDB (R1)

### 3.1 Shows

For each programme name the items give (an episode item's `programme`, and every wanted entry):

1. Look it up on TVmaze (`/search/shows?q=`). Keep the results whose name matches (accents and punctuation folded)
   and that began by the latest year of the uploads, and take the one that began closest to the earliest upload
   year. This is the rule `known_episodes` already uses in profile reports.
2. Fetch its seasons and episodes (`/shows/{id}?embed[]=seasons&embed[]=episodes`, and `/shows/{id}/episodes?specials=1`
   for specials). TVmaze gives each episode a season, number, title, air date and type (regular, or one of its
   special types).
3. Look it up on TMDB by TVmaze's IMDb or TheTVDB id where TVmaze gives one (`/find/{id}`), otherwise by name and
   first-air year; fetch its content ratings and genres.
4. Films: TMDB by title and year (`/search/movie`), then its release certifications.

Every answer is cached in `web_cache` for good, as summaries are now, and asked one at a time with a pause (TVmaze
allows 20 requests in 10 seconds and TMDB about 40; we stay well under both). That's about 2 requests per show for
TVmaze and 2 for TMDB: roughly 6,000 requests the first time for 1,500 shows, about an hour, and only new shows
after that.

`shows.json` can fix a match by hand: `{"Red Dwarf": {"tvmaze": 152}}`, or `{"tvmaze": null}` for "not on TVmaze".

### 3.2 Seasons and years (R2)

A season's `first_aired` is its first regular episode's air date, and its year is that date's year (its decade is a
label from it). A show's first and last years are its seasons'. Season 0 holds the specials.

For an unmatched show the season numbers come from the uploads (today's `episode_order`), and each season's year
from the earliest year in its uploads' titles or descriptions. Where there's none at all, the show's single year
from the wanted list or Wikipedia stands for every season.

### 3.3 Uploads to episodes

Each episode item of a matched show is matched to one of its TVmaze episodes. The first rule that gives exactly one
answer wins, and `matches.how` records which:

1. **numbers**: series and episode numbers in the upload (`EP_NUMBER`: S01E02, 1x02, "Season 1 Episode 2"…).
2. **date**: an air date in the title or description (`find_date`) equal to an episode's air date (for soaps,
   news-style daily shows).
3. **title**: the episode's own title in the upload's (today's `episode_name`), matched against TVmaze's episode
   titles with the same folding.
4. **order**: an absolute number ("Episode 47", "047.mp4", "Gargoyles - 101") counted through the regular episodes
   in order, and checked against the title if the upload has one. This is the case the report flags today.
5. **none**: kept, with today's ordering, as an episode not in the listing.

Two uploads matched to the same episode are copies; the schedule takes the best one: link-checked, then off-air if
the channel prefers it (R11.1), then the longest. This replaces `unique_episodes`.

## 4. Tagging (R3–R6, R11, R12)

All in `tags.py`, each label a small function from what's known about a show, so each can be tested on its own and
rerun cheaply.

### 4.1 Genres (R3)

**The list.** One table, `GENRES` in `tags.py`: each genre with the summary words that suggest it and its
sub-genres (R3.1), each sub-genre with its own words. `TAKES_SUBJECT` names the sub-genres that take a subject
(R3.4). Adding a genre or sub-genre is one entry there; nothing else names them. A check at import fails if a
sub-genre is under two genres, two entries share a name (folded as names are elsewhere), or `TAKES_SUBJECT` names
something not in the table.

```python
GENRES = {
    "Lifestyle": (r"lifestyle", {
        "Cookery": r"\bcook(ery|ing)\b|\bchef|\brecipe",
        "Gardening": r"garden",
        "Antiques": r"antique|collectabl|auction",
        "Motoring": r"motoring|\bcars?\b|motorists?",        # Top Gear
        ...
    }),
    "Sport": (r"\bsports?\b|sporting", {
        "Football": r"football|soccer|premier league|\bfa cup",
        "Boxing": r"\bboxing\b|\bboxer",
        "Wrestling": r"amateur wrestling|olympic wrestling|world of sport wrestling|big daddy|giant haystacks",
        ...
    }),
    "News": (r"\bnews\b", {}),
}
TAKES_SUBJECT = {"Quiz", "Panel Show"}
```

**What's stored.** A show's `genres` holds the most specific entries that fit: `["Antiques"]`, not
`["Lifestyle", "Antiques"]`; `["Sport"]` for Grandstand. A genre is stored on its own only when no sub-genre of it
fits. Parents are worked out when they're read (`expand(genres)` gives `{"Lifestyle", "Antiques"}`), so moving a
sub-genre to another genre in the table never leaves stale tags in the database.

**Working them out.** In order, stopping at the first that gives an answer:

1. **hand**: `shows.json` `"genres"` replaces the worked-out list; `"genres+"` and `"genres-"` add to it or take from
   it (`{"Antiques Roadshow": {"genres": ["Antiques"]}}`, `{"Gladiators": {"genres+": ["Game Show"]}}`).
2. **listings**: TVmaze genres and type, then TMDB genres, mapped onto genres (table below). Then, within each genre
   found, the summary's words for its sub-genres.
3. **summary**: where there's no listing, today's `PART_RULES` patterns give the genre, and the sub-genre words
   narrow it.

Narrowing rules:
- A sub-genre is added only under a genre the show already has. "Football" in a sitcom's summary doesn't make it a
  football show. This is how "what it is, not what it's about" (R3.3) is kept to in the code.
- If the summary names two or more sub-genres of the same genre (a multi-sport programme), the show keeps the genre
  alone (R3.2). Shows that really are two of them (a cookery travelogue) are set by hand.
- A listing genre that is already a sub-genre (TVmaze Food, Nature, Legal, Medical) is taken as it is.
- Sport is narrowed to Wrestling for wrestling shown as sport, staged or not (World of Sport). Only American sports
  entertainment (WWF, WCW, WWE) goes to Pro Wrestling instead (R3.3).

**Subjects** (R3.4). Only a show with a sub-genre in `TAKES_SUBJECT` gets one. It's the most specific entry the
summary (or, failing that, the title: "A Question of *Sport*") names, from the whole table: Football rather than
Sport. If it names two or more of one genre's sub-genres, the subject is that genre. Subjects are stored in
`subjects`, never in `genres`. So the narrowing rule above still holds: "sport" in a quiz's summary gives it a
subject, not the Sport genre. By hand, `shows.json` `"subjects"` replaces them
(`{"Have I Got News for You": {"subjects": ["Current Affairs"]}}`).

**Matching** (R3.7, R3.8). One function, `matches(show, entry)`, used by channel genres, channel excludes and
`request --genre` alike:
- `"Sport"` or `"Boxing"`: true if the entry is in `expand(show.genres)`. Subjects are not looked at.
- `"Quiz: Sport"`: true if `"Quiz"` is in `expand(show.genres)` and `"Sport"` is in `expand(show.subjects)`.
- An entry that isn't in the table, or a `X: Y` whose `X` doesn't take a subject, is an error when the profile is
  read.

| From | To |
|---|---|
| TVmaze Comedy + type Scripted, a sitcom in the summary | Comedy → Sitcom |
| TVmaze Comedy + type Variety / Talk Show | Comedy, narrowed to Sketch, Stand-up or Panel Show by the summary |
| TVmaze Science-Fiction / Fantasy / Supernatural | Sci-Fi & Fantasy → Science Fiction / Fantasy / Supernatural |
| TVmaze Crime; Espionage; "detective", "police" | Crime (→ Spy for Espionage; Detective, Police by the summary) |
| TVmaze Legal, Medical | Drama → Legal, Medical |
| TVmaze Children, TMDB Kids | Children's |
| TVmaze type Game Show; "quiz" in the summary | Game Show & Quiz (→ Quiz, Game Show, Dating by the summary); a subject for Quiz |
| "panel game", "panel show" in the summary | Comedy → Panel Show, with a subject |
| TVmaze type Variety, Talk Show; "entertainment" | Entertainment & Variety (→ Chat Show, Talent Show… by the summary) |
| TVmaze Sports + "WWF", "WCW", "WWE", "professional wrestling" | Entertainment & Variety → Pro Wrestling (not Sport) |
| TVmaze type Documentary; Nature; History | Documentary & Factual (→ Nature & Wildlife, History) |
| TVmaze Food; Travel | Lifestyle → Cookery; Travel |
| TVmaze type Reality with lifestyle words in the summary | Lifestyle, narrowed by the summary |
| Motoring words in the summary of a factual or reality show (Top Gear) | Lifestyle → Motoring (not Documentary & Factual) |
| TVmaze type Reality (others) | Reality (→ Docusoap, Reality Competition by the summary) |
| TVmaze type Sports | Sport, narrowed by the summary |
| TVmaze type News; today's news list | News |
| TVmaze Drama + "soap opera"; today's soap list | Soap |
| … | (one row per TVmaze genre and type; the full table goes in the code) |

Films keep today's genre detection (`films.GENRES`), mapped onto the same list (martial arts → Action & Adventure →
Martial Arts, horror → Horror & Thriller → Horror, and so on).

The tag report shows genres as `Lifestyle › Antiques`, with where they came from, and lists how many shows each
genre and sub-genre has, so thin or empty ones are easy to see (they're kept: R3.9). Subjects show as `Quiz: Sport`.

### 4.2 The other labels (R4, R11)

- **countries**: TVmaze's network or web channel country, else TMDB's `origin_country`, else GB for Classic's British
  channels.
- **first shown on**: one of `tag.FIRST_SHOWN_ON`, a closed list of 13 (BBC One, BBC Two, ITV, Channel 4, Channel 5,
  CBBC, Sky One, Nickelodeon, Cartoon Network, Disney Channel, Fox Kids, US Networks, Other), so a channel can pick
  from it. Network names fold in through one table: ITV1–4, CITV, GMTV and the ITV companies are ITV; E4, More4 and
  S4C are Channel 4; BBC Three, Four, iPlayer, Dave and UKTV are BBC Two (Dave mostly showed old BBC programmes);
  CBeebies is CBBC; British and American cable (FX, Comedy Central, HBO, Paramount Comedy) is Sky One, as is an
  American network the table doesn't know; NBC, CBS, ABC, FOX, The WB and syndication are US Networks. From
  Classic's channel first, then TVmaze's network, unless that's a later home (TVmaze gives today's), then TMDB's
  first network.
- **format**: TVmaze type Miniseries → serial; a show of one episode → one-off; a typical episode under 15 minutes →
  short; otherwise series.
- **animated**: TVmaze type Animation, TMDB genre Animation, or "animated" or "cartoon" in the summary.
- **audience**: pre-school from TV-Y or "pre-school" in the summary; children from Children's; family from Family or a
  U or PG rating; teen from TV-14 with Children's or "teen"; otherwise adult.
- **dayparts**: today's `parts_for`, as a label instead of being worked out while laying out.
- **language**: TVmaze's language.
- **seasonal** (episodes): Christmas from "Christmas", "Xmas" or "Noel" in the episode title, or an air date from 20
  to 26 December for a special; Halloween from "Halloween" or 31 October.
- **source** (uploads, at crawl time): off-air from today's off-air signs (`OFF_AIR`, a channel and date in the
  title, "recorded"); VHS, DVD or HD from the words in the title (`MODERN_RIP` and the like).

### 4.3 Ratings (R5)

In order, recording which gave the answer:

1. **hand**: `shows.json` for a show, season or film.
2. **TMDB, British**: the GB content rating (TV) or release certification (films): U, PG, 12, 12A (as 12), 15, 18.
3. **TMDB, American**, converted as it's read: TV-Y, TV-Y7, TV-G and G → U; TV-PG and PG → PG; TV-14 and PG-13 → 12;
   R → 15; TV-MA and NC-17 → 18. Only the British rating is kept; the source says it was converted (`tmdb:US`).
4. **worked out**: Children's or pre-school → U; Family → PG; today's watershed rules (`AFTER_WATERSHED` patterns,
   the after-watershed list) → 18; a film with heavy nudity → 18, light nudity or horror → 15; otherwise PG for
   comedy, entertainment and factual, and 12 for drama, crime and sci-fi.

Viewers' NSFW reports, acted on through `reports.py`, now set an episode's rating to 18 (`episodes.data.rating`)
instead of the upload-level `nsfw` flag. The flag is still read for uploads that already have it.

### 4.4 Specials (R6)

An episode is a special exactly when TVmaze lists it among the specials (season 0 here), or `shows.json` says so.
Nothing else, so Treehouse of Horror (a regular episode on TVmaze) isn't one and Smeg Ups (a TVmaze special) is.

### 4.5 Measures (R12)

- **completeness**: for a show and each season, the regular episodes matched to at least one playable upload,
  over the regular episodes TVmaze lists. Unmatched shows have none (they pass a minimum-completeness filter only if
  the channel names them as includes).
- **renown**: how well known a show or film is from outside sources, kept per source: TMDB's vote count
  (`tmdb_votes`, every show and film) and Wikipedia pageviews where `programmes.json` has them (`wikipedia_views`).
  Filters and weighting use `tmdb_votes`. The name **popularity** is left for the site's own viewers' votes, should a
  voting system come later.

## 5. Profiles (R7–R9)

### 5.1 The file

Version 2 of `catalogue/profiles/<id>.json`. A setting left out means "no filter", or today's behaviour for flags
(R7.4):

```json
{
  "version": 2,
  "name": "Brother",
  "born": 1987,
  "channels": [
    {
      "number": 2,
      "name": "Sci-Fi",
      "years": [1990, 2009], "years_mode": "inclusive",   // exclusive | inclusive | inclusive-pre | inclusive-post
      "genres": ["Sci-Fi & Fantasy", "Quiz: Sci-Fi & Fantasy"],   // genres, sub-genres and "X: subject", mixed
      "exclude_genres": ["Horror"],     // same kinds of entry; any one rules a show out
      "countries": ["GB", "US"],
      "max_rating": "15",
      "watershed": true,
      "specials": false,
      "films": "yes",
      "adverts": "general",           // general | children | none
      "tapes": false,
      "hours": [0, 24],
      "include": ["Red Dwarf", "Star Trek: The Next Generation | TNG (1987-1994)"],
      "exclude": ["Lexx"]
    }
  ]
}
```

Channel settings also take `first_shown_on`, `format`, `animated` (true or false), `audience`, `source`,
`min_completeness`, `min_renown`, `weight_by_renown`, `seasonal` (`"in season"` or `"any time"`),
`dayparts` (a filter only when given, R11.3), and for news and soaps, `news_every` (hours) and `soap_hours`.

Include and exclude lines are today's syntax: other names after `|`, years in brackets. A name matches a show by its
listed name or any of the other names. A line may name a season (`"Red Dwarf series 7"`) to take only that season.

A version 1 file (Alex today) is read as version 2 by turning each channel's `programmes` into `include`, with
Alex's settings (adverts, children's adverts on 5, films of the shows, no news, no watershed). That keeps Alex
working until it's rewritten as Brother.

### 5.2 Classic as a preset (R9.1)

Classic's channels become:

```json
{"number": 1, "name": "BBC One", "first_shown_on": ["BBC One"], "years": [1990, 2005], "years_mode": "inclusive-pre",
 "wanted": ["popular", "news", "soap"], "watershed": true, "films": "yes", "adverts": "none", "junctions": true,
 "tapes": true}
```

CBBC is the same with `"years": [1984, 2005]`. Every setting Classic uses is one any profile can use. The one that
matters most is **`wanted`**: it limits a channel to shows on the wanted list for those reasons, so Classic keeps to
its curated list rather than every BBC One show the listings know of.

Against today's `window()`, the expected differences, which the P3 comparison will list, are:
- seasons after 2005 of shows that began in the era (Bargain Hunt, Doctors);
- the 2008 grace for shows that ended soon after 2005 (The Royle Family's 2008 specials).

Classic's schedules stay at `web/public/schedule-N.json`. At the change-over, the programmes on each Classic channel
are compared with today's (step P3 below). The aim is the same list, with the differences explained, before
Classic switches over.

### 5.3 Brother and the new presets (R9.2–R9.4)

- `alex.json` becomes `brother.json` (`"name": "Brother", "born": 1987`). Its schedules move to
  `web/public/brother/`.
- The site's profile list comes from a built `web/public/profiles.json` (id, name, folder) instead of the hard-coded
  `PROFILES` in `web/src/lib/profile.ts`.
- A stored choice of `alex` is read as `brother`, so viewers keep their choice.
- `/alex/*` keeps working until the next release after this one, as a copy, then goes.
- **Mum, Dad, Sister and Child** get starting files. Child has the five channels of R9.3, all with `"max_rating":
  "PG"`. The others have years suggested from `born` (R9.4) and a guess at genres for you to change, with no includes.

## 6. Selection (R2–R8)

`select.py` makes a **channel plan** for each channel: what goes in each queue, and the rules for laying it out.
`schedule()` then lays out the plan.

1. **Candidates.** All shows, or only those on the wanted list for the channel's `wanted` reasons.
2. **Filters.** Keep shows that have at least one of each chosen label: genres, countries, first shown on, format,
   audience; `animated` either way; at least `min_completeness` and `min_renown`.
   - Genres use `matches` (4.1). A show qualifies if it matches any entry in `genres` (or there are none) and none
     in `exclude_genres`. So `"Sport"` takes Grandstand (Sport) and a boxing show (Boxing, so Sport too);
     `"Boxing"` takes only the boxing show; `"Quiz: Sport"` takes A Question of Sport, which `"Sport"` doesn't.
   - `exclude_genres` wins over `genres`: Comedy excluding Sci-Fi & Fantasy drops Red Dwarf; Sport excluding Boxing
     drops boxing shows and keeps Grandstand. Excluding `"Sport"` doesn't drop A Question of Sport;
     excluding `"Quiz: Sport"` does.
   - An entry in either list that isn't in `GENRES` is an error when the profile is read, so a typo doesn't quietly
     empty a channel.
3. **Years.** For a channel with `years` from–to, a show qualifies if any season began in range. Its seasons that
   began in range are kept. Seasons from before the range are kept for inclusive and inclusive-pre; seasons from
   after it for inclusive and inclusive-post.
   - Soaps always take only the episodes aired in range, whichever mode is set (R3.10).
4. **Excludes** are taken out. Then **includes** are added whatever the filters, with their own years if given.
5. **Episodes.** Each season's episodes in TVmaze order, then the unmatched ones in today's order.
   - Specials (season 0) are dropped if `specials` is false.
   - Anything rated above `max_rating` is dropped. The rating comes from the episode, else its season, else its show.
     Includes are no exception (R8.3).
6. **News** shows (genre News; News as a subject doesn't count) go into the news pool, not into queues, with `news_every` as today's `NEWS_GAP`.
7. **Films.** Chosen by the same filters, in range by their year. `films: "only"` makes the queues empty and lays out films one
   after another. `"no"` leaves them out.
8. **Tapes and breaks.** Off-air tapes go in if `tapes` is true, and only on Classic-style channels with
   `first_shown_on`. Adverts follow today's `break_reels` and `suits`, with the rule from `adverts`.
9. **Constraints for the layout.**
   - With `watershed` on, anything rated 18 may start only from 21:00 and must end by 05:30. That generalises today's
     `film_fits` and the `late` set to every rated item.
   - With `seasonal: "in season"`, seasonal episodes are held back until their season comes round in the loop. The
     loop's days map onto dates from the EPOCH, so 25 December is a known day of the loop.
   - Dayparts are a tie-breaker, as now.

The plan is a plain data structure: queues, film pool, news pool, tapes, break pieces, hours, constraints. The layout
code doesn't need to know where any of it came from. Today's two branches in `schedule()` (Classic and `themed`)
become one.

## 7. Requests (R13)

New module `tools/rewind/requests.py` and command `python -I tools/catalogue.py request`:

```
request "Ground Force" "Gardeners' World"                       # by title
request --person "Alan Titchmarsh" --genre Gardening            # by person, narrowed (a genre or sub-genre)
request --network ITV --genre "Game Show & Quiz" --years 1990-1999   # by channel and genre
request ... --to mum:3                                          # and include it on Mum's channel 3
```

1. **Find.**
   - Titles: TVmaze and TMDB search.
   - A person: TMDB `/search/person` then `/person/{id}/combined_credits`, with credits as cast or crew kept.
   - A network: TMDB `/discover/tv` with the network and genre ids, and the first-air-date range for the years.
2. **Narrow.** Results are narrowed with the same filter code `select.py` uses, so `--genre Lifestyle` means exactly
   what it means on a channel.
3. **Confirm.** A numbered table is printed: title, years, first shown on, genres, rating, and whether it's already
   wanted or catalogued. Then you choose: all, none, or numbers (`--yes` for all, so I can run it on your
   instruction).
4. **Add.** Confirmed entries go in `wanted.json`, each with its TVmaze and TMDB ids and the request:
   `{"name": "Ground Force", "tvmaze": 5432, "tmdb": 3456, "wanted": "request", "request": "--person 'Alan
   Titchmarsh' --genre Lifestyle", "added": "2026-11-02"}`. With `--to`, the names are also added to that channel's
   `include`.
5. **Crawl only what's new.** `crawl --new` searches archive.org for wanted entries not yet searched. It sorts only
   the uploads it finds, then runs `match` and `tag` for those shows and link-checks only their uploads. The routine
   full crawl and its link checks are left for when you run them.
6. **Report.** `request --report` (and the end of `crawl --new`) writes `reports/requests.md`. For each request it
   lists each show with episodes, seasons and hours found, completeness, and which preset channels take it at the
   next `schedule`. It lists separately what was wanted but not found. The channel check runs `select.py` without
   laying anything out.

Because a request only ever adds to `wanted.json` (and maybe an include), the catalogue grows without any change to
the rules. Every channel's filters decide where the new shows go.

## 8. The crawl (R10.5, R13.1, R13.5)

- **What to search for.** `programme_search` searches the wanted list instead of `load_programmes()` plus the
  profiles' programmes. A wanted entry from a request or an include is searched with the looser rules that profile
  programmes have today (`picked`). The popular list keeps Classic's rules.
- **Year limits.** Today's limits (`YEARS`, `in_period`, `window`, film years) move into one place,
  `catalogue/crawl.json`, as settings with today's values. Widening them is the later step.
- **Source.** Each episode item gets its `source` label at crawl time (4.2).
- **What the crawl leaves alone.** Its sorting rules, politeness (4 at a time, pauses) and caches stay as they are.

## 9. The site

- **Profile list.** The menu reads `profiles.json` (5.3) instead of a fixed list.
- **Alex to Brother.** The stored profile `alex` is moved to `brother` on first load.
- **Schedules unchanged.** `schedule-N.json` keeps its format, so the player and guides don't change. The catalogue
  page's listings may later show genres and ratings, but that isn't part of this change.

## 10. Order of work

Each phase leaves Classic and Alex (later Brother) building and playing as now (R10.4). Each ends with the checks
passing and a report to look at.

| Phase | What | Schedules change? |
|---|---|---|
| **P1 Match** | New tables; `match` command: TVmaze shows, seasons, episodes; uploads to episodes. Report of matches and what didn't match. | No |
| **P2 Tag** | `tags.py`, `shows.json`, TMDB ratings; `tag` command and a report of every show's labels and rating, for you to correct. | No |
| **P3 Select** | Profile v2, `select.py`, channel plans; `schedule()` takes a plan. Classic as a v2 preset, compared with today's programme lists; Alex read as v1. | Classic: only explained differences |
| **P4 Brother and presets** | `alex` to `brother`, `profiles.json`, the site reads it; starting Mum, Dad, Sister, Child. | Yes: new profiles |
| **P5 Requests** | `wanted.json` (with news and soaps moved in), `request`, `crawl --new`, request report. | Only when requested |
| **P6 Crawl settings** | Year limits into `crawl.json` (today's values). | No |

P1 and P2 show you the tags before anything depends on them, which is when correcting them is cheapest. P3 is the
largest step and the riskiest for Classic, so the comparison with today's output decides when it switches over.

## 11. Testing

- **Unit tests, pytest, no network**, for:
  - the four year modes on a TNG-shaped show
  - each matching rule in 3.3, on uploads named the ways seen in the reports (S01E02, 01X02, "Season 3 - Episode 4",
    "101 - Awakening", untitled "01.mp4")
  - genre and rating mapping, specials, seasonal
  - genres: `expand`; a genre matching its sub-genres and a sub-genre matching only itself; a multi-sport summary
    giving Sport alone; WWF giving Pro Wrestling and World of Sport giving Wrestling; Top Gear giving Motoring;
    sub-genre words ignored outside the show's genres; `genres+` and `genres-`; the `GENRES` table check
  - subjects: A Question of Sport is Quiz with subject Sport and not a Sport show; `"Quiz: Sport"` matches it and a
    football quiz but not Mastermind; HIGNFY isn't put in the news pool
  - `exclude_genres`: Comedy without Sci-Fi & Fantasy drops Red Dwarf; Sport without Boxing keeps Grandstand;
    excluding Sport keeps A Question of Sport and excluding `"Quiz: Sport"` drops it; a named include still goes on
  - every channel setting in `select.py`
  - the watershed constraint
  - reading a version 1 profile
- **Recorded answers.** A few real TVmaze and TMDB answers are saved as test data (Red Dwarf, TNG, The Simpsons,
  Gargoyles), so matching is tested on the real shapes.
- **Classic comparison.** In P3, a test builds Classic both ways and lists the differences in programmes per
  channel.
- **Site.** The existing site tests stay, and get a test for the Alex-to-Brother move.

## 12. Risks

- **Wrong matches.** TVmaze has several shows of a name (DuckTales 1987 and 2017). The year rule picks right in the
  cases seen so far, the match report shows every choice, and `shows.json` corrects the rest.
- **Shows not on TVmaze.** Some British shows are missing or thin there. They're still catalogued, with today's
  ordering and Wikipedia's years and genres (R1.5). Ratings fall back to the rules in 4.3.
- **Rating guesses.** The worked-out ratings are rough. The P2 report lists every guessed one so you can check the
  ones that matter (anything 15 or 18, anything on Child).
- **Size and time.** About 6,000 listing requests the first time. The tables hold about 1,500 shows and 60,000
  episodes, which is small for SQLite. A schedule build adds a selection step of seconds.
- **Classic drifting.** Guarded by the comparison in P3 and the `wanted` and `years` settings.
