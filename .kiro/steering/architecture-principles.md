# Architecture principles: follow them, don't work around them

The project is moving from the MVP's batch pipeline (`programmes` → `crawl` → `match` → `tag` → `schedule`, each step
re-doing everything and collecting side jobs) to small services with one job each. The full picture — today, the
target, the scenarios as flow diagrams, and the gap — is in `.kiro/specs/architecture/architecture.md`. Read it
before designing any change that adds behaviour, and keep it up to date when a decision changes it.

Every past "simple" change grew because a job was added to whatever function was nearest. Don't repeat that: the
easy place to put something is usually the wrong one.

## The principles

1. **The catalogue is our data.** Titles, seasons, episodes, tags, ratings, what's missing. Uploads are *copies* of
   it, one source among others. Never build or decide catalogue data from uploads alone.
2. **Strict list in, list out.** A service works on exactly the items it's given and says what it did. It never
   decides for itself what to work on ("everything", "what's ready").
3. **One job per service.** A service does not also write reports, rebuild the site, tag on the side, or trigger
   another service. Chaining is the owner's call, not the code's.
4. **Per item, saved as it goes.** One item at a time, complete when saved; stoppable and re-runnable; polite and
   cached towards every outside service; the shared progress lines and timings.
5. **Stored data changes only by retrieval or a confirmed correction** (steering: historic-data-changes).
6. **Inputs and outputs are kept apart.** Hand-owned inputs live in `catalogue/` (in git) and are never written by
   tools. Generated outputs go to `web/public/`, `reports/user_reports/` (what the owner asked for through
   `data-reports`) or `reports/function_reports/` (what a service writes after it acts).
   The owner's own data is moving from files in `catalogue/` to the database, through its store owners, and the whole
   database is backed up by the `backup` command: requests are rows in `owner_requests`, and a title's values (its
   labels set by hand, which listing a name means) are rows in `title_values` and `name_pins`, set in the back office
   (title-values spec). `catalogue/corrections/titles.json` is retired, and so is `uploads.json`: the owner's upload excludes are rows in
   `upload_excludes` (upload-excludes spec), set on the back office's Excluded page. Requests by link are
   made only in the back office; name requests (`catalogue/requests.txt`, `request`, or the back
   office's add page, queued one after another) stay: no requests page is planned (owner, 16 Nov 2026).
7. **Services import the shared library, never each other.** Sources (archive.org, TVmaze, TMDB, Wikipedia), the
   retrieval steps, the store, and text/progress/timings helpers are the library. A helper lives in the module its
   subject belongs to, not the one that first needed it. Only the **front doors** import services: the command line
   (`cli.py`) and the back office (`tools/rewind/backoffice/`), which only `cli.py` imports.
8. **One owner per table.** Every write to a table goes through the store module that owns it (see the
   "who writes what" table in the architecture doc).

## Design decisions already made

- **Copies are stored** in their own table (placement, checks, `copy_confidence`, `broken`/`nsfw` marks,
  `loudness_check`); `items` holds only archive.org's facts about an upload.
- **What the owner says about a title is a title value** in the database, set in the back office: soaps and news
  are the Soap and News genres, "after the watershed" is a value (retire-hand-lists, 10 Nov 2026: this replaced
  "content hand lists are data in the inputs"). The last hand lists (`favourites`, `hand_programmes`) stay files
  until their own spec. **Mapping tables** (`NETWORK_NAMES`, `TVMAZE_GENRES`…) are rules and stay in code.
- **Loudness is its own hand-run service.** Retrieval sets `loudness_check = false` on every copy it adds or
  replaces; `loudness` measures those. Retrieval never measures.
- **`viewer-reports` marks copies in the database**, never by writing `catalogue/overrides.json`.
- **`crawl`, `match` and `programmes` are retired**; legacy data they made stays as it is. New kinds of content
  (recurring events, segments, adverts, discovery) get their own way in at the retrieval "find" step and reuse the
  rest.
- **Renown is absolute**, per title (`renown_confidence`); copy certainty is `copy_confidence`. Prefix any new
  measure with what it measures.

## Before implementing a change

Answer these, briefly, in the plan or the reply:

1. **Which service owns this job?** If none does, it's a new service or a new retrieval step — say which, and why.
2. **What's its input list and its output?** Where does the output go (which folder, which table)?
3. **Which tables does it write, through which owner?**
4. **Does it touch stored data?** If so, historic-data-changes applies.
5. **Does it extend a legacy path** (`crawl`, `match`, catalogue-wide `tag`, `programmes.json`, `overrides.json`
   written by a tool, `items` used as a copy)? If so, stop and say so: build it in the target shape, or ask.

## Red flags — stop and raise it instead

- Adding a step to the end of an existing command because the data is "already loaded there".
- A command that writes a report, the site, or another service's table as a side effect.
- A service importing another service (rather than the library) to reuse a function.
- A tool writing a file in `catalogue/`.
- A new loop over the whole catalogue where a list would do.
- A new field with a bare, ambiguous name (`confidence`, `score`, `status`) that another measure could share.
- Code that only works because it runs after another command.
- Network (a source, archive.org, ffmpeg) inside a database transaction, or a save that writes back a title read
  before a wait without reading it again: the write lock is per command now, so another writer may have changed it.

When the target shape and a quick fix disagree, say so and offer both: the quick fix's cost to the architecture,
and what doing it properly takes. The owner decides; don't silently take the shortcut.

## While the migration is under way

Legacy code still runs. Small fixes to it are fine (a bug, a crash), but new behaviour goes into the target shape,
and a fix that would deepen a legacy path is raised first. When a change moves something from legacy to target,
update the architecture doc's "today" and "gap" sections.
