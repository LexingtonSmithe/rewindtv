"""The catalogue page's data (task 28): web/public/catalogue.json, one line per title for the list, and
web/public/titles/<slug>.json, everything about one title for its own page: labels, summary, links, and each
series' episodes with whether there's a copy to watch. Written by `tag`; not in git (like listings.json).

Every title is in it, wanted or found: the page shows what isn't there as well as what is. Which channel it's on and
when comes from the current profile's listings.json, joined by the names and ids given here.
"""
import json
import re

from ..config import ROOT
from ..store import wikipedia
from . import listed
from .copies import pick, usable
from .kinds import episodic
from .tags import ESTIMATE_NOTE, PARENT, shown_rating
from .text import name_key, strip_html

OUT = ROOT / "web" / "public"
TOP_TAGS = 2   # genres shown in the list; the title's page has them all


def slug(key):
    """A title's key as a file name: "tvmaze:368" -> "tvmaze-368"."""
    return re.sub(r"[^a-z0-9]+", "-", key.lower()).strip("-")


def genre_label(g):
    """"Sitcom" -> "Comedy › Sitcom"; a genre alone as it is."""
    return f"{PARENT[g]} › {g}" if g in PARENT else g


TYPES = ("show", "film", "event", "segment")   # what the catalogue page calls each kind of title


def page_type(t):
    """A title's type on the page: its kind (show, film, segment; event in phase 5). News bulletins are shows, and
    tapes cut into breaks or junctions are segments too: the page is the site's catalogue, not a channel's."""
    return t["kind"] if t["kind"] in TYPES else "show"


def playable(found):
    """Whether there's anything of it to watch: a copy not known to be broken, matched to an episode or not."""
    return any(usable(c) for cs in found.values() for c in cs)


GUESS_FULL_AT = 100   # an unmeasurable show with this many copies to watch is guessed to be complete


def completeness_pct(t, found):
    """How much of it there is to watch, as a whole percentage, and whether that's a guess: (percent, estimated).

    Measured: a show's regular episodes available over those listed, rounded (1 of Coronation Street's 1,042 is
    0%); a film, segment or event 100 or 0; nothing to watch 0. Guessed, when there's something to watch but nothing
    to measure it against (a show TVmaze doesn't list, or whose copies couldn't be put to episodes: Live & Kicking's
    "Live & Kicking: 00"): a point per copy to watch, 100 from GUESS_FULL_AT up (25 copies, 25%*)."""
    if not playable(found):
        return 0, False
    if t["kind"] != "show":
        return 100, False
    listed, have = t.get("episodes_listed"), t.get("episodes_available") or 0
    if listed and have:
        return round(100 * have / listed), False
    usable_copies = sum(1 for cs in found.values() for c in cs if usable(c))
    return min(100, round(100 * usable_copies / GUESS_FULL_AT)), True


def joins(t):
    """What listings.json calls this title: a show or news by its name, a film by any of its uploads' names, a tape
    or reel by its upload's id."""
    if t["kind"] == "segment":
        return {"names": [], "ids": [t["key"].split(":", 1)[1].split("/")[0]]}
    names = t.get("names") or [t["name"]]
    return {"names": sorted({name_key(n) for n in names}), "ids": []}


def index_entry(t, found):
    """One line of the catalogue. `playable`: there's something to watch (else it's greyed: not found yet, or
    only broken copies). `unplaced`: copies that couldn't be put to an episode."""
    pct, estimated = completeness_pct(t, found)
    return {"slug": slug(t["key"]), "name": t["name"], "type": page_type(t), "year": t.get("year"),
            "tags": [genre_label(g) for g in (t.get("genres") or [])[:TOP_TAGS]], "join": joins(t),
            "completeness": pct, "estimated": estimated, "playable": playable(found),
            "listed": bool(t.get("episodes_listed")), "copies": t.get("copies") or 0,
            "unplaced": len(found.get((None, None), [])) if episodic(t["kind"]) else 0}


def best_copy(cs):
    """The copy to link an episode's tick to: the one the schedule would play (`copies.pick`)."""
    best = pick(cs)
    return best["link"] if best else None


BY_YEAR_OVER = 100   # a series this long (a daily, a soap) is shown a year at a time


def by_year(t):
    """Whether a show's episodes read better a year at a time than a series at a time: a soap, or a show whose
    series run to hundreds of episodes (TVmaze lists some dailies as one long series)."""
    if "Soap" in (t.get("genres") or []):
        return True
    sizes = {}
    for e in t.get("episodes", []):
        if e["season"]:
            sizes[e["season"]] = sizes.get(e["season"], 0) + 1
    return bool(sizes) and max(sizes.values()) > BY_YEAR_OVER


def episode_groups(t, found):
    """A show's episodes in groups for its page, each shown as "Series 3 · 7/20" and opened for the episodes:
    by series, or by the year they aired for a soap; specials last. {"label", "available", "total", "episodes"}."""
    yearly = by_year(t)
    groups = {}
    for e in t.get("episodes", []):
        here = found.get((e["season"], e["number"]), [])
        row = {"season": e["season"], "number": e["number"], "title": e.get("title"), "aired": e.get("aired"),
               "seasonal": e.get("seasonal") or [], "available": bool(e.get("available")), "watch": best_copy(here)}
        if e.get("special") or not e["season"]:
            key, label = (2, 0), "Specials"
        elif yearly:
            year = (e.get("aired") or "")[:4]
            key, label = ((1, int(year)), year) if year.isdigit() else ((1, 9999), "Date unknown")
        else:
            key, label = (0, e["season"]), f"Series {e['season']}"
        groups.setdefault(key, {"label": label, "episodes": []})["episodes"].append(row)
    out = []
    for _, g in sorted(groups.items()):
        g["total"] = len(g["episodes"])
        g["available"] = sum(1 for x in g["episodes"] if x["available"])
        out.append(g)
    return out


