"""The page's form as JSON, and the `LinkRequest` it becomes (back-office design 2, 3; R2.2, R2.3).

The form's JSON has a request's fields:

    {"link": "...", "file": "..." | null, "kind": "show" | "film" | "event",
     "listing": {"source": "tvmaze" | "tmdb-movie" | "tmdb-tv", "id": 368} | null,
     "title": "..." | null,
     "spot": {"season": 1, "episode": 2, "who": null, "date": null} | null,
     "labels": {"genres": [...], "first_shown_on": "...", ...}, "overrides": {field: {"worked_out", "owner"}},
     "wikipedia": "..." | null}

`rules(form)` are the field rules the page's `rules.ts` mirrors (what each kind requires, real dates, years in range),
each problem naming its field; `to_request` applies them and builds the request, whose values are then checked against
the lookups by `link_requests.check`. The page is never trusted: everything is checked again here.
"""
from datetime import date

from ..library.link_requests import YEARS, LinkRequest, Listing, Problem, Spot, parse_link

KINDS = ("show", "film", "event")
REQUIRED = {   # what each kind needs from the form, beyond the link and the kind (link-request design 4)
    "show": ("season", "episode"),
    "film": (),
    "event": (),   # a listed event needs its listing; an unlisted one its title, who and date (below)
}
# A show or film needs a listing, or (added by hand: back-office R7.7) its title; an unlisted one's labels are the
# lookup checks' (link_requests.UNLISTED_NEEDS).
UNLISTED_EVENT = ("title", "who", "date")


def _blank(v):
    return v is None or (isinstance(v, str) and not v.strip())


def _int(v):
    """A whole number from the form ("3" or 3), else None."""
    if isinstance(v, bool):
        return None
    if isinstance(v, int):
        return v
    if isinstance(v, str) and v.strip().lstrip("-").isdigit():
        return int(v.strip())
    return None


def real_date(text):
    """Whether `text` is a real date written YYYY-MM-DD."""
    try:
        return isinstance(text, str) and date.fromisoformat(text).isoformat() == text
    except ValueError:
        return False


def rules(form):
    """The field rules: [Problem], each naming its field. The same as the page's rules.ts."""
    form = form if isinstance(form, dict) else {}
    out = []
    if _blank(form.get("link")):
        out.append(Problem("link", "paste an archive.org link"))
    else:
        try:
            parse_link(form["link"])
        except ValueError as e:
            out.append(Problem("link", str(e)))
    kind = form.get("kind")
    if kind not in KINDS:
        return out + [Problem("kind", "choose TV show, film or event")]
    listing = form.get("listing") or None
    spot = form.get("spot") or {}
    if listing is not None and (not isinstance(listing, dict) or _blank(listing.get("source"))
                                or _int(listing.get("id")) is None):
        out.append(Problem("listing", "choose a listing"))
    have = {"listing": listing is not None, "title": not _blank(form.get("title")),
            "season": not _blank(spot.get("season")), "episode": not _blank(spot.get("episode")),
            "who": not _blank(spot.get("who")), "date": not _blank(spot.get("date"))}
    needed = REQUIRED[kind] + (UNLISTED_EVENT if kind == "event" and listing is None else ())
    if kind in ("show", "film") and listing is None and not have["title"]:
        needed = ("listing",) + needed
    words = {"listing": "choose a listing", "title": "give the event's title (the tournament, the tour)",
             "season": "choose the series", "episode": "choose the episode", "who": "say who played",
             "date": "give the date"}
    out += [Problem(f, words[f]) for f in needed if not have[f]]
    for f in ("season", "episode"):
        if not _blank(spot.get(f)) and _int(spot.get(f)) is None:
            out.append(Problem(f, f"the {'series' if f == 'season' else f} should be a number"))
    if have["date"] and not real_date(spot.get("date")):
        out.append(Problem("date", "the date should be a real date, as 1998-06-30"))
    year = (form.get("labels") or {}).get("year")
    if not _blank(year) and not (_int(year) is not None and YEARS[0] <= _int(year) <= YEARS[1]):
        out.append(Problem("year", f"the year should be from {YEARS[0]} to {YEARS[1]}"))
    return out


