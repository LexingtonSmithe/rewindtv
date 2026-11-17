"""Selecting titles for a channel (design 6, task 30): which of the tagged catalogue's titles a channel's settings
let through. `select(channel, titles)` returns the qualifying titles; `plan` (task 32) turns those into a channel
plan the layout lays out. Years and which episodes come are task 31.

A channel's settings are a checked v2 channel (profile_v2): genres, exclude_genres, countries, first_shown_on,
format, audience, animated, min_completeness, min_renown, max_rating, include, exclude, and the rest. A setting left
out (None, or [] for a list) means no filter on it. A channel is built from the catalogue's tags, not from why a
title was once wanted (that list is the crawl's input, not a property of a title).
"""
import re

from .kinds import episodic
from .tags import RATINGS
from .tags import matches as genre_matches
from .text import fold, norm

# A title line in include/exclude is the same syntax as a profile list line (request_list.parse_line): a name, other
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
    """Whether a title passes a channel's label filters (design 6.2): `why_not` finds nothing to turn it away."""
    return why_not(title, ch) is None


def _years(years):
    lo, hi = years
    return f"years {lo}–{hi}" if lo is not None and hi is not None else f"years from {lo}" if lo is not None \
        else f"years to {hi}"


def why_not(title, ch):
    """The first of a channel's label filters a title fails, as a short phrase for the back office ("genre", "years
    1990–2005"), or None if it passes them all (design 6.2, back-office R3.9). At least one of each chosen label,
    animated either way, the minimum completeness and renown, then the years. Genres use tags.matches, so Sport
    takes Boxing; exclude_genres rules a title out even if genres let it in. first_shown_on, format and
    min_completeness apply to titles with episodes (shows and events, link-request design 11) alone: a film or
    segment carries none of these (store.titles.catalogue_titles only sets them on a show or event), so they must not rule one
    out — they'd drop every film. An event's first shown on is what the Sport channel filters on (link-request
    R2b.7). `passes_filters` is this being None, so the two can't disagree."""
    if ch["exclude_genres"] and any(genre_matches(title, e) for e in ch["exclude_genres"]):
        return "genre left out"
    if ch["genres"] and not any(genre_matches(title, e) for e in ch["genres"]):
        return "genre"
    if ch["countries"] and not (set(title.get("countries") or []) & set(ch["countries"])):
        return "country"
    if ch["first_shown_on"] and episodic(title["kind"]) and title.get("first_shown_on") not in ch["first_shown_on"]:
        return "first shown on"
    if ch["format"] and episodic(title["kind"]) and title.get("format") not in ch["format"]:
        return "format"
    if ch["audience"] and title.get("audience") not in ch["audience"]:
        return "audience"
    if ch["animated"] is not None and bool(title.get("animated")) != ch["animated"]:
        return "animated" if ch["animated"] is False else "not animated"
    if (ch["min_completeness"] is not None and episodic(title["kind"])
            and (title.get("completeness") or 0) < ch["min_completeness"]):
        return f"completeness under {ch['min_completeness']}"
    if ch["min_renown"] is not None and ((title.get("renown") or {}).get("score") or 0) < ch["min_renown"]:
        return f"renown under {ch['min_renown']}"
    if not qualifies_by_year(title, ch["years"], ch["years_mode"]):
        return _years(ch["years"])
    return None


def why_not_shown(title, ch):
    """Why a channel wouldn't show a title, for the back office's review (R3.9): its films setting first, which the
    plan applies (a `films: only` channel shows nothing but films, a `films: no` one no films), then `why_not`'s label
    filters. None if the channel would take it. (`select` leaves the films setting to the plan, as it always has.)
    The named lists go as `select` has them: an exclude rules a title out, and an include takes it whatever the
    labels say (an includes-only channel, `exclude_genres: ["All"]`, takes nothing else)."""
    if ch.get("films") == "only" and title["kind"] != "film":
        return "films only"
    if ch.get("films") == "no" and title["kind"] == "film":
        return "no films"
    if named_by(title, ch.get("exclude")):
        return "left out by name"
    if named_by(title, ch.get("include")):
        return None
    return why_not(title, ch)


def select(ch, titles):
    """The titles a channel takes (design 6.2, 6.4): every title through the label filters, minus the named
    excludes, plus the named includes whatever the filters. A title with nothing to watch is kept only if it's an
    include (so it can be listed as coming). An empty genres list is simply "no genre constraint"; a channel
    declares itself includes-only by `exclude_genres: ["All"]`, which rules every title out by filter and leaves
    only its named includes (the owner's rule: intent declared, not guessed). Channels are built from the tags, not
    from why a title was wanted. Years and episodes are task 31."""
    excluded = [t for t in titles if named_by(t, ch["exclude"])]
    kept = [t for t in titles if t not in excluded and passes_filters(t, ch) and watchable(t)]
    included = [t for t in titles if t not in excluded and named_by(t, ch["include"])]
    seen = {t["key"] for t in kept}
    return kept + [t for t in included if t["key"] not in seen]


def watchable(title):
    """Whether there's a copy of it to play: its episodes (a show's or an event's), or a film/segment copy.
    Measured by `tag` as `available`/`episodes_available`; an include may still be listed with nothing (handled in
    `select`)."""
    if episodic(title["kind"]):
        return bool(title.get("episodes_available"))
    return bool(title.get("available") or title.get("copies"))


