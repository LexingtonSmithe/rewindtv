"""The requestor: acquire programmes and films from a flat list. For each named title it does, in this order and for
that title alone: resolve it (TVmaze for a show, TMDB for a film), find and screen the uploads on archive.org,
classify them (with the owner's excludes), place them on the title, link-check the new copies, flag each added or
replaced copy `loudness_check = false`, tag the title, score its renown, and save it. A title is complete when it is
saved; a run stopped part-way leaves every saved title whole. See the `request` command in cli.

One mechanism, strict list in: the command processes *only* the lines of the list it's given, never the database's
idea of "what's ready". Callers build the lists; the requestor consumes them. A human writes catalogue/requests.txt
(`--source human`); `--source recheck` takes a list of already-known titles and only searches them again.

Each title's network work (TVmaze, TMDB, archive.org, link checks) is done first, politely and cached, and its
database work after it in one short transaction, so a failure leaves nothing half-written. The steps are the library's
(resolve, find, screen, classify, place, link_check, tag, renown); this module is the order they run in.
"""
import sys
from datetime import datetime, timezone

from ..config import FUNCTION_REPORTS
from ..library import profiles
from ..library.films import film_reference
from ..library.progress import done, say, step
from ..library.request_list import read_list, tag_of
from ..library.sources.archive import item_metadata
from ..library.steps import link_check, place, retire, tag, whole_item
from ..library.steps.classify import classify_found, stored
from ..library.steps.find import find, find_film, request_prog
from ..library.steps.resolve import RESOLVE_VERSION, AutoPick, resolve, to_title
from ..library.steps.screen import screen
from ..library.text import name_key
from ..library.timings import Timings
from ..library.title_values import write as write_values
from ..store import archive, connect, copies, owner_requests, title_values, titles, upload_excludes
from ._run import writing

SOURCES = ("human", "recheck")

# Where ambiguous and unresolvable names are diverted to, as re-feedable plain lines (R2b.3).
DIVERT_FILE = FUNCTION_REPORTS / "requests_unresolved.txt"
DIVERT_HEADER = (
    "# Names the requestor could not resolve cleanly. Each is a re-feedable plain line, with a comment above\n"
    "# listing the candidates it found (name, year, source and id). Disambiguate by editing the line — add a\n"
    "# year, a [TV] or [FILM] tag, pick a version, or split it into specific titles — then run `request --source\n"
    "# human` on it again.\n"
)

# How long each requested name took, a row per name per run (reports/ is gitignored).
TIMINGS_FILE = FUNCTION_REPORTS / "request_timings.tsv"

# The uploads screened out from a search's titles alone, before anything was fetched (title-matching R2.4): another
# series' ("another series: Yu-Gi-Oh! GX") or a human's exclude. A row per upload per run.
SCREENED_FILE = FUNCTION_REPORTS / "request_screened.tsv"
SCREENED_COLUMNS = ("when", "title", "name", "identifier", "upload", "why")

# The further searches a thin title got (R2.3): each term, the uploads it brought, and the listed episodes covered
# after it — so a short form can be added later if one proves needed.
SEARCHES_FILE = FUNCTION_REPORTS / "request_searches.tsv"
SEARCHES_COLUMNS = ("when", "title", "name", "term", "uploads", "kept", "covered", "added", "listed")
THIN_COVERAGE = 0.5   # a show whose uploads cover fewer than this share of its listed episodes is searched again

# Where a resolved name's passed-over cross-kind candidate is logged, as a re-feedable plain line (R2b.5). Distinct
# from the divert file: the title IS committed — this file is only a note that a weaker show/film of the same name
# was passed over, so the owner can request it too if the pick was wrong.
CONFIRM_FILE = FUNCTION_REPORTS / "requests_resolved_check.txt"
CONFIRM_HEADER = (
    "# Names the requestor resolved by picking the stronger of a show and a film of the same name. The picked\n"
    "# title is already committed; the passed-over candidate is written below as a re-feedable plain line, with a\n"
    "# comment saying what was picked over what. If the pick was wrong, feed the line back to `request --source\n"
    "# human` to request the other one as well — these are different titles, both may legitimately exist.\n"
    "# A note that most of a title's unspecified uploads look like a sibling (title-matching R3.4) is written here\n"
    "# too, with the line that would request that sibling instead (the title already committed is kept). Franchise\n"
    "# auto-picks (R1.6) are logged here as well: the exact show picked and the same-name siblings it passed over.\n"
)


# Where a mistaken earlier title retired by a now-differently-resolving line is logged (title-matching R5.6): what
# was retired, how many copies it held, which line retired it and why, and what replaced it — so a wrong retirement
# can be seen and the old line put back (the files and archive items stay; re-running the old line rebuilds it).
RETIRED_FILE = FUNCTION_REPORTS / "requests_retired.txt"
RETIRED_HEADER = (
    "# Earlier titles the requestor retired because the request line that made them now resolves to a different\n"
    "# title (title-matching R5). Each block names what was retired (its key, name and copy count), which line\n"
    "# retired it, and what the line now resolves to. The title, its episodes, labels and copies are gone; the\n"
    "# media files and archive items stay. To undo one, feed the old line back to `request --source human`.\n"
)


def now_iso():
    """An ISO timestamp (UTC, to the second) for requested_at / links_checked_at."""
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def fresh_reports():
    """Clear the per-run report files, so each run's reports are its own (the write_* helpers re-create them with
    their header on first write). Removing beats truncating: a run that writes nothing to a file leaves it absent,
    not stale-but-empty. These are rewritten each run — append-as-it-goes within a run (a title is saved whole, its
    divert/confirm/retirement written as it happens), but not stacked across runs, so a name that diverted last run
    but resolves this run leaves no fossil. The timings log is deliberately excluded: it is a kept history, a row
    per name per run. The paths are read fresh here (not frozen in a module constant) so a test's monkeypatch of
    DIVERT_FILE/CONFIRM_FILE/... is honoured."""
    for path in (DIVERT_FILE, CONFIRM_FILE, RETIRED_FILE, SCREENED_FILE, SEARCHES_FILE):
        path.unlink(missing_ok=True)


