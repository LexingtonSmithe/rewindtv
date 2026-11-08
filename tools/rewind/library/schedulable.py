"""Whether a title has everything the scheduler reads (link-request design 7, back-office R3.8): the shared check
that holds Save in the back office and makes `save_one` refuse ("missing for the schedule: countries, rating").

It reads a title as `select` does (flat: `genres`, `countries`, `rating`…) or as the store saves it (its `labels`
block); `view` turns the one into the other. A test reads `select.passes_filters` so a new filter must be either
checked here or named in NOT_NEEDED with why.
"""
from .kinds import episodic
from .tags import RATINGS

KINDS = ("show", "film", "event")   # the kinds a title can be asked for as
FIELDS = ("kind", "genres", "first_shown_on", "countries", "year", "rating", "audience", "format", "copy")
# What select reads but a title may lack and still be scheduled: each has a meaning when missing.
NOT_NEEDED = {
    "animated": "read as a flag: missing is not animated",
    "completeness": "measured from the copies once saved, not given",
    "renown": "scored once saved; missing is 0, which only a min_renown channel minds",
}
WORDS = {"first_shown_on": "first shown on", "copy": "a playable copy"}


def view(title):
    """A title as select reads its labels: the store's `labels` block flattened, or the title as it is."""
    labels = title.get("labels")
    if not isinstance(labels, dict):
        return title
    names = lambda items, role=None: [i["name"] if isinstance(i, dict) else i for i in items or []  # noqa: E731
                                      if role is None or not isinstance(i, dict) or i.get("role", role) == role]
    return {**title, "genres": names(labels.get("genres"), "genre"), "countries": names(labels.get("countries")),
            "rating": labels.get("rating"), "audience": labels.get("audience"),
            "first_shown_on": labels.get("first_shown_on"), "format": labels.get("format"),
            "animated": labels.get("animated")}


def _has_year(t):
    """A year select can place it by: its own, else (with episodes) an episode's date or a season's year, else (a
    tape) its date."""
    if t.get("year"):
        return True
    if episodic(t.get("kind")):
        return any(e.get("aired") for e in t.get("episodes") or []) or any(s.get("year") for s in t.get("seasons") or [])
    return bool(t.get("date"))


def missing(title, has_copy):
    """The fields a title still lacks for the schedule, in FIELDS order ([] when it can be scheduled). `has_copy`:
    there's (or will be, once saved) a playable copy of it."""
    t = view(title)
    out = []
    if t.get("kind") not in KINDS:
        out.append("kind")
    if not t.get("genres"):
        out.append("genres")
    if episodic(t.get("kind")) and not t.get("first_shown_on"):
        out.append("first_shown_on")
    if not t.get("countries"):
        out.append("countries")
    if not _has_year(t):
        out.append("year")
    if t.get("rating") not in RATINGS:
        out.append("rating")
    if not t.get("audience"):
        out.append("audience")
    if episodic(t.get("kind")) and not t.get("format"):
        out.append("format")
    if not has_copy:
        out.append("copy")
    return out


def describe(fields):
    """"missing for the schedule: countries, rating" (or "" when nothing is)."""
    return "missing for the schedule: " + ", ".join(WORDS.get(f, f) for f in fields) if fields else ""
