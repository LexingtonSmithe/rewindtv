"""The requestor: acquire programmes and films from a flat list. For each named title it resolves the data (TVmaze
for a show, TMDB for a film), creates and tags the title, and searches archive.org for a playable copy. See the
`request` command in cli.

One mechanism, strict list in: the command processes *only* the lines of the list it's given (an explicit
allow-list), never the database's idea of "what's ready" — a deliberate correctness boundary. Callers build the
lists; the requestor consumes them. A human writes catalogue/requests.txt (`--source human`); a later recheck crawl
(a separate task) is just a list-builder that feeds a `--source recheck` list to the same command.

It reuses the pipeline's primitives — TVmaze/TMDB resolution (match, listings_tv, cached in web_cache), the
archive.org search and the item classification (programme_search, classify), tagging (tag) — but its flow is its
own, built around the strict list, not shaped to fit the crawl's whole-archive sweep. It is polite and cached like
the rest, and safe to stop and re-run: each title is saved as it is done.
"""
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from . import db
from .archive import check_link
from .classify import classify
from .config import ROOT
from .listings_tv import Unavailable, hand_corrections, name_key, tmdb_search_movie, tvmaze_search
from .match import (
    LATEST_ERA_START,
    YEAR_SLACK,
    began,
    choose_tmdb_film,
    ended,
    film_key,
    film_queries,
    film_titles,
    is_subtitled,
    listed_name,
    match_one,
    match_uploads,
    year_of,
)
from .profiles import YEARS, parse_line
from .programmes import programme_search
from .text import norm

SOURCES = ("human", "recheck")
# The requestor's own "channel" marks every copy it finds as a profile-only item (is_profile_item), so a requested
# title's copies never leak into the Classic channels; the requestor decides a title's home through its tags.
REQUEST_CHANNEL = "request:0"

# Where ambiguous and unresolvable names are diverted to, as re-feedable plain lines (R2b.3).
DIVERT_FILE = ROOT / "catalogue" / "requests_unresolved.txt"
DIVERT_HEADER = (
    "# Names the requestor could not resolve cleanly. Each is a re-feedable plain line, with a comment above\n"
    "# listing the candidates it found (name, year, source and id). Disambiguate by editing the line — add a\n"
    "# year, pick a version, or split it into specific titles — then run `request --source human` on it again.\n"
)


def now_iso():
    """An ISO timestamp (UTC, to the second) for requested_at / links_checked_at."""
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


# ---------- the list ----------

def read_list(path):
    """A flat request list -> [{"name", "aliases", "years"}], one per line (alternates after "|", # comments and
    blank lines skipped), each name once. Reuses the profile list reader, which parses exactly this format."""
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    out, seen = [], set()
    for line in lines:
        entry = parse_line(line)
        if entry and name_key(entry["name"]) not in seen:
            seen.add(name_key(entry["name"]))
            out.append(entry)
    return out


# ---------- diverting a name that doesn't resolve cleanly ----------

def write_divert(name, reason, candidates, path=None):
    """Append a diverted name to requests_unresolved.txt (R2b.3): a comment line naming the reason and every
    candidate (name, year, source and id), then the name on its own as a re-feedable plain line. The header is
    written once, when the file is first created, so the owner can open the file, correct the lines and feed them
    back to `request --source human`. Appending over a run keeps earlier diverts."""
    path = DIVERT_FILE if path is None else path
    listed = " | ".join(
        f"{c.get('name') or name} ({c.get('year') or '?'}, {c.get('source')} {c.get('id')})" for c in candidates
    ) or "nothing found"
    block = f"# {reason}: {listed}\n{name}\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    header = "" if path.exists() else DIVERT_HEADER + "\n"
    with path.open("a", encoding="utf-8") as f:
        f.write(header + block)


# ---------- is it already held? ----------

def held(title_key, matches=None, items=None):
    """Whether a title already has a playable copy (don't re-fetch what's held, R1.2). A copy counts as playable
    unless it was checked and failed (`playable` is False), as the schedule counts it."""
    matches = db.load_matches() if matches is None else matches
    mine = [item for item, m in matches.items() if m["title"] == title_key]
    if not mine:
        return False
    items = db.items_for(mine) if items is None else items
    return any(items[k].get("playable") is not False for k in mine
               if k in items and items[k].get("status") == "ok")


# ---------- resolving a name ----------