# ---------- retiring an earlier title a line now resolves away from (R5) ----------

def write_retired(line, chosen, retired, path=None):
    """Append a block to requests_retired.txt (R5.6): the line, what it now resolves to, and each title retired for
    it (key, name, copies). `line` is the request line's name; `chosen` the Title it resolved to."""
    path = RETIRED_FILE if path is None else path
    block = f"# line {line!r} now resolves to {chosen['name']} ({chosen['key']}); retired:\n"
    for r in retired:
        block += f"#   {r['name']} ({r['key']}), {r['copies']} copies\n"
        block += f"{r['name']}\n"   # re-feedable: the old line, to put the title back if the retirement was wrong
    path.parent.mkdir(parents=True, exist_ok=True)
    header = "" if path.exists() else RETIRED_HEADER + "\n"
    with path.open("a", encoding="utf-8") as f:
        f.write(header + block)


def mistaken_titles(title, entry, other_line_keys=frozenset()):
    """The earlier titles a resolved line makes mistaken (R5.2, R5.4), as retire.mistaken wants them. `title` is the
    Title the line resolved to; `entry` the request list line (its name and aliases). Reads the store owners and the
    profiles' include lines — all without the network.

    Returns (to retire, kept): a tagged line (request-kind-tag R5.1) retires only titles of its own kind, and the
    other kind's are kept, for a note (R5.2). An untagged line retires every mistaken title, as before."""
    line_keys = retire.line_keys_of(entry["name"], entry.get("aliases", []))
    by_request = titles.by_request(line_keys)
    legacy = titles.requested_without_line()
    included = profiles.included_lines()
    found = retire.mistaken(line_keys, title["key"], by_request, legacy, included, other_line_keys)
    if not entry.get("kind") or not found:
        return found, []
    own = set(titles.title_keys(title["kind"]))
    return [r for r in found if r["key"] in own], [r for r in found if r["key"] not in own]


# ---------- diverting a name that doesn't resolve cleanly ----------

def kind_words(kind):
    """How a note names a kind: "TV" for a show, "a film" for a film (request-kind-tag)."""
    return "TV" if kind == "show" else "a film"


def tagged(line, kind):
    """A re-feedable line with its kind tag, if it had one ("Fargo" -> "Fargo [TV]")."""
    tag = tag_of(kind)
    return f"{line} {tag}" if tag else line


def write_divert(name, reason, candidates, path=None, kind=None, line=None):
    """Append a diverted name to requests_unresolved.txt (R2b.3): a comment line naming the reason and every
    candidate (name, year, source and id), then the request line as a re-feedable plain line — `line`, the owner's
    line as written (years, other names and tag kept), else the name. The header is written once, when the file is
    first created. A tagged line (`kind`, request-kind-tag R2.3, R3) says which kind was asked for, lists what the
    other kind found (the candidates marked `other`) apart, and is written back with its tag."""
    path = DIVERT_FILE if path is None else path

    def described(cands):
        return " | ".join(f"{c.get('name') or name} ({c.get('year') or '?'}, {c.get('source')} {c.get('id')})"
                          for c in cands)

    own = [c for c in candidates if not c.get("other")]
    other = [c for c in candidates if c.get("other")]
    said = f"{reason} as {kind_words(kind)}" if kind else reason
    block = f"# {said}: {described(own) or 'nothing found'}"
    if other:
        block += f" (found as {kind_words('film' if kind == 'show' else 'show')}: {described(other)})"
    block += "\n"
    if any(c.get("sibling") for c in own):
        # A franchise (franchise-matching R1.5): the fixes, as lines to copy into the request list instead of this one
        block += "".join(f"#   try: {tagged(fix, kind)}\n" for fix in fixes(name, own))
    block += f"{line or tagged(name, kind)}\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    header = "" if path.exists() else DIVERT_HEADER + "\n"
    with path.open("a", encoding="utf-8") as f:
        f.write(header + block)


def fixes(name, candidates):
    """The re-feedable lines that would settle a franchise name on each candidate (R1.3, R1.5): a sibling by its own
    name (with the requested one as an alias, so the earlier title it made is found: R5.2), the exact match by the
    name with its years."""
    out = []
    for c in candidates:
        years = f" ({c['year']}-{c.get('end') or c['year']})" if c.get("year") else ""
        if c.get("sibling"):
            out.append(f"{c['name']}{years} | {name}")
        else:
            out.append(f"{name}{years}")
    return list(dict.fromkeys(out))


def write_confirm(picked, passed_over, path=None):
    """Append a resolved name's passed-over cross-kind candidate to requests_resolved_check.txt (R2b.5): a comment
    naming what was picked over what, then the passed-over candidate's name as a re-feedable plain line."""
    path = CONFIRM_FILE if path is None else path

    def describe(c):
        return f"{c.get('name')} ({c.get('year') or '?'}, {c.get('source')} {c.get('id')})"

    append_confirm(f"# picked {describe(picked)} over {describe(passed_over)}\n{passed_over.get('name')}\n", path)


def write_autopick(name, picked, passed, path=None):
    """Append a franchise auto-pick to requests_resolved_check.txt (franchise-matching R1.6): a comment naming the
    picked show and listing, by name and count, the same-name siblings passed over, then the requested name as a
    re-feedable plain line. The pick is already committed; this is a visibility note — `is_sibling` is only a literal
    "name starts with the stem" test and does not verify the spin-off is related, so the owner can see what was
    passed over and request a sibling too if the pick was wrong (feed the edited line back)."""
    path = CONFIRM_FILE if path is None else path
    listed = ", ".join(passed)
    block = (f"# auto-picked {picked.get('name')} ({picked.get('source')} {picked.get('id')}); "
             f"passed over {len(passed)} same-name sibling{'' if len(passed) == 1 else 's'}: {listed}\n{name}\n")
    append_confirm(block, path)