def title_page(t, found, programme):
    """Everything about one title, for its page."""
    years = t.get("years") or ([t["year"]] if t.get("year") else [])
    summary, source, link = None, None, None
    if programme.get("summary"):
        summary, source, link = programme["summary"], "Wikipedia", programme.get("link")
    elif t.get("summary"):
        summary, source, link = strip_html(t["summary"]), "TVmaze", t.get("link")
    links = [x for x in [
        ("TVmaze", t.get("link")) if t.get("tvmaze") and t.get("link") else None,
        ("TMDB", f"https://www.themoviedb.org/{'movie' if t['kind'] == 'film' else 'tv'}/{t['tmdb']}")
        if t.get("tmdb") else None,
        ("Wikipedia", programme.get("link")) if programme.get("link") else None] if x]
    page = {
        "slug": slug(t["key"]), "name": t["name"], "type": page_type(t), "year": t.get("year"),
        "years": [years[0], years[-1]] if years else None,
        "genres": [genre_label(g) for g in t.get("genres") or []], "subjects": t.get("subjects") or [],
        "rating": shown_rating(t), "rating_estimated": t.get("rating_source") == "guess",
        "estimate_note": ESTIMATE_NOTE,
        "first_shown_on": t.get("first_shown_on"), "countries": t.get("countries") or [],
        "format": t.get("format"), "audience": t.get("audience"), "animated": bool(t.get("animated")),
        "language": t.get("language"),
        "summary": summary, "summary_source": source, "summary_link": link,
        "links": [{"name": n, "url": u} for n, u in links], "join": joins(t),
        "listed": t.get("episodes_listed"), "available": t.get("episodes_available"),
        **dict(zip(("completeness", "completeness_estimated"), completeness_pct(t, found))),
    }
    if episodic(t["kind"]):   # a show's or an event's episodes
        page["groups"] = episode_groups(t, found)
        page["unplaced"] = len(found.get((None, None), []))   # copies we couldn't put to an episode
    else:
        page["copies"] = [{"link": c["link"], "playable": c["playable"], "checked": c["checked"]}
                          for cs in found.values() for c in cs]
    return page


def totals(titles, found, durations):
    """The catalogue page's number cards: what there is to watch across the whole catalogue. Films and programmes
    with a copy that may play, the programmes' episodes with one, specials (an event's nights with one, and the
    off-air tapes shown whole) and the hours of all of it, one copy a spot (the one that would play, `pick`; a
    programme's copies that couldn't be put to an episode left out). Ad-break and continuity reels (a segment whose
    role is breaks or junctions) aren't counted at all, as the schedule's specials leave them out.
    `durations`: {item key: seconds}."""
    films = programmes = episodes = specials = 0
    seconds = 0.0
    for t in titles:
        by_spot = found.get(t["key"], {})
        kind = page_type(t)
        # (a segment with no role recorded is shown whole, like one tagged "programme": plan.pool)
        if kind == "segment" and (t.get("role") or "programme") != "programme":
            continue
        spots = {s: cs for s, cs in by_spot.items() if any(usable(c) for c in cs)}
        if episodic(t["kind"]):
            spots.pop((None, None), None)
        if not spots:
            continue
        if kind == "film":
            films += 1
        elif kind == "segment":
            specials += 1
        elif kind == "event":
            specials += len(spots)
        else:
            programmes += 1
            episodes += len(spots)
        for cs in spots.values():
            best = pick(cs)
            seconds += (durations.get(best["item"]) or 0) if best else 0
    return {"films": films, "programmes": programmes, "episodes": episodes, "specials": specials,
            "hours": round(seconds / 3600)}


def write(titles, found, out=None, stored=None, hand=None, durations=None):
    """Write the index and every title's page; titles no longer here lose theirs. Returns how many. What the
    programme lists say of each title comes from listed.entry_of, from its Wikipedia-list entries read all at once
    (`stored`, {key: entry}, read here if None) and the hand lists (`hand`, likewise). The index carries the
    catalogue's `totals`, its hours from `durations` ({item key: seconds}; none given, 0)."""
    out = out or OUT
    stored = wikipedia.entries() if stored is None else stored
    hand = listed.hand_entries() if hand is None else hand
    pages = out / "titles"
    pages.mkdir(parents=True, exist_ok=True)
    keep = set()
    index = []
    for t in titles:
        index.append(index_entry(t, found.get(t["key"], {})))
        page = title_page(t, found.get(t["key"], {}), listed.entry_of(t, stored.get(t["key"], {}), hand))
        path = pages / f"{page['slug']}.json"
        path.write_text(json.dumps(page, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        keep.add(path.name)
    for old in pages.glob("*.json"):
        if old.name not in keep:
            old.unlink()
    index.sort(key=lambda e: e["name"].lower())
    (out / "catalogue.json").write_text(json.dumps({"totals": totals(titles, found, durations or {}),
                                                    "titles": index}, ensure_ascii=False, separators=(",", ":")),
                                        encoding="utf-8")
    return len(index)
