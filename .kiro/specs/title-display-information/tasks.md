# Title display information — tasks

Design: [design.md](design.md). Requirements: [requirements.md](requirements.md).

Enrich first, then tidy the display around what enrichment actually produces. Start this spec only once
**tagged-profiles** is finished and verified, so the catalogue data shape is settled.

Every task ends with the checks passing: `python -m pytest`, `python -m ruff check tools`, and for site changes
`cd web && npm run typecheck && npm run lint && npm test && npx prettier --check .`. Enrichment tests use saved
TVmaze answers with no network; the owner does the browser/visual check. `web/about.html` is left for its later
overhaul.

- [ ] 1. Per-episode enrichment in the tagger
  - For every matched episode, carry from the TVmaze match already made (design 1.1 — one request per show, not per
    episode) the episode's **title**, **air date** and **summary/description** onto the episode row and onto the
    copy's chapter the schedule writes (design 1.2). Today `classify.py` `classify_episode` only puts the whole-show
    Wikipedia summary/link/source on the chapter.
  - Strip TVmaze's light HTML from the episode summary the way show summaries are already cleaned.
  - **First aired** cascades (design 1.3): episode air date if known → season/series year if known → show's
    first-aired year. A film uses its release year.
  - **Episode description**: the episode's own summary when present; else the show's Wikipedia summary (today's
    value), so there is always something.
  - Keep both links through to the schedule (design 1.4): the chapter's Wikipedia link/source (data source) and the
    copy's archive.org page (video source), without collision. Confirm the per-copy link field name in the schedule
    JSON before wiring the display.
  - Enrichment covers every title during tag/match; no new per-episode request, so the existing cache and politeness
    hold. Never log or cache the TMDB key.
  - Tests (saved answers, no network): an episode gets its title/date/summary; the cascade falls back correctly; a
    missing episode summary falls back to the show's.
  - _Requirements: R1_

- [ ] 2. Tidy the now-panel and the two source links
  - The "what's on now" panel (TV page; `index.html` around `#tapeTitle`/`#tapeDesc`, rendered in `src/tv/now.ts`)
    shows, in order, each field dropped when missing: **name**, **season / episode**, **episode title**,
    **description**, **genre tags**, **first aired** (design 2.1).
  - Replace the "About this tape" `<details>` block with two plain links, each opening in a new tab
    (`rel="noopener"`), neither showing a raw filename or identifier (design 2.2):
    - **Video source** (was "About this tape") → the copy's archive.org page.
    - **Data source** (was "About this title") → the show's Wikipedia page; hidden when the title has no Wikipedia
      page (segments/tapes).
  - Fields adapt to type: a film has no season/episode; a segment/tape may have neither an episode title nor a
    Wikipedia page; first aired uses task 1's cascade.
  - Tests (vitest): the panel renders each field and hides missing ones; both links point where they should and open
    in a new tab; a film and a segment render without the fields they lack.
  - Site checks pass; the owner does the browser/visual check.
  - _Requirements: R2, R3_

- [ ] 3. Documentation and commit
  - Update CLAUDE.md and README: the per-episode fields, the first-aired cascade, the now-panel fields and the two
    source links.
  - Ask before committing.
  - _Requirements: R4_
