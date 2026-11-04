"""Enrich (a retrieval step): find what the panel shows and the catalogue doesn't yet hold - a show's episode summaries,
a title's summary, a title's Wikipedia link (enrichment-display R4.2, R4.6). It is given a title and returns what it
found; it reads and writes no database (the `enrich` service saves through the title owner).

Each answer is a `Found`: its `value` (empty when nothing was found), the `source` that gave it, and `why` it is empty.
A source that cannot be asked just now (no TMDB key, the service is down) is "not found this time", never a crash, so
one bad title doesn't stop a run. Every call goes through the paced, cached sources.

    episode_summaries(show)  {TVmaze episode id: plain text}   TVmaze's episode list
    title_summary(title)     plain text                        a show's: TVmaze, else Wikipedia's lead
                                                               a film's: TMDB's overview, else Wikipedia's lead
    wikipedia_link(title)    the page's address                Wikipedia, by name (and year, for a film)
"""
from typing import NamedTuple

from ..sources.fetch import Unavailable
from ..sources.tmdb import tmdb_movie
from ..sources.tvmaze import tvmaze_episodes, tvmaze_show
from ..sources.wikipedia import wikipedia
from ..text import plain_text


class Found(NamedTuple):
    value: object   # the text, link or {id: text}; empty when nothing was found
    source: str | None
    why: str        # when empty: what was tried and why it gave nothing


def _none(why):
    return Found(None, None, why)


def _wikipedia(title):
    """Wikipedia's page for a title, or None: by name and year for a film, by name for a show."""
    return wikipedia(title["name"], title.get("year")) if title["kind"] == "film" else wikipedia(title["name"])


def episode_summaries(show):
    """`{TVmaze episode id: summary}` for a show ({"tvmaze_id"}). An episode list cached before summaries were kept
    has none of the key, so it is asked for again once; a list that has it is used as it is."""
    if not show.get("tvmaze_id"):
        return Found({}, None, "not on TVmaze")
    try:
        episodes = tvmaze_episodes(show["tvmaze_id"])
        if episodes and not any("summary" in e for e in episodes):
            episodes = tvmaze_episodes(show["tvmaze_id"], refresh=True)
    except Unavailable as e:
        return Found({}, None, f"TVmaze could not be asked: {e}")
    found = {e["id"]: e["summary"] for e in episodes if e.get("summary")}
    return Found(found, "TVmaze", "") if found else Found({}, None, "TVmaze has no episode summaries for it")


def title_summary(title):
    """A show's or film's summary as plain text: a show's from TVmaze, a film's from TMDB's overview, each else from
    Wikipedia's lead."""
    tried = []
    try:
        if title["kind"] == "film" and title.get("tmdb_id"):
            film = tmdb_movie(title["tmdb_id"])
            text = plain_text((film or {}).get("overview"))
            if text:
                return Found(text, "TMDB", "")
            tried.append("TMDB has no overview")
        elif title["kind"] == "show" and title.get("tvmaze_id"):
            show = tvmaze_show(title["tvmaze_id"])
            text = plain_text((show or {}).get("summary"))
            if text:
                return Found(text, "TVmaze", "")
            tried.append("TVmaze has no summary")
    except Unavailable as e:
        tried.append(f"could not be asked: {e}")
    page = _wikipedia(title)
    text = plain_text((page or {}).get("summary"))
    if text:
        return Found(text, "Wikipedia", "")
    tried.append("no Wikipedia page found")
    return _none("; ".join(tried))


def wikipedia_link(title):
    """The address of a title's Wikipedia page."""
    page = _wikipedia(title)
    if page and page.get("link"):
        return Found(page["link"], "Wikipedia", "")
    return _none("no Wikipedia page found")
