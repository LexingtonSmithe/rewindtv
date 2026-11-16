"""Resolving a requested name to a title: which TVmaze show or TMDB film it is, and a show's seasons and episodes.
The rules (`choose_tvmaze`, `choose_tmdb_film` ...) are the match command's, kept; `resolve` is the requestor's way in
(a name and its year hint -> one confident title, or a reason it was diverted). See sources.tvmaze and sources.tmdb
for the lookups.
"""
import re
from concurrent.futures import ThreadPoolExecutor

from ..progress import say
from ..request_list import YEARS, tag_of
from ..sources.fetch import Unavailable
from ..sources.tmdb import tmdb_find, tmdb_search_movie, tmdb_search_tv
from ..sources.tvmaze import tvmaze_search, tvmaze_show
from ..text import name_key
from .screen import episode_words, is_numeral

RESOLVE_VERSION = "1"   # the rules stamp stored with a resolved title (foundations R13)

LATEST_ERA_START = 2008   # with no upload years to go on, the version that began by then (the original, not a reboot)
YEAR_SLACK = 1            # a show may premiere the year after an upload's year says (a pilot, a date read wrong)


def began(show):
    try:
        return int((show.get("premiered") or "")[:4])
    except ValueError:
        return None


def ended(show):
    try:
        return int((show.get("ended") or "")[:4])
    except ValueError:
        return None


def listed_name(show):
    """A TVmaze name as compared: without a year in brackets ("Top Gear (1977)" is Top Gear), and "The" optional
    (TVmaze's "Adventures of Sonic the Hedgehog" is The Adventures of Sonic the Hedgehog)."""
    return compared(re.sub(r"\s*\((19|20)\d\d\)\s*$", "", show.get("name") or ""))


def compared(name):
    """A programme's name as compared with TVmaze's: folded, and without a leading "The"."""
    return re.sub(r"^the ", "", name_key(name))


# A longer name that's the same programme: the name, then a subtitle ("Digimon: Digital Monsters", "Captain Planet
# and the Planeteers", "A History of Britain by Simon Schama"), not another programme ("Bargain Hunt Famous Finds")
SUBTITLE = re.compile(r"^\s*(:|-|–|and the\b|by\b|with\b)", re.I)


def is_subtitled(name, show):
    raw = show.get("name") or ""
    for cut in range(1, len(raw) + 1):   # the shortest start of the listed name that is the programme's name
        if name_key(raw[:cut]) == name_key(name) and (cut == len(raw) or not raw[cut].isalnum()):
            return bool(SUBTITLE.match(raw[cut:]))
    return False


def choose_tvmaze(name, years, hand=None, search=tvmaze_search, country=None):
    """Which TVmaze show a programme is: (show or None, how). `years` are its uploads' years; `country` the one its
    version should be from, where known (GB for Classic's programmes).

    The same name first ("exact"), else the name with a subtitle ("loose": Captain Planet -> Captain Planet and the
    Planeteers). Of those that began by the latest upload year: the one whose run covers most of the uploads' years
    (Antiques Roadshow's 1979 BBC run, not the 1997 American one), then from the right country, then the one that began
    closest to the earliest (DuckTales from 1987, not 2017). With no years, the earliest that began by 2008, from the
    right country first. A hand correction wins."""
    if hand and "tvmaze" in hand:
        if hand["tvmaze"] is None:
            return None, "hand"
        found = [s for s in search(name) if s["id"] == hand["tvmaze"]]
        return (found[0] if found else {"id": hand["tvmaze"], "name": name}), "hand"
    found = search(name)
    key = compared(name)
    exact = [s for s in found if listed_name(s) == key]
    loose = [s for s in found if s not in exact and is_subtitled(name, s)]
    for how, shows in (("exact", exact), ("loose", loose)):
        dated = [s for s in shows if began(s)]
        foreign = lambda s: bool(country) and s.get("country") not in (None, country)   # noqa: E731
        if years:
            lo, hi = min(years), max(years)
            def covers(s):
                return sum(1 for y in years if began(s) - YEAR_SLACK <= y <= (ended(s) or 9999))

            # (one whose run covers none of the uploads' years is another version: Crossroads' 1964 run for uploads
            # of the 2001 revival, which TVmaze doesn't have)
            fits = [s for s in dated if began(s) <= hi + YEAR_SLACK and covers(s)]
            if fits:
                return min(fits, key=lambda s: (-covers(s), foreign(s), abs(began(s) - lo), began(s))), how
        else:
            early = [s for s in dated if began(s) <= LATEST_ERA_START]
            if early:
                return min(early, key=lambda s: (foreign(s), began(s))), how
    # Uploaders add what the listings leave off: "Spider-Man: The Animated Series" is TVmaze's 1994 "Spider-Man"
    plain = GENERIC_SUFFIX.sub("", name)
    if plain != name and plain.strip():
        show, how = choose_tvmaze(plain, years, None, search, country)
        return show, ("loose" if show else "none")
    return None, "none"


GENERIC_SUFFIX = re.compile(r"\s*[:\-–]?\s*\bthe (animated |cartoon |tv |television )?series$"
                            r"|\s*\((animated |cartoon |tv |television )?series\)$", re.I)


