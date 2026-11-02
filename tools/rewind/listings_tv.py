"""TV listings: what TVmaze and TMDB say about each show (its seasons, episodes, air dates, ratings), cached for good.

TVmaze (api.tvmaze.com, no key) has seasons, episode numbers, titles, air dates, specials, genres, network and
country. TMDB (api.themoviedb.org, a free key in the TMDB_API_KEY environment variable) has age ratings, and films.
Each answer is trimmed to what's used and kept in the database's web cache, so a show is only ever asked about once
(`refresh` asks again). Requests go one at a time with a pause: TVmaze allows 20 in 10 seconds and TMDB about 40,
and we stay well under both.
"""
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.parse

from . import db
from .archive import fetch_json
from .config import ROOT, load_json
from .profiles import fold
from .text import norm

SHOWS = ROOT / "catalogue" / "shows.json"   # hand corrections to shows and films: in git
TVMAZE = "https://api.tvmaze.com"
TMDB = "https://api.themoviedb.org/3"
PAUSE = {"tvmaze": 0.6, "tmdb": 0.3}        # seconds between requests to each

_lock = threading.Lock()                    # one request at a time, whichever thread asks
_last = {}
_warned = set()


def name_key(name):
    """How names are compared: case, accents and punctuation folded ("Pokémon" = "pokemon"), and apostrophes dropped
    rather than made a space, as uploaders often leave them out ("The Queens Nose" is The Queen's Nose)."""
    return norm(re.sub(r"['’‘`]", "", fold(name or "")))


def hand_corrections():
    """catalogue/shows.json, keyed by name_key."""
    return {name_key(k): v for k, v in load_json(SHOWS, {}).items() if not k.startswith("_")}


def tmdb_key():
    """The TMDB key: the environment variable, or on Windows the user's saved one (set after this shell started)."""
    key = os.environ.get("TMDB_API_KEY")
    if not key and os.name == "nt":
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as k:
                key = winreg.QueryValueEx(k, "TMDB_API_KEY")[0]
        except OSError:
            key = None
    return key or None


class Unavailable(Exception):
    """A listing couldn't be had just now (no key, the service is down): try again another time."""


def _get(source, path, params=None, trim=lambda r: r, refresh=False):
    """An answer from TVmaze or TMDB, trimmed, from the cache if it's been asked before. A 404 is cached as None
    ("nothing there"); other failures aren't cached and raise Unavailable."""
    params = dict(params or {})
    cache_key = f"{source}:{path}?{urllib.parse.urlencode(sorted(params.items()))}"   # (never the key)
    if not refresh:
        cached = db.web_cache_get(cache_key)
        if cached is not db._MISSING:
            return cached
    if source == "tmdb":
        key = tmdb_key()
        if not key:
            if "tmdb" not in _warned:
                _warned.add("tmdb")
                print("  No TMDB_API_KEY: TMDB lookups skipped", file=sys.stderr)
            raise Unavailable("no TMDB key")
        params["api_key"] = key
    url = (TVMAZE if source == "tvmaze" else TMDB) + path + ("?" + urllib.parse.urlencode(params) if params else "")
    with _lock:
        wait = PAUSE[source] - (time.monotonic() - _last.get(source, 0))
        if wait > 0:
            time.sleep(wait)
        try:
            value = trim(fetch_json(url, 60))
        except urllib.error.HTTPError as e:
            if e.code != 404:
                raise Unavailable(f"{source} {path}: HTTP {e.code}") from None
            value = None
        except Exception as e:   # (the URL isn't in the message: it can hold the TMDB key)
            raise Unavailable(f"{source} {path}: {type(e).__name__}") from None
        finally:
            _last[source] = time.monotonic()
    db.web_cache_put(cache_key, value)
    return value


# ---------- TVmaze ----------

def _tvmaze_show(s):
    network = s.get("network") or s.get("webChannel") or {}
    return {"id": s["id"], "name": s.get("name") or "", "type": s.get("type"), "language": s.get("language"),
            "genres": s.get("genres") or [], "premiered": s.get("premiered"), "ended": s.get("ended"),
            "runtime": s.get("runtime") or s.get("averageRuntime"), "network": network.get("name"),
            "country": (network.get("country") or {}).get("code"), "web": bool(s.get("webChannel") and not s.get("network")),
            "externals": s.get("externals") or {}, "summary": s.get("summary"), "url": s.get("url")}


def tvmaze_search(name, refresh=False):
    """The shows TVmaze finds for a name (best first), each trimmed to what's used."""
    return _get("tvmaze", "/search/shows", {"q": name},
                lambda r: [_tvmaze_show(x["show"]) for x in r or []], refresh) or []


