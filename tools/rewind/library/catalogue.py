"""The catalogue as the scheduler, the site, the shop and the reports read it: every title with its labels and
episodes (`store.titles.catalogue_titles`), measured from its copies (`store.copies.placements` on
`store.archive.catalogue_files`, through `library.copies`). What `store/bridge.py` did, read from the owners now
(retired 17 Nov 2026), with the counting, which is a rule, here in the library rather than in the store."""
from ..store import archive
from ..store import copies as copy_store
from ..store import titles as title_store
from .copies import available, only_broken, usable
from .copies import copies as build_copies

EPISODIC = title_store.EPISODIC


def files_by_key(conn=None):
    """Every catalogue file, by its key (else its identifier)."""
    return {e.get("key", e["id"]): e for e in archive.catalogue_files(conn)}


def titles(kind=None, completeness=None, files=None, placements=None, conn=None):
    """Every title (or every one of a `kind`), measured from its copies. `completeness` is tag's measure (passed
    in by the services); `files` (by key) and `placements` are read here unless the caller already has them,
    and they are counted over every title whatever the `kind`."""
    files = files if files is not None else files_by_key(conn)
    found = build_copies(placements if placements is not None else copy_store.placements(conn), files)
    out = title_store.catalogue_titles(kind, conn)
    measure(out, found, completeness)
    return out


def measure(titles, found, completeness):
    """The measures tag stores, counted now from the copies (in place): per episode `copies`/`available`, per show
    completeness (and each season's), episodes listed and available, copies, only-broken; per film or segment
    `copies`/`available`. Shared with the comparison, so both sides are counted the same way, from live data."""
    for t in titles:
        here = found.get(t["key"], {})
        matched = available(here)
        if t["kind"] in EPISODIC:
            for e in t["episodes"]:
                e["copies"] = len(here.get((e["season"], e["number"]), []))
                e["available"] = (e["season"], e["number"]) in matched
            # An event's episode list is the catalogue's own (made from its requests), so it's always measured.
            listed = bool(t.get("tvmaze")) or t["kind"] == "event"
            measured = completeness(t["episodes"], matched, listed) if completeness else None
            for s in t["seasons"]:
                s["completeness"] = (measured or {}).get("seasons", {}).get(s["number"])
            regular = [e for e in t["episodes"] if e["season"] and not e.get("special")]
            if "genres" in t:
                t.update(completeness=measured["show"] if measured else None,
                         episodes_listed=len(regular) if listed else None,
                         episodes_available=sum(1 for e in regular if (e["season"], e["number"]) in matched),
                         copies=sum(len(cs) for cs in here.values()), only_broken=len(only_broken(here)))
        elif "genres" in t:
            mine = [c for cs in here.values() for c in cs]
            t.update(copies=len(mine), available=any(usable(c) for c in mine))
