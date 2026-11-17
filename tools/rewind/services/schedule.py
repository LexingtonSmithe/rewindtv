"""Each channel's schedule: a loop of whole days laid out from the catalogue, written for the web player
as web/public/schedules/<id>/<id>_schedule_N.json, with the numbers for its about page in <id>_stats.json."""
import json
import math
import random
import re
import statistics
import sys
from collections import Counter
from datetime import datetime, timezone

from ..config import DATABASE, ROOT, SCHEDULES, load_json
from ..library import catalogue, plan
from ..library.adverts import COMMERCIAL, FOR_CHILDREN, JUNCTION_REEL, tags  # noqa: F401
from ..library.copies import copies as build_copies
from ..library.layout import BREAK_LEN, JUNCTION_LEN, NEWS_HOURS, NEWS_REPEAT, break_reels, cut_reels, might_suit, no_watershed  # noqa: F401
from ..library.profiles import all_profile_ids, read_profile
from ..library.steps.tag import completeness
from ..library.tags import AFTER_WATERSHED, ANY_TIME, PART_RULES, TAPE_PART_RULES
from ..store import archive, title_values
from ..store import copies as copy_store
from ..store import loudness as loudness_store

FILM_GAP = 16 * 3600      # a film starts every 16 hours or so: at least one a day, never more than two
SCHEDULE_FIELDS = ("id", "title", "file", "duration", "description", "timing", "chapters", "date", "region")
DAY = 24 * 3600
# The loop is a whole number of days starting at midnight UTC, so every slot airs at the same time each
# day. UK time is UTC in winter and an hour ahead in summer, so these limits hold all year round.
WATERSHED = {"light": 21 * 3600, "heavy": 23 * 3600}   # earliest start for films with nudity
NIGHT_ENDS = 4.5 * 3600                                  # ...and they must finish by 04:30 UTC (05:30 BST)


BREAK_EVERY = 12 * 60                # ...and no more often than this, so short clips don't each get one
FILM_PART = 25 * 60                  # films get a break about every 25 minutes
# The day in five parts, by UTC hour (UK time is the same in winter, an hour on in summer).
DAYPARTS = [(0, "night"), (6, "morning"), (12, "lunch"), (14, "afternoon"), (18, "evening"), (22, "night")]
# Hours on air, in UTC, for channels that don't run all night: the children's channel is on from
# 06:00 to 18:00 UTC (07:00-19:00 in summer, 06:00-18:00 in winter).
LOUDNESS_HEADROOM = 6   # dB below a typical programme: room for the player to bring quiet videos up
EMPTY_TEXT = "Nothing is scheduled on this channel yet."
# Programmes within this much airtime of each other against their shares count as level, and the one made for the
# time of day goes first; one further behind goes first whatever the time (the daypart is only a soft target). So a
# programme gets at most about this much ahead of its share by suiting the time of day.
SHARE_BAND = 2 * 3600
# A file isn't shown again within this long while another programme has one that hasn't been
FILE_GAP = 24 * 3600
# A show qualifies for double bills with at least this many times the channel's median episode count
DOUBLE_BILL_FROM = 2


def file_of(t):
    """What identifies one file in the layout: its upload and file name."""
    return (t.get("id"), t.get("file"))


def film_name(f):
    """A film's name: the title record's (carried on the media as `info["show"]`, the catalogue's own name),
    falling back to the media file's own title. A film upload's `media_files.title` is usually empty — the name
    lives on the title it's a copy of — so the title record is the authority."""
    return (f.get("info") or {}).get("show") or f.get("title")


def film_label(f):
    name = film_name(f)
    return f"{name} ({f['year']})" if f.get("year") else name


