"""TVmaze: a show's seasons, episodes (specials included), air dates, genres, network and country, cached for good
(see fetch for how it is asked and paced)."""
import urllib.parse

from ..text import norm, plain_text, short, strip_html
from .archive import fetch_json
from .fetch import cached, get


def _tvmaze_show(s):
    network = s.get("network") or s.get("webChannel") or {}
    return {"id": s["id"], "name": s.get("name") or "", "type": s.get("type"), "language": s.get("language"),
            "genres": s.get("genres") or [], "premiered": s.get("premiered"), "ended": s.get("ended"),
            "runtime": s.get("runtime") or s.get("averageRuntime"), "network": network.get("name"),
            "country": (network.get("country") or {}).get("code"), "web": bool(s.get("webChannel") and not s.get("network")),
            "externals": s.get("externals") or {}, "summary": s.get("summary"), "url": s.get("url")}


def tvmaze_search(name, refresh=False):
    """The shows TVmaze finds for a name (best first), each trimmed to what's used."""
    return get("tvmaze", "/search/shows", {"q": name},
               lambda r: [_tvmaze_show(x["show"]) for x in r or []], refresh) or []


def tvmaze_episodes(show_id, refresh=False):
    """Every episode of a TVmaze show, specials included, each trimmed to what's used: its summary is kept as plain
    text (None when TVmaze has none). An answer cached before summaries were kept lacks them: `refresh` asks again."""
    return get("tvmaze", f"/shows/{show_id}/episodes", {"specials": 1},
               lambda r: [{"id": e["id"], "season": e.get("season"), "number": e.get("number"),
                           "name": e.get("name"), "airdate": e.get("airdate") or None, "type": e.get("type"),
                           "runtime": e.get("runtime"), "summary": plain_text(e.get("summary"))} for e in r or []],
               refresh) or []


def tvmaze_show(show_id, refresh=False):
    """A TVmaze show with its seasons and every episode, specials included."""
    show = get("tvmaze", f"/shows/{show_id}", {"embed": "seasons"},
               lambda s: {**_tvmaze_show(s), "seasons": [
                   {"number": x.get("number"), "premiered": x.get("premiereDate"), "episodes": x.get("episodeOrder")}
                   for x in (s.get("_embedded") or {}).get("seasons", [])]}, refresh)
    if show is None:
        return None
    return {**show, "episodes": tvmaze_episodes(show_id, refresh)}


def tvmaze_summary(name, date):
    """A programme's summary from TVmaze for the episode aired on `date` (else the show's own), or None."""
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