def year_hint(entry):
    """The list line's year hint as a (lo, hi) window, or None when the line carried no year. parse_line gives a
    bare line the default YEARS window, which says nothing about the title's era — treat that as "no hint" so a
    bare name is resolved with no year to narrow it (and so diverts more readily, which is correct for TV)."""
    years = entry.get("years")
    return None if not years or tuple(years) == tuple(YEARS) else (years[0], years[1])


def in_era(lo, hi, start, end):
    """Whether a run `start`–`end` sits in the hinted window `lo`–`hi` (with the usual year's slack). With no
    window, a run counts as in-era when it began by the era the tool cares about (LATEST_ERA_START): this mirrors
    choose_tvmaze's no-years branch, so a bare name's contenders are the originals, not every later reboot."""
    if start is None:
        return False
    if lo is None:
        return start <= LATEST_ERA_START
    return start <= hi + YEAR_SLACK and (end or 9999) >= lo - YEAR_SLACK


def show_candidates(name, window, search):
    """The TVmaze shows that plausibly are `name`, in the hinted era: same name ("exact") or name-plus-subtitle
    ("loose"), dated, their run overlapping the window. Each as {name, year, country, id, source}, so the caller
    can judge how many contenders there are and whether they are distinct regional versions. Built on
    choose_tvmaze's own name heuristics (listed_name / is_subtitled), not a reimplementation."""
    lo, hi = window if window else (None, None)
    key = re.sub(r"^the ", "", name_key(name))
    out = []
    for s in search(name):
        same = listed_name(s) == key or is_subtitled(name, s)
        if same and in_era(lo, hi, began(s), ended(s)):
            out.append({"name": s.get("name"), "year": began(s), "country": s.get("country"),
                        "id": s["id"], "source": "tvmaze"})
    return out


def film_candidates(name, window, search):
    """The TMDB films that plausibly are `name`, in the hinted era: the same title (English or original, "The"
    optional), released inside the window. Each as {name, year, id, source}. Mirrors choose_tmdb_film's year-filter
    confidence — one survivor is confident (R2b.2) — over all of film_queries' cleaned titles."""
    lo, hi = window if window else (None, None)
    wanted = {film_key(name)} | {film_key(q) for q in film_queries(name)}
    seen, out = set(), []
    for q in film_queries(name):
        for r in search(q):
            rid = r["id"]
            yr = year_of(r.get("release_date"))
            if rid in seen or yr is None or not (film_titles(r) & wanted):
                continue
            if lo is None or lo - 1 <= yr <= hi + 1:
                seen.add(rid)
                out.append({"name": r.get("title"), "year": yr, "id": rid, "source": "tmdb"})
    return out


