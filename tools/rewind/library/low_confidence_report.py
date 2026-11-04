"""reports/user_reports/low-confidence.md (title-matching R6.6): per title, the copies whose confidence is weak or
disagrees, with their checks, and the episodes held only by such a copy. Built from `store.copies.review`; the titles
named in the list are the ones `request --source recheck` can fill (R3.5)."""
from ..config import USER_REPORTS as REPORTS
from ..store.copies import LEVELS, label

NOTE = ("A copy is shown as `agrees/basis of total`: the checks that agree, out of those that could be made, out of "
        "all recorded. A perfect score on almost nothing reads as weak. A placing by `order` counts half, so a score "
        "may read `1.5/2`.")


def where(row):
    """Where a copy sits: "1x4" for an episode, "special S0" or "whole title" for the rest."""
    if row["episode_number"] is not None:
        return f"{row['season_number']}x{row['episode_number']}"
    return "whole title" if row["season_number"] is None else f"series {row['season_number']}"


def episodes(spots):
    return ", ".join(f"{s}x{n}" for s, n in spots)


def keys(review):
    """The title keys to report: those with a weak or disagreeing copy, or an episode held only by one, most
    flagged copies first, then by key."""
    flagged = {}
    for row in review["rows"]:
        flagged[row["title_key"]] = flagged.get(row["title_key"], 0) + 1
    flagged.update({k: flagged.get(k, 0) for k in review["open"]})
    return sorted(flagged, key=lambda k: (-flagged[k], k))


def names(review, by_key):
    """The names of those titles, a list `request --source recheck` can take."""
    return [by_key[k] for k in keys(review)]


def write_report(review, by_key, out=None):
    """Write the report to `out` (default reports/user_reports/low-confidence.md). `review` is
    `store.copies.review()`, `by_key` {title key: name}."""
    out = out or REPORTS / "low-confidence.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    totals = {}
    for counts in review["spread"].values():
        for level, n in counts.items():
            totals[level] = totals.get(level, 0) + n
    flagged = keys(review)
    lines = ["# Low confidence", "",
             f"{len(flagged)} of {len(review['spread'])} titles with copies have a weak or disagreeing copy or an episode "
             f"held only by one. Copies: {totals.get('strong', 0):,} strong, {totals.get('weak', 0):,} weak, "
             f"{totals.get('disagreeing', 0):,} disagreeing, {totals.get('unscored', 0):,} unscored.", "",
             f"Settled is {_floor(LEVELS['settled'])} (provisional until the checks are back-filled). {NOTE}", ""]
    if totals.get("unscored"):
        lines += [f"{totals['unscored']:,} copies have no checks recorded yet (the import's); they count as neither "
                  "strong nor weak. Run `migrate-schema` to back-fill them.", ""]
    by_title = {}
    for row in review["rows"]:
        by_title.setdefault(row["title_key"], []).append(row)
    for key in flagged:
        counts = review["spread"][key]
        lines += [f"## {by_key.get(key, key)}", "",
                  f"{counts['strong']} strong, {counts['weak']} weak, {counts['disagreeing']} disagreeing, "
                  f"{counts['unscored']} unscored.", ""]
        if review["open"].get(key):
            lines += [f"Held only by a weak or disagreeing copy: {episodes(review['open'][key])}.", ""]
        for row in by_title.get(key, []):
            checks = "; ".join(f"{c['check']} {c['result']}" + (f" ({c['detail']})" if c["detail"] else "")
                               for c in row["checks"])
            lines.append(f"- {where(row)} {row['file_key'][0]}/{row['file_key'][1]}: {label(row['score'])} "
                         f"{row['level']}{'' if row['usable'] else ', not playable'}. {checks}")
        lines.append("")
    if not flagged:
        lines += ["None.", ""]
    out.write_text("\n".join(lines), encoding="utf-8")
    return out


def _floor(floor):
    return "no floor" if floor is None else f"{floor[0]:g}/{floor[1]}"
