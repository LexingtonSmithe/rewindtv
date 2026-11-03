"""Each channel's schedule: a loop of whole days laid out from the catalogue, written for the web player
as web/public/schedule-N.json, with the numbers for its about page in stats.json."""
import json
import math
import random
import re
import sys
from collections import Counter

from . import db, plan
from .adverts import FOR_CHILDREN, is_break_reel, tags
from .adverts import SHORTEST as ADVERT_SHORTEST
from .adverts import suits as advert_suits
from .channels import ON_AIR
from .config import PROGRAMMES, ROOT, SCHEDULES, load_json
from .films import film_name
from .profiles import CLASSIC, is_profile_item, load_profile, profile_ids
from .programmes import PROFILE_NOT_ENGLISH, load_programmes, match_programme
from .text import EP_NUMBER, file_label, norm, years_in

FILM_GAP = 16 * 3600      # a film starts every 16 hours or so: at least one a day, never more than two
SCHEDULE_FIELDS = ("id", "title", "file", "duration", "description", "timing", "chapters", "date", "region")
DAY = 24 * 3600
# The loop is a whole number of days starting at midnight UTC, so every slot airs at the same time each
# day. UK time is UTC in winter and an hour ahead in summer, so these limits hold all year round.
WATERSHED = {"light": 21 * 3600, "heavy": 23 * 3600}   # earliest start for films with nudity
NIGHT_ENDS = 4.5 * 3600                                  # ...and they must finish by 04:30 UTC (05:30 BST)


COMMERCIAL = {"ITV", "Channel 4"}   # channels with ad breaks
AD_REEL = re.compile(r"advert|commercial|ad break|\bads\b", re.I)
BREAK_LEN = 180                      # a typical ITV break of the time: about three minutes
# The BBC had no adverts: its continuity, trailers and idents run between programmes instead, briefly.
JUNCTION_REEL = re.compile(r"continuity|trailers?|junctions?|presentation|promos?|idents?", re.I)
JUNCTION_LEN = 90
BREAK_EVERY = 12 * 60                # ...and no more often than this, so short clips don't each get one
FILM_PART = 25 * 60                  # films get a break about every 25 minutes
# The day in five parts, by UTC hour (UK time is the same in winter, an hour on in summer).
DAYPARTS = [(0, "night"), (6, "morning"), (12, "lunch"), (14, "afternoon"), (18, "evening"), (22, "night")]
MIN_REPEAT_GAP = 3 * 3600   # a programme comes back no sooner than this while anything else suits the time
MAX_PER_DAY = 4             # ...nor more often than this in a day
MAX_SHARE = 0.06            # and no programme gets more than this share of the airtime
MAX_LOOP_DAYS = 365         # a channel's loop is long enough for every run to be seen through, up to this
NEWS_GAP = 36 * 3600        # a random news bulletin from the era goes out about this often...
NEWS_REPEAT = 14 * 24 * 3600   # ...but less often on a channel with few, so none comes back within a fortnight
NEWS_HOURS = (17 * 3600, 22 * 3600)   # ...in the early evening (UTC), or a channel's last hours on air
ANY_TIME = frozenset({"morning", "lunch", "afternoon", "evening", "night"})
# When a programme suits, from its Wikipedia summary; the first rule that matches wins.
# Television made for after the 9pm watershed goes out only at night: what its summary says about it, or a
# hand list for those whose summaries don't (Anna Karenina, a "four-part adaptation", was a graphic one).
AFTER_WATERSHED = r"\bsex(ual|ually)?\b|erotic|explicit|nudity|graphic (sex|violence|scenes)|post-watershed"
AFTER_WATERSHED_PROGRAMMES = {"Anna Karenina", "Queer as Folk", "Tipping the Velvet", "Lady Chatterley", "The Camomile Lawn",
                              "Brass Eye", "Shameless", "Band of Gold", "Bad Girls", "Footballers' Wives", "The Young Ones"}
PART_RULES = [
    (r"\bbreakfast\b", {"morning"}),
    (r"children'?s|pre-?school|\bkids\b|\bCBBC\b|\bCITV\b|cartoon|animated", {"morning", "afternoon"}),
    (r"daytime|chat show|talk show|magazine|antiques?|auction|cookery|cooking|makeover|property|home improvement|gardening"
     r"|consumer", {"morning", "lunch", "afternoon"}),
    (r"late[- ]night|overnight|satir|adult (animated|animation|comedy)", {"night"}),
    (r"soap opera", {"evening"}),
    (r"game show|quiz", {"afternoon", "evening"}),
    (r"sitcom|comedy|drama|crime|detective|police|thriller|documentary|music|talent|reality|entertainment"
     r"|science fiction|adaptation|serial|mini-?series", {"evening", "night"}),
]
# ...and for off-air tapes, from the title
TAPE_PART_RULES = [
    (r"breakfast|morning|\bGMTV\b|TV-am|\bschools?\b", {"morning"}),
    (r"overnight|night|late|closedown", {"night"}),
    (r"\bCITV\b|\bCBBC\b|children", {"morning", "afternoon"}),
    (r"afternoon", {"afternoon"}),
    (r"evening", {"evening"}),
]
# Hours on air, in UTC, for channels that don't run all night: the children's channel is on from
# 06:00 to 18:00 UTC (07:00-19:00 in summer, 06:00-18:00 in winter).
ON_AIR_HOURS = {"CBBC": (6 * 3600, 18 * 3600)}
CLOSED_TEXT = {"CBBC": "That's all from us today. Children's programmes are back in the morning!"}
LOUDNESS_HEADROOM = 6   # dB below a typical programme: room for the player to bring quiet videos up
# A profile's themed channels (see profiles): adverts between every programme, as long as it takes for the next to
# start on the quarter hour if that's no more than MAX_BREAK, otherwise a usual break; and films of the listed
# programmes, each no more than about once a week.
QUARTER = 15 * 60
MIN_BREAK, MAX_BREAK = 30, 4 * 60
FILM_LENGTH = 70 * 60      # an upload of a listed programme this long is a film of it
FILM_REPEAT = 7 * DAY
EMPTY_TEXT = "Nothing is scheduled on this channel yet."