def film_fits(length, nudity, clock):
    if not nudity:
        return True
    start = clock % DAY
    end = start + length
    return (start >= WATERSHED[nudity] and end <= DAY + NIGHT_ENDS) or end <= NIGHT_ENDS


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
    info = t.get("info")
    if info is not None:
        # Stamp the programme's PanelInfo onto each of its chapters, so the web panel reads `c.info` directly
        # (scheduler-rebuild R1.1). The chapters are copied so the shared crawl item is left untouched. A file with
        # no chapter listing (most films) gets one chapter for the whole file: without it the info was lost and the
        # panel showed it as a break, with no archive.org link. The guide names a programme by that chapter, so an
        # upload with no title of its own (an event's added by link) takes its title's name: the World Cup's matches
        # once went out nameless.
        chapters = it.get("chapters") or [{"at": 0, "title": it.get("title") or info.get("show") or ""}]
        it["chapters"] = [{**c, "info": info} for c in chapters]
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
    """The parts of the day a programme or tape suits, a soft target: the title's own tagged dayparts (`tag`, hand
    corrections included, carried onto the media by plan), else worked out from the episode's summary or the tape's
    title; any time if nothing says otherwise."""
    if t.get("dayparts"):
        return frozenset(t["dayparts"])
    if t.get("soap"):
        return frozenset({"evening"})   # the soaps went out in the early evening
    if t["kind"] == "episode":
        text, rules = t["programme"] + " " + ((t.get("chapters") or [{}])[0].get("summary") or ""), PART_RULES
    else:
        text, rules = t["title"], TAPE_PART_RULES
    return next((frozenset(parts) for pattern, parts in rules if re.search(pattern, text, re.I)), ANY_TIME)


def profile_folder(pid):
    """Where a profile's schedules go: a folder of its own, web/public/schedules/<id>/."""
    return SCHEDULES / pid