def choose_tmdb(show, name, years, hand=None):
    """The TMDB id for a programme: by hand, through TVmaze's TheTVDB or IMDb id, else by name and first year."""
    if hand and "tmdb" in hand:
        return hand["tmdb"]
    try:
        externals = (show or {}).get("externals") or {}
        for source, key in (("tvdb_id", "thetvdb"), ("imdb_id", "imdb")):
            if externals.get(key):
                found = tmdb_find(externals[key], source)
                if found:
                    return found["id"]
        year = began(show) if show else (min(years) if years else None)
        names = {compared(name)} | ({listed_name(show)} if show else set())
        for r in tmdb_search_tv(name, year):
            if compared(r["name"]) in names:
                return r["id"]
        # Once more without the year: TMDB's first air date can be a year out from TVmaze's (a pilot, a repeat)
        if year:
            for r in tmdb_search_tv(name):
                first = year_of(r.get("first_air_date"))
                if compared(r["name"]) in names and first and abs(first - year) <= YEAR_SLACK:
                    return r["id"]
    except Unavailable:
        pass
    return None


# ---------- films ----------

def film_key(title):
    """A film title as compared: folded, without a leading "The" ("Pit and the Pendulum" is The Pit and the Pendulum)."""
    return re.sub(r"^the ", "", name_key(title))


def film_titles(r):
    return {film_key(r.get("title")), film_key(r.get("original_title"))} - {""}


# What uploaders put after a film's name: the copy, the cut, a rating, the cast
FILM_CUT = re.compile(r"\s+[:•]\s+|\s+[-–]\s+|★|\bCC:")
FILM_JUNK = re.compile(r"\b(widescreen|high quality( print)?|quality|mpeg|full|uncut|theatrical|dc|remastered|"
                       r"english( dubbed| hard sub| full)?|dvd\s*rip|dvdrip\w*|blu\s*ray|ntsc|h264|aac|rarbg|"
                       r"criterion collection|public domain|with commentary)\b.*$", re.I)
FILM_PREFIXES = 4   # at most this many shorter searches, a word off the end each time, for a cast list after the name


def film_clean(title):
    """An upload's film title without the junk after the name: "Touch Of Satan WIDESCREEN" is Touch Of Satan."""
    t = title.replace(".", " ") if title.count(".") >= 3 else title   # "Kitten.With.A.Whip"
    t = FILM_CUT.split(t)[0]
    return re.sub(r"\s+", " ", FILM_JUNK.sub("", t)).strip(" ,.-")


def film_queries(title):
    """What to search TMDB for, in order: the upload's title as it is, then cleaned of junk after the name, then the
    alternatives in it ("Hang Up, The, Sweet Trash": The Hang Up, Sweet Trash; "City of the Dead/Horror Hotel")."""
    t = film_clean(title)
    out = [title, t]
    for alt in t.split("/"):
        parts = [p.strip() for p in alt.split(",") if p.strip()]
        out.append(parts[0] if parts else alt)
        if len(parts) > 1:
            rest = parts[1:]
            if re.match(r"the\b", rest[0], re.I):   # "Devil's Nightmare, The"; "Ravager, The Pierre Agostino…"
                out.append(f"The {parts[0]}")
                rest = rest[1:] if rest[0].lower() == "the" else rest
            out += rest[:1]
    seen, queries = set(), []
    for q in out:
        if len(film_key(q)) > 1 and name_key(q) not in seen:
            seen.add(name_key(q))
            queries.append(q)
    return queries


def pick_film(found, keys, year):
    """The nearest-year film in `found` whose title is one of `keys` ("exact"), else one that a key starts with
    ("loose"): within a year of `year`, or with no year the earliest of an exact title."""
    dated = [r for r in found if year_of(r.get("release_date"))]
    if not year:
        same = [r for r in dated if film_titles(r) & keys]
        return (min(same, key=lambda r: year_of(r["release_date"]))["id"], "exact") if same else None
    near = [r for r in dated if abs(year_of(r["release_date"]) - year) <= 1]
    for how, fits in (("exact", lambda r: film_titles(r) & keys),
                      ("loose", lambda r: any(k.startswith(t + " ") for t in film_titles(r) for k in keys))):
        ok = [r for r in near if fits(r)]
        if ok:
            return min(ok, key=lambda r: abs(year_of(r["release_date"]) - year))["id"], how
    return None


FAR_YEARS = 5   # an upload's year that's this far out still finds the one film of exactly its title ("far")


def choose_tmdb_film(title, year, hand=None, search=None):
    """The TMDB film an upload is: (id or None, how). Searched in its year first, then at all, for the upload's title
    and then the cleaned ones of film_queries; with a year, also for shorter starts of the cleaned title.

    "exact": the same title, English or original (folded, "The" optional), released within a year of the upload's,
    the nearest (Zulu 1964, not 2013's). "loose": with a year that close, a TMDB title the upload's starts with ("A
    Boy and His Dog" for "A Boy And His Dog Full"). With no year, the earliest of that exact title. "far": the one film
    of exactly the upload's own title, up to FAR_YEARS out (Creepshow 2, uploaded as 1983). A hand correction wins."""
    if hand and "tmdb" in hand:
        return hand["tmdb"], "hand"
    search = search or tmdb_search_movie   # (looked up when called, so a stand-in for the source reaches it too)
    queries = film_queries(title)
    first = []
    for q in queries:
        found = (search(q, year) if year else []) + search(q)
        first = first or found
        got = pick_film(found, {film_key(title), film_key(q)}, year)
        if got:
            return got
    if year:
        # "Portrait In Black Lana Turner, Anthony Quinn": Portrait In Black Lana, Portrait In Black…
        words_ = film_clean(title).split("/")[0].split(",")[0].split()
        for n in range(len(words_) - 1, max(1, len(words_) - 1 - FILM_PREFIXES), -1):
            q = " ".join(words_[:n])
            got = pick_film(search(q, year), {film_key(title)} | {film_key(c) for c in queries[1:]}, year)
            if got and got[1] == "loose":   # the shorter title must be the start of the upload's
                return got
        same = {r["id"]: r for r in first if film_key(title) in film_titles(r) and year_of(r.get("release_date"))}
        if len(same) == 1:
            r = next(iter(same.values()))
            if abs(year_of(r["release_date"]) - year) <= FAR_YEARS:
                return r["id"], "far"
    return None, "none"