def tvmaze_show(show_id, refresh=False):
    """A TVmaze show with its seasons and every episode, specials included."""
    show = _get("tvmaze", f"/shows/{show_id}", {"embed": "seasons"},
                lambda s: {**_tvmaze_show(s), "seasons": [
                    {"number": x.get("number"), "premiered": x.get("premiereDate"), "episodes": x.get("episodeOrder")}
                    for x in (s.get("_embedded") or {}).get("seasons", [])]}, refresh)
    if show is None:
        return None
    episodes = _get("tvmaze", f"/shows/{show_id}/episodes", {"specials": 1},
                    lambda r: [{"id": e["id"], "season": e.get("season"), "number": e.get("number"),
                                "name": e.get("name"), "airdate": e.get("airdate") or None, "type": e.get("type"),
                                "runtime": e.get("runtime")} for e in r or []], refresh) or []
    return {**show, "episodes": episodes}


# ---------- TMDB ----------

def _tmdb_tv(r):
    return {"id": r["id"], "name": r.get("name") or "", "first_air_date": r.get("first_air_date") or None,
            "origin_country": r.get("origin_country") or [], "genre_ids": r.get("genre_ids") or []}


def tmdb_find(external_id, source):
    """A TMDB TV show by its IMDb ("imdb_id") or TheTVDB ("tvdb_id") id, or None."""
    found = _get("tmdb", f"/find/{external_id}", {"external_source": source},
                 lambda r: [_tmdb_tv(x) for x in (r or {}).get("tv_results", [])])
    return found[0] if found else None


def tmdb_search_tv(name, year=None):
    params = {"query": name, **({"first_air_date_year": year} if year else {})}
    return _get("tmdb", "/search/tv", params, lambda r: [_tmdb_tv(x) for x in (r or {}).get("results", [])]) or []


KEYWORDS = 30   # TMDB keywords kept per show or film (for genres, audience and seasonal: see tags)


def _trim_tv(r):
    return r and {
        "id": r["id"], "name": r.get("name"), "first_air_date": r.get("first_air_date") or None,
        "genres": [g["name"] for g in r.get("genres", [])], "origin_country": r.get("origin_country") or [],
        "networks": [n["name"] for n in r.get("networks", [])],
        "ratings": {x["iso_3166_1"]: x["rating"] for x in (r.get("content_ratings") or {}).get("results", [])
                    if x.get("rating")},
        "keywords": [k["name"] for k in (r.get("keywords") or {}).get("results", [])][:KEYWORDS],
        "vote_count": r.get("vote_count") or 0, "overview": r.get("overview") or None}


def tmdb_tv(show_id):
    """A TMDB show's genres, countries, networks, age ratings by country ({"GB": "12", "US": "TV-PG"}), keywords,
    vote count (renown) and overview."""
    return _get("tmdb", f"/tv/{show_id}", {"append_to_response": "content_ratings,keywords"}, _trim_tv)


def tmdb_search_movie(title, year=None):
    """Films TMDB finds for a title (released in `year`, if given), with their original titles too."""
    params = {"query": title, **({"primary_release_year": year} if year else {})}
    return _get("tmdb", "/search/movie", params, lambda r: [
        {"id": x["id"], "title": x.get("title") or "", "original_title": x.get("original_title") or "",
         "release_date": x.get("release_date") or None}
        for x in (r or {}).get("results", [])]) or []


def _certificates(r):
    out = {}
    for c in (r.get("release_dates") or {}).get("results", []):
        certs = [d.get("certification") for d in c.get("release_dates", []) if d.get("certification")]
        if certs:
            out[c["iso_3166_1"]] = certs[0]
    return out


def _trim_movie(r):
    return r and {
        "id": r["id"], "title": r.get("title"), "release_date": r.get("release_date") or None,
        "genres": [g["name"] for g in r.get("genres", [])],
        "origin_country": [c["iso_3166_1"] for c in r.get("production_countries", [])],
        "ratings": _certificates(r),
        "keywords": [k["name"] for k in (r.get("keywords") or {}).get("keywords", [])][:KEYWORDS],
        "vote_count": r.get("vote_count") or 0, "overview": r.get("overview") or None,
        "runtime": r.get("runtime") or None}


def tmdb_movie(movie_id):
    """A TMDB film's genres, countries, certificates by country ({"GB": "PG", "US": "PG"}), keywords, vote count
    (renown), overview and runtime."""
    return _get("tmdb", f"/movie/{movie_id}", {"append_to_response": "release_dates,keywords"}, _trim_movie)