def write_kind_passed(name, kind, title, passed, path=None):
    """Append a tagged line's passed-over kind to requests_resolved_check.txt (request-kind-tag R4.1): what the tag
    picked, the other kind's exact match it passed over, and the line that would request that one too."""
    other = "film" if kind == "show" else "show"
    year = f" ({passed['year']})" if passed.get("year") else ""
    block = (f"# picked {title['name']} ({title.get('year') or '?'}, {title['key']}) by {tag_of(kind)}; passed over "
             f"{other} {passed.get('name')} ({passed.get('year') or '?'}, "
             f"{passed.get('source')} {passed.get('id')})\n{tagged(name + year, other)}\n")
    append_confirm(block, CONFIRM_FILE if path is None else path)


def write_kept_other(name, kind, kept, path=None):
    """Append a note for each earlier title of the other kind a tagged line left in place (request-kind-tag R5.2):
    a tagged line retires only its own kind, so a wrong-kind title made by an untagged line is named for the owner
    to remove by hand."""
    block = "".join(f"# {tagged(name, kind)} left an earlier {'film' if kind == 'show' else 'show'} of this name in "
                    f"place: {k['name']} ({k['key']}), {k['copies']} copies; remove it by hand if it's wrong\n"
                    for k in kept)
    append_confirm(block, CONFIRM_FILE if path is None else path)