MATCH_ORDER = ("hand", "exact", "loose", "far", "none")   # a film found several ways is shown as the surest


# ---------- seasons and episodes ----------

def decade(year):
    """1987 -> "80s", 2004 -> "00s", 2012 -> "10s"."""
    return f"{year // 10 % 10}0s" if year else None


def year_of(date):
    try:
        return int((date or "")[:4])
    except ValueError:
        return None


def listing(tv):
    """A TVmaze show's seasons and episodes, as stored. Regular episodes keep their season and number. Specials (TVmaze
    gives them the season they aired in and no number) go in season 0, numbered in the order they aired, each keeping
    the season it aired in. A season's first_aired is its first regular episode's air date (else TVmaze's premiere)."""
    regular, seen = [], set()
    for e in tv["episodes"]:
        if e.get("type", "regular") == "regular" and e.get("season") and e.get("number"):
            if (e["season"], e["number"]) in seen:
                continue   # (TVmaze lists a few twice under one number: the first stands)
            seen.add((e["season"], e["number"]))
            regular.append(e)
    specials = [e for e in tv["episodes"] if e not in regular and not (
        e.get("type", "regular") == "regular" and e.get("season") and e.get("number"))]
    episodes = [{"season": e["season"], "number": e["number"], "title": e.get("name"), "aired": e.get("airdate"),
                 "tvmaze": e["id"], "summary": e.get("summary")} for e in regular]
    specials.sort(key=lambda e: (e.get("airdate") is None, e.get("airdate") or "", e["id"]))
    episodes += [{"season": 0, "number": i, "title": e.get("name"), "aired": e.get("airdate"), "tvmaze": e["id"],
                  "summary": e.get("summary"), "special": True, "aired_in_season": e.get("season"), "special_kind": e.get("type")}
                 for i, e in enumerate(specials, 1)]
    premieres = {s["number"]: s.get("premiered") for s in tv.get("seasons", [])}
    seasons = []
    for number in sorted({e["season"] for e in episodes}):
        dates = sorted(e["aired"] for e in episodes if e["season"] == number and e["aired"])
        first = dates[0] if dates else premieres.get(number)
        seasons.append({"number": number, "first_aired": first, "year": year_of(first), "decade": decade(year_of(first)),
                        "episodes_listed": sum(1 for e in episodes if e["season"] == number),
                        **({"specials": True} if number == 0 else {})})
    return seasons, episodes


def show_years(seasons):
    """A show's first and last years and its decades, from its regular seasons."""
    years = sorted(s["year"] for s in seasons if s["number"] and s["year"])
    decades = list(dict.fromkeys(decade(y) for y in years))   # in order, each once: ["80s", "90s"]
    return ([years[0], years[-1]] if years else None), decades


def matched_show(name, tv, tmdb, how):
    """The shows row for a programme matched to TVmaze show `tv`, with its seasons and episodes."""
    seasons, episodes = listing(tv)
    years, decades = show_years(seasons)
    show = {"key": f"tvmaze:{tv['id']}", "kind": "show", "name": name, "year": years[0] if years else began(tv),
            "tvmaze": tv["id"], "tmdb": tmdb, "matched": how, "tvmaze_name": tv.get("name"), "years": years,
            "decades": decades, "tvmaze_type": tv.get("type"), "tvmaze_genres": tv.get("genres", []),
            "network": tv.get("network"), "country": tv.get("country"), "language": tv.get("language"),
            "runtime": tv.get("runtime"), "summary": tv.get("summary"), "link": tv.get("url")}
    return show, seasons, episodes


def unmatched_show(name, years, tmdb=None):
    """The row for a programme not on TVmaze (a hand-matched one, or a name TVmaze lacks): no seasons or episodes,
    its year the earliest the hint gives."""
    first = min(years) if years else None
    return {"key": f"name:{name_key(name)}", "kind": "show", "name": name, "year": first, "tvmaze": None,
            "tmdb": tmdb, "matched": "none", "years": None}, [], []


# ---------- resolving a name ----------


def match_one(prog, hand=None, refresh=False):
    """Resolve one programme to TVmaze (and TMDB): (show, seasons, episodes). Raises Unavailable if TVmaze can't be
    asked now. `prog` is {"name", "years", "british"}."""
    name = prog["name"]
    tv, how = choose_tvmaze(name, prog["years"], hand, search=lambda n: tvmaze_search(n, refresh),
                            country="GB" if prog.get("british") else None)
    full = tvmaze_show(tv["id"], refresh) if tv else None
    tmdb = choose_tmdb(full, name, prog["years"], hand)
    if full:
        show, seasons, episodes = matched_show(name, full, tmdb, how)
    else:
        show, seasons, episodes = unmatched_show(name, prog["years"], tmdb)
        if how == "hand":
            show["matched"] = "hand: not on TVmaze"
    return show, seasons, episodes


