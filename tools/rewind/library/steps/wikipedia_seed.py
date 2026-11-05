"""Seeding `wikipedia_entries` from catalogue/programmes.json (retire-programmes-json R2): the evidence half of
migration 11, supplied to the store as a hook by services/migrate_schema (the store can't import the library).

Each entry of Wikipedia's popular-programme list goes onto the **one show it describes**, never onto every title of
its name (R2.1). Until now readers matched it by name alone, so a film of the same name (Driving School, Final
Score, The Storyteller) and both shows of a shared name (Pride and Prejudice, Jericho...) got it. Here:

- only shows are candidates (an entry is a TV programme);
- one show of the name: that one;
- several: the one whose run overlaps the entry's years; then the one whose TVmaze network is the entry's channel;
- still several, or none: no entry, and it's reported for the owner. Never a guess.

It also fills the few NULL `wikipedia_link`s the chosen shows still have (R2.3), as migration 7 did for the rest. It
writes through the owners (`store.wikipedia.put`, `store.titles.fill_wikipedia_link`), never overwrites, and is
idempotent. The plan and what was done go to reports/function_reports/wikipedia_entries_seed.md (R2.4). Nothing here
reaches the network: it reads the file and the database.
"""
from datetime import datetime, timezone

from ...config import FUNCTION_REPORTS, load_json
from ...store import titles, wikipedia
from ...store.migrations import legacy_programmes
from ..text import name_key
from .tag import channel_name

REPORT = FUNCTION_REPORTS / "wikipedia_entries_seed.md"
PROGRAMMES = legacy_programmes()   # the retired list's path: gone once retired, when the seed does nothing (R5.2)
OPEN_END = 9999


def load_entries(path=None):
    """The list's entries, as built: [{name, page, channel, start, end, kids, views, summary, link}]. [] when the file
    has gone (a fresh database, or after the file is retired: R5.2)."""
    return [p for p in load_json(path or PROGRAMMES, []) if p.get("name")]


def overlaps(show, entry):
    """Whether a show's run overlaps the entry's years. A show with no known run can't be ruled out."""
    first = show.get("first_year")
    if first is None:
        return True
    last = show.get("last_year") or OPEN_END
    return first <= (entry.get("end") or OPEN_END) and last >= (entry.get("start") or 0)


def choose(entry, candidates):
    """(show or None, how): the one show an entry describes among `candidates` (every show and film of its name).
    `how` says how it was chosen, or why there is none: "only one", "years", "network", "only films",
    "no title", "ambiguous"."""
    shows = [c for c in candidates if c["kind"] == "show"]
    if not shows:
        return None, ("only films" if candidates else "no title")
    if len(shows) == 1:
        return shows[0], "only one"
    in_years = [s for s in shows if overlaps(s, entry)] or shows
    if len(in_years) == 1:
        return in_years[0], "years"
    on_channel = [s for s in in_years if channel_name(s.get("network")) == entry.get("channel")]
    if len(on_channel) == 1:
        return on_channel[0], "network"
    return None, "ambiguous"


def decide(conn, entries=None):
    """What the seed would do, from the file and the database: (chosen, skipped). `chosen` is [(entry, show, how)],
    one per show; `skipped` is [(entry, why, candidates)]. Reads, writes nothing.

    Where the file lists one name twice (Top Gear's two runs), the **last** entry is the name's, as it has been for
    every reader (they keyed the list by name, so a later entry replaced an earlier one): the earlier is skipped as
    "superseded", so no show's labels change for it (R6.1). An entry whose chosen show another entry already took
    (two names folding to one show) is skipped as "taken"."""
    entries = load_entries() if entries is None else entries
    last = {name_key(e["name"]): i for i, e in enumerate(entries)}
    by_name = {}
    for c in titles.seed_candidates(conn):
        by_name.setdefault(name_key(c["name"]), []).append(c)
    chosen, skipped, taken = [], [], set()
    for i, e in enumerate(entries):
        if last[name_key(e["name"])] != i:
            skipped.append((e, "superseded", []))
            continue
        candidates = by_name.get(name_key(e["name"]), [])
        show, how = choose(e, candidates)
        if show is None:
            skipped.append((e, how, candidates))
        elif show["id"] in taken:
            skipped.append((e, "taken", [show]))
        else:
            taken.add(show["id"])
            chosen.append((e, show, how))
    return chosen, skipped