def _clean_labels(labels):
    """The form's labels with blanks left out and the year a number (it may come as a string)."""
    out = {}
    for k, v in (labels or {}).items():
        if _blank(v) or v == []:
            continue
        out[k] = _int(v) if k == "year" else v
    return out


WAITS_FOR_PREVIEW = ("season", "episode")   # a show's episode is chosen from the list the preview brings


def to_request(form, preview=False):
    """(LinkRequest, []) for a form that passes the field rules, else (None, [Problem]). For a `preview`, a show may
    have no episode chosen yet (the preview brings the episode list), and there may be no link yet (the page asks for
    it last, or a search finds the copies: R7); Save always needs what the request needs."""
    problems = rules(form)
    no_link = preview and _blank((form or {}).get("link"))
    if no_link:
        problems = [p for p in problems if p.field not in ("link", "file")]
    if preview and (form or {}).get("kind") == "show" and not any(
            not _blank(((form or {}).get("spot") or {}).get(f)) for f in WAITS_FOR_PREVIEW):
        problems = [p for p in problems if p.field not in WAITS_FOR_PREVIEW]
    if problems:
        return None, problems
    identifier, linked_file = ("", None) if no_link else parse_link(form["link"])
    listing = form.get("listing")
    spot = form.get("spot") or {}
    has_spot = any(not _blank(spot.get(k)) for k in ("season", "episode", "who", "date"))
    request = LinkRequest(
        link=(form.get("link") or "").strip(), identifier=identifier, file=(form.get("file") or None) or linked_file,
        kind=form["kind"], listing=Listing(listing["source"], _int(listing["id"])) if listing else None,
        title=None if _blank(form.get("title")) else form["title"].strip(),
        spot=Spot(_int(spot.get("season")), _int(spot.get("episode")),
                  None if _blank(spot.get("who")) else spot["who"].strip(),
                  None if _blank(spot.get("date")) else spot["date"]) if has_spot else None,
        labels=_clean_labels(form.get("labels")), overrides=dict(form.get("overrides") or {}),
        wikipedia=None if _blank(form.get("wikipedia")) else form["wikipedia"].strip())
    return request, []


SEARCH_SKIPS = ("link", "file", "spot", "season", "episode", "who", "date")   # what a copy search doesn't take


def to_search_request(form):
    """A request to save a show's or film's information and search for its copies (back-office R7.4): the form
    without a link or an episode (the search finds the copies), so neither is asked for. Only a show or a film, and
    only with a listing (nothing can be searched for without one). (LinkRequest, []) or (None, [Problem])."""
    form = form if isinstance(form, dict) else {}
    kind = form.get("kind")
    if kind not in ("show", "film"):
        return None, [Problem("kind", "only a TV show or a film is searched for: add an event with its link")]
    if not form.get("listing"):
        return None, [Problem("listing", "choose a listing to search for its copies")]
    problems = [p for p in rules({**form, "link": "x", "spot": None}) if p.field not in SEARCH_SKIPS]
    if problems:
        return None, problems
    listing = form["listing"]
    return LinkRequest(
        link="", identifier="", file=None, kind=kind, listing=Listing(listing["source"], _int(listing["id"])),
        title=None if _blank(form.get("title")) else form["title"].strip(), spot=None,
        labels=_clean_labels(form.get("labels")), overrides=dict(form.get("overrides") or {}),
        wikipedia=None if _blank(form.get("wikipedia")) else form["wikipedia"].strip()), []


def from_request(request):
    """The form's JSON for a request (what the page shows again after a refusal, or a saved request's record)."""
    s = request.spot
    return {"link": request.link, "file": request.file, "kind": request.kind,
            "listing": {"source": request.listing.source, "id": request.listing.id} if request.listing else None,
            "title": request.title,
            "spot": {"season": s.season, "episode": s.episode, "who": s.who, "date": s.date} if s else None,
            "labels": dict(request.labels), "overrides": dict(request.overrides), "wikipedia": request.wikipedia}


def problems_json(problems):
    """Problems as the API answers them (422): [{"field", "message"}]."""
    return [{"field": p.field, "message": p.message} for p in problems]
