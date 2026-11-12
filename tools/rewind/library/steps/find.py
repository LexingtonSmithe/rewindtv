"""Finding candidate uploads for a named title: polite searches of archive.org by its name and, for a title that
shares its name with siblings, by the shared name too (title-matching R2.2). The way in for a requested title; the
later kinds (recurring events, segments, adverts, discovery) supply their own and reuse the steps after it (screen,
classify, place)."""
import time
import urllib.parse

from ..programme_match import SEARCH_PAUSE, programme_hits
from ..sources.archive import fetch_json
from ..text import name_key, norm


def request_prog(name, show=None):
    """A search / classify seed for a requested name. `profile` marks it as asked for by name, so the search and the
    classifier use the looser rules for it (any decent copy, short cartoons and DVD rips included); it carries no
    channel: a requested title's home is decided by its tags. `show` is the name its copies go by, when they're
    searched for under another (a shared name: "Yu-Gi-Oh!" for Duel Monsters)."""
    return {"name": name, "show": show or name, "norm": f" {norm(name)} ", "profile": "request",
            "number": 0, "channel": None, "start": 1900, "end": 2005, "years": (1900, 2005), "kids": False}


def find(name, also=()):
    """The uploads that may be copies of the show `name`, searched for by it and by each of the names `also` (one
    polite search each; programme_search pauses between requests and retries a 429): {identifier: upload title}, in
    identifier order. A name already searched isn't searched twice. Off-air TV: archive.org's feature films are left
    out (a film is found by find_film)."""
    return _search(name, also, films=False)


def find_film(name, also=()):
    """The uploads that may be copies of the film `name`, as find does but in every collection, feature films
    included (film-collection-coverage R1): how far each is trusted is decided later, by films.trust_tier."""
    return _search(name, also, films=True)


TRAILER_QUERY = "mediatype:movies AND (title:trailer OR title:trailers OR title:teaser OR title:preview) AND year:{year}"
TRAILER_ROWS = 1000


def find_trailers(year, fetch=None, pause=None):
    """Uploads that may be film trailers, dated `year` on archive.org (rewind-video design 3): {identifier: upload
    title}, in identifier order. One polite search, a page at a time: a year at a time keeps it within what the search
    will page through. `fetch` and `pause` for tests."""
    fetch = fetch or fetch_json
    pause = SEARCH_PAUSE if pause is None else pause
    q = urllib.parse.quote(TRAILER_QUERY.format(year=int(year)))
    found, page = {}, 1
    while True:
        r = fetch(f"https://archive.org/advancedsearch.php?q={q}&fl[]=identifier&fl[]=title&rows={TRAILER_ROWS}"
                  f"&page={page}&output=json")["response"]
        time.sleep(pause)
        for d in r["docs"]:
            found.setdefault(d["identifier"], str(d.get("title", "")))
        if page * TRAILER_ROWS >= r["numFound"] or not r["docs"]:
            break
        page += 1
    return dict(sorted(found.items()))


def _search(name, also, films):
    hits, done = {}, set()
    for term in [name, *also]:
        if name_key(term) in done:
            continue
        done.add(name_key(term))
        for identifier, title in programme_hits([request_prog(term)], films=films).items():
            hits.setdefault(identifier, title)
    return dict(sorted(hits.items()))
