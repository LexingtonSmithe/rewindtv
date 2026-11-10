"""Profile version 2 (design 5.1, task 29): a profile is channels, each a set of settings over the tagged
catalogue. `read(pid, data)` turns a profile file into channels ready for `select.py`, checking every value as it
goes so a mistake fails the build rather than quietly emptying a channel. Every scheduled profile — Classic
included (task 34) — is a version 2 file; the version 1 conversion for Alex's hand lists was removed with Alex.
"""
import re

from ..store.copies import LEVELS
from .tags import AUDIENCES, FIRST_SHOWN_ON, FORMATS_OF, check_entry
from .tags import RATINGS as RATING_VALUES

YEAR_MODES = ("exclusive", "inclusive", "inclusive-pre", "inclusive-post")
FILMS = ("yes", "no", "only")
SOURCES = ("off-air", "vhs", "dvd", "hd")
# Settings that were dropped, and what to use instead: named so an old profile fails with the way forward
RETIRED = {"dayparts": "use `hours` for when the channel is on air; each title's own dayparts guide when it airs"}


class ProfileError(Exception):
    """A profile file that can't be used: a wrong value, named so it can be fixed."""


def _one_of(allowed):
    def check(v, where):
        got = next((a for a in allowed if str(v).strip().lower() == a.lower()), None)
        if got is None:
            raise ProfileError(f"{where}: {v!r} isn't one of {', '.join(allowed)}")
        return got
    return check


def _bool(v, where):
    if not isinstance(v, bool):
        raise ProfileError(f"{where}: should be true or false, not {v!r}")
    return v


def _entries(v, where):
    """A list of genre entries (genres, sub-genres, "Quiz: Sport"), each checked and tidied by tags.check_entry."""
    if not isinstance(v, list):
        raise ProfileError(f"{where}: should be a list of genres, not {v!r}")
    out = []
    for e in v:
        try:
            out.append(check_entry(e))
        except ValueError as exc:
            raise ProfileError(f"{where}: {exc}") from None
    return out


def _codes(v, where):
    codes = [v] if isinstance(v, str) else list(v or [])
    if not codes or not all(isinstance(c, str) and re.fullmatch(r"[A-Za-z]{2}", c) for c in codes):
        raise ProfileError(f"{where}: countries should be two-letter codes, as [\"GB\"]")
    return [c.upper() for c in codes]


def _str_list(v, where):
    if isinstance(v, str):
        v = [v]
    if not isinstance(v, list) or not all(isinstance(x, str) for x in v):
        raise ProfileError(f"{where}: should be a list of names")
    return [x for x in (s.strip() for s in v) if x]


def _year(v, where):
    if v is not None and (not isinstance(v, int) or isinstance(v, bool) or not 1900 <= v <= 2100):
        raise ProfileError(f"{where}: should be a year like 1990, or null")
    return v


def _int(v, where):
    if not isinstance(v, int) or isinstance(v, bool) or v < 0:
        raise ProfileError(f"{where}: should be a whole number of hours, not {v!r}")
    return v


def _number(v, where):
    if not (isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= 1):
        raise ProfileError(f"{where}: should be between 0 and 1, not {v!r}")
    return float(v)


def _hours(v, where):
    if (not isinstance(v, list) or len(v) != 2 or not all(isinstance(h, int) and 0 <= h <= 24 for h in v)
            or v[0] >= v[1]):
        raise ProfileError(f"{where}: hours should be [open, close] in 0–24, as [6, 18]")
    return list(v)


def _advert_categories(v, where):
    """Which advert categories a channel allows (empty: all). Checked against adverts.CATEGORY_NAMES, imported here
    so the reader doesn't pull in the advert module's chain."""
    from .adverts import CATEGORY_NAMES

    if not isinstance(v, list):
        raise ProfileError(f"{where}: should be a list of advert categories, or [] for all")
    out = []
    for c in v:
        name = next((n for n in CATEGORY_NAMES if str(c).strip().lower() == n.lower()), None)
        if name is None:
            raise ProfileError(f"{where}: {c!r} isn't an advert category ({', '.join(CATEGORY_NAMES)})")
        out.append(name)
    return out


