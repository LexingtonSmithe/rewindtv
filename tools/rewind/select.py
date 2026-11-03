"""Selecting titles for a channel (design 6, task 30): which of the tagged catalogue's titles a channel's settings
let through. `select(channel, titles)` returns the qualifying titles; `plan` (task 32) turns those into a channel
plan the layout lays out. Years and which episodes come are task 31.

A channel's settings are a checked v2 channel (profile_v2): genres, exclude_genres, countries, first_shown_on,
format, audience, animated, min_completeness, min_renown, max_rating, include, exclude, and the rest. A setting left
out (None, or [] for a list) means no filter on it. A channel is built from the catalogue's tags, not from why a
title was once wanted (that list is the crawl's input, not a property of a title).
"""
import re

from .profiles import fold
from .tags import matches as genre_matches
from .text import norm

# A title line in include/exclude is the same syntax as a profile list line (profiles.parse_line): a name, other
# names after "|", years in brackets, an optional "series N". Here only the names matter (years and series are for
# task 31's episode picking); so we compare by folded name.


def name_keys(line):
    """The folded names a single include/exclude line matches, e.g. "Captain Planet | Captain Planet and the
    Planeteers (1990-1996)" -> {"captain planet", "captain planet and the planeteers"}. Years and "series N" are
    stripped; they steer episodes, not whether a title matches (task 31)."""
    line = re.sub(r"\s*\((\d{4})?\s*[-–]?\s*(\d{4})?\)\s*$", "", line.strip())   # trailing (years)
    line = re.sub(r"\s+series\s+\d+\s*$", "", line, flags=re.I)                  # "… series 7"
    return {norm(fold(part)) for part in line.split("|") if norm(fold(part))}


def title_names(title):
    """The folded names a title answers to: its own, and TVmaze's if different."""
    names = {norm(fold(title["name"]))}
    if title.get("tvmaze_name"):
        names.add(norm(fold(title["tvmaze_name"])))
    return names


def named_by(title, lines):
    """Whether any include/exclude line names this title."""
    wanted = title_names(title)
    return any(name_keys(line) & wanted for line in lines or [])


# ---------- the filters (design 6.2) ----------

# min_renown is "at least this consolidated score" (0–100: tag.score_renown, from pageviews and votes)


def passes_filters(title, ch):
    """Whether a title passes a channel's label filters (design 6.2): at least one of each chosen label, animated
    either way, and the minimum completeness and renown. Genres use tags.matches, so Sport takes Boxing;
    exclude_genres rules a title out even if genres let it in. Years are task 31."""
    if ch["exclude_genres"] and any(genre_matches(title, e) for e in ch["exclude_genres"]):
        return False
    if ch["genres"] and not any(genre_matches(title, e) for e in ch["genres"]):
        return False
    if ch["countries"] and not (set(title.get("countries") or []) & set(ch["countries"])):
        return False
    if ch["first_shown_on"] and title.get("first_shown_on") not in ch["first_shown_on"]:
        return False
    if ch["format"] and title.get("format") not in ch["format"]:
        return False
    if ch["audience"] and title.get("audience") not in ch["audience"]:
        return False
    if ch["animated"] is not None and bool(title.get("animated")) != ch["animated"]:
        return False
    if ch["min_completeness"] is not None and (title.get("completeness") or 0) < ch["min_completeness"]:
        return False
    if ch["min_renown"] is not None and ((title.get("renown") or {}).get("score") or 0) < ch["min_renown"]:
        return False
    return True


def select(ch, titles):
    """The titles a channel takes (design 6.2, 6.4): every title through the label filters, minus the named
    excludes, plus the named includes whatever the filters. A title with nothing to watch is kept only if it's an
    include (so it can be listed as coming). Channels are built from the tags, not from why a title was wanted.
    Years and episodes are task 31."""
    excluded = [t for t in titles if named_by(t, ch["exclude"])]
    kept = [t for t in titles
            if t not in excluded and passes_filters(t, ch) and watchable(t)]
    included = [t for t in titles if t not in excluded and named_by(t, ch["include"])]
    seen = {t["key"] for t in kept}
    return kept + [t for t in included if t["key"] not in seen]


def watchable(title):
    """Whether there's a copy of it to play: its show episodes, or a film/segment copy. Measured by `tag` as
    `available`/`episodes_available`; an include may still be listed with nothing (handled in `select`)."""
    if title["kind"] == "show":
        return bool(title.get("episodes_available"))
    return bool(title.get("available") or title.get("copies"))