def to_title(row, episodes, entry_name, stamp):
    """The store's Title for a resolved `row` (a show's or film's, as built above) and its `episodes`: provenance of
    a request (`origin`, `requested_at`, `requested_as`, `links_checked_at`) is set by the caller."""
    kind = row["kind"]
    out = {"key": row["key"], "kind": kind, "name": row["name"], "year": row.get("year"),
           "summary": row.get("summary"), "language": row.get("language"), "origin": "discovered",
           "requested_at": None, "requested_as": name_key(entry_name), "links_checked_at": None,
           "labels": None, "renown": None, "stamps": {"resolve": stamp, "tag": None, "renown": None}}
    if kind == "show":
        years = row.get("years") or []
        out.update(tvmaze_id=row.get("tvmaze"), tmdb_id=row.get("tmdb"), tvmaze_name=row.get("tvmaze_name"),
                   tvmaze_type=row.get("tvmaze_type"), network=row.get("network"), runtime=row.get("runtime"),
                   link=row.get("link"), matched=row.get("matched"),
                   first_year=years[0] if years else None, last_year=years[-1] if years else None,
                   episodes=[{"season_number": e["season"], "episode_number": e["number"], "title": e.get("title"),
                              "aired": e.get("aired"), "tvmaze_id": e.get("tvmaze"), "special": bool(e.get("special")),
                              "special_listed": bool(e.get("special")), "special_kind": e.get("special_kind"),
                              "aired_in_season": e.get("aired_in_season"), "summary": e.get("summary")}
                             for e in episodes])
    else:
        out.update(tmdb_id=row.get("tmdb"), release_year=row.get("year"), runtime=row.get("runtime"),
                   matched=row.get("matched"))
    return out


def year_hint(entry):
    """The list line's year hint as a (lo, hi) window, or None when the line carried no year. parse_line gives a
    bare line the default YEARS window, which says nothing about the title's era — treat that as "no hint" so a
    bare name is resolved with no year to narrow it (and so diverts more readily, which is correct for TV)."""
    years = entry.get("years")
    return None if not years or tuple(years) == tuple(YEARS) else (years[0], years[1])


def in_era(lo, hi, start, end):
    """Whether a run `start`–`end` sits in the hinted window `lo`–`hi` (with the usual year's slack). With no
    window, a run counts as in-era when it began by the era the tool cares about (LATEST_ERA_START): this mirrors
    choose_tvmaze's no-years branch, so a bare name's contenders are the originals, not every later reboot."""
    if start is None:
        return False
    if lo is None:
        return start <= LATEST_ERA_START
    return start <= hi + YEAR_SLACK and (end or 9999) >= lo - YEAR_SLACK


def is_sibling(name, title):
    """Whether `title` is a franchise sibling of `name` (franchise-matching R1): it starts with the requested name,
    literally ("The" not dropped: "The Red Dwarf" is no sibling of Red Dwarf), followed by more words, however
    separated — "Yu-Gi-Oh! Duel Monsters", "Yu-Gi-Oh! GX", "Yu-Gi-Oh! The Movie" for "Yu-Gi-Oh!"."""
    key = name_key(name)
    other = name_key(re.sub(r"\s*\((19|20)\d\d\)\s*$", "", title or ""))
    return bool(key) and other != key and other.startswith(key + " ")


# Words too common to tie a listing to a name on their own (the back office's widened find)
FUNCTION_WORDS = frozenset("a an and at by for from in of on or the to with".split())


def holds_name(key, other):
    """Whether the folded name `other` holds `key` as whole words, anywhere ("the fool of the world and the flying
    ship" holds "fool of the world")."""
    return bool(key) and re.search(rf"\b{re.escape(key)}\b", other) is not None


def shares_word(key, other):
    """Whether the folded names share a word that isn't a function word ("thomas and friends" and "thomas the tank
    engine" share "thomas")."""
    return bool((set(key.split()) & set(other.split())) - FUNCTION_WORDS)


def show_candidates(name, window, search, widen=False):
    """The TVmaze shows that plausibly are `name`, in the hinted era, their run overlapping the window: the same name
    ("exact"), the name plus a subtitle ("loose"), or any other franchise sibling (a show whose name starts with the
    requested one: R1.1). Each as {name, year, end, country, id, source, exact, sibling}: `exact` is True when the
    listed name IS the requested name; `sibling` when it is a longer one starting with it (subtitled or not), so
    the caller can tell a franchise from a single show. Built on choose_tvmaze's own name heuristics (listed_name /
    is_subtitled), not a reimplementation.

    `widen` (the back office's find, where the owner picks): also, loose, a show whose name holds the requested one as
    whole words anywhere ("Gene Roddenberry's Andromeda" for "Andromeda"), or that TVmaze found and shares a word
    with it beyond function words (TVmaze finds "Thomas & Friends" for "Thomas the Tank Engine" by its other names).
    Never for a confident match."""
    lo, hi = window if window else (None, None)
    key = re.sub(r"^the ", "", name_key(name))
    out = []
    for s in search(name):
        exact = listed_name(s) == key
        subtitled = is_subtitled(name, s)
        sibling = not exact and (subtitled or is_sibling(name, s.get("name")))
        holds = widen and (holds_name(key, listed_name(s)) or shares_word(key, listed_name(s)))
        if (exact or subtitled or sibling or holds) and in_era(lo, hi, began(s), ended(s)):
            out.append({"name": s.get("name"), "year": began(s), "end": ended(s), "country": s.get("country"),
                        "id": s["id"], "source": "tvmaze", "exact": exact, "sibling": sibling,
                        "subtitled": subtitled})
    return out


