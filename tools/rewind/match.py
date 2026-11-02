"""Matching the catalogue to TV listings: which TVmaze (and TMDB) show each programme is, its seasons and episodes,
and which episode each upload is. See listings_tv for the lookups, and `match` in cli for the command.
"""
import re
import sys

from . import db
from .channels import ON_AIR
from .listings_tv import (
    Unavailable,
    hand_corrections,
    name_key,
    tmdb_find,
    tmdb_search_tv,
    tvmaze_search,
    tvmaze_show,
)
from .profiles import fold
from .schedule import episode_order
from .text import file_label, find_date, norm, years_in

RULES_VERSION = 4   # bump when the matching rules change, so `match` re-matches every show

LATEST_ERA_START = 2008   # with no upload years to go on, the version that began by then (the original, not a reboot)
YEAR_SLACK = 1            # a show may premiere the year after an upload's year says (a pilot, a date read wrong)


def programmes(items):
    """The programmes the catalogue has episodes of, by name_key: {"name", "items", "years"} where years are the
    years in their uploads (the year found at crawl time, and any in the title)."""
    out = {}
    for t in items:
        if t["kind"] != "episode" or t["status"] != "ok":
            continue
        p = out.setdefault(name_key(t["programme"]), {"name": t["programme"], "items": [], "years": set(), "british": False})
        p["items"].append(t)
        p["british"] |= t.get("channel") in ON_AIR   # on a Classic channel: the British version
        p["years"].update(y for y in [t.get("year"), *years_in(t.get("title"))] if isinstance(y, int) and 1940 < y < 2030)
    return out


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
    """A TVmaze name as compared: without a year in brackets ("Top Gear (1977)" is Top Gear)."""
    return name_key(re.sub(r"\s*\((19|20)\d\d\)\s*$", "", show.get("name") or ""))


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
    key = name_key(name)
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
    return None, "none"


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
        for r in tmdb_search_tv(name, year):
            if name_key(r["name"]) == name_key(name):
                return r["id"]
    except Unavailable:
        pass
    return None