def _describe(show):
    years = f"{show['first_year'] or '?'}-{show['last_year'] or ''}" if show["kind"] == "show" else ""
    return f"{show['key']} ({show['kind']}{', ' + years if years else ''}{', ' + show['network'] if show.get('network') else ''})"


def _report(chosen, skipped, entries, written=None, links=None):
    """The plan (or, with `written`/`links`, what was done) as markdown."""
    hows = {}
    for _e, _s, how in chosen:
        hows[how] = hows.get(how, 0) + 1
    lines = ["# Seeding wikipedia_entries from programmes.json", "",
             f"{len(entries)} entries in the file; {len(chosen)} go onto a show "
             f"({', '.join(f'{n} by {h}' for h, n in sorted(hows.items()))}); {len(skipped)} go nowhere."]
    if written is not None:
        lines.append(f"Written: {written} entries (shows that already had one kept theirs); {links} NULL Wikipedia "
                     "links filled.")
    else:
        need = sum(1 for e, s, _ in chosen if e.get("link") and not s.get("wikipedia_link"))
        lines.append(f"{need} chosen shows have no Wikipedia link yet and would get the entry's. Nothing else on "
                     "`titles` changes. Reversible: delete the wikipedia_entries rows and clear those links.")
    picked = [(e, s, how) for e, s, how in chosen if how in ("years", "network")]
    if picked:
        lines += ["", "## Chosen between shows of the same name", ""]
        for e, s, how in picked:
            lines.append(f"- {e['name']} ({e.get('channel')}, {e.get('start')}-{e.get('end')}): {_describe(s)}, by {how}")
    for why, head in (("only films", "Only a film of the name (no entry: an entry is a TV programme)"),
                      ("ambiguous", "Several shows, none told apart (no entry: the owner decides)"),
                      ("superseded", "Listed again later in the file (the later entry is the name's, as before)"),
                      ("taken", "The show already took another entry"),
                      ("no title", "No title of the name (offered as request lines in the correction proposal)")):
        rows = [(e, c) for e, w, c in skipped if w == why]
        if rows:
            lines += ["", f"## {head}: {len(rows)}", ""]
            for e, c in rows:
                found = "; ".join(_describe(x) for x in c)
                lines.append(f"- {e['name']} ({e.get('channel')}, {e.get('start')}-{e.get('end')})"
                             + (f": {found}" if found else ""))
    return "\n".join(lines) + "\n"


def plan_seed(conn):
    """Migration 11's plan, without writing (R2.2): the counts, the shows chosen between same-name ones, and every
    entry that goes nowhere. Also written to the report file."""
    entries = load_entries()
    if not entries:
        return "catalogue/programmes.json is gone or empty: nothing to seed (the migration records itself and stops)."
    chosen, skipped = decide(conn, entries)
    text = _report(chosen, skipped, entries)
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(text, encoding="utf-8")
    return text + f"\n(Also written to {REPORT}.)"


def apply_seed(conn):
    """Migration 11: write each chosen entry onto its show, and the entry's link where the show has none (R2.1,
    R2.3). Idempotent: a show that has an entry keeps it, a link already set is kept. Returns (entries written,
    links filled)."""
    entries = load_entries()
    if not entries:
        return 0, 0
    chosen, skipped = decide(conn, entries)
    stamp = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    written = links = 0
    for e, show, _how in chosen:
        written += wikipedia.put(conn, show["id"], e, stamp)
        if e.get("link"):
            links += titles.fill_wikipedia_link(conn, show["id"], e["link"])
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(_report(chosen, skipped, entries, written, links), encoding="utf-8")
    return written, links