def film_candidates(name, window, search, widen=False):
    """The TMDB films that plausibly are `name`, in the hinted era: the same title (English or original, "The"
    optional), released inside the window. Each as {name, year, id, source, exact}. Mirrors choose_tmdb_film's
    year-filter confidence — one survivor is confident (R2b.2) — over all of film_queries' cleaned titles. `exact`
    is True when a TMDB title matches the requested name *literally* ("The" included: "Fargo" is exact, "The Red
    Dwarf" for a request of "Red Dwarf" is only loose), so an exact cross-kind show can be told from a weaker
    "The"-away film of the same stem (R2b.5).

    `widen` (the back office's find, where the owner picks): also, loose, a film whose title holds the requested name
    as whole words anywhere ("The Fool of the World and the Flying Ship" for "Fool of the World"). Never for a
    confident match."""
    lo, hi = window if window else (None, None)
    key = compared(name)
    wanted = {film_key(name)} | {film_key(q) for q in film_queries(name)}
    literal = {name_key(name)} | {name_key(q) for q in film_queries(name)}
    seen, out = set(), []
    for q in film_queries(name):
        for r in search(q):
            rid = r["id"]
            yr = year_of(r.get("release_date"))
            if rid in seen or yr is None:
                continue
            # A franchise film (R1.4): its title starts with the name ("Yu-Gi-Oh! The Movie"), in the era
            sibling = any(is_sibling(name, t) for t in (r.get("title"), r.get("original_title")))
            holds = widen and any(holds_name(key, name_key(t)) for t in (r.get("title"), r.get("original_title")))
            if not (film_titles(r) & wanted) and not sibling and not holds:
                continue
            if lo is None and sibling and not (film_titles(r) & wanted) and yr > LATEST_ERA_START:
                continue   # a bare name's franchise films are the era's, as its shows are (in_era)
            if lo is None or lo - 1 <= yr <= hi + 1:
                seen.add(rid)
                exact = bool({name_key(r.get("title")), name_key(r.get("original_title"))} & literal)
                out.append({"name": r.get("title"), "year": yr, "end": yr, "id": rid, "source": "tmdb",
                            "exact": exact, "sibling": sibling and not exact, "subtitled": False})
    return out


def covers(cand, window):
    """Whether a candidate's run covers every year of the hinted window (with the usual year's slack): how a year
    hint settles a franchise name on one series (R1.3: "Yu-Gi-Oh! (2000-2006)" is Duel Monsters, not GX)."""
    lo, hi = window
    start, end = cand.get("year"), cand.get("end") or 9999
    return start is not None and start <= lo + YEAR_SLACK and end >= hi - YEAR_SLACK


def build_show(name, window, hand, refresh):
    """Build the one confident show from TVmaze (match_one picks that version). (title, seasons, episodes) or
    (None, [], []) when TVmaze can't be turned into a title."""
    title, seasons, episodes = match_one(
        {"name": name, "years": set(window) if window else set(), "british": False}, hand, refresh)
    if title and title.get("tvmaze"):
        return title, seasons, episodes
    return None, [], []


def build_film(name, window, cand, hand, pinned=False):
    """Build the one confident film title from its TMDB candidate (year-filter confidence, R2b.2). `pinned`: the
    candidate was settled by the line's release year (request-kind-tag R2.7), so it is taken as it is."""
    tmdb, how = (None, None) if pinned else choose_tmdb_film(name, window[1] if window else None, (hand or {}))
    if how != "hand" and tmdb != cand["id"]:
        # The candidate is the film the resolve settled on, and its year is the one stored. A second, name-only pick
        # may land on another film of the name, any year (with no year, the earliest: "Dark Star" 1974 became 1919's
        # "The Dark Star", Charade 1963 the 1953 one), so only a hand pin overrides it.
        tmdb, how = cand["id"], "exact"
    return {"key": f"tmdb-film:{tmdb}", "kind": "film", "name": name, "year": cand["year"], "tvmaze": None,
            "tmdb": tmdb, "matched": how}


class AutoPick(tuple):
    """What `_resolve` returns in the confirm slot when a franchise auto-pick fired (R1.6): the picked show
    candidate and the names of the same-name siblings it passed over. A distinct type so the requestor can tell it
    from the cross-kind `(picked, passed_over)` confirm and log it with the sibling list (write_autopick)."""
    __slots__ = ()

    def __new__(cls, pick, passed):
        return super().__new__(cls, (pick, passed))

    @property
    def pick(self):
        return self[0]

    @property
    def passed(self):
        return self[1]


def autopick(pick, passed):
    return AutoPick(pick, passed)