def hand_for(name):
    return hand_corrections().get(name_key(name))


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
                 "tvmaze": e["id"]} for e in regular]
    specials.sort(key=lambda e: (e.get("airdate") is None, e.get("airdate") or "", e["id"]))
    episodes += [{"season": 0, "number": i, "title": e.get("name"), "aired": e.get("airdate"), "tvmaze": e["id"],
                  "special": True, "aired_in_season": e.get("season"), "special_kind": e.get("type")}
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


def unmatched_show(name, prog, tmdb=None):
    """The shows row for a programme not on TVmaze: seasons from its uploads' series numbers (series 1 where they
    don't say), each season's year the earliest in its uploads, else the programme's earliest year."""
    first = min(prog["years"]) if prog["years"] else None
    by_season = {}
    for t in prog["items"]:
        series = episode_order(t)[0] or 1
        ys = [y for y in [t.get("year"), *years_in(t.get("title"))] if isinstance(y, int) and 1940 < y < 2030]
        by_season.setdefault(series, []).extend(ys)
    seasons = []
    for number in sorted(by_season):
        year = min(by_season[number]) if by_season[number] else first
        seasons.append({"number": number, "first_aired": None, "year": year, "decade": decade(year),
                        "from_uploads": True})
    years, decades = show_years(seasons)
    show = {"key": f"name:{name_key(name)}", "kind": "show", "name": name, "year": years[0] if years else first,
            "tvmaze": None, "tmdb": tmdb, "matched": "none", "years": years, "decades": decades}
    return show, seasons, []


# ---------- which episode each upload is ----------

# Words that say nothing about which episode it is: the copy, numbering, and small words
WORD_NOISE = re.compile(r"\b(s\d+\s?e\d+|\d+x\d+|e\d+|season|series|episode|ep|part|pt|vhs|dvd|dvdrip|rip|uk|us|tv|full|"
                        r"hd|sd|\d{3,4}[pi]|mp4|avi|mkv|ia|the|and|of|a|an|in|on|to|with|byte|volume|vol|tape"
                        # dates aren't an episode's own name (TVmaze titles a soap's episodes "9th March 1981")
                        r"|\d+(st|nd|rd|th)|jan\w*|feb\w*|mar|march|apr\w*|may|jun\w*|jul\w*|aug\w*|sep\w*|oct\w*"
                        r"|nov\w*|dec\w*|mon\w*|tue\w*|wed\w*|thu\w*|fri\w*|sat\w*|sun\w*)\b")
PART = re.compile(r"\b(?:part|pt)\s*(\d+|i{1,3}|one|two|three)\b|\((\d)\)")
PART_WORDS = {"i": 1, "ii": 2, "iii": 3, "one": 1, "two": 2, "three": 3}
# A production code between dashes: "Gargoyles - 101 - Awakening" is series 1, episode 1 (not "Episode 101", which is
# the 101st: see absolute_number)
PRODUCTION_CODE = re.compile(r"\s[-–]\s([1-9])(\d{2})\s[-–]\s")


def words(text, names=()):
    """The words of a title that say which episode it is: its own name, without the show's name, numbers or noise."""
    t = f" {norm(fold(text or ''))} "
    for n in names:
        t = t.replace(n, " ")
    return {w for w in WORD_NOISE.sub(" ", t).split() if not w.isdigit() and w not in PART_WORDS and len(w) > 1}


def part_of(text):
    """A two-parter's part: "Part 2", "Pt II", "(2)"."""
    m = PART.search((text or "").lower())
    if not m:
        return None
    p = m.group(1) or m.group(2)
    return int(p) if p.isdigit() else PART_WORDS.get(p)


def absolute_number(t):
    """An episode counted through the whole run: "Episode 47", "E047", or a file named "047 - …"."""
    m = (re.search(r"\b(?:episode|ep|e)\.?\s*(\d{1,4})\b", upload_text(t), re.I)
         or re.match(r"(\d{1,4})\b", file_label(t.get("file") or "")))
    n = int(m.group(1)) if m else None
    return None if n and 1900 <= n <= 2099 else n   # a year ("1992 03 09.mp4"), not the 1992nd episode


def upload_text(t):
    label = t["chapters"][0].get("episode", "") if t.get("chapters") else ""
    return " ".join(x for x in (t.get("title"), file_label(t.get("file") or ""), label) if x)


def by_title(text, regular, names):
    """The episode whose own title is in the upload's: every word of it there (and the same part, for a two-parter).
    Unique, and with enough to go on: two words, or one long one in a short upload title."""
    have, part = words(text, names), part_of(text)
    best, score, tied = None, 0, False
    for e in regular:
        want = words(e["title"], names)
        if not want or not want <= have:
            continue
        if part and part_of(e["title"]) not in (None, part):
            continue
        s = len(want) + (0.5 if part and part_of(e["title"]) == part else 0)
        if s > score:
            best, score, tied = e, s, False
        elif s == score:
            tied = True
    if not best or tied:
        return None
    one = next(iter(words(best["title"], names)))
    if len(words(best["title"], names)) < 2 and not (len(one) >= 6 and len(have) <= 3):
        return None
    return best


ROMAN = {"i": 1, "ii": 2, "iii": 3, "iv": 4, "v": 5, "vi": 6, "vii": 7, "viii": 8, "ix": 9, "x": 10, "xi": 11, "xii": 12}


def series_after_name(text, names):
    """A series number straight after the show's name: "Red Dwarf IV: Camille", "Red Dwarf 4 - Camille"."""
    t = f" {norm(fold(text or ''))} "
    for n in names:
        if n in t:
            m = re.match(r"\s*(x{0,1}i{0,3}v?i{0,3}|\d{1,2})\b", t.split(n, 1)[1])
            word = m.group(1) if m else ""
            if word in ROMAN:
                return ROMAN[word]
            if word.isdigit() and 1 <= int(word) <= 30:
                return int(word)
    return None


def by_title_in_season(text, regular, names, season):
    """Within one series (named after the show: "Red Dwarf I"), even a short title will do: the one episode of that
    series whose every title word is in the upload's."""
    have = words(text, names)
    found = [e for e in regular if e["season"] == season and words(e["title"], names)
             and words(e["title"], names) <= have]
    return found[0] if len(found) == 1 else None


def agrees(text, e, names):
    """Whether an upload's own title (if it has one) could be episode `e`: no words of its own, or some in common."""
    have = words(text, names)
    return not have or bool(have & words(e["title"], names))


def match_uploads(items, episodes, names):
    """Which episode each upload is: [{"item", "season", "number", "how"}]. The first rule that gives one answer:
    numbers (S01E02, 1x02, Season 1 Episode 2), date (an air date), title (the episode's own title), order (an
    absolute number, "Episode 47", or a production code "101", counted through the regular episodes, as long as the
    upload's own title doesn't say otherwise), else none. A numbered upload whose title names another episode
    outright goes by the title: uploaders get numbers wrong more often than titles."""
    regular = [e for e in episodes if e["season"]]
    by_number = {(e["season"], e["number"]): e for e in regular}
    by_date = {}
    for e in episodes:
        if e["aired"]:
            by_date.setdefault(e["aired"], []).append(e)
    in_order = sorted(regular, key=lambda e: (e["season"], e["number"]))
    out = []
    for t in items:
        if t.get("special"):   # a making-of or Smeg Ups (see programmes.kept_as_special): not one of the run's episodes
            out.append({"item": t.get("key", t["id"]), "season": 0, "number": None, "how": "special"})
            continue
        text = upload_text(t)
        series, number, date, _ = episode_order(t)
        number = number if series else None   # (on its own, episode_order's number may be a part: see absolute_number)
        found, how = None, "none"
        titled = by_title(text, regular, names)
        if series and number and (series, number) in by_number:
            found, how = by_number[(series, number)], "numbers"
            if titled and titled is not found and not agrees(text, found, names):
                found, how = titled, "title"
        if not found:
            dated = by_date.get(t.get("date") or find_date(t.get("description", "")[:600]) or date or "", [])
            # "(Episode 2)" of a day the listing has fewer episodes of: a soap's second that day, not a copy
            nth = re.search(r"\bepisode (\d)\b", t["title"], re.I)
            n = int(nth.group(1)) if nth else None
            if len(dated) == 1 and not (n and n > 1):
                found, how = dated[0], "date"
            elif len(dated) > 1 and n and n <= len(dated):   # two that day: "(Episode 2)" is the second
                found, how = sorted(dated, key=lambda e: (e["season"], e["number"]))[n - 1], "date"
        if not found and titled:
            found, how = titled, "title"
        if not found:
            season = series_after_name(t["title"], names)
            in_season = by_title_in_season(text, regular, names, season) if season else None
            if in_season:
                found, how = in_season, "title"
        if not found:
            code = PRODUCTION_CODE.search(f" {file_label(t.get('file') or '')} ") or PRODUCTION_CODE.search(f" {t['title']} ")
            target = by_number.get((int(code.group(1)), int(code.group(2)))) if code else None
            # (not for an upload with an air date: dated episodes are counted by date, a soap's by thousands)
            n = absolute_number(t) if not series and not (t.get("date") or date) else None
            if not target and n and 1 <= n <= len(in_order):
                target = in_order[n - 1]
            if target and agrees(text, target, names):
                found, how = target, "order"
        out.append({"item": t.get("key", t["id"]), "season": found and found["season"],
                    "number": found and found["number"], "how": how})
    return out


# ---------- the match command ----------

def fingerprint(prog, hand):
    """What a show's match depends on: its uploads and its hand correction. A show is matched again when it changes."""
    return {"uploads": sorted(t.get("key", t["id"]) for t in prog["items"]), "hand": hand or {}, "rules": RULES_VERSION}


def match_one(prog, hand=None, refresh=False):
    """Match one programme: (show, seasons, episodes, matches). Raises Unavailable if TVmaze can't be asked now."""
    name = prog["name"]
    tv, how = choose_tvmaze(name, prog["years"], hand, search=lambda n: tvmaze_search(n, refresh),
                            country="GB" if prog.get("british") else None)
    full = tvmaze_show(tv["id"], refresh) if tv else None
    tmdb = choose_tmdb(full, name, prog["years"], hand)
    if full:
        show, seasons, episodes = matched_show(name, full, tmdb, how)
        names = list(dict.fromkeys(f" {name_key(n)} " for n in (name, full.get("name")) if n))
        matches = match_uploads(prog["items"], episodes, names)
    else:
        show, seasons, episodes = unmatched_show(name, prog, tmdb)
        if how == "hand":
            show["matched"] = "hand: not on TVmaze"
        matches = [{"item": t.get("key", t["id"]), "season": None, "number": None, "how": "none"} for t in prog["items"]]
    show["fingerprint"] = fingerprint(prog, hand)
    return show, seasons, episodes, matches


def run(only=None, refresh=False, out=None):
    """Match every programme not matched yet (or changed since); `only` a name to match just that one. Each is saved as
    it's done, so it can be stopped and run again. Then writes the report."""
    items = db.load_items()
    progs = programmes(items)
    hand = hand_corrections()
    shows = {name_key(s["name"]): s for s in db.load_shows() if s["kind"] == "show"}
    todo = [k for k in progs if (only is None or k == name_key(only))
            and (refresh or only or k not in shows or shows[k].get("fingerprint") != fingerprint(progs[k], hand.get(k)))]
    if only and not todo:
        sys.exit(f"No programme called {only!r} in the catalogue")
    print(f"Matching {len(todo)} of {len(progs)} programmes to TVmaze and TMDB…", file=sys.stderr)
    skipped = 0
    for i, k in enumerate(todo, 1):
        try:
            show, seasons, episodes, matches = match_one(progs[k], hand.get(k), refresh)
            old = shows.get(k)
            if old and old["key"] != show["key"]:
                db.delete_show(old["key"])   # matched differently now (a hand correction, a new upload's years)
            db.save_show(show, seasons, episodes, matches)
        except Unavailable as e:
            skipped += 1
            print(f"  {progs[k]['name']}: {e}; left for next time", file=sys.stderr)
        except Exception as e:   # one odd listing shouldn't stop the rest
            skipped += 1
            print(f"  {progs[k]['name']}: couldn't be matched ({type(e).__name__}: {e})", file=sys.stderr)
        if i % 50 == 0:
            print(f"  {i} of {len(todo)}", file=sys.stderr)
    if only is None:
        for k, s in shows.items():   # programmes no longer in the catalogue
            if k not in progs:
                db.delete_show(s["key"])
    if skipped:
        print(f"{skipped} couldn't be asked about just now: run match again later", file=sys.stderr)
    from .match_report import write_report
    write_report(out)
