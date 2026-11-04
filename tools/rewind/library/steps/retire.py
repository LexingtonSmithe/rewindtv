"""Retiring a mistaken pick (title-matching R5): a title the requestor once committed for a line that now resolves
to a *different* title was never what was asked for, so it is dropped, not kept beside the right one. A pure step
over explicit input — it decides *which* titles are mistaken; the service deletes them through `store.titles` and
reports them. It asks nothing of the network.

Owner decision (4 Nov 2026): a title is retired only once the line resolves to something else. A divert retires
nothing — so this step is only ever called with the title the line resolved to (`chosen_key`), never for a divert.
"""
from ...store import copies
from ..select import named_by
from ..text import name_key


def line_keys_of(name, aliases=()):
    """The folded name keys a request line covers: its name and each alias (R5.2)."""
    return {name_key(name), *(name_key(a) for a in aliases)} - {""}


def mistaken(line_keys, chosen_key, by_request, legacy, included, other_line_keys=frozenset()):
    """Which earlier titles a resolved line makes mistaken (R5.2, R5.4). Returns `[{key, name, copies}]`.

    `line_keys`: the folded name keys of the line (its name and aliases, `line_keys_of`). `chosen_key`: the title
    the line now resolves to (never retired). `by_request`: the Titles whose `requested_as` is one of `line_keys`
    (`store.titles.by_request`). `legacy`: `[(key, name)]` of requested titles with no `requested_as`
    (`store.titles.requested_without_line`), matched by name. `included`: every profile `include` line
    (`profiles.included_lines`). `other_line_keys`: name keys of *other* request lines in this run, whose own
    earlier titles must not be swept up by this one.

    A title is mistaken when:
    - it is this line's own earlier title — by `requested_as` (the `by_request` route) or, for the import's titles,
      by a name key in `line_keys` (the `legacy` route);
    - its key is not `chosen_key` (the line's new, right answer);
    - R5.4: its `origin` is `requested`, no profile `include` names it, and its `requested_as` is not another
      line's (inherent on the `requested_as` route; checked by name on the `legacy` route)."""
    wanted = set(line_keys)
    out, seen = [], set()

    def add(title):
        if title["key"] in seen or title["key"] == chosen_key:
            return
        if title.get("origin") != "requested":
            return   # R5.4: only the requestor's own mistakes (the Classic catalogue is never touched)
        if named_by(title, included):
            return   # R5.4: a title a profile asks for by name is kept
        seen.add(title["key"])
        out.append({"key": title["key"], "name": title["name"], "copies": len(copies.of_title(title["key"]))})

    for title in by_request:   # found by requested_as: inherently this line's own (R5.2)
        add(title)
    for key, name in legacy:   # the import's titles with no requested_as, found by name (R5.2)
        if key == chosen_key or key in seen:
            continue
        if name_key(name) in wanted and name_key(name) not in other_line_keys:   # R5.4: not another line's by name
            add({"key": key, "name": name, "origin": "requested", "tvmaze_name": None})
    return out