def resolve(entry, hand=None, refresh=False):
    """Resolve a requested name, or divert it: see `_resolve`. A resolved title's row also carries its `family`
    (title-matching R2.1): the shared name and the siblings found by the same searches, for find and screen.

    For a tagged line (request-kind-tag R2) the other kind's candidates were set aside, not decided on. A resolved
    row then carries `passed_kind`: the other kind's exact in-era match, if there was one (R4.1). A divert's
    candidates take the other kind's too, each marked `other`, so the divert file can show what the tag passed by
    (R2.3)."""
    seen = {"shows": [], "films": [], "other": []}
    out = _resolve(entry, hand, refresh, seen)
    if out[0]:
        out[0]["family"] = family(entry, out[0], seen, [e.get("title") for e in out[2] or []])
        passed = next((c for c in seen["other"] if c["exact"]), None)
        if passed:
            out[0]["passed_kind"] = passed
    elif out[4] and seen["other"]:
        reason, candidates = out[4]
        out = (*out[:4], (reason, candidates + [{**c, "other": True} for c in seen["other"]]), out[5])
    return out


def strip_year(name):
    return re.sub(r"\s*\((19|20)\d\d\)\s*$", "", name or "")


def marker(shared, name):
    """The words that tell `name` from the other titles sharing the name `shared`: "duel monsters" for
    "Yu-Gi-Oh! Duel Monsters" under "Yu-Gi-Oh!"; "" for the one named just that."""
    key, other = name_key(shared), name_key(strip_year(name))
    return other[len(key):].strip() if other.startswith(key) else other


def words(text):
    return set(name_key(text).split())


def family(entry, row, seen, episode_titles=()):
    """The chosen title's family, from the TVmaze and TMDB answers `resolve` already had (no extra requests):
    {"shared": the shared name, "marker": the chosen title's marker, "siblings": [{name, marker, source, id, year,
    end}], "episode_titles": [...]}, or None when nothing else shares its name.

    The shared name is the line's name, or else the first of its aliases, that the chosen title is named or starts
    with ("Yu-Gi-Oh! (2000-2006)" chose Duel Monsters; "Yu-Gi-Oh! Duel Monsters | Yu-Gi-Oh!" names it outright).
    Every title of the searches starting with it is a sibling, whatever its era: an upload naming a later series
    ("Yu-Gi-Oh! Zexal") is no more a copy of the chosen one than an in-era one's.

    A sibling whose marker is only the shared name again ("Click Click" under "Click"), or only a number ("Inspector
    Gadget 2", "... III"), is no sibling: every upload names it, or a part number looks like it. `episode_titles` are
    the chosen title's own episodes; those whose words take in a sibling's marker are kept as `episode_titles`, so
    `screen.judge` can tell "Goosebumps S03E05 Click" (its own episode) from the TMDB film "Goosebumps: Click", and
    The Bill's "Moving Target" from "The Bill: Target"."""
    chosen = row.get("tvmaze_name") or row["name"]
    mine = ("tvmaze", row.get("tvmaze")) if row["kind"] == "show" else ("tmdb", row.get("tmdb"))
    for shared in [entry["name"], *entry.get("aliases", [])]:
        if name_key(strip_year(chosen)) != name_key(shared) and not is_sibling(shared, chosen):
            continue
        siblings = {}
        for s in seen["shows"]:
            if is_sibling(shared, s.get("name")) and ("tvmaze", s["id"]) != mine:
                siblings[("tvmaze", s["id"])] = {"name": s["name"], "source": "tvmaze", "id": s["id"],
                                                 "year": began(s), "end": ended(s)}
        for f in seen["films"]:
            named = next((t for t in (f.get("title"), f.get("original_title")) if is_sibling(shared, t)), None)
            if named and ("tmdb", f["id"]) != mine:
                y = year_of(f.get("release_date"))
                siblings[("tmdb", f["id"])] = {"name": named, "source": "tmdb", "id": f["id"], "year": y, "end": y}
        own = marker(shared, chosen)
        listed = [{**s, "marker": marker(shared, s["name"])} for s in siblings.values()]
        listed = [s for s in listed if s["marker"] and s["marker"] != own]   # (another listing of the chosen one)
        listed = [s for s in listed if not set(s["marker"].split()) <= words(shared)   # (the shared name again)
                  and not all(is_numeral(w) for w in s["marker"].split())]          # (a sequel's number)
        if listed:
            markers = [set(s["marker"].split()) for s in listed]
            own_titles = sorted({t for t in episode_titles if t and any(m <= episode_words(t)[0] for m in markers)})
            return {"shared": shared, "marker": own, "siblings": listed, "episode_titles": own_titles}
    return None


