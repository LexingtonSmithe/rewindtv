"""reports/user_reports/tags.md: what `tag` worked out for every show, film and off-air tape, for the owner to check and correct
in catalogue/corrections/titles.json (task 21)."""
from collections import Counter

from ..config import USER_REPORTS as REPORTS
from .tags import ESTIMATE_MARK, ESTIMATE_NOTE, GENRES, PARENT, TAKES_SUBJECT, expand, shown_rating

KINDS = ("show", "film", "segment")


def _cell(v):
    if v is None or v == []:
        return ""
    if isinstance(v, list):
        return ", ".join(str(x) for x in v)
    return str(v).replace("|", "/")


def _marked(t, key, value):
    """A value, with ✋ when it was set by hand."""
    return f"{_cell(value)} ✋" if key in (t.get("hand") or []) and value not in (None, []) else _cell(value)


def genre_table(titles):
    """Every genre and sub-genre with how many shows, films and tapes have it, parents counted with their
    sub-genres; "alone" is those with the genre but none of its sub-genres (Grandstand)."""
    lines = ["| Genre | Shows | Films | Tapes |", "|---|---:|---:|---:|"]
    has = {k: [expand(t.get("genres")) for t in titles if t["kind"] == k] for k in KINDS}
    stored = {k: [set(t.get("genres") or []) for t in titles if t["kind"] == k] for k in KINDS}
    for genre, (_, subs) in GENRES.items():
        lines.append(f"| **{genre}** | " + " | ".join(str(sum(genre in g for g in has[k])) for k in KINDS) + " |")
        if subs:
            lines.append("| › alone | " + " | ".join(str(sum(genre in g for g in stored[k])) for k in KINDS) + " |")
        for sub in subs:
            lines.append(f"| › {sub} | " + " | ".join(str(sum(sub in g for g in has[k])) for k in KINDS) + " |")
    return lines


def counts(label, values):
    c = Counter(values)
    return f"- **{label}:** " + ", ".join(f"{k if k not in (None, '') else 'none'} {n}" for k, n in c.most_common())


def check_groups(titles):
    """What the rules are least sure of: [(heading, titles)]."""
    shows = [t for t in titles if t["kind"] == "show"]
    films = [t for t in titles if t["kind"] == "film"]
    young = lambda t: {"Children's"} & expand(t.get("genres")) or t.get("audience") in ("pre-school", "children")  # noqa: E731
    checks = [
        ("Guessed 15 or 18", [t for t in titles if t.get("rating_source") == "guess" and t.get("rating") in ("15", "18")
                              and t["kind"] != "segment"]),
        ("Re-rated as today", [t for t in titles if t.get("rerated")]),
        ("Children's or pre-school rated above PG", [t for t in titles if young(t) and t.get("rating") in ("12", "15", "18")]),
        ("No genre", [t for t in shows + films if not t.get("genres")]),
        ("Genres from the summary alone, no listing behind them", [t for t in shows if t.get("genres_source") == "summary"]),
        ("Quizzes and panel shows with no subject (none set by hand)",
         [t for t in shows if TAKES_SUBJECT & set(t.get("genres") or []) and not t.get("subjects")
          and "subjects" not in (t.get("hand") or [])]),
        ("First shown on a network the table doesn't know (Other)", [t for t in shows if t.get("first_shown_on") == "Other"]),
        ("Films whose TMDB year is far from the upload's", [t for t in films if t.get("matched") == "far"]),
    ]
    return checks


def names_to_check(titles):
    """The names of the titles in any group to check, once each, as a list `tag LIST` can take."""
    return sorted({t["name"] for _, found in check_groups(titles) for t in found}, key=str.lower)


def clash_lines(titles, clashes):
    """The titles.json entries the owner's own requests contradict (link-request design 8): the request wins, so the
    file's value does nothing and can come out. `clashes` is tag.request_clashes' {key: [(field, file, request)]}."""
    by_key = {t["key"]: t for t in titles}
    found = sorted(((by_key[k], c) for k, c in (clashes or {}).items() if k in by_key),
                   key=lambda tc: tc[0]["name"].lower())
    lines = [f"### titles.json values your requests override ({len(found)})", "",
             "A value you gave when asking for the title (in the back office) wins over `catalogue/corrections/"
             "titles.json`; the file's value below does nothing, and can be taken out.", ""]
    for t, cs in found:
        lines += [f"- {t['name']}" + (f" ({t['year']})" if t.get("year") else "") + ": "
                  + "; ".join(f"{field} {file!r} in titles.json, {req!r} asked for" for field, file, req in cs)]
    return lines + (["None."] if not found else []) + [""]


