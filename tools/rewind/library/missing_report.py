"""reports/user_reports/missing.md (task 27): what's wanted and isn't there yet. Titles with nothing found at all, the episodes
missing from the shows that have some, and episodes whose only copies don't play."""
from ..config import USER_REPORTS as REPORTS


def ranges(numbers):
    """[2, 3, 4, 6] -> "2–4, 6"."""
    out, run = [], []
    for n in sorted(numbers):
        if run and n == run[-1] + 1:
            run.append(n)
        else:
            if run:
                out.append(f"{run[0]}–{run[-1]}" if len(run) > 1 else str(run[0]))
            run = [n]
    if run:
        out.append(f"{run[0]}–{run[-1]}" if len(run) > 1 else str(run[0]))
    return ", ".join(out)


def missing_by_season(title, broken=False):
    """{season: [episode numbers]} of a show's regular episodes with no available copy (or, with `broken`, those
    whose copies all fail to play)."""
    out = {}
    for e in title.get("episodes", []):
        if not e["season"] or e.get("special") or e.get("available"):
            continue
        if broken != bool(e.get("copies")):
            continue
        out.setdefault(e["season"], []).append(e["number"])
    return out


def renown_key(t):
    """Most wanted first: Wikipedia's pageviews, then TMDB's votes."""
    r = t.get("renown") or {}
    return (-(r.get("wikipedia_views") or 0), -(r.get("tmdb_votes") or 0), t["name"].lower())


def names(titles):
    """The shows with nothing found, then those with episodes missing, best known first: a list `request --source
    recheck` can take."""
    shows = [t for t in titles if t["kind"] == "show"]
    none_found = sorted((t for t in shows if not t.get("copies")), key=renown_key)
    partial = sorted((t for t in shows if t.get("copies") and missing_by_season(t)), key=renown_key)
    return [t["name"] for t in none_found + partial]


def write_report(titles, out=None):
    out = out or REPORTS / "missing.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    shows = [t for t in titles if t["kind"] == "show"]
    none_found = sorted((t for t in shows if not t.get("copies")), key=renown_key)
    partial = sorted((t for t in shows if t.get("copies") and missing_by_season(t)), key=renown_key)
    broken = sorted((t for t in shows if missing_by_season(t, broken=True)), key=renown_key)
    listed = sum(t.get("episodes_listed") or 0 for t in shows)
    there = sum(t.get("episodes_available") or 0 for t in shows if t.get("episodes_listed"))
    lines = ["# Missing", "",
             f"{len(shows)} shows wanted or found: {len(shows) - len(none_found)} with something to play, "
             f"{len(none_found)} with nothing found yet. Of the {listed:,} regular episodes listed for shows on TVmaze, "
             f"{there:,} have a copy ({there / listed:.0%}).", "" if listed else "",
             f"## Wanted, not found ({len(none_found)})", "",
             "On the wanted list, nothing found on archive.org yet. Best known first (Wikipedia's pageviews, then "
             "TMDB's votes).", "",
             "| Show | Years | First shown on | Episodes listed |", "|---|---|---|---:|"]
    for t in none_found:
        years = t.get("years") or ([t["year"]] if t.get("year") else [])
        span = f"{years[0]}–{years[-1]}" if len(years) > 1 and years[0] != years[-1] else (str(years[0]) if years else "")
        lines.append(f"| {t['name']} | {span} | {t.get('first_shown_on') or ''} | "
                     f"{t.get('episodes_listed') if t.get('episodes_listed') is not None else 'not on TVmaze'} |")
    lines += ["", f"## Missing episodes ({len(partial)} shows)", "",
              "Regular episodes with no copy that plays, by series. Best known first.", ""]
    for t in partial:
        gaps = missing_by_season(t)
        lines.append(f"- **{t['name']}** ({t.get('episodes_available')} of {t.get('episodes_listed')}): "
                     + "; ".join(f"Series {s}: {ranges(ns)}" for s, ns in sorted(gaps.items())))
    lines += ["", f"## Only broken copies ({len(broken)} shows)", "",
              "Episodes found, but every copy failed to play when last checked.", ""]
    for t in broken:
        lines.append(f"- **{t['name']}**: " + "; ".join(f"Series {s}: {ranges(ns)}"
                                                        for s, ns in sorted(missing_by_season(t, broken=True).items())))
    if not broken:
        lines.append("None.")
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out