def quarter_break(clock):
    """How long the adverts starting at `clock` run: up to the next quarter hour if that's MIN_BREAK to MAX_BREAK
    away, so the next programme starts on :00, :15, :30 or :45; otherwise a usual break."""
    gap = -clock % QUARTER
    return gap if MIN_BREAK <= gap <= MAX_BREAK else BREAK_LEN


def break_slots(pieces, year, region, length, loudness=None):
    """A break of `length` seconds: as many pieces of advert reel as it takes, the last one cut short."""
    out, left = [], float(length)
    while left >= 1:
        p = pick_break(pieces, year, region)
        take = min(left, p["duration"])
        out.append(break_slot({**p, "duration": take}, True, loudness))
        left -= take
    return out


def themed_programmes(good, progs, exclude=()):
    """A themed channel's programmes, by the names they're listed under: episodes under any of a listed
    programme's names, whichever profile catalogued them (Classic's Danger Mouse counts for a children's channel
    that lists it), except uploads the profile excludes. Each episode's first chapter carries the listed name, which
    the site finds it by. Copies of the same episode count once, by number or, failing that, by its title."""
    by_prog = {}
    for t in sorted((t for t in good if t["kind"] == "episode" and t["id"] not in exclude),
                    key=lambda t: (t.get("playable") is not True, t.get("key", t["id"]))):
        p = match_programme(t["programme"], progs)
        if p:
            first = {**(t["chapters"][0] if t["chapters"] else {"at": 0}), "title": p["show"]}
            entry = {k: v for k, v in t.items() if k != "news"}
            by_prog.setdefault(p["show"], []).append({**entry, "programme": p["show"], "chapters": [first, *t["chapters"][1:]]})
    for name, eps in by_prog.items():
        names = [p["norm"] for p in progs if p["show"] == name]
        by_prog[name] = sorted(unique_episodes(unique_episodes(eps), names), key=episode_order)
    return by_prog


# What's left of an episode's title once the programme's name, numbers and the copy's details are taken out: its
# own name ("When Halloween Was Forever"), for spotting the same episode in uploads that don't number it.
EPISODE_NOISE = re.compile(r"\b(s\d+\s?e\d+|\d+x\d+|e\d+|season|series|episode|ep|part|pt|vhs|dvd|rip|uk|us|tv|"
                           r"full|hd|sd|\d{3,4}p|mp4|avi|mkv|the|and|of|a)\b")


def episode_name(t, names):
    """The episode's own title, as words: copies number episodes differently (S01E10, 10, 110), so numbers are left
    out, but a two-parter's "Part 2" is kept."""
    label = t["chapters"][0].get("episode", "") if t["chapters"] else ""
    text = f" {norm(label or t['title'])} "
    for n in names:
        text = text.replace(n, " ")
    parts = re.findall(r"\b(?:part|pt) (\d+|i{1,3}|one|two|three)\b", text)
    words = [w for w in EPISODE_NOISE.sub(" ", text).split() if not w.isdigit() and w not in ("i", "ii", "iii")]
    if len(words) < 2:
        return None   # one word ("Pilot") is too little to go on
    return " ".join(words) + (" part " + " ".join(parts) if parts else "")


def unique_episodes(eps, names=None):
    """Uploads of the same episode count once (the first, which is link-checked if any is): the same series and
    episode number or, given the programme's `names`, the same episode title."""
    seen, unique = set(), []
    for t in eps:
        if names is None:
            series, number, _, _ = episode_order(t)
            key = (series, number) if series or number else None
        else:
            key = episode_name(t, names)
        if key and key in seen:
            continue
        seen.add(key)
        unique.append(t)
    return unique


def film_label(f):
    return f"{f['title']} ({f['year']})" if f.get("year") else f["title"]


MOVIE = re.compile(r"\b(the )?movie\b|\bfilm\b", re.I)
# A long upload that's several episodes, an off-air block or a box set, not a film
COMPILATION = re.compile(r"\b(vol(ume)?|season|series|complete|episodes?|eps?|woc|marathon|collection|commercials|te nos"
                         r"|block|volumes|disc|s\d+|e\d+)\b|\b[KW][A-Z]{3}\b", re.I)
JOINING = re.compile(r"^(of|and|in|on|vs|versus|with|meets)\b")   # "The Mask of Zorro" is another film
COPY_WORDS = re.compile(r"\b(vhs|dvd|rip|uk|us|rental|open matte|sensical cut|extended|cut|screening|copy|censored|"
                        r"exported|remastered|warner archive edition|full screen|vcd|hdtv|broadcast|\d{3,4}[pi]|"
                        r"s\d+m\d+|the movie|movie|move|pan and scan|iso|9go)\b")
FILM_EARLIEST = 1980   # a film named only after the programme ("The Mask") must be from about its time


def film_title(t, name):
    """What a film upload is called: the file's label in a series upload ("The Powerpuff Girls Movie"), or the
    upload's title, tidied ("Teenage Mutant Ninja Turtles II Secret of the Ooze (1991) VHS Rip" -> "... Secret of the
    Ooze")."""
    series = t.get("key", t["id"]) != t["id"]
    label = (t["chapters"][0].get("episode") if series and t.get("chapters") else None) or t["title"]
    label = re.sub(r"^[\d\s._-]+(?=[A-Za-z])", "", label)   # "02. Pokemon…", "11 23 Teenage…"
    label = re.sub(r"\s*-\d$", "", label)                   # "The Powerpuff Girls Movie -1"
    return film_name(label) or name


