# Title display information — design

Requirements: [requirements.md](requirements.md).

Two parts, done in order: enrich the catalogue with per-episode detail (so there is something to show), then
redisplay the now-panel around it. The display adapts to whatever enrichment produces, so some decisions below are
left to confirm against the real data when the work starts.

## 1. Enrichment (tools/rewind/)

### 1.1 Where the episode facts come from

`match` already fetches a TVmaze show with its seasons and episodes (`listings_tv.py`, cached in `web_cache`), and
matches each upload to an episode (`matches.how`, the episode's `season`/`number`). The episode's **title**, **air
date** and **summary** are already in that cached answer — enrichment reads them from the match, it does not make a
new request per episode. So the "polite, one-at-a-time, cached" rule is already satisfied by the existing fetch; the
new work is carrying those fields onto the episode row and the chapter.

To confirm when the work starts: whether the cached TVmaze episode payload retains summary/airdate, or whether the
show fetch needs `embed=episodes` widened. If a field was dropped at fetch time, the fetch keeps it; this stays one
request per show, not per episode.

### 1.2 What gets stored

- On the **episode** row: `title` (episode title), `aired` (air date, already present from task 5/6 of
  tagged-profiles — confirm), and `summary` (episode description). TVmaze summaries carry light HTML; strip it the
  way show summaries are already cleaned (`text.py`/`summaries.py`).
- On the **copy's chapter** (the dict the schedule writes and the site reads — today set in `classify.py`
  `classify_episode`, where a chapter gets `summary`, `link`, `source="Wikipedia"` from the whole-show match):
  - `episode` — the episode label (already set).
  - `episode_title` — the TVmaze episode title (new).
  - `summary` — the episode's own summary when present, else the show's Wikipedia summary (the current value).
  - `first_aired` — the cascade value (see 1.3).
  - `source`/`link` — the show's Wikipedia link stays (data source). The copy already carries its archive.org
    `link` (per-copy, task 25); the schedule output must keep both, distinctly (see 1.4).

### 1.3 The first-aired cascade

A single value, resolved in order, by what is known:

1. the episode's own air date (TVmaze `airdate`), when the upload matched a specific episode;
2. else the season/series year (the matched season's year, `seasons.year`);
3. else the show's first-aired year (the title's earliest season / first-aired year).

A film uses its stored release year directly. A segment/tape with no episode match uses whatever the tape's own data
gives, else nothing (the field is dropped, R2.1).

### 1.4 Two links through to the schedule

The schedule's chapter already carries the Wikipedia `link` + `source`. The copy separately carries its archive.org
`link`. The schedule writer (and the site's schedule JSON) must expose both without collision — e.g. the chapter's
`link`/`source` stays the data source (Wikipedia), and the copy's archive.org page travels as the existing per-copy
field the player already knows (confirm the field name in `schedule.py`/the schedule JSON when the work starts). No
raw filename or identifier is written for display; the archive.org URL is the page link already stored.

## 2. The now-panel (web/)

### 2.1 Fields and order

The panel (TV page; markup around `#tapeTitle`/`#tapeDesc` in `index.html`, rendered in `src/tv/now.ts`) shows, each
dropped when missing:

1. **name** — show or film name
2. **season / episode** — e.g. "S3 · E7" (hidden for a film or a segment)
3. **episode title**
4. **description** — the chapter summary (episode's own, or the show fallback)
5. **genre tags** — the title's genres
6. **first aired** — the cascade value

Type adapts the set: a film shows name, description, genres, first aired (its release year); a segment/tape may show
only name, description, first aired.

### 2.2 The two source links

Replace the old "About this tape" `<details>` block with two plain links in the panel, each `target="_blank"
rel="noopener"`, no raw filename or identifier shown:

- **Video source** → the copy's archive.org page (the per-copy link).
- **Data source** → the show's Wikipedia page (the chapter's data-source link). Hidden when the title has no
  Wikipedia page (segments/tapes, R3.3).

### 2.3 Where the values come from

These fields travel in the schedule JSON the site already loads (`web/public/schedule-N.json`), set by the
enrichment in part 1. No new site fetch. `now.ts` reads the current chapter and renders the fields it has.

## 3. Testing

- **Python:** saved TVmaze answers in `tools/tests/data/` (no network), reusing the existing fixtures (Red Dwarf,
  Star Trek TNG, The Simpsons, Gargoyles, DuckTales). An episode gets its title/date/summary; the first-aired
  cascade falls back correctly; a missing episode summary falls back to the show's.
- **Web (vitest):** the panel renders each field and hides missing ones; both links point where they should and open
  in a new tab; a film and a segment render without the fields they lack.
- The owner does the browser/visual check.
