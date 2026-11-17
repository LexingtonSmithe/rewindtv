"""TMDB: age ratings, genres, keywords, vote counts, and films, cached for good (see fetch for how it is asked and
paced). Needs a free key in the TMDB_API_KEY environment variable."""
import sys

from .fetch import Unavailable, get


def _tmdb_tv(r):
    return {"id": r["id"], "name": r.get("name") or "", "first_air_date": r.get("first_air_date") or None,
            "origin_country": r.get("origin_country") or [], "genre_ids": r.get("genre_ids") or []}


def tmdb_find(external_id, source):
    """A TMDB TV show by its IMDb ("imdb_id") or TheTVDB ("tvdb_id") id, or None."""
    found = get("tmdb", f"/find/{external_id}", {"external_source": source},
                lambda r: [_tmdb_tv(x) for x in (r or {}).get("tv_results", [])])
    return found[0] if found else None


def tmdb_search_tv(name, year=None):
    params = {"query": name, **({"first_air_date_year": year} if year else {})}
    return get("tmdb", "/search/tv", params, lambda r: [_tmdb_tv(x) for x in (r or {}).get("results", [])]) or []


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
    return get("tmdb", f"/tv/{show_id}", {"append_to_response": "content_ratings,keywords"}, _trim_tv)


def tmdb_search_movie(title, year=None):
    """Films TMDB finds for a title (released in `year`, if given), with their original titles too."""
    params = {"query": title, **({"primary_release_year": year} if year else {})}
    return get("tmdb", "/search/movie", params, lambda r: [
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
    return get("tmdb", f"/movie/{movie_id}", {"append_to_response": "release_dates,keywords"}, _trim_movie)


CAST = 20   # the top-billed cast kept per film
CREW_JOBS = frozenset({"Director", "Producer", "Executive Producer", "Screenplay", "Writer", "Novel", "Story",
                       "Original Music Composer", "Director of Photography"})


def _trim_credits(r):
    return r and {"cast": [c["name"] for c in r.get("cast", []) if c.get("name")][:CAST],
                  "crew": sorted({c["name"] for c in r.get("crew", []) if c.get("job") in CREW_JOBS and c.get("name")})}


def tmdb_credits(movie_id):
    """A TMDB film's top-billed cast and its principal crew (director, producers, writers, composer), by name."""
    return get("tmdb", f"/movie/{movie_id}/credits", None, _trim_credits)


def _trim_tv_cast(r):
    people = sorted((c for c in (r or {}).get("cast", []) if c.get("name")), key=lambda c: c.get("order", 999))
    return r and {"cast": [{"name": c["name"], "episodes": c.get("total_episode_count")} for c in people][:CAST]}


def tmdb_tv_cast(show_id):
    """A TMDB show's cast across its whole run (aggregate credits), top-billed first: [{name, episodes}], cached for
    good. A revival's cast is in it too (teletext-games R14.5)."""
    return get("tmdb", f"/tv/{show_id}/aggregate_credits", None, _trim_tv_cast)


def details(title):
    """A matched show's or film's TMDB details (genres, keywords, vote count, ratings…), cached; None if not on
    TMDB. Raises Unavailable if TMDB can't be asked now."""
    if not title.get("tmdb"):
        return None
    return (tmdb_movie if title["kind"] == "film" else tmdb_tv)(title["tmdb"])


def tmdb_details(titles):
    """Fetch TMDB's details for every title on TMDB, for tag to read from the cache; returns how many couldn't be
    asked about now. Each is asked once, ever."""
    on_tmdb = [t for t in titles if t.get("tmdb") and t["kind"] in ("show", "film")]
    print(f"TMDB details for {len(on_tmdb)} shows and films…", file=sys.stderr)
    skipped = 0
    for i, t in enumerate(on_tmdb, 1):
        try:
            details(t)
        except Unavailable as e:
            skipped += 1
            if skipped == 1:
                print(f"  details: {e}; left for next time", file=sys.stderr)
        if i % 200 == 0:
            print(f"  {i} of {len(on_tmdb)}", file=sys.stderr)
    return skipped