def resolve(entry, hand=None, refresh=False):
    """Resolve a requested name, or divert it. Searches TVmaze (show) and TMDB (film) in parallel — each polite to
    its own API — and only commits when the name resolves to exactly one confident match after the list line's year
    hint (R2b.1). Returns (title, seasons, episodes, kind, divert): divert is None on a clean resolve, else a
    (reason, candidates) pair the caller writes to the divert file. A name diverts when several candidates sit in
    the same era (`ambiguous`), when a show and a film both match (`ambiguous`), when distinct regional versions
    exist (`versions`), or when nothing matches at all (`unresolved`).

    Films take the year-filter confidence directly (choose_tmdb_film + the window). Shows reuse choose_tvmaze's
    heuristics (exact vs subtitled name, year window, country) rather than a naive filter — TV is less certain, so
    shows divert more often, which is correct, not a failure (R2b.2)."""
    name = entry["name"]
    window = year_hint(entry)

    def show_side():
        """The in-era TVmaze contenders, and whether a hand correction names this as a show. Candidates come from
        the search alone, so the ambiguity decision stands whether or not a full show is later built."""
        try:
            cands = show_candidates(name, window, lambda n: tvmaze_search(n, refresh))
            return {"candidates": cands, "hand": bool(hand and "tvmaze" in hand)}
        except Unavailable:
            return {"candidates": [], "hand": bool(hand and "tvmaze" in hand)}

    def film_side():
        try:
            return film_candidates(name, window, lambda q: tmdb_search_movie(q, None))
        except Unavailable:
            return []

    with ThreadPoolExecutor(2) as ex:
        show_future, film_future = ex.submit(show_side), ex.submit(film_side)
        show, film_cands = show_future.result(), film_future.result()

    # A hand correction is a deliberate answer: resolve the named show (via match_one, which honours it), whatever
    # the search turned up, and let it win outright over any film.
    if show["hand"]:
        title, seasons, episodes, _ = match_one(
            {"name": name, "items": [], "years": set(window) if window else set(), "british": False}, hand, refresh)
        if title and (title.get("tvmaze") or str(title.get("matched") or "").startswith("hand")):
            return title, seasons, episodes, "show", None

    show_cands = show["candidates"]
    show_ok = len(show_cands) == 1
    show_versions = len({c["country"] for c in show_cands}) > 1
    show_many = len(show_cands) > 1 and not show_versions
    film_ok = len(film_cands) == 1
    film_many = len(film_cands) > 1

    # Distinct regional versions of the one name: pick a version (R2b.3 "versions").
    if show_versions:
        return None, [], [], None, ("versions", show_cands)
    # Several in-era shows, or several in-era films, or a show and a film both plausible: ambiguous (R2b.3).
    if show_many or film_many or (show_ok and film_ok):
        return None, [], [], None, ("ambiguous", show_cands + film_cands)
    # Exactly one confident show, no competing film: build it from TVmaze (match_one picks that one version).
    if show_ok:
        title, seasons, episodes, _ = match_one(
            {"name": name, "items": [], "years": set(window) if window else set(), "british": False}, hand, refresh)
        if title and title.get("tvmaze"):
            return title, seasons, episodes, "show", None
    # Exactly one confident film, no competing show.
    if film_ok:
        f = film_cands[0]
        tmdb, how = choose_tmdb_film(name, window[1] if window else None, (hand or {}))
        if not tmdb:   # the window's upper year didn't pin it; take the single survivor the filter left
            tmdb, how = f["id"], "exact"
        title = {"key": f"tmdb-film:{tmdb}", "kind": "film", "name": name, "year": f["year"], "tvmaze": None,
                 "tmdb": tmdb, "matched": how}
        return title, [], [], "film", None
    # Nothing on either service (R2b.3 "unresolved").
    return None, [], [], None, ("unresolved", [])


# ---------- searching archive.org for a copy ----------

def request_prog(name, kind):
    """A programme-search / classify seed for a requested name. It's shaped as a profile's hand-picked programme
    (`profile` set), so the search and classify use the looser request rules — any decent copy, short cartoons and
    DVD rips included — and the copies are marked profile-only so they stay out of Classic."""
    return {"name": name, "show": name, "norm": f" {norm(name)} ", "profile": "request",
            "number": 0, "channel": REQUEST_CHANNEL, "start": 1900, "end": 2005, "years": (1900, 2005), "kids": False}


def classify_found(identifier, prog):
    """Classify one archive upload for a requested title: the episode(s) or film it holds, or [] if it's not a
    usable copy of the title. Reuses the crawl's classifier (file picking, quality, language) without the crawl.

    The requested prog is passed as `progs` so classify's unconditional match (`match_programme(title, progs)`)
    catches a clean, in-period, channel-bearing copy — not only one that trips classify's quality gate; it is also
    passed as `profile_progs` so a copy that *does* trip the gate still gets the second look under the looser
    request rules. Either way the `profile` flag on the prog selects those looser episode rules in classify."""
    entries = classify(identifier, {}, [prog], [prog]) or []
    return [e for e in entries if e.get("status") == "ok" and e.get("file")]


def search_copies(title, kind, names):
    """Search archive.org for copies of a resolved title and return them as classified items, matched to the title.
    Returns (items, matches). One search, politely (programme_search pauses between requests and retries a 429);
    each found upload is classified and link-checked. For a show, each copy is matched to its episode; for a film,
    every copy is a copy of the film."""
    prog = request_prog(title["name"], kind)
    identifiers = sorted(programme_search([prog]))
    items = []
    for identifier in identifiers:   # one at a time: archive.org is a free service, metadata is cached
        items += classify_found(identifier, prog)
    for t in items:
        t["source"] = "archive.org"
        t["channel"] = REQUEST_CHANNEL
        check_link(t)   # does it still load?
    if kind == "show":
        episodes = title.get("episodes") or []
        placed = match_uploads(items, [e for e in episodes], names)
        matches = [{**m, "title_key": title["key"]} for m in placed]
    else:
        matches = [{"item": t.get("key", t["id"]), "season": None, "number": None, "how": "film",
                    "title_key": title["key"]} for t in items]
    return items, matches


