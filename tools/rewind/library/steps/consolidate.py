"""Copy consolidation (title-matching R3.5, R4): the new-request pipeline's one-copy-per-spot rule applied
retroactively to the imported backlog. The import brought one copy per legacy `matches` row with no dedup, so an
episode (and a film) can hold dozens of live copies; `plan_copies` keeps only one going forward. This is the evidence
half of a data-changing migration (migration 8), the migrations 5-7 precedent: the keeper is picked with the schedule
and site's own ordering (`library.copies.pick`), which the store can't import, so the apply/plan live here and
`services/migrate_schema` reaches them through a hook. The store owner (`store.copies.displace_extras`) does the
writing. Nothing here reaches the network: it is a correction from stored data alone.

A spot's keeper is its `pick` — so the schedule's and site's chosen item never changes — with one stricter test than
`pick` uses: a copy whose file is marked broken counts as unusable (as `store.copies._usable` / the `usable_copies`
view do), not merely dead. On the catalogue today that changes no keeper (no broken copy sits in a multi-copy spot),
and it future-proofs the correction. The extras are displaced (their `replaced_by` set to the keeper), never deleted,
so the correction is fully reversible by the ids it logs.
"""
from ...config import FUNCTION_REPORTS
from ...store import copies
from .. import copies as pick_copies

# Where the apply logs the copies it displaced, so the correction is reversible by id (undo: clear `replaced_by` for
# exactly these). One row per displaced copy: the spot it was on, the copy displaced, and the keeper it yielded to.
DISPLACED_LOG = FUNCTION_REPORTS / "consolidate_displaced.tsv"


def _usable(copy):
    """Usable for consolidation: playable (never-checked counts, as `pick` counts it) and its file not broken. The
    broken test is the only difference from `library.copies.usable` (title-matching R4.1 + the `usable_copies` view),
    and it changes no keeper on the catalogue today (no broken copy in a multi-copy spot)."""
    return pick_copies.usable(copy) and copy["broken"] is None


def _degraded(spot_copies):
    """The best of a spot with no usable copy (broken-only or dead-only): the same ranking `library.copies.pick`
    uses (copy confidence, then the crc32 coin flip), but over every copy, so the spot keeps the degraded copy the
    schedule already shows. `pick` itself no longer returns a broken copy (it honours `broken` now, like the
    `usable_copies` view), so this fallback is computed here, the one place that wants a degraded keeper."""
    if not spot_copies:
        return None
    by_coin = sorted(spot_copies, key=pick_copies.coin)
    return sorted(by_coin, key=lambda c: pick_copies.rank_copy(c["playable"], c.get("score")), reverse=True)[0]


def keeper(spot_copies):
    """The one copy of a spot to keep: `library.copies.pick` over the copies usable for consolidation (so the keeper
    is the schedule/site pick), falling back to the best over every copy when none is usable — a broken-only or
    dead-only spot keeps the same degraded copy the schedule already shows. Returns a copy dict, or None for an empty
    spot. The crc32 coin flip breaks a tie deterministically, so one keeper always results."""
    usable = [c for c in spot_copies if _usable(c)]
    return pick_copies.pick(usable) or _degraded(spot_copies)


def plan_rows(conn):
    """{keeper id: [displaced id]} the consolidation would produce, from stored data alone. For each spot with more
    than one live copy (episodes and films, `store.copies.multi_copy_spots`), its keeper and the other live copies it
    displaces. Reads, writes nothing."""
    out = {}
    for _spot, spot_copies in copies.multi_copy_spots(conn):
        kept = keeper(spot_copies)
        if kept is None:
            continue
        out[kept["id"]] = [c["id"] for c in spot_copies if c["id"] != kept["id"]]
    return out


def _spot_label(spot):
    kind, spot_id = spot
    return f"{kind} {spot_id}"


def apply_consolidate(conn):
    """Migration 8: collapse every episode and film spot with more than one live copy to its keeper, displacing the
    rest (title-matching R3.5). Writes through the owner (`store.copies.displace_extras`); logs every displaced copy
    (its spot and keeper) to `reports/function_reports/consolidate_displaced.tsv`, so the correction is reversible by
    id. Idempotent: a spot already at one copy displaces nothing. Returns how many copies were displaced."""
    log_lines = ["spot\tdisplaced_copy_id\tkeeper_copy_id"]
    displaced = 0
    for spot, spot_copies in copies.multi_copy_spots(conn):
        kept = keeper(spot_copies)
        if kept is None:
            continue
        extras = [c["id"] for c in spot_copies if c["id"] != kept["id"]]
        done = copies.displace_extras(conn, kept["id"], extras)
        displaced += len(done)
        for cid in done:
            log_lines.append(f"{_spot_label(spot)}\t{cid}\t{kept['id']}")
    DISPLACED_LOG.parent.mkdir(parents=True, exist_ok=True)
    DISPLACED_LOG.write_text("\n".join(log_lines) + "\n", encoding="utf-8")
    return displaced


def plan_consolidate(conn):
    """What migration 8 would do, without writing: how many episode and film spots collapse, how many copies are
    displaced, the keeper==pick guarantee, a sample, and the undo. Reads, writes nothing."""
    spots = copies.multi_copy_spots(conn)
    by_kind = {"episode": [0, 0], "film": [0, 0]}   # kind -> [spots collapsed, copies displaced]
    sample = []
    for spot, spot_copies in spots:
        kind = spot[0]
        kept = keeper(spot_copies)
        if kept is None:
            continue
        extras = len(spot_copies) - 1
        by_kind[kind][0] += 1
        by_kind[kind][1] += extras
        if len(sample) < 8:
            sample.append(f"  {_spot_label(spot)}: {len(spot_copies)} copies -> keep copy {kept['id']}, "
                          f"displace {extras}")
    ep_spots, ep_disp = by_kind["episode"]
    film_spots, film_disp = by_kind["film"]
    total = ep_disp + film_disp
    lines = [
        f"{ep_spots:,} episode spots and {film_spots:,} film titles hold more than one live copy; collapsing each to "
        f"its keeper displaces {total:,} copies ({ep_disp:,} on episodes, {film_disp:,} on films), leaving one live "
        "copy per spot.",
        "The keeper is each spot's schedule/site pick (`library.copies.pick`), so no pick changes; a broken file is "
        "treated as unusable, which changes no keeper today.",
        "Unplaced show copies (episode_id IS NULL on a show) and segments are left untouched for "
        "`request --source recheck` to place.",
        "Nothing is dropped: only the extras' `replaced_by` is set to the keeper. Reversible by clearing "
        f"`replaced_by` for exactly the ids logged to {DISPLACED_LOG.name} (which leaves copies displaced by the "
        "normal pipeline before this ran as they are).",
    ]
    if sample:
        lines.append("Sample (spot: live copies -> keeper, displaced):")
        lines.extend(sample)
    return "\n".join(lines)
