"""Making the title a request by link adds a copy to (link-request design 7 and 10): the network may be asked
(TVmaze, TMDB, Wikipedia, all cached), the store read, nothing written. The service writes what `build` returns.

- A listed show: resolve's hand-id route, as a name pinned to its TVmaze listing takes: the show, its
  seasons and episodes. The copy's spot is one of its listed episodes.
- A film: pinned on its TMDB id.
- A listed event (a stand-up special, a concert): the listing's details give the name, year and summary; the title
  is kind `event`, keyed `event:<slug of the name>-<year>`, with one season; its episode is the spot's who and date,
  by default the special itself.
- An unlisted event (a match, a fight): found by its title (`event_key`) or made; its labels are the request's.

A title already held is loaded, not rebuilt, and keeps its own provenance. Labels are worked out by the normal tag
rules in memory, the request's own values laid over the file's corrections; renown is scored as `tag_stored` does;
Wikipedia is best-effort (nothing found, nothing refused). `missing` is the schedulability check, for the service to
refuse on and the back office to show.
"""
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone

from ..store import copies, titles
from ..store import title_values as stored_values
from .link_requests import fold_channel
from .schedulable import missing as missing_for_schedule
from .sources.fetch import Unavailable
from .sources.tmdb import tmdb_movie, tmdb_tv
from .sources.tvmaze import tvmaze_show
from .sources.wikipedia import wikipedia
from .steps import renown, tag
from .steps.find_links import Divert
from .steps.resolve import RESOLVE_VERSION, match_one, to_title, unmatched_show
from .text import name_key, strip_html


@dataclass
class Built:
    title: dict                        # the Title titles.save takes: labels, renown and episodes included
    spot: tuple | None                 # (season, number) of a show's episode; None for a film or an event
    episode: dict | None               # an event's episode, {"title": who, "aired": date}: numbered once saved
    gathered: dict = field(repr=False)
    held: bool = False                 # the title was already in the catalogue
    missing: list = field(default_factory=list)   # what the schedule still lacks (schedulable.missing)


def slugged(text):
    return re.sub(r"[^a-z0-9]+", "-", name_key(text or "")).strip("-")


def event_key(name, year=None):
    """An event's key: `event:` and its slugged name, with the year for a listed one (`…-2002`) unless the name
    already ends with it."""
    slug = slugged(name)
    return f"event:{slug}" + (f"-{year}" if year and not slug.endswith(f"-{year}") else "")


def year_of(date):
    m = re.match(r"(\d{4})", date or "")
    return int(m.group(1)) if m else None


def stored_labels(labels):
    """The request's labels as they're stored and read back by tag: first shown on folded ("Sky Box Office" is Sky
    One), countries upper-case; `year` is the title's column, not a label."""
    out = {k: v for k, v in (labels or {}).items() if k != "year"}
    if out.get("first_shown_on"):
        out["first_shown_on"] = fold_channel(out["first_shown_on"]) or out["first_shown_on"]
    if out.get("countries"):
        out["countries"] = [c.upper() for c in out["countries"]]
    return out


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _provenance(title, name):
    title.update(origin="requested", requested_at=_now(), requested_as=name_key(name), requested_via="link")
    return title


# ---------- each kind ----------

def _with_episode(title, spot):
    """A show's episodes with the typed one added if it isn't there (an unlisted show's, back-office R7.7)."""
    episodes = list(title.get("episodes") or [])
    if not any((e["season_number"], e["episode_number"]) == spot for e in episodes):
        episodes.append({"season_number": spot[0], "episode_number": spot[1], "title": None, "aired": None,
                         "tvmaze_id": None, "special": spot[0] == 0, "special_listed": False})
    return episodes


