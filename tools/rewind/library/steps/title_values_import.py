"""Moving catalogue/corrections/titles.json and the owner's request values into `title_values` and `name_pins`
(title-values spec, design 6): the evidence half of migration 18, supplied to the store as a hook by
services/migrate_schema (the store can't import the library). This is the one place left that reads titles.json.

- Each entry finds its titles by name, as tag found them: a show or event by its name, a film by "Title (Year)" then
  its name. An entry on two titles of one name goes on both, as tag laid it on both.
- Its value fields go to `title_values` as `hand`, its `_why` as the note.
- The owner's requests (`owner_requests`, oldest first) are laid over them, as tag laid them: a request's value wins
  for each field it sets (listed where it differs from the file), and a request's genres take away the file's
  `genres+`/`genres-`. Each names its request; an unlisted event's are `hand-link`.
- `tvmaze`/`tmdb` go to `name_pins` under the entry's name; `wanted` is dropped (listed).
- An entry whose name finds no title writes nothing (listed with its fields, for the owner to enter later).
- A value that fails the checks stops the move, every problem listed, as a wrong titles.json stopped `tag`.

Nothing here reaches the network. It writes through the owners (`store.title_values.put`, `put_pin`) and is
idempotent: a value already stored is written again with the same answer.
"""
from ...config import ROOT
from ...store import lookups as store_lookups
from ...store import owner_requests
from ...store import title_values as store
from ..corrections import BadCorrections, check_entries, read_entries
from ..text import name_key
from ..title_values import LOOKED_UP, check

TITLES_JSON = ROOT / "catalogue" / "corrections" / "titles.json"
PIN_FIELDS = ("tvmaze", "tmdb")
FILE_GENRES = ("genres", "genres+", "genres-")


def _is_str(v):
    return isinstance(v, str) and bool(v.strip())


def _str_list(v):
    return isinstance(v, list) and all(_is_str(x) for x in v)


def _is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


# What each key of a titles.json entry may be (the file's own checks, as its loader made them).
ENTRY_KEYS = {
    "wanted": (lambda v: isinstance(v, bool), "true or false"),
    "tvmaze": (lambda v: v is None or _is_int(v), "a TVmaze show number, or null"),
    "tmdb": (lambda v: v is None or _is_int(v), "a TMDB number, or null"),
    "genres": (_str_list, "a list of genre names"), "genres+": (_str_list, "a list of genre names"),
    "genres-": (_str_list, "a list of genre names"), "subjects": (_str_list, "a list of genre names"),
    "rating": (_is_str, "a rating"),
    "seasons": (lambda v: isinstance(v, dict) and all(isinstance(f, dict) for f in v.values()),
                "an object of season number: {\"rating\": ...}"),
    "special": (lambda v: isinstance(v, dict), "an object of <season>x<episode>: true or false"),
    "first_shown_on": (_is_str, "a channel name"),
    "countries": (lambda v: _is_str(v) or _str_list(v), "a country code, or a list of them"),
    "format": (_is_str, "a format name"),
    "animated": (lambda v: isinstance(v, bool), "true or false"),
    "audience": (_is_str, "an audience name"),
}


def load_entries(path=None):
    """titles.json's entries, checked, as {name as written: entry}. {} when the file has gone. Raises BadCorrections."""
    path = path or TITLES_JSON
    entries = check_entries(path, read_entries(path), ENTRY_KEYS)
    seen = {}
    for name in entries:
        if name_key(name) in seen:
            raise BadCorrections(f"{path.name}: {name!r} is listed twice (names are compared without case or "
                                 f"punctuation, as {seen[name_key(name)]!r})")
        seen[name_key(name)] = name
    return entries


def _values_of(entry):
    """An entry's value fields, in the store's shape (a lone country code made a list)."""
    out = {k: v for k, v in entry.items() if k in store.FIELDS}
    if isinstance(out.get("countries"), str):
        out["countries"] = [out["countries"]]
    return out


def _titles(conn):
    return [{"id": i, "key": key, "kind": kind, "name": name, "year": year} for i, key, kind, name, year in conn.execute(
        "SELECT t.id, t.key, k.name, t.name, t.year FROM titles t JOIN title_kinds k ON k.id = t.kind_id ORDER BY t.key")]


def _entry_for(title, by_name):
    """The entry (its name as written) a title takes, as tag looked it up: a film's as "Title (Year)" first."""
    if title["kind"] == "film" and title["year"]:
        name = by_name.get(name_key(f"{title['name']} ({title['year']})"))
        if name:
            return name
    return by_name.get(name_key(title["name"]))


