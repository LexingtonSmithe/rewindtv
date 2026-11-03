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
    tmdb_movie,
    tmdb_search_movie,
    tmdb_search_tv,
    tmdb_tv,
    tvmaze_search,
    tvmaze_show,
)
from .profiles import fold, load_profile_programmes
from .programmes import load_programmes
from .schedule import AD_REEL, COMMERCIAL, JUNCTION_REEL, episode_order
from .text import file_label, find_date, norm, years_in

RULES_VERSION = 9   # bump when the matching rules change, so `match` re-matches every show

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


def wanted_programmes(classic=None, profile=None, hand=None):
    """The wanted list, by name_key: {"name", "years", "british"}. The list of programmes to look for — Classic's
    (the Wikipedia list with the news, soap and hand lists) and each profile's — so each gets a title whether or not
    uploads are found, and isn't deleted when uploads vanish. Being wanted is this list, not a fact kept on a title:
    a channel is built from the title's tags, not from why it was looked for. `"wanted": false` in shows.json takes
    one off. `years` are what the lists say of when it ran, for choosing its version when there's nothing else."""
    classic = load_programmes() if classic is None else classic
    profile = load_profile_programmes() if profile is None else profile
    hand = hand_corrections() if hand is None else hand
    out = {}
    for p in classic:
        w = out.setdefault(name_key(p["name"]), {"name": p["name"], "years": set(), "british": True})
        w["years"].update(y for y in (p.get("start"), p.get("end")) if isinstance(y, int) and 1940 < y < 2030)
    for p in profile:
        name = p.get("show") or p["name"]
        w = out.setdefault(name_key(name), {"name": name, "years": set(), "british": False})
        lo, hi = p.get("years") or (None, None)
        if not w["british"]:   # (Classic's years, where it has them, say more about the version)
            w["years"].update(y for y in (lo, hi) if isinstance(y, int) and 1940 < y < 2030)
    return {k: w for k, w in out.items() if (hand.get(k) or {}).get("wanted", True) is not False}


def with_wanted(progs, wanted, hand):
    """The programmes to match: those with uploads, and every one on the wanted list (with no uploads, its list's
    years). A programme marked `"wanted": false` goes, uploads or not."""
    out = {k: p for k, p in progs.items() if (hand.get(k) or {}).get("wanted", True) is not False}
    for k, w in wanted.items():
        p = out.setdefault(k, {"name": w["name"], "items": [], "years": set(w["years"]), "british": w["british"]})
        if not p["years"]:
            p["years"] = set(w["years"])
        p["british"] |= w["british"]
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


def hand_for(name):
    return hand_corrections().get(name_key(name))


# ---------- films ----------

FILM_REASONS = {None, "film: genre unknown"}   # also catalogued: a feature film turned away only for a genre


def films(items):
    """The catalogue's films, by (title, year), each with its uploads: those accepted, and those turned away only for
    an unknown genre, which a profile's own rules may still want."""
    out = {}
    for t in items:
        if t["kind"] != "film" or not t.get("file") or (t["status"] != "ok" and t.get("reason") not in FILM_REASONS):
            continue
        year = t.get("year") if isinstance(t.get("year"), int) else None
        f = out.setdefault((name_key(t["title"]), year), {"name": t["title"], "year": year, "items": []})
        f["items"].append(t)
    return out


def film_hand(hand, title, year):
    """A film's entry in shows.json: "Title (Year)" first, then the title alone."""
    by_year = hand.get(name_key(f"{title} ({year})")) if year else None
    return by_year or hand.get(name_key(title))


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


def choose_tmdb_film(title, year, hand=None, search=tmdb_search_movie):
    """The TMDB film an upload is: (id or None, how). Searched in its year first, then at all, for the upload's title
    and then the cleaned ones of film_queries; with a year, also for shorter starts of the cleaned title.

    "exact": the same title, English or original (folded, "The" optional), released within a year of the upload's,
    the nearest (Zulu 1964, not 2013's). "loose": with a year that close, a TMDB title the upload's starts with ("A
    Boy and His Dog" for "A Boy And His Dog Full"). With no year, the earliest of that exact title. "far": the one film
    of exactly the upload's own title, up to FAR_YEARS out (Creepshow 2, uploaded as 1983). A hand correction wins."""
    if hand and "tmdb" in hand:
        return hand["tmdb"], "hand"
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