def is_film_of(title, year, single, prog):
    """Whether a long upload of a listed programme is a film of it (see themed_films)."""
    words = f" {norm(title)} "
    if prog["norm"] not in words or COMPILATION.search(title) or PROFILE_NOT_ENGLISH.search(title):
        return False
    if year and year < FILM_EARLIEST:   # The Mask (1961), Gargoyles (1972): another film of the same name
        return False
    rest = words.split(prog["norm"], 1)[1].strip()
    if JOINING.match(rest):
        return False
    if MOVIE.search(title):
        return True
    # What follows the name, in words: a subtitle ("Wakko's Wish", "II Secret of the Ooze"), not a tape number
    # ("4357 240722 02") or a copy ("VHS Rip")
    named = [w for w in COPY_WORDS.sub(" ", rest).split() if not w.isdigit()]
    if not named:   # just the programme's name: a film of that name and its time ("Teenage Mutant Ninja Turtles (1990)")
        return single and bool(year) and year >= FILM_EARLIEST
    return single and len(rest.split()) <= 6


def themed_films(items, by_prog, progs, exclude=()):
    """Films of a themed channel's programmes, each copy once: film-length uploads among its episodes that look like
    a film of the programme rather than several episodes (taken out of `by_prog`; the rest stay as long programmes),
    and feature films named after a listed programme. Classic's genre rules don't apply, so a feature film turned
    away only for its genre counts."""
    found = []
    for name in list(by_prog):
        prog = next(p for p in progs if p["show"] == name)
        for t in [t for t in by_prog[name] if t["duration"] >= FILM_LENGTH]:
            title = film_title(t, name)
            year = t.get("year") or (years_in(t["title"]) or [None])[0]
            single = t.get("key", t["id"]) == t["id"]
            # (the upload's own title too: the tidied one has lost what was in brackets, "(4 Episodes)")
            if not COMPILATION.search(t["title"]) and (is_film_of(title, year, single, prog)
                                                       or is_film_of(t["title"], year, single, prog)):
                by_prog[name].remove(t)
                found.append(as_film(t, title, year))
        if not by_prog[name]:
            del by_prog[name]
    for t in items:
        if (t["kind"] == "film" and t.get("file") and t.get("playable") is not False and t["id"] not in exclude
                and (t["status"] == "ok" or t.get("reason") == "film: genre unknown")):
            prog = match_programme(t["title"], progs)
            if prog and f" {norm(t['title'])} ".startswith(prog["norm"]) and is_film_of(t["title"], t.get("year"), True, prog):
                found.append(as_film(t, t["title"], t.get("year")))
    # One copy of each: several uploaders often have the same film. Prefer a link-checked copy with a year.
    copies = {}
    for f in sorted(found, key=lambda f: (f.get("playable") is not True, not f.get("year"), f["id"])):
        words = COPY_WORDS.sub(" ", norm(f["title"].replace("'", ""))).split()
        key = " ".join({"iii": "3", "ii": "2"}.get(w, w) for w in words if w != "the")
        if key not in copies:
            copies[key] = f
    return list(copies.values())


def as_film(t, title, year):
    f = {**t, "kind": "film", "title": title, "year": year, "nudity": None}
    first = t["chapters"][0] if t.get("chapters") else {"at": 0}
    f["chapters"] = [{**first, "title": film_label(f)}]
    return f


def watershed(f):
    """When a film may start: nudity sets it, and horror (or a viewer's NSFW report) waits until after 9pm too."""
    return f.get("nudity") or ("light" if "horror" in f.get("genres", []) or f.get("nsfw") else None)


def themed_watershed(f):
    """A themed channel has no watershed, except for films viewers reported as NSFW (see reports)."""
    return "light" if f.get("nsfw") else None


def film_fits(length, nudity, clock):
    if not nudity:
        return True
    start = clock % DAY
    end = start + length
    return (start >= WATERSHED[nudity] and end <= DAY + NIGHT_ENDS) or end <= NIGHT_ENDS


def cut_reels(reels, rng, length=BREAK_LEN):
    """Advert (or continuity) reels cut into break-length pieces: at the uploader's chapter marks where there are any,
    otherwise evenly (so an untimed reel's break can start or end mid-advert)."""
    pieces = []

    def piece(r, start, length):
        # (an advert on its own can be ten seconds; a stray bit of a tape that short is nothing)
        if length >= (ADVERT_SHORTEST if r["kind"] == "advert" else 30):
            pieces.append({"reel": r, "start": round(start, 2), "duration": round(length, 2),
                           "year": r.get("year"), "region": r.get("region"), "used": 0,
                           **tags(r, start, start + length)})

    for r in reels:
        if r["chapters"]:
            start = 0.0
            marks = [c["at"] for c in r["chapters"][1:]] + [r["duration"]]
            for i, mark in enumerate(marks):
                if mark - start >= length * 0.8 or i == len(marks) - 1:
                    piece(r, start, mark - start)
                    start = mark
        else:
            n = max(1, round(r["duration"] / length))
            for i in range(n):
                piece(r, i * r["duration"] / n, r["duration"] / n)
    rng.shuffle(pieces)
    return pieces


BREAK_POOL_HOURS = 30   # what a channel's breaks are cut from: a sample of this much of the advert catalogue


def might_suit(upload, rule):
    """Whether some of an upload of adverts could suit a channel (each piece cut from it is checked again by suits):
    for children, nothing unsuitable named in it and either a children's source or something for children in it."""
    if rule == "children":
        return not upload["unsuitable"] and (upload["audience"] == "children" or bool(upload["categories"] & FOR_CHILDREN))
    return advert_suits(upload, rule)