def append_confirm(block, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    header = "" if path.exists() else CONFIRM_HEADER + "\n"
    with path.open("a", encoding="utf-8") as f:
        f.write(header + block)


def write_run_note(title, note, family, path=None):
    """Append R3.4's note to requests_resolved_check.txt: most of a title's unspecified uploads look like a sibling,
    so the pick was probably wrong. Then, when the sibling is known, the re-feedable line that would request it
    (with the shared name as an alias, so the earlier title is found when R5 retires it)."""
    block = f"# {note['text']}\n"
    if note["sibling"]:
        block += fixes(family["shared"], [{**note["sibling"], "sibling": True}])[0] + "\n"
    append_confirm(block, CONFIRM_FILE if path is None else path)


# ---------- is it already held? ----------

def held(title):
    """Whether a title is already held, so nothing is looked for (R1.2, R2.5): every listed regular episode of a show
    (or the film, or, for a show with no episode list, anything) has a settled copy that may play (R3.5). A copy may
    play unless it was checked and failed, or viewers reported it broken; settled is the level in store.copies. So a
    title with only some of its episodes held, or held only weakly, is open and is searched again."""
    mine = [c for c in copies.of_title(title["key"]) if place.usable(c)]
    score = copies.scores([c["id"] for c in mine])
    settled = {(c["season_number"], c["episode_number"]) for c in mine if copies.is_settled(score.get(c["id"]))}
    listed = regular_listed(title) if title["kind"] == "show" else set()
    return listed <= settled if listed else bool(settled)


# ---------- the network work for one title: find, screen, classify, link-check ----------

def match_names(title, family=None):
    """The names an upload's episode title is compared against: the title's name, its TVmaze name, and the name it
    shares with its siblings (last, so the longer names are taken off first)."""
    names = (title["name"], title.get("tvmaze_name"), family["shared"] if family else None)
    return list(dict.fromkeys(f" {name_key(n)} " for n in names if n))


def regular_listed(title):
    """A show's listed regular episodes, as (season, number)."""
    return {(e["season_number"], e["episode_number"]) for e in title.get("episodes") or [] if e["season_number"]}


def covered(title, found, names, family=None):
    """How many of a show's listed regular episodes the classified uploads `found` would place on."""
    entries = [e for es in found.values() for e in es]
    spots = {(s, n) for _, s, n, how in place.placements(title, entries, names, family) if how not in place.UNPLACED}
    return len(spots & regular_listed(title))


def is_thin(title, found, names, family=None):
    """Whether a show's results leave it thin: fewer than THIN_COVERAGE of its listed episodes covered (R2.3)."""
    listed = regular_listed(title)
    return bool(listed) and covered(title, found, names, family) < THIN_COVERAGE * len(listed)


def more_terms(title, base, aliases):
    """The further searches for a thin title, in order (R2.3): the line's other names and the title's TVmaze name,
    each classified under its own name, then the title's name with its first year, classified as the first search's
    uploads are (`base`). [(term, prog)]."""
    out, seen = [], {name_key(title["name"]), name_key(base["name"])}
    for other in [*aliases, title.get("tvmaze_name")]:
        if other and name_key(other) not in seen:
            seen.add(name_key(other))
            out.append((other, request_prog(other, show=title["name"])))
    year = title.get("first_year") or title.get("year")
    if year:
        out.append((f"{title['name']} {year}", base))
    return out


def log_rows(path, columns, rows):
    """Append rows to a function report (a TSV with a header). A nicety: never lets the run stop."""
    if not rows:
        return
    try:
        new = not path.exists()
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as f:
            if new:
                f.write("\t".join(columns) + "\n")
            for row in rows:
                f.write("\t".join(str(row.get(c) if row.get(c) is not None else "").replace("\t", " ")
                                  for c in columns) + "\n")
    except OSError as e:
        say(f"  couldn't write {path}: {e}")


def retrieve(title, s=None, family=None, aliases=()):
    """Search archive.org for copies of a (resolved) title and classify and link-check what's found. Nothing is
    written. Returns ({identifier: classified entries}, {file_key: the file's new link state}). Each search is polite;
    each upload's metadata is cached; a file the store already confirmed recently isn't checked again.

    A title sharing its name with siblings (`family`, from resolve: R2.1) is searched by its name and by the shared
    name, and its uploads classified under the shared name, so a bare "Yu-Gi-Oh! Episode 12" is found and kept; one
    naming a sibling ("Yu-Gi-Oh! GX 12") is screened out before anything is fetched (R2.2, R2.4). A show the results
    leave thin is searched for again by further terms (R2.3). `aliases` are the request line's other names."""
    shared = family["shared"] if family else None
    base = request_prog(shared, show=title["name"]) if shared else request_prog(title["name"])
    if s:
        s.phase("searching")
    overrides = excluded_overrides()
    film = title["kind"] == "film"   # a film is searched for, and its uploads checked, as a film (R1, R2.1)
    hits = (find_film if film else find)(title["name"],
                                         [shared] if shared and name_key(shared) != name_key(title["name"]) else [])
    identifiers, away = screen(hits, overrides, family, base)
    # what we know of a film, read once for all its uploads, before any is judged (R4; cached, shared with tag)
    reference = film_reference(title) if film and identifiers else None
    when = now_iso()
    log_rows(SCREENED_FILE, SCREENED_COLUMNS,
             [{"when": when, "title": title["key"], "name": title["name"], "identifier": i, "upload": hits.get(i),
               "why": why} for i, why in away.items()])
    if s:
        s.uploads = len(identifiers)
        s.count(len(identifiers), "uploads")
    found, turned_away = {}, ({} if film else None)   # (a film's rejects are logged with why: R3.5)
    for identifier in identifiers:   # one at a time: archive.org is a free service, metadata is cached
        entries = classify_found(identifier, base, overrides.get(identifier), title["kind"], reference, turned_away)
        if entries:
            found[identifier] = entries
        if s:
            s.tick()
    log_rows(SCREENED_FILE, SCREENED_COLUMNS,
             [{"when": when, "title": title["key"], "name": title["name"], "identifier": i, "upload": hits.get(i),
               "why": why} for i, why in (turned_away or {}).items()])
    names = match_names(title, family)
    if title["kind"] == "show" and is_thin(title, found, names, family):
        first = " + ".join(dict.fromkeys([title["name"], shared] if shared else [title["name"]]))
        searches = [{"when": when, "title": title["key"], "name": title["name"], "term": first,
                     "uploads": len(hits), "kept": len(identifiers), "covered": covered(title, found, names, family),
                     "added": None, "listed": len(regular_listed(title))}]
        looked = set(hits)
        for term, prog in more_terms(title, base, aliases):
            if s:
                s.phase(f"thin, searching {term!r} too")
            before = covered(title, found, names, family)
            more = {i: t for i, t in find(term).items() if i not in looked}
            looked |= set(more)
            kept, away = screen(more, overrides, family, prog)
            log_rows(SCREENED_FILE, SCREENED_COLUMNS,
                     [{"when": when, "title": title["key"], "name": title["name"], "identifier": i,
                       "upload": more.get(i), "why": why} for i, why in away.items()])
            for identifier in kept:
                entries = classify_found(identifier, prog, overrides.get(identifier))
                if entries:
                    found[identifier] = entries
            after = covered(title, found, names, family)
            searches.append({"when": when, "title": title["key"], "name": title["name"], "term": term,
                             "uploads": len(more), "kept": len(kept), "covered": after, "added": after - before})
            if not is_thin(title, found, names, family):
                break
        log_rows(SEARCHES_FILE, SEARCHES_COLUMNS, searches)
    keys = [(e["id"], e["file"]) for entries in found.values() for e in entries]
    known = archive.files(keys)
    stale, at = link_check.stale_before(), now_iso()
    due = [k for k in keys if k not in known or link_check.is_due(known[k], stale)]
    if s:
        s.count(len(due), "links")
    states = {}
    for key in due:
        f = known.get(key) or {"identifier": key[0], "file_name": key[1], "playable": None, "fail_count": 0}
        states[key] = link_check.check(f, at)   # does it still load?
        if s:
            s.tick()
    for key in keys:   # a file left alone keeps the state the store has
        if key not in states:
            states[key] = {"playable": known[key]["playable"], "checked_at": known[key]["checked_at"],
                           "fail_count": known[key]["fail_count"], "dropped": False, "kept": True}
    if s:
        s.note = f"({len(identifiers)} uploads, {len(keys)} copies)"
    return found, states


# ---------- the database work for one title, in one transaction ----------

def save_title(title, found, states, retag, stamp, family=None, retire_keys=(), record=None):
    """Save everything retrieved for one title as one unit: the uploads and their files, the link states, the title,
    its copies (with checks), the loudness flags, (when `retag`) its labels and renown, and — in the same
    transaction, so there is never a moment with neither (D13) — the earlier titles this line now makes mistaken
    (`retire_keys`, from mistaken_titles: title-matching R5). `record`, if given, is called with the title's key once
    it's saved and before it's tagged (the back office records the request there, so tag reads the owner's values
    back: back-office R7.4). Returns the number of copies added or replaced."""
    prepared = [(stored(identifier, entries), entries) for identifier, entries in found.items()]
    gathered = tag.gather(title) if retag else None   # (network, cached: before the transaction)
    with connect.transaction():
        for key in retire_keys:   # R5.3: title, episodes, labels and copies go; files and archive items stay
            titles.delete(key, force=True)
        for (item, files), entries in prepared:
            archive.save_classified(item, files)
            for e in entries:
                if e.get("nsfw"):
                    archive.mark_nsfw((e["id"], e["file"]))
        for key, state in states.items():
            if not state.get("kept"):
                archive.set_link_state(key, state["playable"], state["checked_at"], state["fail_count"])
                copies.record_link(key, state["playable"])   # (the held copies' link check follows the file: R3.7)
        titles.save(title)
        if record:
            record(title["key"])
        names = match_names(title, family)
        entries = [e for _, es in found.items() for e in es]
        # (a feature film attached to a show is no copy of it: film-collection-coverage R6)
        placed, clashes = place.without_kind_clashes(title, place.placements(title, entries, names, family))
        in_hand = copies.of_title(title["key"])
        adds, replaces = place.plan_copies(title, placed, in_hand, {k: s["playable"] for k, s in states.items()}, stamp,
                                           family, copies.scores([c["id"] for c in in_hand]), copies.strengths(), names)
        note = place.run_note(title, placed, family)
        changed = set()
        for copy, checks in adds:
            copies.add(copy, checks)
            changed.add(copy["file_key"])
        for old, copy, checks in replaces:
            copies.replace(old, copy, checks)
            changed.add(copy["file_key"])
        for key in sorted(changed):
            archive.set_loudness_check(key, False)   # loudness is measured by its own command, not here
        if retag:
            tag.tag_stored(title["key"], gathered)
    when = now_iso()   # (the logs are outside the transaction: files, not the database)
    log_rows(SCREENED_FILE, SCREENED_COLUMNS,
             [{"when": when, "title": title["key"], "name": title["name"], "identifier": e["id"],
               "upload": e.get("title"), "why": place.KIND_CLASH} for e, *_ in clashes])
    if note:
        write_run_note(title, note, family)
        say(f"  {note['text']} -> {CONFIRM_FILE}")
    return len(adds) + len(replaces)


def status_of(states):
    return "found" if any(s["playable"] is not False for s in states.values()) else "resolved"


# ---------- handling one name ----------

def retire_mistaken(line, title, entry, retire_in_own_transaction, other_line_keys):
    """Retire the earlier titles this resolved line makes mistaken (R5), saying each and logging the block. When
    `retire_in_own_transaction` (the title was already held, so save_title isn't called), the deletions run here in
    one transaction; otherwise the keys are returned for save_title to delete in the same transaction as the save
    (D13). Returns (the keys to retire (empty when it ran them itself), the other kind's titles a tagged line left in
    place, for the caller to note once the title is committed: request-kind-tag R5.2)."""
    retired, kept = mistaken_titles(title, entry, other_line_keys)
    if not retired:
        return [], kept
    if retire_in_own_transaction:
        with connect.transaction():
            for r in retired:
                titles.delete(r["key"], force=True)
    write_retired(line, title, retired)
    for r in retired:
        say(f"  retired {r['name']} ({r['copies']} copies) -> {RETIRED_FILE}")
    return ([] if retire_in_own_transaction else [r["key"] for r in retired]), kept


def handle_human(entry, refresh=False, n=None, times=None, other_line_keys=frozenset()):
    """`--source human`: resolve the name, find and place its copies, tag and score it, mark it requested (R1.3, R1.5).
    A name that resolves but has no copy is still saved and marked requested — a protected wishlist entry (R1.5).
    A name that doesn't resolve cleanly is diverted and skipped entirely — nothing written, no archive search (R2b).
    When the resolve picked a stronger show or film over a plausible weaker cross-kind candidate (R2b.5), or
    auto-picked an exact show over its same-name franchise siblings (R1.6), the passed-over candidate(s) are logged to
    the confirm file once the title is committed: the confirm file is a log of committed picks,
    not resolves, so a name that resolves but fails to save writes no confirm. When the line now resolves to a different
    title than an earlier request made, the earlier one is retired (title-matching R5); a divert retires nothing.
    Returns (status, title key) where status is "resolved", "found", "held", or a divert reason
    (`ambiguous`/`versions`/`unresolved`). `n` (a "251/571" position), if given, shows timed progress lines;
    `times` (a dict), if given, is filled with how long the metadata and tapes steps took, in seconds.
    `other_line_keys` are the name keys of the run's other lines (so one line doesn't retire another's title)."""
    tag_ = f" {n}" if n else ""
    times = {} if times is None else times
    asked = entry.get("kind")   # a [TV]/[FILM] tag's kind, or None (request-kind-tag)
    with step(f"Getting metadata{tag_} {tagged(entry['name'], asked)}", quiet=not n) as s:
        # (a name pinned to a listing resolves to it: title-values R2.1)
        row, seasons, episodes, kind, divert, confirm = resolve(entry, title_values.pins(name_key(entry["name"])) or None,
                                                                refresh)
    times["metadata"] = s.seconds
    if divert:   # a divert retires nothing (owner decision 1): the earlier title stays until the line settles
        reason, candidates = divert
        write_divert(entry["name"], reason, candidates, kind=asked, line=entry.get("line"))
        if n:
            say(f"Mismatch ({reason}), diverting record{tag_}")
        return reason, None
    title = to_title(row, episodes, entry["name"], RESOLVE_VERSION)
    if held(title):
        _, kept = retire_mistaken(entry["name"], title, entry, True, other_line_keys)   # (its own transaction: D13)
        if confirm:   # the picked title is held, so the passed-over note stands (R2b.5, R1.6)
            write_passed_over(entry["name"], confirm)
        write_kind_notes(entry, title, row, kept)
        if n:
            say(f"Already held, no need to look for tapes{tag_}")
        return "held", title["key"]
    s = step(f"Looking for tapes{tag_}", quiet=not n)
    fam = row.get("family")
    aliases = [a for a in entry.get("aliases", []) if name_key(a) != name_key(entry["name"])]
    try:
        with s:
            found, states = retrieve(title, s, fam, aliases)
    finally:   # timed even when it fails part-way: those are the ones a timeout is for
        times.update(tapes=s.seconds, uploads=s.uploads)
    times["copies"] = len(states)
    stamp = now_iso()
    title.update(origin="requested", requested_at=stamp, links_checked_at=stamp)
    retire_keys, kept = retire_mistaken(entry["name"], title, entry, False, other_line_keys)   # saved with it (D13)
    save_title(title, found, states, True, stamp, fam, retire_keys)
    if confirm:   # written only now the title is committed: the confirm file logs committed picks, not resolves
        write_passed_over(entry["name"], confirm)
    write_kind_notes(entry, title, row, kept)
    return status_of(states), title["key"]


def coverage(key):
    """What a title has to play now, for the back office's report (R7.5): a show's regular episodes with a usable copy
    over those listed, in all and by series; a film's or event's usable copies."""
    title = titles.title(key)
    mine = [c for c in copies.of_title(key) if place.usable(c)]
    if title["kind"] != "show":
        return {"kind": title["kind"], "copies": len(mine)}
    have = {(c["season_number"], c["episode_number"]) for c in mine}
    by_series = {}
    for season, number in sorted(regular_listed(title)):
        listed, with_copy = by_series.get(season, (0, 0))
        by_series[season] = (listed + 1, with_copy + ((season, number) in have))
    return {"kind": "show", "listed": sum(v[0] for v in by_series.values()),
            "with_copy": sum(v[1] for v in by_series.values()),
            "by_series": [{"series": s, "listed": v[0], "with_copy": v[1]} for s, v in sorted(by_series.items())],
            "copies": len(mine)}


def request_one(title, request=None, s=None):
    """The back office's request by name for one title already pinned to its listing (back-office R7.4, design 11.2):
    `title` is the Title `link_titles.build` made (a show or film, labelled, no spot). The same work `--source human`
    does once a name has resolved: unless every episode is already held, search archive.org for its copies
    (`retrieve`), then save the title and what was found in one transaction (`save_title`), tagging it with the
    owner's values. The title is kept even with no copy (a protected wishlist entry, R1.5): `origin = requested`,
    `requested_via = name`. `request` (the form, as JSON) is recorded in `owner_requests` with the save, and its
    labels (the owner's overrides) written to `title_values` naming it, before the title is tagged. `s` is a
    progress step (`library.progress.step`) to report through. Returns {status, title_key, copies_added, coverage}:
    status "found", "resolved" (saved, nothing playable found) or "held" (nothing looked for)."""
    stamp = now_iso()
    title = {**title, "requested_via": "name", "origin": "requested",
             "requested_at": title.get("requested_at") or stamp}
    exists = titles.title(title["key"]) is not None

    def record(key, outcome="added"):
        if request is None:
            return
        request_id = owner_requests.record(stamp, "name", request, key, None, outcome)
        if outcome == "added":
            write_values(key, {k: v for k, v in (request.get("labels") or {}).items() if k != "year"}, "hand",
                         request_id)

    if exists and held(title):
        record(title["key"], "held")
        return {"status": "held", "title_key": title["key"], "copies_added": 0, "coverage": coverage(title["key"])}
    found, states = retrieve(title, s)
    title["links_checked_at"] = stamp
    added = save_title(title, found, states, True, stamp, record=record)
    return {"status": status_of(states), "title_key": title["key"], "copies_added": added,
            "coverage": coverage(title["key"])}


def write_kind_notes(entry, title, row, kept):
    """A committed tagged line's notes (request-kind-tag R4.1, R5.2): the other kind's exact match the tag passed
    over, and any earlier title of the other kind it left in place. Nothing for an untagged line."""
    kind = entry.get("kind")
    if not kind:
        return
    if row.get("passed_kind"):
        write_kind_passed(entry["name"], kind, title, row["passed_kind"])
    if kept:
        write_kept_other(entry["name"], kind, kept)
        for k in kept:
            say(f"  left {k['name']} ({k['key']}) in place -> {CONFIRM_FILE}")


def write_passed_over(name, confirm):
    """Write the confirm-file note for a committed resolve that passed over a candidate: a franchise auto-pick with
    its siblings (R1.6, `AutoPick`), or a cross-kind pick over one weaker candidate (R2b.5)."""
    if isinstance(confirm, AutoPick):
        write_autopick(name, confirm.pick, confirm.passed)
    else:
        write_confirm(*confirm)


def handle_recheck(entry, index, n=None, times=None):
    """`--source recheck`: the title already exists, resolved and tagged, so search archive.org only — no re-resolve,
    no re-tag — and stamp links_checked_at, leaving origin alone (R1.4). Returns (status, title key).

    `index` is {(name key, kind): title key}, with kind None for any kind (the last key, as before); a `[TV]` or
    `[FILM]` line takes the title of its kind (request-kind-tag R6.1)."""
    key = index.get((name_key(entry["name"]), entry.get("kind")))
    if not key:
        if n:
            say(f"Not in the catalogue, skipping {n}: {tagged(entry['name'], entry.get('kind'))}")
        return "unknown", None
    if held(titles.title(key)):
        if n:
            say(f"Already held, no need to look for tapes {n}: {entry['name']}")
        return "held", key
    times = {} if times is None else times
    s = step(f"Looking for tapes {n} {entry['name']}", quiet=not n)
    try:
        with s:
            out = recheck_one(key, s)
    finally:   # timed even when it fails part-way
        times.update(tapes=s.seconds, uploads=s.uploads)
    times["copies"] = out["files"]
    return out["status"], key


def recheck_one(key, s=None):
    """Search archive.org again for a held title's copies (`--source recheck` for one title, and the back office's
    "Search for more copies?", R7.8): no re-resolve, no re-tag; `links_checked_at` stamped, origin left alone (a
    recheck is not a deliberate request, R1.4). A title every episode of which is held isn't searched. Returns
    {status, title_key, copies_added, files, coverage}: status "found" (a playable copy among what was found),
    "checked" (searched, nothing playable new) or "held"."""
    title = titles.title(key)
    if held(title):
        return {"status": "held", "title_key": key, "copies_added": 0, "files": 0, "coverage": coverage(key)}
    found, states = retrieve(title, s)
    stamp = now_iso()
    title["links_checked_at"] = stamp
    added = save_title(title, found, states, False, stamp)
    return {"status": "found" if states and status_of(states) == "found" else "checked", "title_key": key,
            "copies_added": added, "files": len(states), "coverage": coverage(key)}


# ---------- a whole archive.org item, from the Titles page (item-links R2, R3) ----------

ITEM_KINDS = ("show", "film")   # an event's nights are found by who and date, one link each (R2.5)


def excluded_overrides():
    """The owner's excludes (`upload_excludes`, upload-excludes R2) in the shape `screen` and `classify` read:
    {identifier: {"exclude": why}}. Read once a search, before anything is fetched."""
    return {identifier: {"exclude": why} for identifier, why in upload_excludes.reasons().items()}


class ItemRefused(ValueError):
    """A whole item that can't be previewed or saved, with why."""


def _item_entries(title, identifier):
    """The item's entries for this title, keyed by file: as the copy search reads an upload (classify_found; metadata
    cached), or, when that finds nothing, read as vouched for (whole_item.vouched_entries, link-request stage 2). Also
    why the copy search turned it away, if it did."""
    if title["kind"] not in ITEM_KINDS:
        raise ItemRefused(f"{title['name']} is a {title['kind']}: a whole item is for a TV show or a film")
    why = upload_excludes.reasons().get(identifier)
    if why:
        raise ItemRefused(f"Excluded by you: {why}")
    film = title["kind"] == "film"
    rejected = {}
    entries = classify_found(identifier, request_prog(title["name"]), None,
                             title["kind"], film_reference(title) if film else None, rejected)
    if not entries:
        entries = whole_item.vouched_entries(identifier, item_metadata(identifier), title["name"], title["kind"])
    return {e["file"]: e for e in entries}, rejected.get(identifier)


def _placing(by_file):
    """The entries as a whole item is placed and checked (whole_item.for_placing: no date from the item's
    description), by file."""
    return {f: whole_item.for_placing(e) for f, e in by_file.items()}


def _episode_titles(title):
    return {(e["season_number"], e["episode_number"]): e.get("title") for e in title.get("episodes") or []}


def item_preview(key, identifier):
    """Where each video of an archive.org item would go on a held show or film, and what would happen there (R2.1,
    R2.2), nothing written and nothing link-checked: the item read and classified as the copy search does, each
    entry placed by the same rules (`place.placements`), and `place.plan_copies` asked what it would do with every
    file's playability unknown. Rows: {file, length, season, episode, episode_title, how, action, why, replaces,
    holder}: `action` add, replace (`replaces`: the weaker copy), kept (`holder`: the copy already there), held (this
    very file is there already) or unplaced (`why`). Raises KeyError for a title not held, ItemRefused otherwise."""
    title = titles.title(key)
    if title is None:
        raise KeyError(f"no title {key!r} held")
    by_file, turned_away = _item_entries(title, identifier)
    if not by_file:
        raise ItemRefused(f"nothing in {identifier} is a copy of {title['name']}"
                          + (f" ({turned_away})" if turned_away else ""))
    names = match_names(title)
    placed, clashes = place.without_kind_clashes(title, place.placements(title, list(_placing(by_file).values()),
                                                                         names))
    held_copies = copies.of_title(key)
    adds, replaces = place.plan_copies(title, placed, held_copies, {}, now_iso(), None,
                                       copies.scores([c["id"] for c in held_copies]), copies.strengths(), names)
    planned = {copy["file_key"][1]: ("add", None) for copy, _ in adds}
    planned.update({copy["file_key"][1]: ("replace", old) for old, copy, _ in replaces})
    here = {(c["file_key"][1], c["season_number"], c["episode_number"]) for c in held_copies
            if c["file_key"][0] == identifier}
    holders = {}
    for c in held_copies:
        if place.usable(c) and c["episode_number"] is not None:
            holders.setdefault((c["season_number"], c["episode_number"]), c["id"])
    names_of = _episode_titles(title)
    rows = []
    for entry, season, number, how in placed + [(e, None, None, "kind clash") for e, *_ in clashes]:
        file_name = entry["file"]
        row = {"file": file_name, "length": entry.get("duration"), "season": season, "episode": number,
               "episode_title": names_of.get((season, number)), "how": how, "action": None, "why": None,
               "replaces": None, "holder": None}
        if how == "kind clash":
            row.update(action="unplaced", why=place.KIND_CLASH)
        elif how in place.UNPLACED or (title["kind"] == "show" and number is None):
            row.update(action="unplaced", why="a sibling's" if how == "sibling" else "no episode found for it")
        elif (file_name, season, number) in here:
            row.update(action="held", why="this file is already a copy there")
        elif file_name in planned:
            row["action"], row["replaces"] = planned[file_name]
        else:
            row.update(action="kept", holder=holders.get((season, number)),
                       why="a copy that plays is already there")
        rows.append(row)
    rows.sort(key=lambda r: (r["season"] is None, r["season"] or 0, r["episode"] or 0, r["file"]))
    return {"identifier": identifier, "title_key": key, "rows": rows,
            "episodes": [{"season": e["season_number"], "episode": e["episode_number"], "title": e.get("title")}
                         for e in title.get("episodes") or []]}


def item_save(key, identifier, rows, s=None):
    """Save the owner's chosen rows of an item as copies (R3): `rows` [{file, season, episode, how, replaces}] (moved
    rows `how = "hand-link"`; skipped rows left out). Every row checked first (its file in the item, its spot one of
    the title's, no two on one spot); each file link-checked and its language read; then, in one transaction, the item,
    its files and link states, a copy per row that plays and is in English (displacing `replaces` where the preview
    said a weaker copy is outranked), the loudness flags, one `owner_requests` row (via `item`), and the title tagged
    again. A file that fails is left out with why; with none left, nothing is written. Returns {saved, left_out}.
    Raises KeyError for a title not held, ItemRefused for rows that can't be saved."""
    title = titles.title(key)
    if title is None:
        raise KeyError(f"no title {key!r} held")
    if not rows:
        raise ItemRefused("choose at least one video to save")
    by_file, _ = _item_entries(title, identifier)
    spots = set(_episode_titles(title))
    held_ids = {c["id"]: c for c in copies.of_title(key)}
    seen = set()
    for r in rows:
        if r.get("file") not in by_file:
            raise ItemRefused(f"no video {r.get('file')!r} in {identifier} to save")
        spot = (r.get("season"), r.get("episode"))
        if title["kind"] == "show":
            if spot not in spots:
                raise ItemRefused(f"{title['name']} has no episode {spot[0]}x{spot[1]}")
            if spot in seen:
                raise ItemRefused(f"two videos are going to {spot[0]}x{spot[1]}: skip or move one")
            seen.add(spot)
        elif spot != (None, None):
            raise ItemRefused("a film's copy has no series or episode")
        if r.get("replaces") is not None and r["replaces"] not in held_ids:
            raise ItemRefused(f"no copy {r['replaces']} of {title['name']} to replace")
    if s:
        s.phase("checking each video plays")
        s.count(len(rows), "videos")
    known, at = archive.files([(identifier, r["file"]) for r in rows]), now_iso()
    states, left_out, chosen = {}, [], []
    for r in rows:   # (the network: outside any transaction)
        file_key = (identifier, r["file"])
        f = known.get(file_key) or {"identifier": identifier, "file_name": r["file"], "playable": None, "fail_count": 0}
        states[file_key] = link_check.check(f, at)
        entry = by_file[r["file"]]
        if states[file_key]["playable"] is not True:
            left_out.append({"file": r["file"], "why": "it doesn't play"})
        elif entry.get("language") and entry["language"] != "English":
            left_out.append({"file": r["file"], "why": f"it's in {entry['language']}"})
        else:
            chosen.append(r)
        if s:
            s.tick()
    if not chosen:
        return {"saved": [], "left_out": left_out}
    names, stamp = match_names(title), now_iso()
    gathered = tag.gather(title)
    item, files = stored(identifier, [by_file[r["file"]] for r in rows])   # (a dead link's state is kept too)
    saved = []
    with connect.transaction():
        archive.save_classified(item, files)
        for file_key, state in states.items():
            archive.set_link_state(file_key, state["playable"], state["checked_at"], state["fail_count"])
        placing = _placing(by_file)
        for r in chosen:
            entry, how = placing[r["file"]], r.get("how") or "hand-link"
            copy = place.new_copy(key, entry, r.get("season"), r.get("episode"), how, stamp)
            checks = place.checks_for(title, entry, r.get("season"), r.get("episode"), how, None, True, names)
            copy_id = (copies.replace(r["replaces"], copy, checks) if r.get("replaces") is not None
                       else copies.add(copy, checks))
            archive.set_loudness_check(copy["file_key"], False)
            saved.append({"file": r["file"], "season": r.get("season"), "episode": r.get("episode"),
                          "copy_id": copy_id})
        owner_requests.record(stamp, "item", {"identifier": identifier, "rows": rows}, key, None, "added")
        tag.tag_stored(key, gathered)
    return {"saved": saved, "left_out": left_out}


def recheck_index(names, kinds):
    """{(name key, kind): title key} for handle_recheck: each name under its own kind, and under None for an untagged
    line (the last key of that name, as the plain name index always took)."""
    index = {}
    for key, name in names.items():
        index[(name_key(name), None)] = key
        index[(name_key(name), kinds.get(key))] = key
    return index


# ---------- the command ----------

def run(list_path, source, refresh=False):
    """Handle a flat request list. `--source human` resolves, finds, places, tags and scores each name;
    `--source recheck` searches already-known titles only. Saved as it goes, so it can be stopped and run again.
    Returns {status: how many names}."""
    if source not in SOURCES:
        sys.exit(f"--source must be one of {', '.join(SOURCES)}")
    entries = read_list(list_path)
    done("Validating")
    say(f"{len(entries)} names from {list_path}")
    counts, diverted = {}, []
    with writing("request"):
        fresh_reports()   # each run's reports reflect that run alone: these files are rewritten, not appended across runs
        timings = Timings(source, TIMINGS_FILE)
        if source == "human":
            all_keys = {name_key(e["name"]) for e in entries} | {
                name_key(a) for e in entries for a in e.get("aliases", [])}   # every line's name keys (R5.4)
            for i, entry in enumerate(entries, 1):
                own = retire.line_keys_of(entry["name"], entry.get("aliases", []))
                others = all_keys - own   # the other lines' keys: this line must not retire their titles (R5.4)
                with timings.timed(entry["name"]) as times:
                    status, _ = handle_human(entry, refresh, f"{i}/{len(entries)}", times, others)
                    times["status"] = status
                counts[status] = counts.get(status, 0) + 1
                if status in ("ambiguous", "versions", "unresolved"):   # diverted, not committed (R2b)
                    diverted.append(entry["name"])
            if diverted:   # point at the file so the strict human list can be corrected and fed back (R2b.3)
                say(f"Diverted ({len(diverted)}) to {DIVERT_FILE}: " + ", ".join(diverted))
        else:
            index = recheck_index(titles.names(), titles.kinds())
            for i, entry in enumerate(entries, 1):
                with timings.timed(entry["name"]) as times:
                    status, _ = handle_recheck(entry, index, f"{i}/{len(entries)}", times)
                    times["status"] = status
                counts[status] = counts.get(status, 0) + 1
    say("Done: " + ", ".join(f"{n} {s}" for s, n in sorted(counts.items())))
    return counts

