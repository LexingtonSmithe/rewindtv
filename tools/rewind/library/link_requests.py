"""One request to add a title by link (link-request design 3 and 4): its shape, the link read, and every check that
can be made without the network or the database. The back office builds a `LinkRequest` from its form; `check` runs
the same rules there and again in `save_one`, so a request that passes is one the store can write.

`lookups` is `{lookup name: [names]}` as the store's lookup tables hold them (`title_kinds`, `genres`,
`first_shown_on_channels`, `countries`, `ratings`, `audiences`, `formats`), passed in so this stays pure: a value a
migration adds to a lookup is accepted with no change here. Label values are checked by `tag.check_hand` too, the
one set of rules for hand values wherever they come from.
"""
import re
from dataclasses import dataclass, field
from datetime import date
from urllib.parse import unquote, urlsplit

from .steps.tag import channel_name, check_hand

KINDS = ("show", "film", "event")         # what can be asked for by link (a segment isn't offered yet)
SOURCES = ("tvmaze", "tmdb-movie", "tmdb-tv")
LISTING_FOR = {"show": ("tvmaze",), "film": ("tmdb-movie",), "event": SOURCES}   # the listings each kind can take
LABEL_FIELDS = ("genres", "first_shown_on", "countries", "rating", "audience", "format", "animated", "year")
OVERRIDABLE = ("kind",) + LABEL_FIELDS
# What a title with no listing must be given (rating and audience are guessed if not set): an event's own fields
# (link-request design 4); an unlisted show or film (back-office R7.7, design 11.3) its year too, since nothing else
# gives one, and a film no channel (it was shown in cinemas).
UNLISTED_NEEDS = {"event": ("genres", "first_shown_on", "countries"),
                  "show": ("genres", "first_shown_on", "countries", "year"),
                  "film": ("genres", "countries", "year")}
UNLISTED_EVENT_NEEDS = UNLISTED_NEEDS["event"]
YEARS = (1900, 2030)
LOOKUP_OF = {"genres": "genres", "first_shown_on": "first_shown_on_channels", "countries": "countries",
             "rating": "ratings", "audience": "audiences", "format": "formats"}

IDENTIFIER = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
ARCHIVE_HOSTS = ("archive.org", "www.archive.org")
WIKIPEDIA = re.compile(r"^https?://en\.(m\.)?wikipedia\.org/wiki/[^\s?#]+$")


@dataclass(frozen=True)
class Listing:
    source: str      # "tvmaze" | "tmdb-movie" | "tmdb-tv"
    id: int


@dataclass(frozen=True)
class Spot:
    season: int | None = None    # a show's episode, by its listed numbers
    episode: int | None = None
    who: str | None = None       # an event's episode: who played, or the special's name
    date: str | None = None      # an event's episode: YYYY-MM-DD


@dataclass(frozen=True)
class LinkRequest:
    link: str                          # as pasted
    identifier: str
    file: str | None                   # the chosen file (a download link's, or picked in the back office)
    kind: str                          # "show" | "film" | "event"
    listing: Listing | None = None     # the listing the title takes its data from, if any
    title: str | None = None           # the title's name: needed when there's no listing (an event's tournament)
    spot: Spot | None = None           # where the copy goes
    labels: dict = field(default_factory=dict)      # the request's own labels: an unlisted event's, and overrides
    overrides: dict = field(default_factory=dict)   # {field: {"worked_out": v, "owner": v}} (back-office R3.5a)
    wikipedia: str | None = None       # an article named in the form (R2b.6)


@dataclass(frozen=True)
class Problem:
    field: str
    message: str


def parse_link(text):
    """An archive.org link -> (identifier, file or None). Takes a `details`, `download` or `metadata` URL (http or
    https, with or without www, a trailing slash, a query or a fragment) or a bare identifier. A download link's
    file is URL-decoded and may sit in folders. Anything else raises ValueError("not an archive.org link")."""
    text = (text or "").strip()
    if IDENTIFIER.match(text) and "archive.org" not in text.lower():   # a bare identifier (it has no "/")
        return text, None
    if not re.match(r"^https?://", text, re.I):
        text = "https://" + text
    parts = urlsplit(text)
    if parts.hostname not in ARCHIVE_HOSTS:
        raise ValueError("not an archive.org link")
    path = [p for p in parts.path.split("/") if p]
    if len(path) < 2 or path[0] not in ("details", "download", "metadata"):
        raise ValueError("not an archive.org link")
    identifier = unquote(path[1])
    if not IDENTIFIER.match(identifier):
        raise ValueError("not an archive.org link")
    rest = "/".join(unquote(p) for p in path[2:])
    return identifier, (rest or None) if path[0] in ("download", "details") else None


def _full_date(text):
    try:
        return bool(text) and date.fromisoformat(text).isoformat() == text
    except (TypeError, ValueError):
        return False


def _hand_problem(key, value):
    """What tag.check_hand says of one label value, without its "titles.json: " prefix (None if fine)."""
    found = check_hand({key: value})
    return found[0].removeprefix("titles.json: ") if found else None


def fold_channel(value):
    """A first-shown-on value as the closed list names it: "Sky Box Office" is Sky One, "BBC1" BBC One (the
    tag's network table). None for a channel the table doesn't know (only "Other" itself is Other)."""
    if not isinstance(value, str) or not value.strip():
        return None
    folded = channel_name(value)
    return None if folded == "Other" and value.strip().lower() != "other" else folded