def film_rows(found, chosen):
    """The titles rows for films, with their uploads' matches: [(row, matches)]. `chosen` gives each of `found`'s
    films its (TMDB id or None, how). Uploads named differently that are one TMDB film ("Touch Of Satan" and "Touch Of
    Satan WIDESCREEN") make one row, named as the one with the most uploads (then the shortest name)."""
    groups = {}
    for k, f in found.items():
        tmdb, how = chosen[k]
        key = f"tmdb-film:{tmdb}" if tmdb else f"film:{k[0]}:{k[1] or ''}"
        groups.setdefault(key, []).append((f, tmdb, how))
    out = []
    for key, members in groups.items():
        f, tmdb, _ = min(members, key=lambda m: (-len(m[0]["items"]), len(m[0]["name"])))
        how = min((m[2] for m in members), key=MATCH_ORDER.index)
        items = [t for m in members for t in m[0]["items"]]
        row = {"key": key, "kind": "film", "name": f["name"], "year": f["year"], "tvmaze": None, "tmdb": tmdb,
               "matched": how, "names": sorted({m[0]["name"] for m in members})}
        out.append((row, [{"item": t.get("key", t["id"]), "season": None, "number": None, "how": "film"} for t in items]))
    return out


# ---------- segments ----------

def segment_role(t):
    """What the schedule does with an off-air tape: cuts its "breaks" (a commercial channel's adverts) or its
    "junctions" (the BBC's continuity, up to 45 minutes) into pieces between programmes, or shows it whole as a
    "programme"."""
    if AD_REEL.search(t["title"]) and t["channel"] in COMMERCIAL:
        return "breaks"
    if JUNCTION_REEL.search(t["title"]) and t["duration"] <= 45 * 60:
        return "junctions"
    return "programme"


def segment_rows(items, hand):
    """A titles row (kind segment) for each off-air tape that's ok, with its upload's match: [(row, matches)]. Its
    year and first shown on (the channel recorded from) are the tape's, as the crawl read them from its title and
    description (else the year of its date); a shows.json entry under its title can correct either."""
    out = []
    for t in items:
        if t["kind"] != "tape" or t["status"] != "ok":
            continue
        item = t.get("key", t["id"])
        fix = hand.get(name_key(t["title"])) or {}
        year = fix.get("year") or (t["year"] if isinstance(t.get("year"), int) else None) or year_of(t.get("date"))
        row = {"key": f"segment:{item}", "kind": "segment", "name": t["title"], "year": year, "tvmaze": None,
               "tmdb": None, "first_shown_on": fix.get("channel") or t["channel"], "region": t.get("region"),
               "date": t.get("date"), "role": segment_role(t), "hand": sorted(set(fix) & {"year", "channel"})}
        out.append((row, [{"item": item, "season": None, "number": None, "how": "segment"}]))
    return out


def match_segments(items, hand):
    """Rebuild the segment rows: no lookups, so every run simply redoes them."""
    rows = segment_rows(items, hand)
    keep = {row["key"] for row, _ in rows}
    for s in db.load_titles("segment"):
        if s["key"] not in keep:
            db.delete_title(s["key"])
    for row, matches in rows:
        db.save_title(row, [], [], matches)
    print(f"{len(rows)} off-air tapes as segments", file=sys.stderr)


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