def _unlisted_show(request):
    """A show added by hand (back-office R7.7, design 11.3): keyed `name:<name_key>` as resolve keys a show TVmaze
    doesn't list, its episode the series and number typed (added to it if it's already held)."""
    name = request.title.strip()
    year = (request.labels or {}).get("year")
    row, _, _ = unmatched_show(name, {year} if year else set())
    held = titles.title(row["key"])
    title = held or _provenance(to_title(row, [], name, RESOLVE_VERSION), name)
    spot = (request.spot.season, request.spot.episode)
    title["episodes"] = _with_episode(title, spot)
    return title, bool(held), spot, None


def _unlisted_film(request):
    """A film added by hand (back-office R7.7, design 11.3): keyed `film:<slug>-<year>`."""
    name = request.title.strip()
    year = (request.labels or {}).get("year")
    key = f"film:{slugged(name)}-{year}"
    held = titles.title(key)
    if held:
        return held, True, None, None
    row = {"key": key, "kind": "film", "name": name, "year": year, "tmdb": None, "matched": "none",
           "summary": None, "runtime": None, "language": "English"}
    return _provenance(to_title(row, [], name, RESOLVE_VERSION), name), False, None, None


def _show(request):
    if request.listing is None:
        return _unlisted_show(request)
    listing = request.listing
    key = f"tvmaze:{listing.id}"
    held = titles.title(key)
    if held:
        title = held
    else:
        name = request.title or (tvmaze_show(listing.id) or {}).get("name") or key
        row, _, episodes = match_one({"name": name, "years": set(), "british": False}, {"tvmaze": listing.id})
        if not row.get("tvmaze"):
            return Divert(f"TVmaze has no show {listing.id}")
        title = _provenance(to_title(row, episodes, name, RESOLVE_VERSION), name)
    if request.spot is None:   # (a preview, before the episode is chosen from the list it brings)
        return title, bool(held), None, None
    spot = (request.spot.season, request.spot.episode)
    if not any((e["season_number"], e["episode_number"]) == spot for e in title.get("episodes") or []):
        return Divert(f"{title['name']} has no episode {spot[0]}x{spot[1]} listed")
    return title, bool(held), spot, None


def _film(request):
    if request.listing is None:
        return _unlisted_film(request)
    tmdb = request.listing.id
    key = f"tmdb-film:{tmdb}"
    held = titles.title(key)
    if held:
        return held, True, None, None
    d = tmdb_movie(tmdb)
    if not d:
        return Divert(f"TMDB has no film {tmdb}")
    name = request.title or d.get("title") or key
    year = year_of(d.get("release_date"))
    row = {"key": key, "kind": "film", "name": name, "year": year, "tmdb": tmdb, "matched": "hand",
           "summary": d.get("overview"), "runtime": d.get("runtime"), "language": "English"}
    return _provenance(to_title(row, [], name, RESOLVE_VERSION), name), False, None, None


def _listed_event_details(listing):
    """(name, year, summary, the special's date) from an event's listing."""
    if listing.source == "tmdb-movie":
        d = tmdb_movie(listing.id) or {}
        return d.get("title"), year_of(d.get("release_date")), d.get("overview"), d.get("release_date"), bool(d)
    if listing.source == "tmdb-tv":
        d = tmdb_tv(listing.id) or {}
        first = d.get("first_air_date")
        return d.get("name"), year_of(first), d.get("overview"), first, bool(d)
    tv = tvmaze_show(listing.id) or {}
    return tv.get("name"), year_of(tv.get("premiered")), strip_html(tv.get("summary") or ""), tv.get("premiered"), bool(tv)