# ---------- years and episodes (design 6.3, 6.5, task 31) ----------

def year_of(date):
    try:
        return int((date or "")[:4])
    except (TypeError, ValueError):
        return None


def in_years(year, years):
    """Whether a year is within a channel's [from, to] (either end may be None: open)."""
    lo, hi = years
    return (lo is None or (year is not None and year >= lo)) and (hi is None or (year is not None and year <= hi))


def seasons_in_range(title, years, mode):
    """Which of a show's regular seasons a channel takes (R2.2, design 6.3). A show qualifies if any season began in
    range; then the mode says which of the others come: exclusive none, inclusive both sides, inclusive-pre the
    earlier ones too, inclusive-post the later ones too. Returns the set of season numbers, or None when there's no
    range (take them all)."""
    if years is None:
        return None
    regular = [s for s in title.get("seasons", []) if s["number"]]
    in_range = {s["number"] for s in regular if in_years(s.get("year"), years)}
    if not in_range:
        return set()   # nothing began in range: the show doesn't qualify (checked by `qualifies_by_year`)
    lo, hi = years
    keep = set(in_range)
    for s in regular:
        y = s.get("year")
        before = lo is not None and y is not None and y < lo
        after = hi is not None and y is not None and y > hi
        if before and mode in ("inclusive", "inclusive-pre"):
            keep.add(s["number"])
        if after and mode in ("inclusive", "inclusive-post"):
            keep.add(s["number"])
    return keep


def qualifies_by_year(title, years, mode):
    """Whether a title is in a channel's years at all (design 6.3): a show with a season begun in range; an event
    with an episode that took place in range (its one season can span decades: World Cup classics, 1966–2002); a
    film or segment by its year/date. No range: always."""
    if years is None:
        return True
    if title["kind"] == "show":
        return bool(seasons_in_range(title, years, mode))
    if title["kind"] == "event":
        return any(in_years(event_year(e, title), years) for e in title.get("episodes", []) if not e.get("special"))
    when = title.get("year") or year_of(title.get("date"))
    return in_years(when, years) if when is not None else False


def event_year(episode, title):
    """The year an event's episode took place: its date, else the event's own year."""
    return year_of(episode.get("aired")) or title.get("year")


def event_episode_in(year, years, mode):
    """Whether an event's episode of `year` is one a channel takes, by its years mode (as seasons are for a show):
    exclusive only in range, inclusive-pre also before it, inclusive-post also after it, inclusive any (the event
    qualifying at all is `qualifies_by_year`'s). An undated episode of an undated event comes only with no range."""
    if years is None or mode == "inclusive":
        return True
    if year is None:
        return False
    lo, hi = years
    return (lo is None or year >= lo or mode == "inclusive-pre") and (hi is None or year <= hi or mode == "inclusive-post")


def episodes_for(title, ch):
    """A show's episodes for a channel, in order (design 6.5): each kept season's episodes (TVmaze order, then the
    unmatched in today's order), specials only if `specials`, nothing rated above `max_rating`, and for a soap only
    the episodes aired in the channel's years whatever the mode (R3.10); for an event (one season of matches,
    races or nights) each episode by its own date and the mode. Only episodes with a copy to watch."""
    soap = "Soap" in (title.get("genres") or [])
    event = title["kind"] == "event"
    keep = None if soap or event else seasons_in_range(title, ch["years"], ch["years_mode"])
    cap = RATINGS.index(ch["max_rating"]) if ch.get("max_rating") else None
    floor = RATINGS.index(ch["min_rating"]) if ch.get("min_rating") else None
    out = []
    for e in title.get("episodes", []):
        if not e.get("available"):
            continue
        if e.get("special") and not ch["specials"]:
            continue
        if not e.get("special"):
            if keep is not None and e["season"] not in keep:
                continue
            if soap and ch["years"] and not in_years(year_of(e.get("aired")), ch["years"]):
                continue
            if event and not event_episode_in(event_year(e, title), ch["years"], ch["years_mode"]):
                continue
        if cap is not None and _too_strong(e, title, cap):
            continue
        if floor is not None and _too_weak(e, title, floor):
            continue
        out.append(e)
    return out


def effective_rating(episode, title):
    """An episode's effective rating by the precedence episode -> season -> show (design 6). None if none is set."""
    season = next((s for s in title.get("seasons", []) if s["number"] == episode["season"]), {})
    return episode.get("rating") or season.get("rating") or title.get("rating")


def _too_strong(episode, title, cap):
    """Whether an episode is rated above the channel's cap: its own rating, else its season's, else the show's."""
    rating = effective_rating(episode, title)
    return rating in RATINGS and RATINGS.index(rating) > cap


def _too_weak(episode, title, floor):
    """The mirror of _too_strong: whether an episode is rated below the channel's min_rating floor. An unrated
    episode (effective rating not in RATINGS) is kept, matching _too_strong — the band is about known ratings, not
    treating "unknown" as too weak."""
    rating = effective_rating(episode, title)
    return rating in RATINGS and RATINGS.index(rating) < floor
