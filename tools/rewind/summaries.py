"""Programme summaries from TVmaze and Wikipedia, cached in the database."""
import re
import time
import urllib.error
import urllib.parse

from . import db
from .archive import fetch_json
from .listings import FILLER
from .text import find_date, norm, programme_name, short, strip_html


def cache_key(key):
    """The key as it was when each answer was a file of this name, so the answers carried over."""
    return re.sub(r"[^\w.-]+", "_", key)[:150]


def cached(key, fn):
    key = cache_key(key)
    value = db.web_cache_get(key)
    if value is not db._MISSING:
        return value
    time.sleep(0.5)  # be polite to free APIs
    try:
        value = fn()
    except urllib.error.HTTPError as e:
        if e.code != 404:
            return None  # rate limited or down: don't remember it as "nothing found"
        value = None     # TVmaze's answer for "no such show"
    except Exception:
        return None
    db.web_cache_put(key, value)
    return value


def tvmaze(name, date):
    show = cached(f"tvmaze_{name}", lambda: fetch_json("https://api.tvmaze.com/singlesearch/shows?q=" + urllib.parse.quote(name)))
    if not show or norm(show.get("name", "")) != norm(name):
        return None
    premiered = (show.get("premiered") or "9999")[:4]
    if date and premiered > date[:4]:
        return None  # a later show with the same name
    if date:
        eps = cached(f"tvmaze_ep_{show['id']}_{date}",
                     lambda: fetch_json(f"https://api.tvmaze.com/shows/{show['id']}/episodesbydate?date={date}"))
        if isinstance(eps, list) and eps and strip_html(eps[0].get("summary")):
            ep = eps[0]
            label = f"S{ep.get('season')}E{ep.get('number')}: {ep.get('name')}" if ep.get("number") else ep.get("name")
            return {"summary": short(strip_html(ep["summary"])), "episode": label, "link": ep.get("url"), "source": "TVmaze"}
    if strip_html(show.get("summary")):
        return {"summary": short(strip_html(show["summary"])), "link": show.get("url"), "source": "TVmaze"}
    return None


def wikipedia(name, year=None, hint="television"):
    q = f"{name} {year} film" if year else f"{name} {hint}".strip()
    res = cached(f"wiki_search_{q}", lambda: fetch_json(
        "https://en.wikipedia.org/w/api.php?action=query&list=search&format=json&srlimit=3&srsearch=" + urllib.parse.quote(q)))
    hits = (res or {}).get("query", {}).get("search", [])
    for h in hits:
        page = h["title"]
        base = norm(re.sub(r"\s*\(.*\)$", "", page))
        if base != norm(name):
            continue
        if year and str(year) not in page and str(year) not in h.get("snippet", ""):
            continue
        s = cached(f"wiki_summary_{page}", lambda: fetch_json(   # cached() calls it straight away
            "https://en.wikipedia.org/api/rest_v1/page/summary/" + urllib.parse.quote(page.replace(" ", "_"))))  # noqa: B023
        if s and s.get("extract") and s.get("type") != "disambiguation":
            return {"summary": short(s["extract"]), "link": s.get("content_urls", {}).get("desktop", {}).get("page"),
                    "source": "Wikipedia"}
    return None


def summarise(chapter, length, tape_title):
    name = programme_name(chapter["title"])
    if length < 120:
        return  # individual adverts and stings
    if not name or len(name) < 3 or FILLER.search(name) or re.search(r"\bnews\b|^start of tape$", name, re.I):
        return
    film_year = re.search(r"\((19\d\d|20\d\d)\)", chapter["title"])
    if film_year:
        name = re.sub(r"\s*\((19\d\d|20\d\d)\)", "", name).strip()
        info = wikipedia(name, film_year.group(1))
    else:
        date = find_date(chapter["title"]) or find_date(tape_title)
        info = tvmaze(name, date) or wikipedia(name)
        if not info and length >= 60 * 60:  # only something feature-length can be a film
            info = wikipedia(name, hint="film")
        if info and info["source"] == "Wikipedia" and length < 60 * 60 and re.search(r"\bfilm\b", info["summary"][:120]):
            info = None
    if info:
        chapter.update(info)


def add_summaries(t):
    ch = t["chapters"]
    for i, c in enumerate(ch):
        end = ch[i + 1]["at"] if i + 1 < len(ch) else t["duration"]
        summarise(c, end - c["at"], t["title"])
