"""Wikipedia: a programme's or film's summary, and the action-API query the programmes list is built from, each paced
and cached (see fetch)."""
import re
import time
import urllib.parse

from ..text import norm, short
from .archive import fetch_json
from .fetch import cached


def wikipedia(name, year=None, hint="television"):
    """A summary and link for a programme (or, with a `year`, a film) from Wikipedia, or None."""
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


def wiki_query(**params):
    """An action-API query, following continuations and merging the results by page."""
    params.update(action="query", format="json", formatversion=2)
    pages, members, cont = {}, [], {}
    while True:
        r = fetch_json("https://en.wikipedia.org/w/api.php?" + urllib.parse.urlencode({**params, **cont}))
        time.sleep(0.2)
        q = r.get("query", {})
        members += q.get("categorymembers", [])
        for p in q.get("pages", []):
            merged = pages.setdefault(p["title"], {})
            for k, v in p.items():
                if isinstance(v, dict) and isinstance(merged.get(k), dict):
                    merged[k].update(v)
                else:
                    merged[k] = v
        if "continue" not in r:
            return members or list(pages.values())
        cont = r["continue"]