def match_films(items, hand):
    """Match every film to TMDB and rebuild the film rows; returns how many couldn't be asked about now. TMDB's
    answers are cached, so only films not asked about before cost a request. A film TMDB can't be asked about keeps
    its row from last time; if there was none, it waits for the next run."""
    found = films(items)
    print(f"Matching {len(found)} films to TMDB…", file=sys.stderr)
    known = db.load_titles("film")
    was = {}   # each film's key last time, by the upload items it had
    for s in known:
        if s.get("tmdb"):
            was.update({m: (s["tmdb"], s.get("matched") or "exact") for m in s.get("uploads", [])})
    chosen, skipped = {}, 0
    for i, (k, f) in enumerate(found.items(), 1):
        try:
            chosen[k] = choose_tmdb_film(f["name"], f["year"], film_hand(hand, f["name"], f["year"]))
        except Unavailable as e:
            skipped += 1
            if skipped == 1:
                print(f"  films: {e}; left for next time", file=sys.stderr)
            before = {was.get(t.get("key", t["id"])) for t in f["items"]} - {None}
            chosen[k] = before.pop() if len(before) == 1 else (None, "none")
        if i % 100 == 0:
            print(f"  {i} of {len(found)} films", file=sys.stderr)
    rows = film_rows(found, chosen)
    keep = {row["key"] for row, _ in rows}
    for s in known:
        if s["key"] not in keep:
            db.delete_title(s["key"])
    for row, matches in rows:
        row["uploads"] = [m["item"] for m in matches]
        db.save_title(row, [], [], matches)
    return skipped


def details(title):
    """A matched show's or film's TMDB details (genres, keywords, vote count, ratings…), cached; None if not on
    TMDB. Raises Unavailable if TMDB can't be asked now."""
    if not title.get("tmdb"):
        return None
    return (tmdb_movie if title["kind"] == "film" else tmdb_tv)(title["tmdb"])


def tmdb_details(titles):
    """Fetch TMDB's details for every title on TMDB, for tag to read from the cache; returns how many couldn't be
    asked about now. Each is asked once, ever."""
    on_tmdb = [t for t in titles if t.get("tmdb") and t["kind"] in ("show", "film")]
    print(f"TMDB details for {len(on_tmdb)} shows and films…", file=sys.stderr)
    skipped = 0
    for i, t in enumerate(on_tmdb, 1):
        try:
            details(t)
        except Unavailable as e:
            skipped += 1
            if skipped == 1:
                print(f"  details: {e}; left for next time", file=sys.stderr)
        if i % 200 == 0:
            print(f"  {i} of {len(on_tmdb)}", file=sys.stderr)
    return skipped


def run(only=None, refresh=False, out=None):
    """Match every programme not matched yet (or changed since); `only` a name to match just that one. Each is saved as
    it's done, so it can be stopped and run again. Then writes the report."""
    items = db.load_items()
    hand = hand_corrections()
    # Every programme with uploads, and everything wanted whether or not it has any (task 24)
    progs = with_wanted(programmes(items), wanted_programmes(hand=hand), hand)
    shows = {name_key(s["name"]): s for s in db.load_titles("show")}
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
                db.delete_title(old["key"])   # matched differently now (a hand correction, a new upload's years)
            db.save_title(show, seasons, episodes, matches)
        except Unavailable as e:
            skipped += 1
            print(f"  {progs[k]['name']}: {e}; left for next time", file=sys.stderr)
        except Exception as e:   # one odd listing shouldn't stop the rest
            skipped += 1
            print(f"  {progs[k]['name']}: couldn't be matched ({type(e).__name__}: {e})", file=sys.stderr)
        if i % 50 == 0:
            print(f"  {i} of {len(todo)}", file=sys.stderr)
    if only is None:
        for k, s in shows.items():   # neither wanted nor with uploads any more (losing its uploads isn't enough)
            if k not in progs:
                # an explicit `wanted: false` removes it even if requested; otherwise a requested title is kept
                forced = (hand.get(k) or {}).get("wanted") is False
                db.delete_title(s["key"], force=forced)
        skipped += match_films(items, hand)
        match_segments(items, hand)
        skipped += tmdb_details(db.load_titles())
    if skipped:
        print(f"{skipped} couldn't be asked about just now: run match again later", file=sys.stderr)
    from .match_report import write_report
    write_report(out)
    # Then tag, so the two stay in step (imported here: tag imports match)
    from .tag import run as tag
    tag()
