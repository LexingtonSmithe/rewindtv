"""The match report (reports/user_reports/matches.md): how well the catalogue matched TVmaze and TMDB,
and what to check by hand."""
from collections import Counter

from ..config import USER_REPORTS

REPORTS = USER_REPORTS   # reports/user_reports/: not in git
RULES = ("numbers", "date", "title", "order", "special", "none")
TOO_LATE, TOO_EARLY = 3, 10   # a matched version that began this many years after (or before) its uploads: check it


def span(show):
    """A show's first and last years as text: "1988–1999", or just "1988" when it ran one year."""
    years = show.get("years") or []
    return "" if not years else f"{years[0]}–{years[-1]}" if years[0] != years[-1] else str(years[0])


def upload_years(items):
    years = [t.get("year") for t in items if isinstance(t.get("year"), int)]
    return (min(years), max(years)) if years else None


def segment_lines(segments):
    """The Segments section: off-air tapes by year and channel, and those with no year."""
    roles = Counter(s.get("role") for s in segments)
    channels = sorted({s.get("first_shown_on") for s in segments}, key=str)
    by = Counter((s["year"], s.get("first_shown_on")) for s in segments)
    years = sorted({s["year"] for s in segments if s["year"]})
    lines = ["", "## Segments", "",
             f"{len(segments)} off-air tapes: {roles['programme']} shown whole, {roles['breaks']} cut into ad breaks, "
             f"{roles['junctions']} into BBC junctions. A wrong year or channel is fixed in `catalogue/corrections/titles.json` "
             "under the tape's title: `{\"<title>\": {\"year\": 1994, \"channel\": \"BBC Two\"}}`.", "",
             "| Year | " + " | ".join(channels) + " |", "|---:|" + "---:|" * len(channels)]
    lines += [f"| {y} | " + " | ".join(str(by.get((y, c), "")) for c in channels) + " |" for y in years]
    undated = sorted((s for s in segments if not s["year"]), key=lambda s: s["name"].lower())
    lines += ["", f"No year ({len(undated)}): a profile's year range can't place these.", ""]
    lines += [f"- {s['name']} ({s.get('first_shown_on')}, {s.get('role')})" for s in undated] or ["None."]
    return lines


