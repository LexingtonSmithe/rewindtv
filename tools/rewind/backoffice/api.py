"""The back office's JSON API (back-office design 3): one function per endpoint, JSON in, JSON out, library and
service calls only. `ROUTES` maps (method, path) to a function: a GET's takes the query ({name: value}), a POST's the
body (a dict); each returns (status, JSON-able answer). Reads take no lock.

A request the page got wrong is a 422 with `{"problems": [{"field", "message"}]}`, so the page shows each beside its
field; a reason not tied to one field (no such item) is a problem on the field it came from.
"""
from ..library import link_titles
from ..library.link_requests import KINDS, parse_link
from ..library.sources.archive import download_url
from ..library.sources.fetch import Unavailable
from ..library.sources.tmdb import tmdb_search_movie
from ..library.sources.tvmaze import tvmaze_search
from ..library.steps import resolve
from ..library.steps.find_links import Divert, item, linked_file
from ..services import backup, link_request
from ..store import copies, lookups, owner_requests, titles

CHOICES = ("first_shown_on_channels", "countries", "ratings", "audiences", "formats", "seasonal_kinds")
LISTING_PAGE = {"tvmaze": "https://www.tvmaze.com/shows/{}", "tmdb-movie": "https://www.themoviedb.org/movie/{}",
                "tmdb-tv": "https://www.themoviedb.org/tv/{}"}


def problem(field, message, status=422):
    return status, {"problems": [{"field": field, "message": message}]}


def _year(text):
    text = (text or "").strip()
    return int(text) if text.isdigit() else None


# ---------- GET /api/lookups ----------

def get_lookups(query):
    """Every choice list (R2.1), from the database's lookup tables: the kinds a link can be asked for as, genres
    nested as the genre table nests them (a genre, then its sub-genres), and the rest by name."""
    genres = []
    for g in lookups.genre_table():
        if g["parent"] is None:
            genres.append({"name": g["name"], "subs": []})
        else:
            next(x for x in genres if x["name"] == g["parent"])["subs"].append(g["name"])
    kinds = [k for k in lookups.names("title_kinds") if k in KINDS]
    return 200, {"kinds": kinds, "genres": genres, **{name: lookups.names(name) for name in CHOICES}}


# ---------- GET /api/item ----------

def get_item(query):
    """The item a link names and its playable videos (R3.1): title, description, date, each video's file, original,
    length and download link, and `selected`, the file a download link (or a one-video item) settles."""
    try:
        identifier, named = parse_link(query.get("link"))
    except ValueError as e:
        return problem("link", str(e))
    it = item(identifier)
    if isinstance(it, Divert):
        return problem("link", it.reason)
    videos = [{"file": v["file"]["name"], "original": v["original"]["name"], "length": v["length"],
               "link": download_url(identifier, v["file"]["name"])} for v in it.videos]
    chosen = linked_file(it, named)
    if named and isinstance(chosen, Divert):
        return problem("file", chosen.reason)
    return 200, {"identifier": identifier, "title": it.title, "description": it.description,
                 "date": it.metadata.get("date"), "videos": videos,
                 "selected": None if isinstance(chosen, Divert) else chosen["file"],
                 "why_not_selected": chosen.reason if isinstance(chosen, Divert) else None}


# ---------- GET /api/file-checks ----------

def get_file_checks(query):
    """Plays? English? (R3.2) on the chosen file, nothing saved."""
    identifier, file_name = (query.get("identifier") or "").strip(), (query.get("file") or "").strip()
    if not identifier or not file_name:
        return problem("file", "choose a file")
    it = item(identifier)
    if isinstance(it, Divert):
        return problem("link", it.reason)
    if not any(file_name in (v["file"]["name"], v["original"]["name"]) for v in it.videos):
        return problem("file", f"no playable file {file_name} in {identifier}")
    found = link_request.file_checks(it, file_name)
    return 200, {"plays": found["plays"], "language": found["language"], "mismatch": found["mismatch"],
                 "ok": found["why"] is None, "why": found["why"]}


# ---------- GET /api/listings ----------

def _held(key):
    t = titles.title(key)
    return (key, len(copies.of_title(key))) if t else (None, 0)


def _shows(name, window):
    out = []
    for c in resolve.show_candidates(name, window, tvmaze_search):
        key, n = _held(f"tvmaze:{c['id']}")
        out.append({"source": "tvmaze", "id": c["id"], "name": c["name"], "years": [c["year"], c.get("end")],
                    "country": c.get("country"), "exact": c["exact"], "url": LISTING_PAGE["tvmaze"].format(c["id"]),
                    "held": key, "copies": n})
    return out


def _films(name, window, kind):
    out = []
    for c in resolve.film_candidates(name, window, lambda q: tmdb_search_movie(q, None)):
        key = f"tmdb-film:{c['id']}" if kind == "film" else link_titles.event_key(c["name"], c["year"])
        held, n = _held(key)
        out.append({"source": "tmdb-movie", "id": c["id"], "name": c["name"], "years": [c["year"], c["year"]],
                    "country": None, "exact": c["exact"], "url": LISTING_PAGE["tmdb-movie"].format(c["id"]),
                    "held": held, "copies": n})
    return out


def get_listings(query):
    """The candidates for a name (R3.4), with `held` (the catalogue's title key, if it has it) and its copy count. A
    show from TVmaze; a film from TMDB; an event from both (a stand-up special TMDB lists as a film, a series of
    nights TVmaze lists as a show)."""
    kind, name = query.get("kind"), (query.get("name") or "").strip()
    if kind not in KINDS:
        return problem("kind", "choose TV show, film or event")
    if len(name) < 2:
        return 200, {"candidates": []}
    year = _year(query.get("year"))
    window = (year, year) if year else None
    try:
        found = (_shows(name, window) if kind in ("show", "event") else []) + \
                (_films(name, window, kind) if kind in ("film", "event") else [])
    except Unavailable as e:
        return problem("listing", f"a listing service isn't answering just now ({e})", 503)
    return 200, {"candidates": sorted(found, key=lambda c: (not c["exact"], c["years"][0] or 9999))}


# ---------- GET /api/events ----------

def get_events(query):
    """The held event titles whose name holds `q` (R3.6), for choosing an existing tournament."""
    return 200, {"events": titles.event_titles(query.get("q") or "")}


# ---------- GET /api/backup ----------

def get_backup(query):
    """When the last backup was made, and how many back-office saves have been made since (R4.3)."""
    when = backup.latest()
    return 200, {"latest": when, "saves_since": len(owner_requests.since(when or "")),
                 "folder_set": backup.folder() is not None}


ROUTES = {
    ("GET", "/api/lookups"): get_lookups,
    ("GET", "/api/item"): get_item,
    ("GET", "/api/file-checks"): get_file_checks,
    ("GET", "/api/listings"): get_listings,
    ("GET", "/api/events"): get_events,
    ("GET", "/api/backup"): get_backup,
}
