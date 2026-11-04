"""Hand corrections, in catalogue/corrections/: `uploads.json` (an archive.org upload's excludes, includes, field and
chapter fixes) and `titles.json` (a show's or film's matches, genres, ratings and other labels). Each is read through
one loader that checks it and fails the run on a bad value, naming the file and the entry. Tools only read them: they
are hand-owned inputs (steering: architecture-principles).

A key starting with an underscore (`_help`, a `_why` note on an entry) is a note for whoever edits the file.
"""
import json

from ..config import ROOT
from .text import name_key

DIRECTORY = ROOT / "catalogue" / "corrections"
UPLOADS = DIRECTORY / "uploads.json"
TITLES = DIRECTORY / "titles.json"


class BadCorrections(ValueError):
    """A corrections file that can't be used: names the file, the entry and what is wrong with it."""


def _is_str(v):
    return isinstance(v, str) and bool(v.strip())


def _is_bool(v):
    return isinstance(v, bool)


def _is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _str_list(v):
    return isinstance(v, list) and all(_is_str(x) for x in v)


def _broken(v):
    return isinstance(v, dict) and all(isinstance(k, str) and _is_str(w) for k, w in v.items())


def _chapters(v):
    return isinstance(v, list) or (isinstance(v, dict) and all(str(k).isdigit() and isinstance(f, dict) for k, f in v.items()))


# Each key an upload's entry may carry, with what its value may be (apply_override and classify read these).
UPLOAD_KEYS = {
    "exclude": (_is_str, "a reason, as text"),
    "include": (_is_bool, "true or false"),
    "title": (_is_str, "text"), "channel": (_is_str, "text"), "description": (_is_str, "text"),
    "date": (_is_str, "text"), "region": (_is_str, "text"), "timing": (_is_str, "text"),
    "channels": (_str_list, "a list of channel names"),
    "nudity": (lambda v: v in ("light", "heavy"), '"light" or "heavy"'),
    "nsfw": (_is_bool, "true or false"),
    "broken": (_broken, "an object of file name: reason"),
    "chapters": (_chapters, "a list of chapters, or an object of chapter number: fields"),
}
# ...and a title's (tag reads these; match reads tvmaze, tmdb and wanted).
TITLE_KEYS = {
    "wanted": (_is_bool, "true or false"),
    "tvmaze": (lambda v: v is None or _is_int(v), "a TVmaze show number, or null"),
    "tmdb": (lambda v: v is None or _is_int(v), "a TMDB number, or null"),
    "genres": (_str_list, "a list of genre names"), "genres+": (_str_list, "a list of genre names"),
    "genres-": (_str_list, "a list of genre names"), "subjects": (_str_list, "a list of genre names"),
    "rating": (_is_str, "a rating"),
    "seasons": (lambda v: isinstance(v, dict) and all(isinstance(f, dict) for f in v.values()),
                "an object of season number: {\"rating\": ...}"),
    "special": (lambda v: isinstance(v, dict), "an object of <season>x<episode>: true or false"),
    "first_shown_on": (_is_str, "a channel name"),
    "countries": (lambda v: _is_str(v) or _str_list(v), "a country code, or a list of them"),
    "format": (_is_str, "a format name"),
    "animated": (_is_bool, "true or false"),
    "audience": (_is_str, "an audience name"),
}


def _read(path):
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as e:
        raise BadCorrections(f"{path}: not valid JSON ({e})") from None
    if not isinstance(data, dict):
        raise BadCorrections(f"{path}: should be an object of entries, not {type(data).__name__}")
    return data


def _check(path, data, allowed):
    """The entries without the notes, each checked against `allowed` ({key: (test, what it should be)})."""
    out = {}
    for name, entry in data.items():
        if name.startswith("_"):
            continue
        if not isinstance(entry, dict):
            raise BadCorrections(f"{path.name}, {name!r}: should be an object, not {type(entry).__name__}")
        unknown = sorted(k for k in entry if k not in allowed and not k.startswith("_"))
        if unknown:
            raise BadCorrections(f"{path.name}, {name!r}: unknown key {', '.join(map(repr, unknown))} "
                                 f"(known: {', '.join(allowed)})")
        for key, value in entry.items():
            if key in allowed and not allowed[key][0](value):
                raise BadCorrections(f"{path.name}, {name!r}: {key} should be {allowed[key][1]}, not {value!r}")
        out[name] = entry
    return out


def uploads(path=None):
    """catalogue/corrections/uploads.json, keyed by archive.org identifier. Raises BadCorrections."""
    path = path or UPLOADS
    return _check(path, _read(path), UPLOAD_KEYS)


def titles(path=None):
    """catalogue/corrections/titles.json, keyed by name_key (case, accents and punctuation don't matter). Raises
    BadCorrections for an unknown key or a value of the wrong kind; whether a genre or rating exists is for `tag`."""
    path = path or TITLES
    checked = _check(path, _read(path), TITLE_KEYS)
    out = {}
    for name, entry in checked.items():
        key = name_key(name)
        if key in out:
            raise BadCorrections(f"{path.name}: {name!r} is listed twice (names are compared without case or punctuation)")
        out[key] = entry
    return out


def hand_corrections():
    """The title corrections, by name_key (what match, request and tag read)."""
    return titles()


def film_hand(hand, title, year):
    """A film's entry in titles.json: "Title (Year)" first, then the title alone."""
    by_year = hand.get(name_key(f"{title} ({year})")) if year else None
    return by_year or hand.get(name_key(title))