# setting -> (checker, default). A setting left out gets its default: None means "no filter".
SETTINGS = {
    "name": (lambda v, w: str(v), None),
    "year_from": (_year, None),
    "year_to": (_year, None),
    "years_mode": (_one_of(YEAR_MODES), "inclusive"),
    "genres": (_entries, []),
    "exclude_genres": (_entries, []),
    "countries": (_codes, None),
    "first_shown_on": (lambda v, w: [_one_of(FIRST_SHOWN_ON)(x, w) for x in (v if isinstance(v, list) else [v])], None),
    "format": (lambda v, w: [_one_of(FORMATS_OF)(x, w) for x in (v if isinstance(v, list) else [v])], None),
    "animated": (_bool, None),
    "audience": (lambda v, w: [_one_of(AUDIENCES)(x, w) for x in (v if isinstance(v, list) else [v])], None),
    "source": (lambda v, w: [_one_of(SOURCES)(x, w) for x in (v if isinstance(v, list) else [v])], None),
    "min_rating": (_one_of(RATING_VALUES), None),
    "max_rating": (_one_of(RATING_VALUES), None),
    "watershed": (_bool, False),
    "nsfw": (_bool, True),      # show items viewers reported NSFW? default yes; false on a children's channel
    "specials": (_bool, False),
    "films": (_one_of(FILMS), "yes"),
    "breaks": (_bool, False),               # cut ad/continuity reels in between programmes?
    "advert_categories": (_advert_categories, []),   # which to allow; [] means all (less children's exclusions)
    "children_adverts": (_bool, False),     # a children's channel: only child-safe adverts, never alcohol/betting/adult
    "segments": (_bool, False),             # show off-air recordings (segment titles) whole, like films
    "junctions": (_bool, False),
    "hours": (_hours, [0, 24]),
    "min_completeness": (_number, None),
    "min_renown": (_int, None),
    "weight_by_renown": (_bool, False),
    "soap_hours": (_hours, None),
    "include": (_str_list, []),
    "exclude": (_str_list, []),
}


def _positive(v, where):
    if not (isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0):
        raise ProfileError(f"{where}: should be a positive number, not {v!r}")
    return float(v)


def _copy_floor(v, where):
    """A copy-confidence floor (title-matching R6.7): a level name from store.copies.LEVELS ("settled", "placed") or
    "agrees/basis" ("2/3": at least that on at least that many checks made). Returns the `(agrees, basis)` floor, or
    None for a level that sets no floor. A copy below it is kept off the channel (plan._media_for)."""
    if isinstance(v, str) and v.strip().lower() in LEVELS:
        return LEVELS[v.strip().lower()]
    m = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*/\s*(\d+)\s*", v) if isinstance(v, str) else None
    if m is None or float(m[1]) > int(m[2]) or int(m[2]) == 0:
        raise ProfileError(f"{where}: should be a level ({', '.join(LEVELS)}) or \"agrees/basis\" like \"2/3\", not {v!r}")
    return (float(m[1]), int(m[2]))


# The layout knobs: tuning, not identity. A profile sets them once in `settings`; a channel may override any.
# (The loop length isn't here: it's worked out from the runs against the shares, capped at max_loop_days.)
GLOBAL_SETTINGS = {
    "max_share": (_number, 0.06),      # most of a channel's airtime one show may take (raised to an equal share)
    "films_per_day": (_positive, 1.5), # a soft target; min_film_gap wins where they conflict
    "min_film_gap": (_int, 6),         # hours; a hard floor between films, so they don't clump
    "long_from": (_int, 90),           # minutes; a programme this long is paced like a film (a match, a pay-per-view)
    "long_per_day": (_positive, 2),    # a soft target for long programmes; min_long_gap wins where they conflict
    "min_long_gap": (_int, 6),         # hours long programmes are kept apart while anything else will do
    "max_loop_days": (_int, 365),      # a ceiling on the worked-out loop length
    "news_every": (_int, 36),          # hours between news editions on a channel that has News-genre shows
    "repeat_gap": (_int, 3),           # hours before a show comes round again while anything else suits
    "max_per_day": (_int, 4),          # most times a show goes out in a day
    "double_bills": (_number, 0.0),    # chance a long-runner's showing is two episodes back to back (0: never)
    "min_copy_confidence": (_copy_floor, None),   # keep a copy below this off the channel (None: no floor)
}