_programmes = []


def names_a_programme(title):
    """Whether a tape's title names one of the popular programmes ("Channel 4 Archive 1997 (Brookside) and ads"):
    then it's a recording of that, not just breaks."""
    if not _programmes:
        _programmes.extend(load_programmes())
    return match_programme(title, _programmes) is not None


def break_reels(good, years, british, rule="general", rng=None):
    """What breaks are cut from: the adverts catalogued from `years` (British only if `british`), and off-air tapes of
    breaks from the commercial channels that are only breaks, not programmes with adverts between. The catalogue
    is far bigger than a channel needs, so it's a sample of about BREAK_POOL_HOURS of those that might suit the
    channel (`rule`; see adverts.suits): a year at a time in turn, so every year has some, link-checked first."""
    lo, hi = years
    ads = [t for t in good if t["kind"] == "advert" and lo <= (t.get("year") or 0) <= hi
           and (t.get("country") == "uk" or not british)]
    reels = [t for t in good if t["kind"] == "tape" and t["channel"] in COMMERCIAL and AD_REEL.search(t["title"])
             and is_break_reel(t) and not names_a_programme(t["title"]) and (not t.get("year") or lo <= t["year"] <= hi)]
    pool = [t for t in ads + reels if might_suit(tags(t), rule)]
    rng = rng or random.Random(1997)
    by_year = {}
    for t in sorted(pool, key=lambda t: (t.get("playable") is not True, rng.random())):
        by_year.setdefault(t.get("year") or 0, []).append(t)
    sample, total, queues = [], 0.0, [by_year[y] for y in sorted(by_year)]
    while total < BREAK_POOL_HOURS * 3600 and any(queues):
        for q in queues:
            if q and total < BREAK_POOL_HOURS * 3600:
                t = q.pop(0)
                sample.append(t)
                total += min(t["duration"], 3600)   # (a sample from a long compilation counts an hour at most)
    return sample


def pick_break(pieces, year, region):
    """The closest in era, then region, spreading use across the pool so breaks don't repeat."""
    best = min(pieces, key=lambda p: abs((p["year"] or 1997) - year) + 2 * p["used"] + (p["region"] != region))
    best["used"] += 1
    return best


def slot(t, title=None, start=0.0, length=None, loudness=None):
    """`loudness` maps "id/file" to the video's measured LUFS, for the player to level it."""
    it = {k: t[k] for k in SCHEDULE_FIELDS if k in t}
    if it.get("description"):
        it["description"] = it["description"][:800]   # long loops: keep the schedule files a sensible size
    lufs = (loudness or {}).get(f"{t['id']}/{t['file']}")
    if lufs is not None:
        it["lufs"] = lufs
    if title:
        it["title"] = title
    if start:
        it["start"] = round(start, 2)
    if length is not None:
        it["duration"] = round(length, 2)
    return it


def break_slot(p, adverts=True, loudness=None):
    r = p["reel"]
    title, chapter = ("Advertisements", "Adverts") if adverts else ("Continuity", "Continuity")
    it = {"id": r["id"], "file": r["file"], "start": p["start"], "duration": p["duration"], "break": True,
          "title": title, "timing": "exact", "chapters": [{"at": 0, "title": chapter}],
          "description": f"From: {r['title']}"}
    lufs = (loudness or {}).get(f"{r['id']}/{r['file']}")
    if lufs is not None:
        it["lufs"] = lufs
    return it


def film_slots(f, commercial, loudness=None):
    """A film as parts with a break between each, the way ITV showed them; the BBC ran them straight through."""
    n = max(1, round(f["duration"] / FILM_PART)) if commercial else 1
    size = f["duration"] / n
    title = f"Film: {film_label(f)}"
    return [slot(f, title, i * size, size, loudness) for i in range(n)]


def closedown(length, text):
    return {"id": "closedown", "closedown": True, "title": "Closedown", "file": "", "chapters": [],
            "duration": round(length, 2), "timing": "exact", "description": text}


def daypart(clock):
    hour = clock % DAY / 3600
    return next(name for start, name in reversed(DAYPARTS) if hour >= start)


def parts_for(t):
    """The parts of the day a programme or tape suits; any time if nothing says otherwise."""
    if t.get("soap"):
        return frozenset({"evening"})   # the soaps went out in the early evening
    if t["kind"] == "episode":
        text, rules = t["programme"] + " " + (t["chapters"][0].get("summary") or ""), PART_RULES
    else:
        text, rules = t["title"], TAPE_PART_RULES
    return next((frozenset(parts) for pattern, parts in rules if re.search(pattern, text, re.I)), ANY_TIME)


def episode_order(t):
    """A sort key that runs a programme in order: series and episode number where the upload gives them,
    otherwise the air date, an episode or part number, then the file name (numbers compared as numbers)."""
    label = t["chapters"][0].get("episode", "") if t["chapters"] else ""
    text = " ".join([t["title"], file_label(t["file"]), label])
    natural = re.sub(r"\d+", lambda m: m.group(0).zfill(6), t.get("key", t["id"]))
    for pattern in EP_NUMBER:
        m = pattern.search(text)
        if m:
            return (int(m.group(1)), int(m.group(2)), "", natural)
    m = (re.search(r"\b(?:episode|ep\.?|e|part|pt\.?)\s*(\d+)", text, re.I)   # "Episode 4", "E04"
         or re.match(r"(\d{1,3})\b", file_label(t["file"])))
    return (0, int(m.group(1)) if m else 0, t.get("date") or "", natural)


def profile_folder(pid):
    """Where a profile's schedules go: Classic's in web/public itself, the others' in a folder of their own."""
    return SCHEDULES if pid == CLASSIC else SCHEDULES / pid


