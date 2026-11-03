# Incremental catalogue — design (options sketch)

Requirements: [requirements.md](requirements.md). **Parked.** This sketches options only; the real design is written
after the investigation (tasks.md task 1) reports what the pipeline actually does today. Nothing here should be
built before that.

## The two layers

The hypothesis the investigation tests:

- **Stable layer** — titles, seasons, episodes, and all their tags (genres, subjects, rating, audience, format,
  first-shown-on, animated, renown, seasonal, completeness). Computed from cached listings; for a given show and the
  current tagging rules, re-running produces the same answer. Changes only when the *rules* change or a *hand
  correction* changes.
- **Volatile layer** — copies: each upload of a title/episode, its `source`, archive.org `link`, and freshness
  (playable, last checked, fails, NSFW, reported broken). Changes whenever archive.org changes.

If that split holds, the expensive stable layer is computed once and kept; the cheap volatile layer is re-crawled
often.

## Options to weigh (after the investigation)

### Option A — recompute guard (smallest change)
Keep the current rebuild model, but skip re-tagging a title whose inputs (cached listings + its `shows.json` entry +
the rule version) are unchanged since last run. A stored hash/fingerprint per title decides. `tag --force`
recomputes everything. Copies are always re-crawled.
- Pro: minimal structural change; the db stays "derived" but stops redoing identical work.
- Con: needs a correct fingerprint (easy to get subtly wrong — a missed input means a stale tag).

### Option B — durable titles/tags, re-crawl copies (the owner's shape)
Titles/tags persist as first-class stored data, not rebuilt by default. `crawl`/a new `refresh` updates only the
copies layer (links, freshness). Tagging runs on demand (new titles, changed rules, changed corrections).
- Pro: matches the mental model; cheap routine refresh; stable data is genuinely kept.
- Con: more moving parts; needs a clear "recompute this / all" path (R2.3) and care that corrections still re-apply.

### Option C — corrections into the db, files as import/export
Fold `overrides.json`/`shows.json` into db tables, with a git-tracked export for review (R2.1). `programmes.json`
stays an input (it is a seed list, not a correction).
- Pro: one place for corrections; still reviewable via export.
- Con: loses the "edit a file in git" simplicity; only worth it if B makes the db durable anyway.

## What stays true in every option

- Hand corrections remain human decisions: durable and reviewable in git (R2.1).
- A full recompute stays possible on demand (R2.3).
- `programmes.json` is a seed/input, not derived — it does not move into "derived data" regardless.
- The web cache (`web_cache`) already avoids re-fetching the network; this spec is about recompute, not re-fetch.

## Open questions for the investigation to settle

1. How durable is the db already after phase 2b (task 24)? Option B may be half-built.
2. What dominates rebuild cost — tagging compute, or something else?
3. Is a per-title fingerprint (Option A) reliable given all the tag inputs?
4. Do the three correction files have overlapping or clean-separate roles?