def decide(conn, entries=None):
    """What the move would write, without writing: {"values": [(title, field, value, source, request_id, note)],
    "pins": [(name_key, service, id, note)], "overridden": [(title, field, file's, request's)], "wanted": [names],
    "unfound": [(name, fields)], "problems": [(where, field, problem)]}."""
    entries = load_entries() if entries is None else entries
    by_name = {name_key(n): n for n in entries}
    lookups = {lookup: store_lookups.names(lookup, conn) for lookup in LOOKED_UP.values()}
    out = {"values": [], "pins": [], "overridden": [], "wanted": [], "unfound": [], "problems": []}
    used = set()
    requests = {}
    for row in owner_requests.since("", conn):
        requests.setdefault(row["title_key"], []).append(row)
    for title in _titles(conn):
        name = _entry_for(title, by_name)
        entry = entries.get(name) if name else None
        if name:
            used.add(name)
        chosen = {f: (v, "hand", None, (entry or {}).get("_why")) for f, v in _values_of(entry or {}).items()}
        for row in requests.get(title["key"], []):
            asked = {k: v for k, v in ((row["request"] or {}).get("labels") or {}).items() if k in store.FIELDS}
            if not asked:
                continue
            source = "hand-link" if title["kind"] == "event" and not (row["request"] or {}).get("listing") else "hand"
            if "genres" in asked:
                for field in ("genres+", "genres-"):
                    chosen.pop(field, None)
            for field, value in asked.items():
                if isinstance(value, str) and field == "countries":
                    value = [value]
                was = chosen.get(field)
                if was and was[2] is None and was[0] != value:
                    out["overridden"].append((title, field, was[0], value))
                chosen[field] = (value, source, row["id"], None)
        for field, (value, source, request_id, note) in sorted(chosen.items()):
            problem = check(field, value, lookups)
            if problem:
                out["problems"].append((f"{title['name']} ({title['key']})", field, problem))
            out["values"].append((title, field, value, source, request_id, note))
    for name, entry in entries.items():
        for service in PIN_FIELDS:
            if service in entry:
                out["pins"].append((name_key(name), service, entry[service], entry.get("_why")))
        if "wanted" in entry:
            out["wanted"].append(name)
        if name not in used and _values_of(entry):
            out["unfound"].append((name, sorted(_values_of(entry))))
    return out


def _report(d):
    titles_with = {t["key"] for t, *_ in d["values"]}
    lines = [f"{len(d['values'])} values on {len(titles_with)} titles "
             f"({sum(1 for v in d['values'] if v[4] is not None)} from the owner's requests), {len(d['pins'])} name pins."]
    if d["overridden"]:
        lines += ["", f"titles.json values a request overrides (the request's kept) ({len(d['overridden'])}):"]
        lines += [f"  {t['name']} ({t['key']}): {f} {file!r} in titles.json, {asked!r} asked for"
                  for t, f, file, asked in d["overridden"]]
    if d["wanted"]:
        lines += ["", f"`wanted` dropped ({len(d['wanted'])}): " + ", ".join(d["wanted"])]
    if d["unfound"]:
        lines += ["", f"Entries that find no title, not moved ({len(d['unfound'])}):"]
        lines += [f"  {name}: {', '.join(fields)}" for name, fields in d["unfound"]]
    if d["problems"]:
        lines += ["", f"Values that fail the checks: the move stops until they're fixed ({len(d['problems'])}):"]
        lines += [f"  {where}: {field}: {problem}" for where, field, problem in d["problems"]]
    return "\n".join(lines)


def plan_move(conn):
    """Migration 18's plan, without writing: the counts and each list."""
    if not TITLES_JSON.exists() and not owner_requests.since("", conn):
        return "No titles.json and no requests: nothing to move (the migration records itself and stops)."
    return _report(decide(conn))


def apply_move(conn):
    """Migration 18: write every value and pin. Raises ValueError, writing nothing, if any value fails the checks.
    Returns (values written, pins written)."""
    d = decide(conn)
    if d["problems"]:
        raise ValueError("titles.json or a request has values that fail the checks; fix them, then migrate again:\n"
                         + "\n".join(f"  {w}: {f}: {p}" for w, f, p in d["problems"]))
    for title, field, value, source, request_id, note in d["values"]:
        store.put(conn, title["id"], field, value, source, request_id, note)
    for key, service, listing, note in d["pins"]:
        store.put_pin(conn, key, service, listing, note)
    return len(d["values"]), len(d["pins"])
