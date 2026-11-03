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
from .config import ROOT, SCHEDULES, load_json
from .copies import copies as build_copies
from .profiles import CLASSIC, all_profile_ids
from .programmes import load_programmes, match_programme
from .text import EP_NUMBER, file_label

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
NEWS_REPEAT = 14 * 24 * 3600   # a channel with few news editions doesn't repeat one within a fortnight
NEWS_HOURS = (17 * 3600, 22 * 3600)   # news goes out in the early evening (UTC), or a channel's last hours on air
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
LOUDNESS_HEADROOM = 6   # dB below a typical programme: room for the player to bring quiet videos up
EMPTY_TEXT = "Nothing is scheduled on this channel yet."


def film_label(f):
    return f"{f['title']} ({f['year']})" if f.get("year") else f["title"]


def no_watershed(f):
    """A channel with the watershed off still keeps films viewers reported as NSFW to the night (see reports)."""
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
    otherwise the air date, an episode or part number, then the file name (numbers compared as numbers). Kept as a
    shared helper the match pipeline (match.segment_role, season inference and copy ordering) still uses; the old
    legacy scheduling route that also used it is gone (task 34)."""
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
    """Every profile's schedules (Classic and those in catalogue/profiles), or just `profile`'s. Every profile is a
    version 2 profile now (task 34): Classic is the preset in catalogue/profiles/classic.json, built from the
    tagged catalogue through the select route like any other, so the same code path serves them all."""
    cat = {"items": db.load_items(), "updated": db.get_state("updated")}
    if not cat["items"]:
        sys.exit("No catalogue yet: run `python -I tools/catalogue.py crawl` (or `migrate`) first.")
    titles = db.load_titles()
    if not titles:
        sys.exit("No tagged catalogue yet: run `python -I tools/catalogue.py match` (it runs `tag`) first.")
    items_by_key = {t.get("key", t["id"]): t for t in cat["items"]}
    copies = build_copies(db.load_matches(), items_by_key)
    loudness = db.loudness()   # "id/file" -> LUFS
    levels = sorted(v for v in loudness.values() if v is not None)
    # What the player levels each video to
    loudness_target = round(levels[len(levels) // 2] - LOUDNESS_HEADROOM, 1) if levels else None
    for pid in [profile] if profile else all_profile_ids():
        p = read_profile(pid)
        channels = [(ch["number"], ch) for ch in p["channels"]]
        # How many titles the wanted list carries (Classic's curated list plus any profile lists): what was asked
        # for, against what has a copy to watch (the about page's "programmes listed").
        listed = sum(1 for t in titles if pid in (t.get("wanted_by") or []))
        print(f"Profile {pid}:", file=sys.stderr)
        schedule_profile(cat, profile_folder(pid), channels, seed, only, loudness, loudness_target, listed,
                         cat["items"], titles, copies, p["settings"])


def read_profile(pid):
    """A profile's channels, read as version 2 (profile_v2). Classic is the preset in classic.json; every other
    profile is a version 2 file in catalogue/profiles/."""
    from . import profile_v2
    path = ROOT / "catalogue" / "profiles" / f"{pid}.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    return profile_v2.read(pid, data)


# Classic's five channels, read from the preset, for anything that wants them without a schedule build.
def classic_preset():
    return read_profile(CLASSIC)


def schedule_profile(cat, folder, channel_list, seed, only, loudness, loudness_target, listed, items, titles, copies,
                     settings):
    """One profile's schedule-N.json, listings.json and stats.json, in `folder`."""
    folder.mkdir(parents=True, exist_ok=True)
    stats_path = folder / "stats.json"
    stats = load_json(stats_path, {})
    channels = {c["number"]: c for c in stats.get("channels", [])}
    listings_path = folder / "listings.json"
    by_channel = {int(n): entries for n, entries in load_json(listings_path, {}).get("channels", {}).items()}
    for number, ch in channel_list:
        if only in (None, number):
            channels[number] = schedule(cat, ch, seed, loudness, loudness_target, titles=titles, copies=copies)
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
        # The profile's layout knobs (profile_v2 GLOBAL_SETTINGS); the film gap is the hard floor min_film_gap, the
        # films_per_day target permitting (schedule works the effective gap out the same way).
        "rules": {"max_share": settings["max_share"], "max_per_day": settings["max_per_day"],
                  "repeat_gap_hours": settings["repeat_gap"], "film_gap_hours": settings["min_film_gap"],
                  "max_loop_days": settings["max_loop_days"]},
        "channels": [channels[n] for n in sorted(channels)],
    }, indent=1, ensure_ascii=False), encoding="utf-8")


def schedule(cat, channel, seed=1997, loudness=None, loudness_target=None, titles=None, copies=None):
    # The plan gathers what the channel shows (queues, films, news, segments, break pieces) and the rules for laying
    # it out (plan.build_plan: a version 2 channel built from the tagged catalogue through the select route). From
    # here down there's one layout, reading the plan (design 6.9).
    chan_plan = plan.build_plan(cat, channel, seed, titles=titles, copies=copies)
    by_prog, tapes, films, news = chan_plan["by_prog"], chan_plan["tapes"], chan_plan["films"], chan_plan["news"]
    pieces, queues = chan_plan["pieces"], chan_plan["queues"]
    commercial = chan_plan["commercial"]
    opens, closes = chan_plan["opens"], chan_plan["closes"]
    news_hours, news_gap = chan_plan["news_hours"], chan_plan["news_gap"]
    rating, break_len = chan_plan["rating"], chan_plan["break_len"]
    films_mode, knobs = chan_plan["films_mode"], chan_plan["knobs"]
    watershed_on, dayparts_filter = chan_plan["watershed"], chan_plan["dayparts_filter"]
    number, label, closed_text_base = chan_plan["number"], chan_plan["label"], chan_plan["closed_text"]
    max_share, max_per_day = knobs["max_share"], knobs["max_per_day"]
    repeat_gap, max_loop_days = knobs["repeat_gap"], knobs["max_loop_days"]
    rng = random.Random(seed)
    # Films: films_per_day is a soft target, min_film_gap a hard floor; where they conflict the gap wins (10/day
    # with a 12h gap yields 2/day, no error).
    film_gap = max(DAY / knobs["films_per_day"], knobs["min_film_gap"]) if knobs["films_per_day"] else FILM_GAP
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
        closed_text = (EMPTY_TEXT if films_mode == "only" and not queues and not films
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
            if always or programme_since_break >= BREAK_EVERY:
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

        gap = break_len if pieces else 0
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
