# Title display information — requirements

The "what's on now" panel on the TV page shows too little, shows it untidily, and duplicates the archive listing
rather than linking to it. At the same time the catalogue only holds a whole-show Wikipedia summary, not per-episode
facts, so even a tidy panel has little to show for an individual episode.

This feature enriches the catalogue with per-episode detail during tagging, then redisplays the now-panel around it:
a clean field order, and two plain source links in place of the old "About this tape" block.

## Dependencies and scope

- Builds on the catalogue the **tagged-profiles** spec produces: `titles`, `seasons`, `episodes`, `matches` and the
  per-copy chapters the schedule reads. This spec adds fields to episodes and the chapters the schedule writes; it
  does not change how titles are matched or how channels are selected.
- Start this only once tagged-profiles is finished and verified, so the data shape is settled.
- Enrichment data comes from **TVmaze** (already used by `match`, cached in `web_cache`) for episodes, and the
  release year already stored for films. No new data source.
- `web/about.html` is out of scope; it gets a separate later overhaul.

## Requirements

### R1 — Per-episode enrichment

**R1.1** For every matched episode, the tagger SHALL store the episode's **title**, **air date** and
**summary/description** from TVmaze (via the match already made), on the episode and on the copy's chapter that the
schedule reads.

**R1.2** The tagger SHALL derive a **first-aired** value by cascade: the episode's own air date when known; else the
season/series year when known; else the show's first-aired year.

**R1.3** The episode **description** SHALL be the episode's own TVmaze summary when present, and SHALL fall back to
the show's Wikipedia summary when absent, so a description is always shown.

**R1.4** Both the show's **Wikipedia** link (the title's data source) and each copy's **archive.org** link (the
video source) SHALL ride through to what the schedule writes.

**R1.5** Enrichment SHALL run for every title during the tag/match pipeline, cached for good like the other lookups,
one request at a time with the existing pause, waiting and retrying on 429 and otherwise staying polite to TVmaze.

**R1.6** The TMDB key SHALL never be logged or cached (unchanged rule, restated because enrichment touches the
lookup paths).

### R2 — The now-panel

**R2.1** The "what's on now" panel SHALL show, in this order, each field dropped when it is missing: show/film
**name**, **season / episode**, **episode title**, **description**, **genre tags**, **first aired**.

**R2.2** What a field shows SHALL adapt to the title's type: a film has no season/episode; a segment/tape may have
neither an episode title nor a Wikipedia page.

### R3 — The two source links

**R3.1** The panel SHALL show a **Video source** link (replacing "About this tape") to the copy's archive.org page,
opening in a new tab, showing neither a raw filename nor an identifier.

**R3.2** The panel SHALL show a **Data source** link (replacing "About this title") to the show's Wikipedia page,
opening in a new tab, as a plain link.

**R3.3** When a title has no Wikipedia page (e.g. a segment/tape), the Data source link SHALL be hidden rather than
shown empty or broken.

### R4 — Checks

**R4.1** Python checks SHALL pass: `python -m ruff check tools` and `python -m pytest`.

**R4.2** Web checks SHALL pass: `cd web && npm run typecheck && npm run lint && npm test && npx prettier --check .`.

**R4.3** Enrichment tests SHALL use saved TVmaze answers with no network; the owner does the browser/visual check.