def to_check(titles, clashes=None):
    """The lists to go through: what the rules are least sure of, and the file values a request overrides."""
    lines = ["## To check", "",
             "Correct any of these in `catalogue/corrections/titles.json` under the title's name (a film's as "
             "\"Title (Year)\"), then `python -I tools/catalogue.py tag LIST` (the list beside this report).", ""]
    for heading, found in check_groups(titles):
        lines += [f"### {heading} ({len(found)})", ""]
        lines += [f"- {t['name']}" + (f" ({t['year']})" if t.get("year") else "")
                  + f": {_cell(t.get('genres')) or 'no genre'}; {shown_rating(t)}"
                  + (f"; network {t.get('network')}" if heading.startswith("First shown") else "")
                  for t in sorted(found, key=lambda t: t["name"].lower())] or ["None."]
        lines.append("")
    return lines + clash_lines(titles, clashes)


def every_title(titles, kind, heading):
    rows = sorted((t for t in titles if t["kind"] == kind), key=lambda t: (t["name"].lower(), t.get("year") or 0))
    lines = [f"## Every {heading}", "",
             "| Name | Year | Genres | Subjects | Rating | First shown on | Countries | Format | Audience | Animated "
             "| Complete | TMDB votes | Wikipedia views |",
             "|---|---:|---|---|---|---|---|---|---|---|---:|---:|---:|"]
    for t in rows:
        genres = ", ".join(f"{PARENT[g]} › {g}" if g in PARENT else g for g in t.get("genres") or [])
        if "genres" in (t.get("hand") or []) and genres:
            genres += " ✋"
        renown = t.get("renown") or {}
        complete = t.get("completeness")
        lines.append(" | ".join([
            f"| {_cell(t['name'])}", _cell(t.get("year")), genres, _marked(t, "subjects", t.get("subjects")),
            _marked(t, "rating", shown_rating(t)) + (" ↕" if t.get("rerated") else ""),
            _marked(t, "first_shown_on", t.get("first_shown_on")), _marked(t, "countries", t.get("countries")),
            _marked(t, "format", t.get("format")), _marked(t, "audience", t.get("audience")),
            "yes" if t.get("animated") else "", f"{complete:.0%}" if complete is not None else "",
            _cell(renown.get("tmdb_votes")), _cell(renown.get("wikipedia_views"))]) + " |")
    return lines + [""]


def write_report(titles, out=None, clashes=None):
    out = out or REPORTS / "tags.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    shows = [t for t in titles if t["kind"] == "show"]
    films = [t for t in titles if t["kind"] == "film"]
    episodes = [e for t in shows for e in t.get("episodes", [])]
    lines = ["# Tags", "",
             f"{len(shows)} shows, {len(films)} films, {sum(t['kind'] == 'event' for t in titles)} events and "
             f"{sum(t['kind'] == 'segment' for t in titles)} off-air tapes, "
             "as `tag` worked them out. ✋ marks a value set by hand in `catalogue/corrections/titles.json`; ↕ a rating "
             "changed to how it would be rated today (horror before 2000 an 18 then, a 15 now; nudity outside horror, 18).", "",
             f"{ESTIMATE_MARK} {ESTIMATE_NOTE} (A rating worked out here rather than given by TMDB or by hand.)", "",
             "## Genres", "", *genre_table(titles), "",
             "## Counts", "",
             counts("Subjects (quizzes and panel shows)", [s for t in shows for s in t.get("subjects") or []]),
             counts("Show ratings", [t.get("rating") for t in shows]),
             counts("Show ratings from", [t.get("rating_source") for t in shows]),
             counts("Film ratings", [t.get("rating") for t in films]),
             counts("Film ratings from", [t.get("rating_source") for t in films]),
             counts("Genres from", [t.get("genres_source") for t in titles]),
             counts("First shown on", [t.get("first_shown_on") for t in shows]),
             counts("Countries (first)", [(t.get("countries") or [None])[0] for t in shows + films]),
             counts("Format", [t.get("format") for t in shows]),
             counts("Audience", [t.get("audience") for t in shows + films]),
             counts("Animated", ["yes" if t.get("animated") else "no" for t in shows + films]),
             counts("Seasonal episodes", [s for e in episodes for s in e.get("seasonal") or []]),
             counts("Seasonal films", [s for t in films for s in t.get("seasonal") or []]),
             f"- **Episodes rated 18 by viewers' reports:** {sum(1 for e in episodes if e.get('rating') == '18')}",
             counts("Re-rated as today (↕)", [t["rerated"] for t in titles if t.get("rerated")]), "",
             *to_check(titles, clashes),
             *every_title(titles, "show", "show"), *every_title(titles, "film", "film"),
             *every_title(titles, "event", "event"),
             f"{ESTIMATE_MARK} {ESTIMATE_NOTE}"]
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out
