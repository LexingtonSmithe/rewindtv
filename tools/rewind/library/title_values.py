"""Checking and writing the owner's values on a title (title-values spec, design 4). The rules are the one set for hand
values (`tag.check_hand`), with the lookups for the closed lists; the store (`store/title_values.py`)
then takes only what passed.
"""
from ..store import lookups as store_lookups
from ..store import title_values as store
from .link_requests import WIKIPEDIA
from .steps.tag import check_hand

FIELDS = store.FIELDS
EMPTY_ALLOWED = ("genres-", "subjects")   # (no subject at all: a quiz about nothing in particular)
LOOKED_UP = {"countries": "countries", "first_shown_on": "first_shown_on_channels", "rating": "ratings",
             "audience": "audiences", "format": "formats"}


class BadValues(ValueError):
    """Values that can't be written: `problems` is [(field, message)]."""

    def __init__(self, problems):
        self.problems = problems
        super().__init__("; ".join(f"{f}: {m}" for f, m in problems))


def check(field, value, lookups=None):
    """The problem with one value for a title's field, or None. `lookups` ({lookup: [names]}) is read from the store if
    not given."""
    if field not in FIELDS:
        return f"{field} isn't a value the owner can set (one of {', '.join(FIELDS)})"
    if field == "after_watershed":
        return None if isinstance(value, bool) else "after the watershed should be true or false"
    if field == "wikipedia_link":   # (an English Wikipedia article, or "" for none)
        ok = value == "" or (isinstance(value, str) and WIKIPEDIA.match(value))
        return None if ok else "the Wikipedia link should be an English Wikipedia article, or empty for none"
    if field in ("genres", "genres+", "genres-", "subjects", "countries") and (
            not isinstance(value, list) or not value and field not in EMPTY_ALLOWED):
        return f"{field.replace('_', ' ')} should be a list"
    found = check_hand({field: value})
    if found:
        return found[0]
    lookup = LOOKED_UP.get(field)
    if lookup:
        names = (lookups or {}).get(lookup) or store_lookups.names(lookup)
        wanted = value if isinstance(value, list) else [value]
        known = {n.lower() for n in names}
        missing = [v for v in wanted if str(v).lower() not in known]
        if missing:
            return f"{field.replace('_', ' ')} {', '.join(map(str, missing))} isn't in the list"
    return None


def problems_of(values, lookups=None):
    """[(field, message)] for every value that can't be written."""
    return [(f, p) for f, v in values.items() for p in [check(f, v, lookups)] if p]


def write(key, values, source="hand", request_id=None, notes=None, lookups=None):
    """Check every value, then set them all on the title (in the caller's transaction if there is one). Raises
    BadValues, writing nothing, if any can't be written. `notes` is {field: note}."""
    bad = problems_of(values, lookups)
    if bad:
        raise BadValues(bad)
    if "genres" in values:   # (a whole genre list replaces any adding or taking away)
        for field in ("genres+", "genres-"):
            store.clear(key, field)
    for field, value in values.items():
        store.set(key, field, value, source, request_id, (notes or {}).get(field))