def write_report(items, everything, matches, out=None):
    """Write the report from the catalogue as it stands: `items` {key: upload}, `everything` every title, `matches`
    {upload key: {title, season, number, how}}. Returns the names of the titles to check, and those not on TVmaze."""
    out = out or REPORTS / "matches.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    shows = [s for s in everything if s["kind"] == "show"]
    film_rows = sorted((s for s in everything if s["kind"] == "film"), key=lambda s: (s["name"].lower(), s["year"] or 0))
    by_show = {}
    for item, m in matches.items():
        by_show.setdefault(m["title"], []).append((item, m))

    rules = Counter(m["how"] for m in matches.values())
    on_tvmaze = [s for s in shows if s["tvmaze"]]
    on_tmdb = [s for s in shows if s["tmdb"]]
    copies = 0
    rows, check, check_names, mostly_none = [], [], [], []
    for s in sorted(shows, key=lambda s: s["name"].lower()):
        mine = by_show.get(s["key"], [])
        how = Counter(m["how"] for _, m in mine)
        episodes = {(m["season"], m["number"]) for _, m in mine if m["number"] is not None}
        copies += sum(1 for _, m in mine if m["number"] is not None) - len(episodes)
        regular = [e for e in s["episodes"] if e["season"]]
        specials = len(s["episodes"]) - len(regular)
        seasons = [x for x in s["seasons"] if x["number"]]
        uploads = upload_years([items[i] for i, _ in mine if i in items])
        links = " ".join(x for x in (f"[TVmaze]({s['link']})" if s.get("link") else "",
                                     f"[TMDB](https://www.themoviedb.org/tv/{s['tmdb']})" if s["tmdb"] else "") if x)
        years = span(s)
        rows.append(f"| {s['name']} | {s.get('tvmaze_name') or '–'} | {years} | {len(seasons)} | {len(regular)} | "
                    f"{len(episodes)} | {specials} | " + " | ".join(str(how.get(r, 0)) for r in RULES) + f" | {links} |")
        why = []
        start = s.get("year")
        if s["tvmaze"] and uploads and start:
            if start > uploads[0] + TOO_LATE:
                why.append(f"matched version began {start}, uploads from {uploads[0]}")
            elif start < uploads[0] - TOO_EARLY and s.get("years") and s["years"][-1] < uploads[0]:
                why.append(f"matched version ran {years}, uploads from {uploads[0]}")
        if s.get("matched") == "loose":
            why.append(f"matched a longer name: {s.get('tvmaze_name')}")
        if why:
            check.append(f"- **{s['name']}**: {'; '.join(why)} ({links or 'no links'})")
            check_names.append(s["name"])
        if s["tvmaze"] and len(mine) >= 3 and how.get("none", 0) * 3 > len(mine):
            mostly_none.append((how["none"], len(mine), s["name"]))

    unmatched = sorted((s for s in shows if not s["tvmaze"]), key=lambda s: -len(by_show.get(s["key"], [])))
    lines = ["# Matching to TVmaze and TMDB", "",
             f"{len(shows)} programmes: {len(on_tvmaze)} matched to TVmaze, {len(on_tmdb)} to TMDB, "
             f"{len(shows) - len(on_tvmaze)} not on TVmaze. {sum(rules.values())} uploads: "
             + ", ".join(f"{rules.get(r, 0)} by {r}" for r in RULES) + f". {copies} are copies of an episode "
             "another upload already is.", "",
             "Rules, in the order tried: **numbers** (S01E02, 1x02…), **date** (an air date), **title** (the episode's "
             "own title), **order** (counted through the run, or a production code like 101), **special** (a "
             "making-of, or a favourite's Smeg Ups: outside the run), **none**. Fix a wrong "
             "match in `catalogue/corrections/titles.json`, then `request LIST --source recheck` for its copies.", ""]
    lines += ["## To check", "", "Possibly the wrong version, or a longer name that may be another programme.", ""]
    lines += check or ["Nothing stands out."]
    lines += ["", "## Mostly unmatched uploads", "",
              "Matched to TVmaze, but most uploads say nothing that tells which episode they are (often off-air "
              "recordings), or TVmaze's listing has gaps (Coronation Street's 1990s). They keep today's order.", "",
              "| Programme | Uploads | Not matched to an episode |", "|---|---:|---:|"]
    lines += [f"| {n} | {total} | {none} |" for none, total, n in sorted(mostly_none, key=lambda x: (-x[0], x[2]))]
    lines += ["", "## Not on TVmaze", "",
              "Kept with seasons and years from their uploads. If one is on TVmaze under another name, put its id in "
              "`catalogue/corrections/titles.json`.", ""]
    lines += [f"- {s['name']} ({len(by_show.get(s['key'], []))} uploads"
              + (f", {span(s)}" if s.get("years") else "") + ")" for s in unmatched] or ["None."]
    matched_films = [f for f in film_rows if f["tmdb"]]
    uploads_per_film = Counter(m["title"] for m in matches.values() if m["how"] == "film")
    lines += ["", "## Films", "",
              f"{len(film_rows)} films: {len(matched_films)} matched to TMDB, {len(film_rows) - len(matched_films)} not. "
              f"{sum(n - 1 for n in uploads_per_film.values() if n > 1)} uploads are copies of a film another is.", "",
              "Not found on TMDB (by title, within a year), with their uploads. A wrong one is fixed in "
              "`catalogue/corrections/titles.json` under its title and year: `{\"Zulu (1964)\": {\"tmdb\": 14433}}`.", ""]
    lines += [f"- {f['name']} ({f['year'] or 'no year'}): {uploads_per_film.get(f['key'], 0)} uploads"
              for f in film_rows if not f["tmdb"]] or ["None."]
    lines += ["", "To check: found by the start of the title, or with the year more than one out (**far**).", ""]
    lines += [f"- {f['name']} ({f['year'] or 'no year'}): {f.get('matched')} "
              f"([TMDB](https://www.themoviedb.org/movie/{f['tmdb']}))"
              for f in film_rows if f.get("matched") in ("loose", "far")] or ["None."]
    lines += segment_lines([s for s in everything if s["kind"] == "segment"])
    lines += ["", "## Every programme", "",
              "| Programme | On TVmaze as | Years | Seasons | Episodes listed | Episodes with an upload | Specials | "
              + " | ".join(f"By {r}" for r in RULES) + " | Links |",
              "|---|---|---|---:|---:|---:|---:|" + "---:|" * len(RULES) + "---|"] + rows
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return check_names + [s["name"] for s in unmatched]
