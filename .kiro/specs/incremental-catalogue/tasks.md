# Incremental catalogue — tasks

Design: [design.md](design.md). Requirements: [requirements.md](requirements.md).

**Parked.** Do not start until the tagged-profiles work is finished and verified. Task 1 is a read-only
investigation; it gates everything after it — the design and any change are decided from its findings, not before.

- [ ] 1. Investigate the pipeline (read-only, no code changes)
  - Establish, with file/line evidence, what `crawl` / `match` / `tag` recompute versus reuse today; what is cached
    (`web_cache`), persisted, or wiped; and how durable the db already is after phase 2b (task 24). (R1.1, R1.3)
  - Map the stable layer (titles/tags) versus the volatile layer (copies/links). (R1.2)
  - Document what `catalogue/programmes.json`, `catalogue/shows.json` and `catalogue/overrides.json` each do, where
    and when each is read, and which survive a rebuild. (R1.4)
  - Assess whether, in a "titles+tags durable, copies re-crawled" world, the correction files stay, change role, or
    partly fold into the db. (R1.5)
  - Deliverable: a findings report under `.agents/tasks/incremental-catalogue/` (or a short doc the owner picks),
    plus a recommendation among design.md's options A/B/C. No code is changed.
  - Suggested shape: the `bundled://investigate` recipe with a self-contained brief and the questions above.

- [ ] 2. Decide and (re)write the design
  - With the owner, pick an option (A/B/C or a mix) from the findings. Rewrite design.md as a real design.
  - Only then break the change into implementation tasks below.

- [ ] 3+. Implementation tasks
  - Written after task 2. Must preserve R2.1–R2.4: corrections durable and reviewable, copies re-crawlable without
    recomputing stable data, full recompute still possible on demand, checks pass.