def _event(request):
    listing = request.listing
    if listing:
        name, year, summary, date, found = _listed_event_details(listing)
        if not found:
            return Divert(f"{listing.source} has no listing {listing.id}")
        name = request.title or name
        key = event_key(name, year)
        ids = {"tmdb_movie_id": listing.id if listing.source == "tmdb-movie" else None,
               "tmdb_tv_id": listing.id if listing.source == "tmdb-tv" else None,
               "tvmaze_id": listing.id if listing.source == "tvmaze" else None, "matched": "hand"}
        who = (request.spot.who if request.spot and request.spot.who else None) or name
        aired = (request.spot.date if request.spot and request.spot.date else None) or date
    else:
        name, summary = request.title.strip(), None
        year = (request.labels or {}).get("year") or year_of(request.spot.date)
        key = event_key(name)
        ids = {"tmdb_movie_id": None, "tmdb_tv_id": None, "tvmaze_id": None, "matched": None}
        who, aired = request.spot.who.strip(), request.spot.date
    held = titles.title(key)
    if held:
        title = held
    else:
        title = _provenance({"key": key, "kind": "event", "name": name, "year": year, "summary": summary,
                             "language": "English", "labels": None, "renown": None, "episodes": [],
                             "stamps": {"resolve": RESOLVE_VERSION, "tag": None, "renown": None}, **ids}, name)
    episode = {"title": who, "aired": aired}
    episodes = title.get("episodes") or []
    if not any((titles.event_fold(e.get("title")), e.get("aired")) == (titles.event_fold(who), aired)
               for e in episodes):   # a second request for the same match is the same episode (R2b.4)
        number = max((e.get("episode_number") or 0 for e in episodes), default=0) + 1
        episodes = [*episodes, {"season_number": 1, "episode_number": number, **episode}]
    title["episodes"] = episodes
    return title, bool(held), None, episode


# ---------- the whole title ----------

def _wikipedia(title, request):
    """The title's Wikipedia summary and link, best-effort: a listed title's own summary comes first; nothing found
    is nothing saved. An article named in the form is taken as the link."""
    if request.wikipedia:
        title.setdefault("wikipedia_link", request.wikipedia)
    try:
        found = wikipedia(title["name"], title.get("year") if title["kind"] == "film" else None,
                          "television" if title["kind"] == "show" else "")
    except Exception:   # (best-effort: Wikipedia not answering refuses nothing)
        found = None
    if found:
        title.setdefault("wikipedia_link", found.get("link"))
        if not title.get("summary"):
            title["summary"] = found.get("summary")


def build(request):
    """The title a checked request adds a copy to, as `Built`, or a Divert (a listing the service doesn't have, a
    spot the show doesn't list, TVmaze or TMDB not answering). Nothing is written."""
    try:
        made = {"show": _show, "film": _film, "event": _event}[request.kind](request)
        if isinstance(made, Divert):
            return made
        title, held, spot, episode = made
        if not held:
            if (request.labels or {}).get("year"):
                title["year"] = request.labels["year"]
            _wikipedia(title, request)
        gathered = tag.gather(title)
    except Unavailable as e:
        return Divert(f"a listing service isn't answering just now ({e}): try again later")
    found = copies.of_title(title["key"]) if held else []
    values, link_fields = owner_values(title, request, held)
    tag.tag_title(title, gathered, found, values, link_fields=link_fields)
    raw = title.pop("raw_renown")
    title["renown"] = renown.score(raw, titles.renown_sources(exclude_key=title["key"]))
    title["stamps"] = {**(title.get("stamps") or {}), "resolve": (title.get("stamps") or {}).get("resolve")
                       or RESOLVE_VERSION, "tag": tag.TAG_VERSION, "renown": tag.RENOWN_VERSION}
    return Built(title, spot, episode, gathered, held, missing_for_schedule(title, has_copy=True))


def owner_values(title, request, held):
    """The owner's values to tag the title with, in memory (the save writes them: title-values R4.1): a held title's
    stored values with this request's laid over them (its genres replacing any `genres+`/`genres-`), and which of them
    are `hand-link` (an unlisted title's or event's own values; an override on a listed one is `hand`)."""
    stored = stored_values.labels_of(title["key"]) if held else {}
    link = tag.link_fields_of(title["key"]) if held else set()
    mine = stored_labels(request.labels)
    if "genres" in mine:
        stored = {k: v for k, v in stored.items() if k not in ("genres+", "genres-")}
    link = (link | set(mine)) if request.listing is None else (link - set(mine))
    return {**stored, **mine}, link