def check_label(key, value, lookups):
    """The problems with one label value: [] if it's fine. `first_shown_on` is checked after folding."""
    if key == "year":
        ok = isinstance(value, int) and not isinstance(value, bool) and YEARS[0] <= value <= YEARS[1]
        return [] if ok else [Problem("year", f"year should be a year from {YEARS[0]} to {YEARS[1]}, not {value!r}")]
    if key == "first_shown_on":
        folded = fold_channel(value)
        if folded is None:
            return [Problem(key, f"first shown on {value!r} isn't a channel we know")]
        value = folded
    if key == "genres" and (not isinstance(value, list) or not value):
        return [Problem(key, "genres should be one or more from the genre list")]
    said = _hand_problem(key, value)
    if said:
        return [Problem(key, said)]
    lookup = LOOKUP_OF.get(key)
    if lookup and lookup in lookups:
        values = value if isinstance(value, list) else [value]
        if key == "countries":
            values = [v.upper() for v in values]
        known = set(lookups[lookup])
        if key in ("audience", "format"):   # (tag's check takes them in any case)
            known_folded = {k.lower() for k in known}
            values = [v for v in values if str(v).lower() not in known_folded]
        else:
            values = [v for v in values if v not in known]
        if values:
            return [Problem(key, f"{key.replace('_', ' ')} {', '.join(map(str, values))} isn't in the list")]
    return []


def _check_link(r):
    try:
        identifier, file = parse_link(r.link)
    except ValueError as e:
        return [Problem("link", str(e))]
    out = []
    if identifier != r.identifier:
        out.append(Problem("link", f"the link is to {identifier}, not {r.identifier}"))
    if file and r.file and file != r.file:
        out.append(Problem("file", f"the link names {file}, not {r.file}"))
    return out


def _check_spot(r):
    s = r.spot
    if r.kind == "show":
        if s is None or s.season is None or s.episode is None:
            return [Problem("spot", "a show's copy needs its episode: series and number")]
        ok = all(isinstance(n, int) and not isinstance(n, bool) for n in (s.season, s.episode))
        if not ok or s.season < 0 or s.episode < 1:
            return [Problem("spot", f"episode {s.season}x{s.episode} isn't a series and number")]
        return []
    if r.kind == "film":
        if s is not None and any(v is not None for v in (s.season, s.episode, s.who, s.date)):
            return [Problem("spot", "a film is one copy of the whole film: it has no episode")]
        return []
    # an event: numbers aren't given (they're worked out by date); who and a full date, defaulting for a listed one
    out = []
    if s is not None and (s.season is not None or s.episode is not None):
        out.append(Problem("spot", "an event's episode is given by who and the date, not by numbers"))
    if r.listing is None:
        if s is None or not (s.who or "").strip():
            out.append(Problem("who", "an event's episode needs who played (or the night's name)"))
        if s is None or not _full_date(s.date):
            out.append(Problem("date", "an event's episode needs its full date, as 1998-06-30"))
    elif s is not None and s.date is not None and not _full_date(s.date):
        out.append(Problem("date", f"{s.date!r} isn't a full date, as 1998-06-30"))
    return out


def _check_listing(r):
    if r.listing is None:   # (a show or film with none is added by hand: back-office R7.7)
        if not (r.title or "").strip():
            what = "an event" if r.kind == "event" else f"a {r.kind}"
            return [Problem("title", f"{what} with no listing needs its title"
                                     + (" (the tournament, the tour)" if r.kind == "event" else ""))]
        return []
    l = r.listing   # noqa: E741
    if l.source not in SOURCES or not isinstance(l.id, int) or isinstance(l.id, bool) or l.id < 1:
        return [Problem("listing", f"{l.source} {l.id!r} isn't a listing")]
    if l.source not in LISTING_FOR[r.kind]:
        return [Problem("listing", f"a {r.kind} can't take a {l.source} listing")]
    return []


def _check_overrides(r):
    out = []
    for key, change in (r.overrides or {}).items():
        if key not in OVERRIDABLE:
            out.append(Problem(key, f"{key} can't be overridden"))
            continue
        if not isinstance(change, dict) or "owner" not in change or "worked_out" not in change:
            out.append(Problem(key, f"the {key} override needs the worked-out value and yours"))
            continue
        if change["owner"] == change["worked_out"]:
            out.append(Problem(key, f"{key} is the same as worked out: not an override"))
            continue
        carried = r.kind if key == "kind" else r.labels.get(key)
        if change["owner"] != carried:
            out.append(Problem(key, f"the {key} override ({change['owner']!r}) isn't what the request carries"))
        # (the value itself is checked where the request carries it: as its kind, or in its labels)
    return out


def check(request, lookups):
    """Every problem with a request that can be found without the network: [] if it's fine. Each names its field."""
    r = request
    out = _check_link(r)
    if r.kind not in KINDS or ("title_kinds" in lookups and r.kind not in lookups["title_kinds"]):
        return out + [Problem("kind", f"kind should be one of {', '.join(KINDS)}, not {r.kind!r}")]
    out += _check_listing(r) + _check_spot(r)
    for key, value in (r.labels or {}).items():
        if key not in LABEL_FIELDS:
            out.append(Problem(key, f"{key} isn't a label a request can set"))
        else:
            out += check_label(key, value, lookups)
    if r.listing is None:
        what = "an event" if r.kind == "event" else f"a {r.kind}"
        out += [Problem(k, f"{what} with no listing needs its {k.replace('_', ' ')}")
                for k in UNLISTED_NEEDS[r.kind] if k not in (r.labels or {})]
    if r.kind == "film" and "format" in (r.labels or {}):
        out.append(Problem("format", "a film has no format: it's for shows and events"))
    out += _check_overrides(r)
    if r.wikipedia is not None and not WIKIPEDIA.match(r.wikipedia):
        out.append(Problem("wikipedia", "the article should be an English Wikipedia link"))
    return out