def schedule_all(seed=1997, only=None, profile=None, film_seed=None):
    """Every profile's schedules (each catalogue/profiles/<id>_profile.json), or just `profile`'s. Every profile is
    a version 2 preset (task 34, phase 4): preset_0 is Classic, and each is built from the tagged catalogue through
    the select route the same way, so one code path serves them all. Films are shuffled afresh on every run (a new
    `film_seed`, printed so a run can be repeated) while shows keep their run order on `seed`."""
    if film_seed is None:
        film_seed = random.SystemRandom().randrange(2 ** 31)
    print(f"Films shuffled with --film-seed {film_seed}", file=sys.stderr)
    cat = {"items": archive.catalogue_files()}
    if not cat["items"]:
        sys.exit(f"No archive.org uploads in the database ({DATABASE.path}): nothing to schedule. Run "
                 "`python -I tools/catalogue.py request` on a list, or point REWIND_DATABASE at the catalogue.")
    titles = with_owner_flags(catalogue.titles(completeness=completeness))
    if not titles:
        sys.exit(f"No titles in the database ({DATABASE.path}): nothing to schedule. Run "
                 "`python -I tools/catalogue.py request` on a list (it tags what it adds) first.")
    cat["updated"] = last_updated(cat["items"], titles)
    items_by_key = {t.get("key", t["id"]): t for t in cat["items"]}
    copies = build_copies(copy_store.placements(), items_by_key)
    loudness = loudness_store.levels_by_path()   # "id/file" -> LUFS
    levels = sorted(v for v in loudness.values() if v is not None)
    # What the player levels each video to
    loudness_target = round(levels[len(levels) // 2] - LOUDNESS_HEADROOM, 1) if levels else None
    # When this run rebuilt the loops, so the web client can tell a reseed from a mere catalogue refresh (R6): every
    # profile in one run shares the stamp, and a later run always produces a newer one. Distinct from `updated`
    # (the catalogue timestamp), which wouldn't change on a rebuild of the same catalogue.
    built = datetime.now(timezone.utc).isoformat()
    for pid in [profile] if profile else all_profile_ids():
        p = read_profile(pid)
        channels = [(ch["number"], ch) for ch in p["channels"]]
        # The titles the profile asks for by name (its channels' include lists): the about page's "programmes listed"
        listed = len({line.strip().lower() for ch in p["channels"] for line in ch.get("include") or [] if line.strip()})
        print(f"Profile {pid}:", file=sys.stderr)
        schedule_profile(cat, profile_folder(pid), channels, seed, only, loudness, loudness_target, listed,
                         cat["items"], titles, copies, p["settings"], built, film_seed)


def last_updated(items, titles):
    """When the catalogue last changed, from its own dates: the newest link check of an upload, or the newest request
    or links check of a title (an ISO date), or None if it has none."""
    dates = [t.get("checked") for t in items] + [t.get(k) for t in titles for k in ("requested_at", "links_checked_at")]
    dates = [d[:10] for d in dates if isinstance(d, str) and d]
    return max(dates) if dates else None


def schedule_profile(cat, folder, channel_list, seed, only, loudness, loudness_target, listed, items, titles, copies,
                     settings, built=None, film_seed=None):
    """One profile's <id>_schedule_N.json, <id>_listings.json and <id>_stats.json, in `folder` (named for the id).
    `built` is this run's build stamp (R6): it changes on every rebuild so the client can wipe a preset's stale
    favourites. None (no stamp passed) keeps the file's existing `built`, so a single-channel rebuild doesn't drop
    the stamp of the loop it isn't touching."""
    folder.mkdir(parents=True, exist_ok=True)
    pid = folder.name
    stats_path = folder / f"{pid}_stats.json"
    stats = load_json(stats_path, {})
    channels = {c["number"]: c for c in stats.get("channels", [])}
    built = built if built is not None else stats.get("built")
    listings_path = folder / f"{pid}_listings.json"
    by_channel = {int(n): entries for n, entries in load_json(listings_path, {}).get("channels", {}).items()}
    for number, ch in channel_list:
        if only in (None, number):
            channels[number] = schedule(cat, ch, seed, loudness, loudness_target, titles=titles, copies=copies,
                                        film_seed=None if film_seed is None else film_seed + number)
            by_channel[number] = channels[number].pop("listing")
    entries = write_listings(listings_path, by_channel)
    # The numbers on the about page
    ok = [t for t in items if t["status"] == "ok" and t.get("playable") is not False]
    years = [y for t in ok for y in [t.get("year")] if isinstance(y, int) and 1950 < y < 2030]
    every_copy = [c for by_episode in copies.values() for cs in by_episode.values() for c in cs]
    stats_path.write_text(json.dumps({
        "updated": cat.get("updated"),
        # When this run rebuilt the loop (R6): the web client wipes a preset's favourites when this changes.
        "built": built,
        # The stats page's tiles: what this preset shows, each thing once however many channels show it
        "preset": preset_totals(entries),
        # What the catalogue holds (R7.2): its titles, their copies, and the copies confirmed playable
        "titles": len(titles),
        "copies": len(every_copy),
        "playable": sum(1 for c in every_copy if c.get("playable") is True),
        "tapes": sum(1 for t in ok if t["kind"] == "tape"),
        "episodes": sum(1 for t in ok if t["kind"] == "episode"),
        "films": sum(1 for t in ok if t["kind"] == "film"),
        "programmes": len({t.get("programme") for t in ok if t["kind"] == "episode" and t.get("programme")}),
        "hours": round(sum(t["duration"] for t in ok) / 3600),
        "uploads": len({t["id"] for t in ok}),
        "years": [min(years), max(years)] if years else None,
        "programmes_listed": listed,
        # The profile's layout knobs (profile_v2 GLOBAL_SETTINGS); the film gap is the hard floor min_film_gap, the
        # films_per_day target permitting (schedule works the effective gap out the same way).
        "rules": {"max_share": settings["max_share"], "max_per_day": settings["max_per_day"],
                  "repeat_gap_hours": settings["repeat_gap"], "film_gap_hours": settings["min_film_gap"],
                  "max_loop_days": settings["max_loop_days"], "double_bills": settings["double_bills"]},
        "channels": [channels[n] for n in sorted(channels)],
    }, indent=1, ensure_ascii=False), encoding="utf-8")


def with_owner_flags(titles):
    """The titles with the owner's flags the layout reads that tag doesn't store: `after_watershed` (retire-hand-lists
    R1.3: made for after the watershed, night only)."""
    values = title_values.all_values()
    for t in titles:
        if values.get(t["key"], {}).get("after_watershed"):
            t["after_watershed"] = True
    return titles


def schedule(cat, channel, seed=1997, loudness=None, loudness_target=None, titles=None, copies=None, film_seed=None):
    # The plan gathers what the channel shows (queues, films, news, segments, break pieces) and the rules for laying
    # it out (plan.build_plan: a version 2 channel built from the tagged catalogue through the select route). From
    # here down there's one layout, reading the plan (design 6.9).
    chan_plan = plan.build_plan(cat, channel, seed, titles=titles, copies=copies, film_seed=film_seed)
    film_rng = random.Random(seed if film_seed is None else film_seed)
    by_prog, tapes, films, news = chan_plan["by_prog"], chan_plan["tapes"], chan_plan["films"], chan_plan["news"]
    pieces, queues = chan_plan["pieces"], chan_plan["queues"]
    commercial = chan_plan["commercial"]
    opens, closes = chan_plan["opens"], chan_plan["closes"]
    news_hours, news_gap = chan_plan["news_hours"], chan_plan["news_gap"]
    rating, break_len = chan_plan["rating"], chan_plan["break_len"]
    films_mode, knobs = chan_plan["films_mode"], chan_plan["knobs"]
    watershed_on = chan_plan["watershed"]
    number, label, closed_text_base = chan_plan["number"], chan_plan["label"], chan_plan["closed_text"]
    max_share, max_per_day = knobs["max_share"], knobs["max_per_day"]
    repeat_gap, max_loop_days = knobs["repeat_gap"], knobs["max_loop_days"]
    double_chance = knobs["double_bills"]
    rng = random.Random(seed)
    # A films-"only" channel shows nothing but films, back-to-back: the films_per_day/min_film_gap pacing meant to
    # space films *among* shows doesn't apply (there are no shows to space them against), so the gap is zero and the
    # whole pool plays in sequence. films:"yes"/"no" keep the paced gap below.
    films_only = films_mode == "only"
    # Films: films_per_day is a soft target, min_film_gap a hard floor; where they conflict the gap wins (10/day
    # with a 12h gap yields 2/day, no error).
    film_gap = 0.0 if films_only else (
        max(DAY / knobs["films_per_day"], knobs["min_film_gap"]) if knobs["films_per_day"] else FILM_GAP)
    # Long programmes (a match, a pay-per-view: long_from and over) are paced like films: long_per_day a soft
    # target, min_long_gap the floor, and the gap wins. A long one waits while anything else will do (a channel of
    # nothing but long programmes still runs them, rather than going off air), and is never half of a double bill.
    long_from = knobs["long_from"]
    long_gap = max(DAY / knobs["long_per_day"], knobs["min_long_gap"])
    # What suits each programme, within the hours the channel is on air (anything goes on a channel
    # whose hours don't include the programme's usual time, such as a sitcom on the children's channel).
    open_parts = frozenset(daypart(t) for t in range(opens, closes, 1800))
    # Dayparts are a soft target only (parts_for): a programme made for this part of the day goes first, but anything
    # fills a slot nothing suits, so an all-one-daypart channel isn't starved. When a channel is on air is `hours`.
    def parts_of(q):
        return parts_for(q[0]) & open_parts or ANY_TIME
    suits = {name: parts_of(q) for name, q in queues.items()}
    # Made for after the watershed: night only, never anywhere else even if nothing else fits. With the watershed
    # on, anything rated 18 (episode, season or show) is held back too, generalising today's hand `late` set to
    # every rated item (films are held by film_fits; this covers the queues).
    made_late = {t["name"] for t in titles or () if t.get("after_watershed")}   # (the owner's, on the title)
    late = {
        name for name, q in queues.items()
        if watershed_on and (
            name in made_late
            or (q[0]["kind"] == "episode" and re.search(  # (an episode with no chapter has no summary to read)
                AFTER_WATERSHED, (q[0].get("chapters") or [{}])[0].get("summary") or "", re.I))
            or q[0].get("rating") == "18")}
    for name in late:
        suits[name] = frozenset({"night"})
    # The soaps: held to their part of the day more firmly than other programmes (see the pick below)
    soaps = {name for name, q in queues.items()
             if q[0].get("soap") or "Soap" in ((q[0].get("info") or {}).get("tags") or [])}
    # Double bills (spec double-bills): a show with at least DOUBLE_BILL_FROM times the channel's median episode count
    # sometimes goes out as two episodes back to back. Shows only (not tapes, films or news), never the soaps.
    shows = [n for n in by_prog if n in queues]
    median = statistics.median(len(queues[n]) for n in shows) if double_chance and shows else 0
    eligible = {n for n in shows
                if n not in soaps and len(queues[n]) >= 2 and len(queues[n]) >= DOUBLE_BILL_FROM * median} if median else set()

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
    weight = paced_shares(weight, run, queues, long_from, long_gap, closes - opens, films_only)
    # The loop is long enough for every run to be seen through at its share (an output, capped at max_loop_days),
    # counting only the hours the channel is on air and not the films.
    on_air = closes - opens
    if films_only:
        # A films-"only" channel's loop is as long as it takes to show its whole pool once, back-to-back, capped at
        # max_loop_days. Off-air hours and the watershed cost extra room, so this is rounded up.
        need = sum(length_with_breaks(f) for f in films) / on_air if on_air and films else 1
    else:
        film_day = (DAY / film_gap) * (sum(length_with_breaks(f) for f in films) / len(films) if films else 0)
        programme_day = max(on_air - film_day, on_air / 2)
        # A double bill's second episode doesn't count against the share, so an eligible show gets through its run in
        # about 1 / (1 + chance) of the counted airtime. But those free episodes take real airtime: the eligible shows
        # take their shares of the counted airtime, each bringing `chance` free on top, so a day holds that much less
        # counted airtime. The total stays real: every episode takes real airtime.
        counted = {n: run[n] / (1 + double_chance) if n in eligible else run[n] for n in run}
        counted_day = programme_day / (1 + double_chance * sum(weight[n] for n in eligible))
        need = (max([sum(run.values()) / programme_day] + [counted[n] / weight[n] / counted_day for n in run if weight[n]])
                if run else 1)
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
        last_shown, shown_on, last_file = {}, {}, {}
        doubled_on, doubled = set(), Counter()   # (show, day) that had a double bill; how many each show had
        aired = dict.fromkeys(queues, 0.0)
        aired_total = 0.0
        film_pool = list(films)
        news_shown, last_news = 0, -news_gap / 2
        last_long = -long_gap
        last_programme = None   # the programme that went out last (a double bill's pair counts once)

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

        def held_long(n):
            """A long programme within min_long_gap (or the long_per_day pace) of the last one's start."""
            return next_up(n)["duration"] >= long_from and clock - last_long < long_gap

        def share_used(n):
            """How much of its share a programme has had so far: under 1 behind, over 1 ahead."""
            return aired[n] / (weight[n] * aired_total + 1)

        def ahead_band(n):
            """How far ahead of its share a programme is, in SHARE_BAND steps (negative: behind)."""
            return math.floor((aired[n] - weight[n] * aired_total) / SHARE_BAND)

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
                    film_pool = film_rng.sample(films, len(films))   # every film shown: round again, reshuffled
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
            # Next up: not a long programme within the long gap, while anything else will do; never the programme
            # that just went out (a thin channel whose other shows were all at max_per_day or their file gap once ran
            # three Saturday Night Takeaways back to back: a fifth showing of something else is better); a soap only in its
            # part of the day (the soaps went out in the evening) while anything else will do; not a file shown in
            # the last FILE_GAP while a fresher one will do (so a show with one episode
            # doesn't fill a thin channel with it); not shown too often today; then furthest behind its share of the
            # airtime so far; among those about as far behind (the same SHARE_BAND), one made for this part of the
            # day, then one not shown in the last repeat_gap. Otherwise the daypart is a soft target: it never lets
            # a show run past its share, so a show that suits a part few others do (Lovejoy's mornings, the one show
            # tagged for the night) can't take that part over.
            part, today = daypart(clock), int(clock // DAY)
            best = min(((held_long(n), n == last_programme, n in soaps and part not in suits[n],
                         clock - last_file.get(file_of(next_up(n)), -FILE_GAP) < FILE_GAP,
                         shown_on.get((n, today), 0) >= max_per_day,
                         ahead_band(n), part not in suits[n],
                         clock - last_shown.get(n, -DAY) < repeat_gap,
                         round(share_used(n), 1), last_shown.get(n, -DAY), suits[n] == ANY_TIME, n)
                        for n in queues if next_up(n)["duration"] <= room
                        and ((n not in late and not next_up(n).get("nsfw")) or part == "night")),
                       default=None)
            if not best:
                if films_only and films and clock < end - 1:
                    # Films only and nothing fits right now: the gap is zero, so pacing never blocks; the only reason
                    # is the watershed holding the remaining films to the night. Fill dead air to the next half-hour
                    # and try again (a held film fits once night comes) rather than ending the loop early, so the
                    # whole length is used instead of being truncated at the first daytime run of held films.
                    step = min(1800 - clock % 1800 or 1800, end - clock)
                    items.append(closedown(step, closed_text))
                    clock += step
                    continue
                if closes - tod < end - clock and (opens, closes) != (0, DAY):
                    close_until_open()   # nothing fits before tonight's close: close early
                    continue
                break
            name = best[-1]
            tape = next_up(name)
            pos[name] += 1
            last_programme = name
            if tape["duration"] >= long_from:
                last_long = clock
            add_break(tape.get("year") or 1997, tape.get("region"))
            last_shown[name] = clock
            last_file[file_of(tape)] = clock
            shown_on[(name, today)] = shown_on.get((name, today), 0) + 1
            add(slot(tape, loudness=loudness))
            aired[name] += with_breaks(tape["duration"])
            aired_total += with_breaks(tape["duration"])
            # A double bill: the next episode straight after, within this pass of the run (never the finale with
            # episode 1), at most once a show a day, if it fits and may go out now. It counts as the same showing
            # (shown_on and last_shown are left alone) and is free under the share: out of the show's airtime and the
            # total alike. (Counting it in the total alone left every show behind its share by a growing amount,
            # most of all the big ones, which then took the picks and starved the smallest shows.)
            if (name in eligible and (name, today) not in doubled_on and pos[name] % len(queues[name])
                    and tape["duration"] < long_from and next_up(name)["duration"] < long_from):
                second = next_up(name)
                tod = clock % DAY
                room = (end - clock if (opens, closes) == (0, DAY) else min(end - clock, closes - tod)) - gap
                may_air = ((name not in late and not second.get("nsfw"))
                           or daypart(clock) == daypart(clock + gap) == "night")
                if second["duration"] <= room and may_air and rng.random() < double_chance:
                    pos[name] += 1
                    doubled_on.add((name, today))
                    doubled[name] += 1
                    add_break(second.get("year") or 1997, second.get("region"))
                    last_file[file_of(second)] = clock
                    add(slot(second, loudness=loudness))

        if end - clock >= 1:
            items.append(closedown(end - clock, closed_text))
        unfinished = [n for n in queues if pos[n] < len(queues[n])]
        if not unfinished or days >= max_loop_days:
            break
        days = min(max_loop_days, math.ceil(days * min(2, max(len(queues[n]) / max(pos[n], 1) for n in unfinished))))

    pid = chan_plan["profile"]
    out = profile_folder(pid) / f"{pid}_schedule_{number}.json"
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
          + (f"{sum(doubled.values())} double bills from {len(eligible)} long-runners "
             f"({', '.join(n for n, _ in doubled.most_common(3))}{'…' if len(doubled) > 3 else ''}), "
             if eligible else "")
          + f"{off_air / 3600:.1f}h off air, {out.stat().st_size / 1e6:.1f} MB -> {out.relative_to(ROOT)}", file=sys.stderr)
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

    # For the stats page. Specials are events (a match, a fight, a stand-up night) and off-air tapes; programmes and
    # episodes are the rest.
    programme_air = sum(aired[n] for n in by_prog) or 1
    events = {n for n, q in by_prog.items() if is_event(q)}
    shows = {n: q for n, q in by_prog.items() if n not in events}
    special_items = [t for n in events for t in by_prog[n]] + list(tapes)
    return {
        "number": number,
        "loop_days": days,
        "hours_on_air": round((end - off_air) / 3600),
        "programmes": len(shows),
        "episodes": sum(len(q) for q in shows.values()),
        "episode_hours": round(sum(t["duration"] for q in shows.values() for t in q) / 3600),
        "specials": len(special_items),
        "special_hours": round(sum(t["duration"] for t in special_items) / 3600),
        "tapes": len(tapes),
        "tape_hours": round(sum(t["duration"] for t in tapes) / 3600),
        "films": len(films),
        "films_shown": len(film_starts),
        "breaks": n_breaks,
        "break_kind": "ad breaks" if commercial else "continuity junctions",
        "break_reels": len({p["reel"]["id"] for p in pieces}),
        "repeating": repeats,
        "double_bills": sum(doubled.values()),
        "hours": [opens // 3600, closes // 3600],
        "biggest": [{"name": n, "episodes": len(by_prog[n]), "share": round(aired[n] / programme_air, 3)}
                    for n in sorted(by_prog, key=lambda n: -aired[n])[:5]],
        "listing": listing(by_prog, news, tapes, films, pieces, number),
    }


def is_event(queue):
    """Whether a programme's queue is an event's nights (its title's kind, carried on the media's PanelInfo)."""
    return bool(queue) and (queue[0].get("info") or {}).get("kind") == "event"


def merge_listings(by_channel):
    """Every channel's listing as one list, the same thing shown on several channels (a film, say) merged into one
    entry with all its channel numbers."""
    merged = {}
    for number in sorted(by_channel):
        for e in by_channel[number]:
            m = merged.setdefault((e["kind"], e["key"]), {**e, "channels": []})
            m["channels"] = sorted(set(m["channels"]) | {number})
    return sorted(merged.values(), key=lambda e: e["name"].lower())


def preset_totals(entries):
    """The preset's own numbers for the stats page's tiles, from its merged listing so a programme or film on two
    channels counts once: films, programmes and their episodes, specials (events' nights and off-air tapes) and the
    hours of all of them (adverts and continuity left out). A listing written before entries carried hours adds 0."""
    shows = [e for e in entries if e["kind"] in ("show", "news") and not e.get("event")]
    specials = [e for e in entries if e["kind"] == "tape" or (e["kind"] == "show" and e.get("event"))]
    films = [e for e in entries if e["kind"] == "film"]
    return {
        "films": len(films),
        "programmes": len(shows),
        "episodes": sum(e["episodes"] for e in shows),
        "specials": sum(e["episodes"] for e in specials),
        "hours": round(sum(e.get("hours", 0) for e in shows + specials + films)),
    }


def write_listings(path, by_channel):
    """listings.json for the catalogue page: every channel's listing, and the merged entries (`merge_listings`).
    Returns the merged entries."""
    entries = merge_listings(by_channel)
    path.write_text(json.dumps({"channels": {str(n): v for n, v in sorted(by_channel.items())},
                                "entries": entries},
                               ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return entries


def listing(by_prog, news, tapes, films, pieces, number):
    """Everything a channel shows, for the catalogue page. Each entry's `key` is what the page finds it by in
    the schedule: a programme's name (its episodes' first chapter), a film's slot title, or a tape or reel's id."""
    def first_year(items):
        years = [t["year"] for t in items if isinstance(t.get("year"), int)]
        return min(years) if years else None

    bulletins = {}
    for t in news:
        bulletins.setdefault(t["programme"], []).append(t)
    def hours(items):
        return round(sum(t.get("duration") or 0 for t in items) / 3600, 2)

    # (an event stays kind "show", which the catalogue page finds it by, marked `event` for the stats' specials)
    out = [{"key": n, "name": n, "kind": "show", "year": first_year(q), "episodes": len(q), "hours": hours(q),
            **({"event": True} if is_event(q) else {})} for n, q in by_prog.items()]
    out += [{"key": n, "name": n, "kind": "news", "year": first_year(q), "episodes": len(q), "hours": hours(q)}
            for n, q in bulletins.items()]
    out += [{"key": t["id"], "name": t["title"], "kind": "tape", "year": t.get("year"), "episodes": 1,
             "hours": hours([t])} for t in tapes]
    out += [{"key": f"Film: {film_label(f)}", "name": film_name(f), "kind": "film", "year": f.get("year"),
             "episodes": 1, "hours": hours([f])} for f in films]
    reels = {p["reel"]["id"]: p["reel"] for p in pieces}
    out += [{"key": r["id"], "name": r["title"], "kind": "reel", "year": r.get("year"), "episodes": 1} for r in reels.values()]
    for e in out:
        e["channels"] = [number]
        if not e["name"]:   # (an archive.org item with no title: listed by its key, and said)
            print(f"  Channel {number}: a {e['kind']} with no name, listed as {e['key']}", file=sys.stderr)
            e["name"] = str(e["key"])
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


def paced_shares(weight, run, queues, long_from, long_gap, on_air, films_only=False):
    """The shares with the long programmes' (on average long_from or more a showing) cut to what the long pacing
    lets them have, a long slot every `long_gap` of the day, and the rest shared out among the others in proportion.
    Left as they are, the long ones' shares can't be met, so they all fall behind, and the biggest runs (furthest
    behind) took every long slot while a short run (four cup finals) never came round. Cut, they take turns and the
    loop is long enough to see them through. Unchanged when the long ones fit, or the channel has nothing else."""
    long_names = {n for n, q in queues.items() if q and sum(t["duration"] for t in q) / len(q) >= long_from}
    if films_only or not long_names or not on_air:
        return weight
    w_long = sum(weight[n] for n in long_names)
    if w_long >= 1 - 1e-9:
        return weight
    showing = sum(run[n] for n in long_names) / sum(len(queues[n]) for n in long_names)   # an average long slot
    fits = min(1.0, (DAY / long_gap) * showing / on_air)   # the most of the airtime long slots can take
    if w_long <= fits:
        return weight
    cut, rest = fits / w_long, (1 - fits) / (1 - w_long)
    return {n: w * (cut if n in long_names else rest) for n, w in weight.items()}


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
