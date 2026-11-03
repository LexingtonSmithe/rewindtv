# Incremental catalogue — requirements

**Status: parked.** This spec frames a question and a possible change; it is not scheduled. Start it (beginning with
the investigation in tasks.md task 1) only after the tagged-profiles work is finished and verified, and only if the
investigation shows the change is worthwhile.

## The question

Today the catalogue is produced by a pipeline — `crawl` finds uploads, `match` ties them to TVmaze/TMDB shows and
episodes, `tag` works out genres/ratings/labels/measures — and the database is treated as derived output that can be
rebuilt. Hand corrections live in files in git (`catalogue/overrides.json`, `catalogue/programmes.json`,
`catalogue/shows.json`) so they survive a rebuild and are re-applied each run.

The owner's observation: a full re-derive is expensive, and most of what it recomputes never changes. A programme's
**title and tags** (genres, rating, first-aired, audience, renown, etc.) are stable once correct — a 1994 episode
will not change its genre. The data that genuinely churns is the **copies / archive links**: uploads on archive.org
appear, disappear, and get re-uploaded under new identifiers.

So the shape the owner is reaching for: **titles + tags are durable stored data (computed once, kept), and only the
copies/links layer is re-crawled.** This spec is to check whether that is true and worthwhile, then (separately)
design the change.

## What must be established first (the investigation)

Before any change, a read-only investigation SHALL establish, with file/line evidence:

**R1.1** What a `crawl` / `match` / `tag` run actually recomputes versus reuses today: what is cached (the
`web_cache` TVmaze/TMDB/Wikipedia answers), what is persisted across runs, and what is wiped and rebuilt. In
particular, what phase 2b ("the catalogue is ours", tagged-profiles task 24) already made durable.

**R1.2** Which catalogue data is **stable** (titles, seasons, episodes, tags, ratings, measures) versus **volatile**
(copies: `source`, `link`, playable/last-checked/fails/NSFW/broken).

**R1.3** The real cost of a rebuild today: roughly how long, how many network requests (if any, given the cache),
and which step dominates.

**R1.4** What the three correction files each do today, where and when each is read, and which survive a rebuild:
- `catalogue/programmes.json` — Classic's seed list (wanted programmes + news/soap/hand lists): an **input**.
- `catalogue/shows.json` — hand corrections keyed by show name (ids, label overrides).
- `catalogue/overrides.json` — hand corrections keyed by archive identifier (per-upload: summary, broken, NSFW).

**R1.5** Whether, in a "titles+tags durable, copies re-crawled" world, the correction files would still be needed,
change role, or could partly fold into the database.

## What a change would need to preserve (acceptance criteria, if the change is pursued)

**R2.1** Hand corrections SHALL remain durable and reviewable in git (they are human decisions, not derived data) —
unless the investigation shows a better home with the same durability and review.

**R2.2** Re-crawling the copies layer SHALL be possible without recomputing stable titles/tags.

**R2.3** A full recompute SHALL still be possible on demand (e.g. after changing the tagging rules), so stable data
is "keep by default, recompute when asked", not "frozen".

**R2.4** The existing checks SHALL pass: `python -m ruff check tools`, `python -m pytest`.

## Out of scope

- The change itself is not designed here; design.md sketches options only. The investigation decides whether and how
  to proceed.
- No behaviour changes to tagged-profiles, the select route, or the profiles work.
