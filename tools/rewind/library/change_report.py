"""reports/user_reports/compare.md (title-matching R7.3): what the checks back-fill (R6.8) and the single pick (R4)
change about what plays, compared on two copies of the real database — the one before the change (at migration 1,
read read-only) and the one after (migrated and back-filled). Before anything is kept, the owner sees: the titles
whose picked copy changes, the episodes that gain or lose a copy, and every profile's channel queues before vs after.

A read-only report: it opens both databases, writes nothing to either. The "before" pick uses a frozen copy of the
old two rules (`legacy_pick`); delete it, and this module, once the change is kept (D14: "schedules compared" is the
plan queues, episode -> chosen media item, not slot times — the layout is seeded and independent of the pick)."""
from ..config import USER_REPORTS as REPORTS
from .copies import copies as build_copies
from .copies import pick, usable
from .profiles import all_profile_ids, read_profile
from .steps.tag import completeness


def legacy_pick(cs):
    """The copy the old rules would have played, before R4 unified it: the first usable copy, link-checked ones
    first, then in the order they were stored (what `plan._media_for` and `site_catalogue.best_copy` did). A frozen
    copy of the retired behaviour, so the report can show what the new pick changes. Delete with this module once
    the change is kept."""
    good = [c for c in cs if usable(c)]
    if not good:
        return None
    return sorted(good, key=lambda c: (c["playable"] is not True,))[0]


def _catalogue(conn):
    """The flat items, tagged titles and copies on a connection, as the schedule builds them (the catalogue
    reads). Works on a raw connection to either database."""
    from ..store import archive
    from ..store import copies as copy_store
    from . import catalogue
    items = archive.catalogue_files(conn)
    items_by_key = {i.get("key", i["id"]): i for i in items}
    placements = copy_store.placements(conn)
    titles = catalogue.titles(completeness=completeness, files=items_by_key, placements=placements, conn=conn)
    copies = build_copies(placements, items_by_key)
    return {"items": items, "items_by_key": items_by_key}, titles, copies


def picks(conn, how):
    """{(title key, season, number): chosen item key} for the copy each episode-or-whole-title spot would play.
    `how` is "legacy" (the old rules, on the before database) or "current" (`copies.pick`, on the after one). An item
    key, so the before and after can be compared even though the two databases hold different copies."""
    _cat, _titles, copies = _catalogue(conn)
    chooser = legacy_pick if how == "legacy" else pick
    out = {}
    for title_key, by_episode in copies.items():
        for (season, number), cs in by_episode.items():
            chosen = chooser(cs)
            if chosen is not None:
                out[(title_key, season, number)] = chosen["item"]
    return out


def copy_counts(conn):
    """{(title key, season, number): number of copies} the live copies per spot, on a connection (for the gained/lost
    count, which includes a retired title's spots vanishing)."""
    _cat, _titles, copies = _catalogue(conn)
    return {(title_key, season, number): len(cs)
            for title_key, by_episode in copies.items() for (season, number), cs in by_episode.items()}


def _queues(conn):
    """{(profile id, channel number, programme): [item key]} the plan queues of every profile's channel, on a
    connection (D14). The pick decides which media item an episode resolves to, so the queue's item keys are what
    change; the layout (slot times) is seeded and independent."""
    from . import plan
    cat, titles, copies = _catalogue(conn)
    out = {}
    for pid in all_profile_ids():
        p = read_profile(pid)
        for ch in p["channels"]:
            built = plan.build_plan(cat, ch, titles=titles, copies=copies)
            for prog, eps in built["queues"].items():
                out[(pid, ch["number"], prog)] = [e.get("key", e["id"]) for e in eps]
    return out


def _diff_picks(before, after):
    """The spots whose picked item changes: [(spot, before item or None, after item or None)]."""
    changed = []
    for spot in sorted(set(before) | set(after), key=lambda s: (s[0], s[1] or -1, s[2] or -1)):
        b, a = before.get(spot), after.get(spot)
        if b != a:
            changed.append((spot, b, a))
    return changed


def _spot(spot):
    key, season, number = spot
    where = f"{season}x{number}" if number is not None else "whole title"
    return f"{key} {where}"


def write_report(before_conn, after_conn, out=None):
    """Write the before/after report (title-matching R7.3) comparing the two connections. Returns (path, changed
    title keys) for the re-feedable list."""
    out = out or REPORTS / "compare.md"
    out.parent.mkdir(parents=True, exist_ok=True)

    before_picks, after_picks = picks(before_conn, "legacy"), picks(after_conn, "current")
    changed_picks = _diff_picks(before_picks, after_picks)
    before_counts, after_counts = copy_counts(before_conn), copy_counts(after_conn)
    before_queues, after_queues = _queues(before_conn), _queues(after_conn)

    gained, lost = [], []
    for spot in sorted(set(before_counts) | set(after_counts), key=lambda s: (s[0], s[1] or -1, s[2] or -1)):
        b, a = before_counts.get(spot, 0), after_counts.get(spot, 0)
        if a > b:
            gained.append((spot, b, a))
        elif a < b:
            lost.append((spot, b, a))

    changed_titles = sorted({spot[0] for spot, _, _ in changed_picks})
    lines = ["# Before and after: the checks back-fill and the single pick", "",
             "What the confirmed corrections (migrations 4 and 5) and the unified pick (R4) change about what plays, "
             "compared on a copy of the database before and after. Nothing live was touched to make this.", ""]

    lines += ["## Titles whose picked copy changes", "",
              f"{len(changed_picks)} episode-or-title spots across {len(changed_titles)} titles now play a different "
              "copy (the before pick used the old rules; the after pick, R4's).", ""]
    for spot, b, a in changed_picks[:30]:
        lines.append(f"- {_spot(spot)}: {b or '(none)'} -> {a or '(none)'}")
    if len(changed_picks) > 30:
        lines.append(f"- … and {len(changed_picks) - 30} more")
    lines.append("")

    lines += ["## Episodes that gain or lose a copy", "",
              f"{len(gained)} spots gain a copy, {len(lost)} lose one (a retired title's spots vanish here too).", ""]
    for title_line, rows in (("Gained", gained), ("Lost", lost)):
        lines.append(f"### {title_line}")
        for spot, b, a in rows[:30]:
            lines.append(f"- {_spot(spot)}: {b} -> {a} copies")
        if len(rows) > 30:
            lines.append(f"- … and {len(rows) - 30} more")
        lines.append("")

    lines += ["## Every profile's channel queues", "",
              "Per profile and channel, the programmes whose queue of media items changes (D14: the queue is what the "
              "pick moves; the layout's slot times are seeded and independent).", ""]
    changed_q = [(k, before_queues.get(k), after_queues.get(k))
                 for k in sorted(set(before_queues) | set(after_queues))
                 if before_queues.get(k) != after_queues.get(k)]
    lines.append(f"{len(changed_q)} channel queues differ.")
    lines.append("")
    for (pid, number, prog), b, a in changed_q[:60]:
        lines.append(f"- {pid} ch{number} {prog}: {len(b or [])} -> {len(a or [])} items"
                     + ("" if (b and a and len(b) == len(a)) else " (count changed)"))
    if len(changed_q) > 60:
        lines.append(f"- … and {len(changed_q) - 60} more")
    lines.append("")

    out.write_text("\n".join(lines), encoding="utf-8")
    return out, changed_titles
