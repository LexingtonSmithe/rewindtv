"""Setting and clearing the owner's values on a held title (title-values R4.2), for the back office's Titles page:
each value checked, then, in one transaction, written or taken away and the title tagged again, so the labels saved
are the labels shown. What tag reads from the outside (`gather`) is asked first, outside the transaction."""
from ..library.steps import tag
from ..library.title_values import FIELDS, BadValues, check
from ..library.title_values import write as write_values
from ..store import connect, titles
from ..store import title_values as store


def problems(set_values, clear, notes):
    """[(field, message)] for a change that can't be made: a bad value, an unknown field, a field both set and
    cleared, a note on a value neither set nor held (checked again in `save`)."""
    out = [(f, p) for f, v in (set_values or {}).items() for p in [check(f, v)] if p]
    out += [(f, f"{f} isn't a value the owner can set") for f in clear or () if f not in FIELDS]
    out += [(f, f"{f} can't be both set and cleared") for f in clear or () if f in (set_values or {})]
    out += [(f, "a note should be text") for f, n in (notes or {}).items() if n is not None and not isinstance(n, str)]
    return out


def save(key, set_values=None, clear=(), notes=None):
    """Write `set_values` ({field: value}, as `hand`), take `clear` away, and set `notes` ({field: note}: on a value
    set now, or on one already held, keeping its source), then tag the title again: the saved Title. Raises KeyError
    for a title not held and BadValues, writing nothing, for any change that can't be made."""
    title = titles.title(key)
    if title is None:
        raise KeyError(f"no title {key!r} held")
    set_values, notes = dict(set_values or {}), dict(notes or {})
    bad = problems(set_values, clear, notes)
    if bad:
        raise BadValues(bad)
    gathered = tag.gather(title)
    with connect.transaction():
        held = store.details_of(key)
        orphan = [f for f in notes if f not in set_values and f not in held]
        if orphan:
            raise BadValues([(f, f"{f} has no value to note") for f in orphan])
        write_values(key, set_values, "hand", notes={f: n or None for f, n in notes.items() if f in set_values})
        for field in clear:
            store.clear(key, field)
        if "wikipedia_link" in set_values:   # (the title's own column, as the owner set it: "" empties it)
            titles.set_wikipedia_link(key, set_values["wikipedia_link"] or None)
        for field, note in notes.items():
            if field not in set_values and field not in clear:
                d = held[field]
                store.set(key, field, d["value"], d["source"], d["request_id"], note or None)
        return tag.tag_stored(key, gathered)