def schedule_all(seed=1997, only=None, profile=None):
    """Every profile's schedules (Classic and those in catalogue/profiles), or just `profile`'s."""
    cat = {"items": db.load_items(), "updated": db.get_state("updated")}
    if not cat["items"]:
        sys.exit("No catalogue yet: run `python -I tools/catalogue.py crawl` (or `migrate`) first.")
    loudness = db.loudness()   # "id/file" -> LUFS
    levels = sorted(v for v in loudness.values() if v is not None)
    # What the player levels each video to
    loudness_target = round(levels[len(levels) // 2] - LOUDNESS_HEADROOM, 1) if levels else None
    for pid in [profile] if profile else [CLASSIC, *profile_ids()]:
        if pid == CLASSIC:
            channels = [(channel, number, None) for channel, number in ON_AIR.items()]
            listed, items = len(load_json(PROGRAMMES, [])), [t for t in cat["items"] if not is_profile_item(t)]
        else:
            p = load_profile(pid)
            channels = [(ch["theme"], ch["number"], {**ch, "profile": pid, "exclude": p["exclude"]}) for ch in p["channels"]]
            listed, items = sum(len(ch["shows"]) for ch in p["channels"]), cat["items"]
        print(f"Profile {pid}:", file=sys.stderr)
        schedule_profile(cat, profile_folder(pid), channels, seed, only, loudness, loudness_target, listed, items)


def classic_preset():
    """Classic's version 2 channels, read from catalogue/profiles/classic.json (the task 33 preset). Not the v1
    list reader (profiles.load_profile): Classic is a version 2 profile, read by profile_v2."""
    from . import profile_v2
    path = ROOT / "catalogue" / "profiles" / "classic.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    return profile_v2.read(CLASSIC, data)


def compare_classic(cat, titles, copies, seed=1997):
    """List, per Classic channel, the programmes today's legacy route (window()/programmes) schedules against the
    preset's select route (catalogue/profiles/classic.json), so the differences can be agreed before Classic
    switches over (task 33, design 5.2). Prints to stdout; writes no schedule file.

    The expected differences are later seasons of era shows (Bargain Hunt, Doctors) and the 2008 grace for shows
    that ended soon after 2005 (The Royle Family), both of which the preset's inclusive-pre years keep and today's
    window() may not."""
    items = [t for t in cat["items"] if not is_profile_item(t)]
    legacy_cat = {**cat, "items": items}
    preset = {ch["number"]: ch for ch in classic_preset()["channels"]}
    print("Classic: today's schedule against the version 2 preset, per channel.", file=sys.stdout)
    for channel, number in ON_AIR.items():
        legacy = plan.build_plan(legacy_cat, channel, seed)
        ch = preset.get(number)
        select_plan = plan.build_plan(legacy_cat, ch, seed, titles=titles, copies=copies) if ch else {"by_prog": {}}
        today = {name: len(eps) for name, eps in legacy["by_prog"].items()}
        preset_by = {name: len(eps) for name, eps in select_plan["by_prog"].items()}
        only_today = sorted(set(today) - set(preset_by), key=str.lower)
        only_preset = sorted(set(preset_by) - set(today), key=str.lower)
        # Shows on both sides but with a different number of episodes: later seasons of era shows (Bargain Hunt,
        # Doctors) and the 2008 grace (The Royle Family) show up here, as more episodes in the preset.
        changed = sorted((n for n in set(today) & set(preset_by) if today[n] != preset_by[n]), key=str.lower)
        print(f"\nChannel {number} ({channel}): {len(today)} programmes today, {len(preset_by)} in the preset.",
              file=sys.stdout)
        if only_today:
            print(f"  Only today ({len(only_today)}): {', '.join(only_today)}", file=sys.stdout)
        if only_preset:
            print(f"  Only in the preset ({len(only_preset)}): {', '.join(only_preset)}", file=sys.stdout)
        if changed:
            print("  Different episode counts (today -> preset): "
                  + ", ".join(f"{n} ({today[n]} -> {preset_by[n]})" for n in changed), file=sys.stdout)
        if not only_today and not only_preset and not changed:
            print("  The same programmes on both.", file=sys.stdout)
    return preset


def schedule_profile(cat, folder, channel_list, seed, only, loudness, loudness_target, listed, items):
    """One profile's schedule-N.json, listings.json and stats.json, in `folder`."""
    folder.mkdir(parents=True, exist_ok=True)
    stats_path = folder / "stats.json"
    stats = load_json(stats_path, {})
    channels = {c["number"]: c for c in stats.get("channels", [])}
    listings_path = folder / "listings.json"
    by_channel = {int(n): entries for n, entries in load_json(listings_path, {}).get("channels", {}).items()}
    for channel, number, spec in channel_list:
        if only in (None, number):
            channels[number] = schedule(cat, channel, seed, loudness, loudness_target, spec)
            by_channel[number] = channels[number].pop("listing")
    write_listings(listings_path, by_channel)
    # The numbers on the about page
    ok = [t for t in items if t["status"] == "ok" and t.get("playable") is not False]
    years = [y for t in ok for y in [t.get("year")] if isinstance(y, int) and 1950 < y < 2030]
    stats_path.write_text(json.dumps({
        "updated": cat.get("updated"),
        "items_examined": len(items),
        "accepted": len(ok),
        "tapes": sum(1 for t in ok if t["kind"] == "tape"),
        "episodes": sum(1 for t in ok if t["kind"] == "episode"),
        "films": sum(1 for t in ok if t["kind"] == "film"),
        "programmes": len({t["programme"] for t in ok if t["kind"] == "episode"}),
        "hours": round(sum(t["duration"] for t in ok) / 3600),
        "uploads": len({t["id"] for t in ok}),
        "years": [min(years), max(years)] if years else None,
        "programmes_listed": listed,
        "rules": {"max_share": MAX_SHARE, "max_per_day": MAX_PER_DAY, "repeat_gap_hours": MIN_REPEAT_GAP / 3600,
                  "film_gap_hours": FILM_GAP / 3600, "max_loop_days": MAX_LOOP_DAYS},
        "channels": [channels[n] for n in sorted(channels)],
    }, indent=1, ensure_ascii=False), encoding="utf-8")


def schedule(cat, channel, seed=1997, loudness=None, loudness_target=None, spec=None, titles=None, copies=None):
    # The plan gathers what the channel shows (queues, films, news, segments, break pieces) and the rules for laying
    # it out, whoever built it (plan.build_plan: today's Classic/themed setup, or a v2 channel from the tagged
    # catalogue). From here down there's one layout, reading the plan — no Classic-vs-themed branch (design 6.9).
    chan_plan = plan.build_plan(cat, channel, seed, spec=spec, titles=titles, copies=copies)
    by_prog, tapes, films, news = chan_plan["by_prog"], chan_plan["tapes"], chan_plan["films"], chan_plan["news"]
    pieces, queues = chan_plan["pieces"], chan_plan["queues"]
    commercial, themed = chan_plan["commercial"], chan_plan["themed"]
    opens, closes = chan_plan["opens"], chan_plan["closes"]
    news_hours, news_gap = chan_plan["news_hours"], chan_plan["news_gap"]
    rating, break_len = chan_plan["rating"], chan_plan["break_len"]
    films_mode, knobs = chan_plan["films_mode"], chan_plan["knobs"]
    watershed_on, dayparts_filter = chan_plan["watershed"], chan_plan["dayparts_filter"]
    number, label, closed_text_base = chan_plan["number"], chan_plan["label"], chan_plan["closed_text"]
    max_share, max_per_day = knobs["max_share"], knobs["max_per_day"]
    repeat_gap, max_loop_days = knobs["repeat_gap"], knobs["max_loop_days"]
    rng = random.Random(seed)
    # Films: films_per_day is a soft target, min_film_gap a hard floor; where they conflict the gap wins (10/day with
    # a 12h gap yields 2/day, no error). Classic/themed carry a single film_gap from the legacy route.
    if "films_per_day" in knobs:
        film_gap = max(DAY / knobs["films_per_day"], knobs["min_film_gap"]) if knobs["films_per_day"] else FILM_GAP
    else:
        film_gap = chan_plan["film_gap"]
    # What suits each programme, within the hours the channel is on air (anything goes on a channel
    # whose hours don't include the programme's usual time, such as a sitcom on the children's channel).
    open_parts = frozenset(daypart(t) for t in range(opens, closes, 1800))
    # Dayparts steer ties only (parts_for, below), so an all-one-daypart channel isn't starved; a channel that sets
    # `dayparts` hardens it to a filter, narrowing every queue to those parts.
    def parts_of(q):
        fits = parts_for(q[0]) & open_parts
        if dayparts_filter is not None:
            fits &= dayparts_filter & open_parts
        return fits or (dayparts_filter & open_parts if dayparts_filter is not None else ANY_TIME) or ANY_TIME
    suits = {name: parts_of(q) for name, q in queues.items()}
    # Made for after the watershed: night only, never anywhere else even if nothing else fits. With the watershed
    # on, anything rated 18 (episode, season or show) is held back too, generalising today's hand `late` set to
    # every rated item (films are held by film_fits; this covers the queues).
    late = {
        name for name, q in queues.items()
        if watershed_on and (
            name in AFTER_WATERSHED_PROGRAMMES
            or (q[0]["kind"] == "episode" and re.search(AFTER_WATERSHED, q[0]["chapters"][0].get("summary") or "", re.I))
            or q[0].get("rating") == "18")}
    for name in late:
        suits[name] = frozenset({"night"})

    def with_breaks(length, parts=1):
        return length + (break_len * parts if pieces else 0)

    def length_with_breaks(f):
        return with_breaks(f["duration"], len(film_slots(f, commercial)))

    run = {name: sum(with_breaks(t["duration"]) for t in q) for name, q in queues.items()}
    # Each programme's share of the airtime is in proportion to the length of its run, but no more than
    # max_share — never below an equal split, so a 2-show channel splits 50/50 rather than being starved by 6%
    # (airtime_shares applies the floor). What the giants give up goes to the rest, which then reach the end of
    # their runs sooner and go round again.
    weight = airtime_shares(run, max_share)
    # The loop is long enough for every run to be seen through at its share (an output, capped at max_loop_days),
    # counting only the hours the channel is on air and not the films.
    on_air = closes - opens
    film_day = (DAY / film_gap) * (sum(length_with_breaks(f) for f in films) / len(films) if films else 0)
    programme_day = max(on_air - film_day, on_air / 2)
    need = max([sum(run.values())] + [run[n] / weight[n] for n in run if weight[n]]) / programme_day if run else 1
    days = min(max_loop_days, max(1, math.ceil(need)))
    # Lay the loop out; if any run isn't seen through (children's shows only get the daytime, say),
    # lengthen the loop and lay it out again, up to MAX_LOOP_DAYS.
    for _attempt in range(5):
        end = days * DAY
        pos = dict.fromkeys(queues, 0)
        rng = random.Random(seed)
        for p in pieces:
            p["used"] = 0
        closed_text = (EMPTY_TEXT if (themed or films_mode == "only") and not queues and not films
                       else closed_text_base)

        # Lay the days out in order. A film goes in whenever ~16 hours have passed since the last one started
        # (at least one a day and never more than two), choosing one whose rating suits the time; once every
        # film has been shown they go round again. On commercial channels a break of adverts from the same era
        # runs between programmes; on the BBC, a short continuity junction.
        items, film_starts, clock, since = [], [], 0.0, film_gap / 2
        programme_since_break = 0.0
        last_shown, shown_on = {}, {}
        aired = dict.fromkeys(queues, 0.0)
        aired_total = 0.0
        film_pool = list(films)
        news_shown, last_news = 0, -news_gap / 2

        def add(it):
            nonlocal clock, since, programme_since_break
            items.append(it)
            clock += it["duration"]
            since += it["duration"]
            programme_since_break = 0.0 if it.get("break") else programme_since_break + it["duration"]

        def add_break(year, region, always=False, align=True):
            if not pieces:
                return
            if themed:   # between every programme, lined up to the quarter hour where it can be
                for it in break_slots(pieces, year, region, quarter_break(clock) if align else BREAK_LEN, loudness):
                    add(it)
            elif always or programme_since_break >= BREAK_EVERY:
                add(break_slot(pick_break(pieces, year, region), commercial, loudness))

        def close_until_open():
            """Off air until the channel next opens (or the loop ends)."""
            nonlocal clock
            day_start = clock - clock % DAY
            reopen = day_start + opens if clock % DAY < opens else day_start + DAY + opens
            length = min(reopen, end) - clock
            items.append(closedown(length, closed_text))
            clock += length

        def next_up(n):
            q = queues[n]
            return q[pos[n] % len(q)]

        gap = (MAX_BREAK if themed else break_len) if pieces else 0
        while clock < end - 1:
            tod = clock % DAY
            if not opens <= tod < closes:
                close_until_open()
                continue
            # What fits before the loop ends or, on a channel with hours, before it closes.
            room = (end - clock if (opens, closes) == (0, DAY) else min(end - clock, closes - tod)) - gap
            if since >= film_gap and films:
                if not film_pool:
                    film_pool = list(films)   # every film has been shown: round again
                film = next((f for f in film_pool if length_with_breaks(f) <= room
                             and film_fits(length_with_breaks(f), rating(f), clock + gap)), None)
                if film:
                    film_pool.remove(film)
                    era = rng.randint(1990, 2005)   # the year it's "being shown", for the adverts
                    add_break(era, None, always=True)   # always, so the watershed check above holds exactly
                    film_starts.append((clock, film))   # after the opening break, so watershed times are exact
                    since = 0.0
                    for i, part in enumerate(film_slots(film, commercial, loudness)):
                        if i:
                            add_break(era, None, always=True, align=False)
                        add(part)
                    continue
            if news and clock - last_news >= news_gap and news_hours[0] <= tod < news_hours[1]:
                bulletin = news[news_shown % len(news)]
                if bulletin["duration"] <= room:
                    news_shown += 1
                    last_news = clock
                    add_break(bulletin.get("year") or 1997, bulletin.get("region"))
                    add(slot(bulletin, loudness=loudness))
                    continue
            # Next up: something that suits this part of the day (made for it, then fine at any time), not shown
            # too often today or too recently, and furthest behind its share of the airtime so far.
            part, today = daypart(clock), int(clock // DAY)
            # (Being made for this time of day only breaks ties: every programme also gets its fair share.)
            best = min(((part not in suits[n], shown_on.get((n, today), 0) >= max_per_day,
                         clock - last_shown.get(n, -DAY) < repeat_gap,
                         round(aired[n] / (weight[n] * aired_total + 1), 1), last_shown.get(n, -DAY), suits[n] == ANY_TIME, n)
                        for n in queues if next_up(n)["duration"] <= room
                        and ((n not in late and not next_up(n).get("nsfw")) or part == "night")
                        and (dayparts_filter is None or part in dayparts_filter)),   # hard only when `dayparts` set
                       default=None)
            if not best:
                if films_mode == "only" and films and since < film_gap and clock < end - 1:
                    # Films only: nothing else fills the gap, so wait out the hard floor (dead air) until the next
                    # film is due rather than breaking. The film goes in at the top of the loop once since >= gap.
                    wait = min(film_gap - since, end - clock)
                    items.append(closedown(wait, closed_text))
                    clock += wait
                    since += wait
                    continue
                if closes - tod < end - clock and (opens, closes) != (0, DAY):
                    close_until_open()   # nothing fits before tonight's close: close early
                    continue
                break
            name = best[-1]
            tape = next_up(name)
            pos[name] += 1
            add_break(tape.get("year") or 1997, tape.get("region"))
            last_shown[name] = clock
            shown_on[(name, today)] = shown_on.get((name, today), 0) + 1
            add(slot(tape, loudness=loudness))
            aired[name] += with_breaks(tape["duration"])
            aired_total += with_breaks(tape["duration"])

        if end - clock >= 1:
            items.append(closedown(end - clock, closed_text))
        unfinished = [n for n in queues if pos[n] < len(queues[n])]
        if not unfinished or days >= max_loop_days:
            break
        days = min(max_loop_days, math.ceil(days * min(2, max(len(queues[n]) / max(pos[n], 1) for n in unfinished))))

    out = profile_folder(chan_plan["profile"]) / f"schedule-{number}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"channel": f"Channel {number}", "number": number, "loudness_target": loudness_target,
                               **compact(items)}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    per_day = Counter(int(s // DAY) for s, _ in film_starts)
    # (a themed channel's break can be several pieces of reel in a row: it counts once)
    n_breaks = sum(1 for i, it in enumerate(items) if it.get("break") and not (i and items[i - 1].get("break")))
    off_air = sum(it["duration"] for it in items if it.get("closedown"))
    episodes = sum(len(q) for q in queues.values())
    unfinished = sorted((n for n in queues if pos[n] < len(queues[n])), key=lambda n: pos[n] - len(queues[n]))
    repeats = sum(1 for n in queues if pos[n] > len(queues[n]))
    print(f"Channel {number} ({label}): {days} days, {len(queues)} programmes and tapes ({episodes} episodes), "
          f"{repeats} going round again, {len(film_starts)} films "
          f"(per day: {', '.join(str(per_day[d]) for d in range(min(days, 14)))}{'…' if days > 14 else ''}), "
          f"{n_breaks} {'ad breaks' if commercial else 'junctions'} from {len(pieces)} pieces, "
          f"{off_air / 3600:.1f}h off air, {out.stat().st_size / 1e6:.1f} MB -> {out.relative_to(ROOT)}", file=sys.stderr)
    if unfinished:
        print("  Not seen through in one loop (they start again from the beginning when it does): "
              + ", ".join(f"{n} ({pos[n]} of {len(queues[n])})" for n in unfinished[:6]), file=sys.stderr)
    for s, f in film_starts[:8]:
        tod = s % DAY
        print(f"  day {int(s // DAY) + 1} {int(tod // 3600):02d}:{int(tod % 3600 // 60):02d} UTC  "
              f"{film_label(f)} {f['duration'] / 3600:.1f}h {rating(f) or ''}", file=sys.stderr)
    if off_air > days * (DAY - (closes - opens) + 3600):
        print("  Warning: more than an hour a day off air beyond the channel's closed hours: it needs more programmes.",
              file=sys.stderr)

    # For the about page
    programme_air = sum(aired[n] for n in by_prog) or 1
    return {
        "number": number,
        "loop_days": days,
        "hours_on_air": round((end - off_air) / 3600),
        "programmes": len(by_prog),
        "episodes": sum(len(q) for q in by_prog.values()),
        "episode_hours": round(sum(t["duration"] for q in by_prog.values() for t in q) / 3600),
        "tapes": len(tapes),
        "tape_hours": round(sum(t["duration"] for t in tapes) / 3600),
        "films": len(films),
        "films_shown": len(film_starts),
        "breaks": n_breaks,
        "break_kind": "ad breaks" if commercial else "continuity junctions",
        "break_reels": len({p["reel"]["id"] for p in pieces}),
        "repeating": repeats,
        "hours": [opens // 3600, closes // 3600],
        "biggest": [{"name": n, "episodes": len(by_prog[n]), "share": round(aired[n] / programme_air, 3)}
                    for n in sorted(by_prog, key=lambda n: -aired[n])[:5]],
        "listing": listing(by_prog, news, tapes, films, pieces, number),
    }


def write_listings(path, by_channel):
    """listings.json for the catalogue page: every channel's listing, and the same thing shown on several
    channels (a film, say) merged into one entry with all its channel numbers."""
    merged = {}
    for number in sorted(by_channel):
        for e in by_channel[number]:
            m = merged.setdefault((e["kind"], e["key"]), {**e, "channels": []})
            m["channels"] = sorted(set(m["channels"]) | {number})
    path.write_text(json.dumps({"channels": {str(n): v for n, v in sorted(by_channel.items())},
                                "entries": sorted(merged.values(), key=lambda e: e["name"].lower())},
                               ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def listing(by_prog, news, tapes, films, pieces, number):
    """Everything a channel shows, for the catalogue page. Each entry's `key` is what the page finds it by in
    the schedule: a programme's name (its episodes' first chapter), a film's slot title, or a tape or reel's id."""
    def first_year(items):
        years = [t["year"] for t in items if isinstance(t.get("year"), int)]
        return min(years) if years else None

    bulletins = {}
    for t in news:
        bulletins.setdefault(t["programme"], []).append(t)
    out = [{"key": n, "name": n, "kind": "show", "year": first_year(q), "episodes": len(q)} for n, q in by_prog.items()]
    out += [{"key": n, "name": n, "kind": "news", "year": first_year(q), "episodes": len(q)} for n, q in bulletins.items()]
    out += [{"key": t["id"], "name": t["title"], "kind": "tape", "year": t.get("year"), "episodes": 1} for t in tapes]
    out += [{"key": f"Film: {film_label(f)}", "name": f["title"], "kind": "film", "year": f["year"], "episodes": 1}
            for f in films]
    reels = {p["reel"]["id"]: p["reel"] for p in pieces}
    out += [{"key": r["id"], "name": r["title"], "kind": "reel", "year": r.get("year"), "episodes": 1} for r in reels.values()]
    for e in out:
        e["channels"] = [number]
    return out


def airtime_shares(sizes, cap):
    """Shares of the airtime in proportion to size, none above `cap`; what's over is shared among the rest."""
    cap = max(cap, 1 / max(1, len(sizes)))
    shares, free, left = {}, dict(sizes), 1.0
    while free:
        total = sum(free.values()) or 1
        over = [n for n, s in free.items() if s / total * left > cap]
        if not over:
            shares.update({n: s / total * left for n, s in free.items()})
            break
        for n in over:
            shares[n] = cap
            left -= cap
            del free[n]
    return shares


def compact(items):
    """The schedule as each distinct programme, film part, break or closedown once ("media"), and the
    running order as references to them with their lengths and start points ("slots"). A loop of months
    would otherwise repeat every episode's details at each showing."""
    media, index, slots = [], {}, []
    for it in items:
        base = {k: v for k, v in it.items() if k not in ("start", "duration")}
        key = json.dumps(base, sort_keys=True)
        if key not in index:
            index[key] = len(media)
            media.append(base)
        s = [index[key], round(it["duration"], 2)]
        if it.get("start"):
            s.append(round(it["start"], 2))
        slots.append(s)
    return {"version": 2, "media": media, "slots": slots}