def _resolve(entry, hand, refresh, seen):
    """Resolve a requested name, or divert it. `seen` collects the raw TVmaze and TMDB answers the searches gave.
    Searches TVmaze (show) and TMDB (film) in parallel — each polite to
    its own API. Show and film are resolved **independently** (R2b.5): each kind yields exactly one confident match,
    several (intra-kind ambiguity → divert) or none. Returns (title, seasons, episodes, kind, divert, confirm):
    divert is None on a clean resolve, else a (reason, candidates) pair for the divert file; confirm is None unless
    the resolve passed over a plausible candidate, when it is either a (picked, passed_over) pair for a cross-kind
    pass-over (R2b.5) or an `AutoPick(pick, passed)` for a franchise auto-pick (R1.6) — either way the title is
    still committed, the confirm slot is only a note.

    A name is NOT diverted merely because both a show and a film match — those are different titles that can both
    exist. Instead the **strongest match wins across kinds**: an exact name match beats a loose/subtitle one. A
    genuine tie (both kinds match exactly, e.g. Fargo show and film) diverts `ambiguous` ("show or film?"). A name
    diverts when several in-era shows or films of one name sit in the same era (`ambiguous`), when distinct known
    regional versions of a show exist (`versions`), or when nothing matches at all (`unresolved`).

    **Franchise auto-pick (R1.6):** one obvious exact *show* whose only other candidates are same-name franchise
    siblings of it is the one meant, so it resolves instead of diverting — "Blackadder" over "Blackadder: The
    Cavalier Years", "Knight Rider" over "Knight Rider 2000", "The Bill" over "The Bill Engvall Show". It fires only
    when there is exactly one exact match, it is a show, and *every other* candidate is a sibling. The cross-kind-tie
    carve-out stands: an exact show does NOT auto-pick over an exact same-name *film* — those still divert `ambiguous`
    (Doctor Who show + film, The X-Files show + film), and a single exact film with sibling films (Shrek, Toy Story)
    still diverts. The pick is confirm-logged with the siblings it passed over, because `is_sibling` only checks the
    name starts with the stem and does not verify the spin-off is related.

    Films take the year-filter confidence directly (choose_tmdb_film + the window). Shows reuse choose_tvmaze's
    heuristics (exact vs subtitled name, year window, country) rather than a naive filter — TV is less certain, so
    shows divert more often, which is correct, not a failure (R2b.2).

    **A kind tag (request-kind-tag R2):** a `[TV]` or `[FILM]` line (`entry["kind"]`) still searches both services,
    but the other kind's candidates are set aside in `seen["other"]` before anything is decided, so the rules below
    run on the tagged kind alone: no cross-kind tie, no fall-back to the other kind. A hand id of the other kind is
    ignored for the line, and said so (R2.5)."""
    name = entry["name"]
    window = year_hint(entry)
    kind = entry.get("kind")
    if kind and hand:
        other_id = "tmdb" if kind == "show" else "tvmaze"
        if hand.get(other_id) is not None:
            say(f"  {name} {tag_of(kind)}: hand {other_id} id ignored")
            hand = {k: v for k, v in hand.items() if k != other_id}

    def show_side():
        """The in-era TVmaze contenders, and whether a hand correction names this as a show. Candidates come from
        the search alone, so the ambiguity decision stands whether or not a full show is later built."""
        def search(n):
            found = tvmaze_search(n, refresh)
            seen["shows"].extend(found)
            return found

        try:
            cands = show_candidates(name, window, search)
            return {"candidates": cands, "hand": bool(hand and "tvmaze" in hand)}
        except Unavailable:
            return {"candidates": [], "hand": bool(hand and "tvmaze" in hand)}

    def film_side():
        def search(q):
            found = tmdb_search_movie(q, None)
            seen["films"].extend(found)
            return found

        try:
            return film_candidates(name, window, search)
        except Unavailable:
            return []

    with ThreadPoolExecutor(2) as ex:
        show_future, film_future = ex.submit(show_side), ex.submit(film_side)
        show, film_cands = show_future.result(), film_future.result()
    if kind == "show":   # a tagged line decides on its own kind only; the other is kept aside for the notes (R2.1)
        seen["other"], film_cands = film_cands, []
    elif kind == "film":
        seen["other"], show = show["candidates"], {**show, "candidates": []}
        if window and window[0] == window[1] and not (hand and hand.get("tmdb")):   # (a hand id wins: below)
            # A [FILM] line's year is the release year (R2.7): one exact-name film released in that very year is the
            # one meant, over namesakes and sequels a year either side ("The Secret Garden (1993)", not 1994's)
            same = [c for c in film_cands if c["exact"] and c["year"] == window[0]]
            if len(same) == 1:
                return build_film(name, window, same[0], hand, pinned=True), [], [], "film", None, None

    # A hand correction is a deliberate answer: resolve the named show (via match_one, which honours it), whatever
    # the search turned up, and let it win outright over any film.
    if show["hand"]:
        title, seasons, episodes = match_one(
            {"name": name, "years": set(window) if window else set(), "british": False}, hand, refresh)
        if title and (title.get("tvmaze") or str(title.get("matched") or "").startswith("hand")):
            return title, seasons, episodes, "show", None, None

    # Likewise a hand `tmdb` id names the film outright: same-year namesakes don't make it ambiguous, and TMDB
    # listing it under another name ("Horror of Dracula" is TMDB's "Dracula") doesn't leave it unresolved. Its year
    # is the candidate's, else a one-year window's.
    if hand and hand.get("tmdb"):
        pick = next((c for c in film_cands if c["id"] == hand["tmdb"]), None)
        year = pick["year"] if pick else (window[0] if window and window[0] == window[1] else None)
        return ({"key": f"tmdb-film:{hand['tmdb']}", "kind": "film", "name": name, "year": year, "tvmaze": None,
                 "tmdb": hand["tmdb"], "matched": "hand"}, [], [], "film", None, None)

    show_cands = show["candidates"]
    all_cands = show_cands + film_cands

    # Distinct KNOWN regional versions of the one name (UK/US The Office): a None/unknown country is not a distinct
    # version, so it never pushes a name into `versions` (R2b.5). Several exact shows across known countries is the
    # versions case; it is settled before anything else.
    exact_shows = [c for c in show_cands if c["exact"]]
    if len(exact_shows) > 1 and len({c["country"] for c in exact_shows if c["country"]}) > 1:
        return None, [], [], None, ("versions", show_cands), None

    # The decision turns on EXACT matches, not raw candidate counts: loose matches (a show reached only via a
    # subtitle, a film reached only by dropping "The") only matter when there is no single exact winner. So an
    # exact show wins over any number of merely-loose "The Red Dwarf" films; an exact film wins over subtitled
    # shows. (R2b.5)
    exact = [c for c in all_cands if c["exact"]]

    # A franchise (franchise-matching R1): the name has in-era siblings, shows or films that start with it. With an
    # exact match too, the exact-name one is not assumed to be the one meant: divert, listing them all (R1.2, R1.4).
    # The owner settles it by the line: naming the sibling (then it's the exact match), or a year hint that one
    # sibling's run covers (R1.3).
    siblings = [c for c in all_cands if c.get("sibling")]

    # Franchise auto-pick (franchise-matching R1.6): one obvious exact *show* surrounded only by same-name franchise
    # siblings is the one meant — "Blackadder" over "Blackadder: The Cavalier Years", "The Bill" over "The Bill
    # Engvall Show". Fire only when there is exactly one exact match, it is a show, and *every other* candidate is a
    # sibling of it. The len(exact) == 1 guard keeps a genuine tie diverting: a cross-kind show+film clash (an exact
    # show AND an exact same-name film: Doctor Who, The X-Files) still diverts, as does a multi-exact name clash; a
    # single exact *film* with sibling films (Shrek, Toy Story) still diverts. A non-sibling near-name among the
    # candidates (Minder's "Less Dead Than the Others", reached as a loose/clean candidate not a sibling) fails the
    # all(... sibling ...) test, so the branch does not fire and the diverts below take over. The picked show is
    # logged to the confirm file naming the passed-over siblings, because is_sibling is only a literal starts-with
    # test and does not verify the spin-off is actually related — the owner sees what was passed over (R1.6).
    if (siblings and len(exact) == 1 and exact[0]["source"] == "tvmaze"
            and all(c.get("sibling") for c in all_cands if c is not exact[0])):
        pick = exact[0]
        title, seasons, episodes = build_show(name, window, hand, refresh)
        if title:
            passed = [c["name"] for c in all_cands if c is not pick]
            return title, seasons, episodes, "show", None, autopick(pick, passed)
        # build_show couldn't turn TVmaze into a title: fall through to the existing divert logic, don't crash

    if siblings and exact:
        return None, [], [], None, ("ambiguous", all_cands), None
    if siblings and window:
        covering = [c for c in siblings if covers(c, window)]
        if len(covering) == 1 and covering[0]["source"] == "tvmaze":
            pick = covering[0]
            title, seasons, episodes = build_show(pick["name"], window, {"tvmaze": pick["id"]}, refresh)
            if title:
                return title, seasons, episodes, "show", None, None
    if any(c.get("sibling") and not c.get("subtitled") for c in all_cands):
        # A sibling found only by its name's start ("Bargain Hunt" for "Bargain") is never resolved quietly
        return None, [], [], None, ("ambiguous", all_cands), None

    if len(exact) == 1:
        # One exact match across both kinds: it wins. Anything loose it beat is passed over (confirm-logged, since
        # the owner might have meant the other). With nothing loose beaten, it is a silent, obvious resolve.
        winner = exact[0]
        passed = next((c for c in all_cands if c is not winner), None)
        confirm = (winner, passed) if passed else None
        if winner["source"] == "tvmaze":
            title, seasons, episodes = build_show(name, window, hand, refresh)
            if title:
                return title, seasons, episodes, "show", None, confirm
            # the exact show couldn't be built into a title; fall back to a film if there is a single one
            if len(film_cands) == 1:
                return build_film(name, window, film_cands[0], hand), [], [], "film", None, None
            return None, [], [], None, ("unresolved", all_cands), None
        return build_film(name, window, winner, hand), [], [], "film", None, confirm

    if len(exact) > 1:
        # Several exact matches — a genuine tie (Fargo show + Fargo film, or two exact shows): the owner decides.
        # A cross-kind show+film tie (Doctor Who, The X-Files) diverts here by design — no silent show-over-film
        # preference. The owner settles it on the line with a `[TV]`/`[FILM]` tag (request-kind-tag), which drops the
        # other kind before this point, so a tagged line only reaches here with several exacts of its own kind.
        return None, [], [], None, ("ambiguous", all_cands), None

    # No exact match. A single loose candidate of one kind resolves quietly; anything more (several loose, or loose
    # of both kinds) is too weak to pick between — divert for the owner.
    loose = all_cands
    if len(loose) == 1:
        only = loose[0]
        if only["source"] == "tvmaze":
            title, seasons, episodes = build_show(name, window, hand, refresh)
            if title:
                return title, seasons, episodes, "show", None, None
            return None, [], [], None, ("unresolved", all_cands), None
        return build_film(name, window, only, hand), [], [], "film", None, None
    if loose:
        return None, [], [], None, ("ambiguous", all_cands), None
    # Nothing on either service (R2b.3 "unresolved").
    return None, [], [], None, ("unresolved", []), None
