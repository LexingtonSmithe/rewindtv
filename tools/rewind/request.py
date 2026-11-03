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
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from . import db
from .archive import check_link
from .classify import classify
from .listings_tv import Unavailable, hand_corrections, name_key
from .match import choose_tmdb_film, match_one, match_uploads
from .profiles import parse_line
from .programmes import programme_search
from .text import norm

SOURCES = ("human", "recheck")
# The requestor's own "channel" marks every copy it finds as a profile-only item (is_profile_item), so a requested
# title's copies never leak into the Classic channels; the requestor decides a title's home through its tags.
REQUEST_CHANNEL = "request:0"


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

def resolve(entry, hand=None, refresh=False):
    """Resolve a requested name to a title: a show (TVmaze) or a film (TMDB), tried in parallel as the task asks
    (the two services are independent, each polite to its own API). Returns (title, seasons, episodes, kind) or
    (None, [], [], None) if neither resolves. A show wins over a film when both do: most of the list is programmes,
    and TVmaze is the firmer match."""
    name = entry["name"]
    prog = {"name": name, "items": [], "years": set(), "british": False}

    def as_show():
        try:
            show, seasons, episodes, _ = match_one(prog, hand, refresh)
            # A show counts as resolved when TVmaze has it, or when a hand correction names it as a show with no
            # TVmaze listing (match_one marks it "hand: not on TVmaze"); otherwise it isn't a show and may be a film.
            if show and (show.get("tvmaze") or str(show.get("matched") or "").startswith("hand")):
                return show, seasons, episodes
            return None
        except Unavailable:
            return None

    def as_film():
        try:
            tmdb, how = choose_tmdb_film(name, None, (hand or {}))
            return (tmdb, how) if tmdb else None
        except Unavailable:
            return None

    with ThreadPoolExecutor(2) as ex:
        show_future, film_future = ex.submit(as_show), ex.submit(as_film)
        show, film = show_future.result(), film_future.result()

    if show:
        title, seasons, episodes = show
        return title, seasons, episodes, "show"
    if film:
        tmdb, how = film
        title = {"key": f"tmdb-film:{tmdb}", "kind": "film", "name": name, "year": None, "tvmaze": None,
                 "tmdb": tmdb, "matched": how}
        return title, [], [], "film"
    return None, [], [], None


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
    Returns (status, title) where status is "resolved", "found", "held" or "unresolved"."""
    title, seasons, episodes, kind = resolve(entry, hand, refresh)
    if not title:
        return "unresolved", None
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
        unresolved = []
        for i, entry in enumerate(entries, 1):
            status, _ = handle_human(entry, hand.get(name_key(entry["name"])), refresh)
            counts[status] = counts.get(status, 0) + 1
            changed |= status in ("found", "resolved")
            if status == "unresolved":
                unresolved.append(entry["name"])
            if i % 25 == 0:
                print(f"  {i} of {len(entries)}", file=sys.stderr)
        if unresolved:   # name them, so a strict human list can be corrected (not just counted)
            print(f"Unresolved ({len(unresolved)}): " + ", ".join(unresolved), file=sys.stderr)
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