def read_settings(data, pid):
    """A profile's global layout settings, checked and defaulted (GLOBAL_SETTINGS). Channels inherit these and may
    override any (read_channel)."""
    given = data.get("settings") or {}
    unknown = set(given) - set(GLOBAL_SETTINGS)
    if unknown:
        raise ProfileError(f"profile {pid}, settings: unknown {', '.join(sorted(unknown))}")
    return {k: (check(given[k], f"profile {pid}, settings, {k}") if k in given and given[k] is not None else default)
            for k, (check, default) in GLOBAL_SETTINGS.items()}


def read_channel(ch, pid, settings=None):
    """One channel's settings, checked and defaulted, over the profile's global `settings`. Raises ProfileError
    naming the channel for a bad value."""
    number = ch.get("number")
    if not isinstance(number, int) or not 1 <= number <= 5:
        raise ProfileError(f"profile {pid}: a channel needs a number 1–5, not {number!r}")
    where_base = f"profile {pid}, channel {number}"
    for key in sorted(set(ch) & set(RETIRED)):
        raise ProfileError(f"{where_base}: `{key}` is retired: {RETIRED[key]}")
    settings = settings or {k: default for k, (_, default) in GLOBAL_SETTINGS.items()}
    unknown = set(ch) - set(SETTINGS) - set(GLOBAL_SETTINGS) - {"number"}
    if unknown:
        raise ProfileError(f"{where_base}: unknown setting{'s' if len(unknown) > 1 else ''} {', '.join(sorted(unknown))}")
    out = {"number": number, "profile": pid, **settings}   # the global layout knobs, then this channel's overrides
    for key, (check, default) in {**SETTINGS, **GLOBAL_SETTINGS}.items():
        if key in ch and ch[key] is not None:   # an explicit null means "left out": take the default (or inherited)
            out[key] = check(ch[key], f"{where_base}, {key}")
        elif key in SETTINGS:
            out[key] = default
    # The rating band [min, max] must not be inverted; min == max is valid (a single-rating channel). Ratings are
    # ordered weakest to strongest in RATING_VALUES, so "below" is a lower index.
    lo_r, hi_r = out["min_rating"], out["max_rating"]
    if lo_r is not None and hi_r is not None and RATING_VALUES.index(lo_r) > RATING_VALUES.index(hi_r):
        raise ProfileError(f"{where_base}: min_rating {lo_r} is above max_rating {hi_r}")
    # One range for select.py, from the two settings; its mode says nothing without one
    lo, hi = out.pop("year_from"), out.pop("year_to")
    if lo is not None and hi is not None and lo > hi:
        raise ProfileError(f"{where_base}: year_from {lo} is after year_to {hi}")
    out["years"] = [lo, hi] if (lo is not None or hi is not None) else None
    if out["years"] is None:
        out["years_mode"] = None
    return out


def read(pid, data):
    """A profile file -> {"id", "name", "version": 2, "channels": [checked channel, …]}. Raises ProfileError.
    Only version 2 files are read now; the version 1 list conversion went with Alex (task 34)."""
    if data.get("version") != 2:
        raise ProfileError(f"profile {pid}: not a version 2 profile (version {data.get('version')!r})")
    channels = data.get("channels")
    if not isinstance(channels, list) or not channels:
        raise ProfileError(f"profile {pid}: no channels")
    settings = read_settings(data, pid)
    read_channels = [read_channel(ch, pid, settings) for ch in channels]
    numbers = [c["number"] for c in read_channels]
    if len(set(numbers)) != len(numbers):
        raise ProfileError(f"profile {pid}: two channels share a number")
    # archive.org ids this profile leaves out, for the crawl and select (Classic keeps them); _about and the like dropped
    exclude_items = {k: v for k, v in (data.get("exclude_items") or {}).items() if not k.startswith("_")}
    return {"id": pid, "name": data.get("name", pid.title()), "version": 2, "channels": read_channels,
            "settings": settings, "exclude_items": exclude_items}