def match_names(title):
    """The names an upload's episode title is compared against (as match_one builds them): the title's name and its
    TVmaze name."""
    return list(dict.fromkeys(f" {name_key(n)} " for n in (title["name"], title.get("tvmaze_name")) if n))


# ---------- handling one name ----------

def handle_human(entry, hand, refresh=False):
    """`--source human`: resolve the name, create/tag the title, search for a copy, mark it requested (R1.3, R1.5).
    A name that resolves but has no copy is still created and marked requested — a protected wishlist entry (R1.5).
    A name that doesn't resolve cleanly is diverted and skipped entirely — no DB write, no archive search (R2b).
    Returns (status, title) where status is "resolved", "found", "held", or a divert reason
    (`ambiguous`/`versions`/`unresolved`)."""
    title, seasons, episodes, kind, divert = resolve(entry, hand, refresh)
    if divert:
        reason, candidates = divert
        write_divert(entry["name"], reason, candidates)
        return reason, None
    if held(title["key"]):
        return "held", title
    title["episodes"] = episodes
    stamp = now_iso()
    items, matches = search_copies(title, kind, match_names(title))
    title.pop("episodes", None)
    # Create/update the title and mark it requested; the provenance guards keep this through later match runs.
    title.update(origin="requested", requested_at=stamp, links_checked_at=stamp)
    db.save_title(title, seasons, episodes, [{k: v for k, v in m.items() if k != "title_key"} for m in matches])
    if items:
        db.add_items(items)
    return ("found" if any(t.get("playable") is not False for t in items) else "resolved"), title


def handle_recheck(entry, titles_by_name):
    """`--source recheck`: the title already exists, resolved and tagged, so search archive.org only — no
    re-resolve, no re-tag — and stamp links_checked_at, leaving origin alone (R1.4). Returns (status, title)."""
    title = titles_by_name.get(name_key(entry["name"]))
    if not title:
        return "unknown", None
    if held(title["key"]):
        return "held", title
    kind = "film" if title["kind"] == "film" else "show"
    seasons, episodes = title.get("seasons", []), title.get("episodes", [])
    items, matches = search_copies(title, kind, match_names(title))
    # Keep the title's own row, seasons and labels; just re-stamp when it was last actually checked and refresh its
    # matches. Origin is left alone — a recheck is not a deliberate request (R1.4).
    row = {k: v for k, v in title.items() if k not in ("seasons", "episodes")}
    row["links_checked_at"] = now_iso()
    db.save_title(row, seasons, episodes, [{k: v for k, v in m.items() if k != "title_key"} for m in matches])
    if items:
        db.add_items(items)
    return ("found" if items and any(t.get("playable") is not False for t in items) else "checked"), title


# ---------- the command ----------

def run(list_path, source, refresh=False):
    """Handle a flat request list. `--source human` resolves, tags and searches for each name; `--source recheck`
    searches already-known titles only. Saved as it goes, so it can be stopped and run again."""
    if source not in SOURCES:
        sys.exit(f"--source must be one of {', '.join(SOURCES)}")
    entries = read_list(list_path)
    print(f"{len(entries)} names from {list_path}", file=sys.stderr)
    counts = {}
    if source == "human":
        hand = hand_corrections()
        changed = False
        diverted = []
        for i, entry in enumerate(entries, 1):
            status, _ = handle_human(entry, hand.get(name_key(entry["name"])), refresh)
            counts[status] = counts.get(status, 0) + 1
            changed |= status in ("found", "resolved")
            if status in ("ambiguous", "versions", "unresolved"):   # diverted, not committed (R2b)
                diverted.append(entry["name"])
            if i % 25 == 0:
                print(f"  {i} of {len(entries)}", file=sys.stderr)
        if diverted:   # point at the file so the strict human list can be corrected and fed back (R2b.3)
            print(f"Diverted ({len(diverted)}) to {DIVERT_FILE}: " + ", ".join(diverted), file=sys.stderr)
        if changed:   # tag the new/updated titles (and the rest), reusing the pipeline's tagger, as match does
            from .tag import run as tag
            tag()
    else:
        titles_by_name = {name_key(t["name"]): t for t in db.load_titles()}
        for i, entry in enumerate(entries, 1):
            status, _ = handle_recheck(entry, titles_by_name)
            counts[status] = counts.get(status, 0) + 1
            if i % 25 == 0:
                print(f"  {i} of {len(entries)}", file=sys.stderr)
    print("Done: " + ", ".join(f"{n} {k}" for k, n in sorted(counts.items())), file=sys.stderr)
    return counts
