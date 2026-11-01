"""Each channel's schedule: a loop of whole days laid out from the catalogue, written for the web player
as web/public/schedule-N.json, with the numbers for its about page in stats.json."""
import json
import math
import random
import re
import sys
from collections import Counter

from . import db
from .channels import ON_AIR
from .config import PROGRAMMES, ROOT, SCHEDULES, load_json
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


def watershed(f):
    """When a film may start: nudity sets it, and horror waits until after 9pm too."""
    return f.get("nudity") or ("light" if "horror" in f.get("genres", []) else None)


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
        if length >= 30:
            pieces.append({"reel": r, "start": round(start, 2), "duration": round(length, 2),
                           "year": r.get("year"), "region": r.get("region"), "used": 0})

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
    title = f"Film: {f['title']} ({f['year']})"
    return [slot(f, title, i * size, size, loudness) for i in range(n)]


def closedown(length, text):
    return {"id": "closedown", "closedown": True, "title": "Closedown", "file": "", "chapters": [],
            "duration": round(length, 2), "timing": "exact", "description": text}


def daypart(clock):
    hour = clock % DAY / 3600
    return next(name for start, name in reversed(DAYPARTS) if hour >= start)


def parts_for(t):
    """The parts of the day a programme or tape suits; any time if nothing says otherwise."""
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
    m = re.search(r"\b(?:episode|ep\.?|part|pt\.?)\s*(\d+)", text, re.I) or re.match(r"(\d{1,3})\b", file_label(t["file"]))
    return (0, int(m.group(1)) if m else 0, t.get("date") or "", natural)


def schedule_all(seed=1997, only=None):
    cat = {"items": db.load_items(), "updated": db.get_state("updated")}
    if not cat["items"]:
        sys.exit("No catalogue yet: run `python -I tools/catalogue.py crawl` (or `migrate`) first.")
    loudness = db.loudness()   # "id/file" -> LUFS
    levels = sorted(v for v in loudness.values() if v is not None)
    # What the player levels each video to
    loudness_target = round(levels[len(levels) // 2] - LOUDNESS_HEADROOM, 1) if levels else None
    stats_path = SCHEDULES / "stats.json"
    stats = load_json(stats_path, {})
    channels = {c["number"]: c for c in stats.get("channels", [])}
    listings_path = SCHEDULES / "listings.json"
    by_channel = {int(n): entries for n, entries in load_json(listings_path, {}).get("channels", {}).items()}
    for channel, number in ON_AIR.items():
        if only in (None, number):
            channels[number] = schedule(cat, channel, seed, loudness, loudness_target)
            by_channel[number] = channels[number].pop("listing")
    write_listings(listings_path, by_channel)
    # The numbers on the about page
    ok = [t for t in cat["items"] if t["status"] == "ok" and t.get("playable") is not False]
    years = [y for t in ok for y in [t.get("year")] if isinstance(y, int) and 1950 < y < 2030]
    stats_path.write_text(json.dumps({
        "updated": cat.get("updated"),
        "items_examined": len(cat["items"]),
        "accepted": len(ok),
        "tapes": sum(1 for t in ok if t["kind"] == "tape"),
        "episodes": sum(1 for t in ok if t["kind"] == "episode"),
        "films": sum(1 for t in ok if t["kind"] == "film"),
        "programmes": len({t["programme"] for t in ok if t["kind"] == "episode"}),
        "hours": round(sum(t["duration"] for t in ok) / 3600),
        "uploads": len({t["id"] for t in ok}),
        "years": [min(years), max(years)] if years else None,
        "programmes_listed": len(load_json(PROGRAMMES, [])),
        "rules": {"max_share": MAX_SHARE, "max_per_day": MAX_PER_DAY, "repeat_gap_hours": MIN_REPEAT_GAP / 3600,
                  "film_gap_hours": FILM_GAP / 3600, "max_loop_days": MAX_LOOP_DAYS},
        "channels": [channels[n] for n in sorted(channels)],
    }, indent=1, ensure_ascii=False), encoding="utf-8")


def schedule(cat, channel, seed=1997, loudness=None, loudness_target=None):
    good = [t for t in cat["items"] if t["status"] == "ok" and t.get("playable") is not False]
    rng = random.Random(seed)
    commercial = channel in COMMERCIAL
    opens, closes = ON_AIR_HOURS.get(channel, (0, DAY))
    tapes = [t for t in good if t["kind"] == "tape" and t["channel"] == channel]
    # Every episode of each programme, in order; uploads of the same numbered episode count once.
    by_prog = {}
    for t in sorted((t for t in good if t["kind"] == "episode" and t["channel"] == channel),
                    key=lambda t: (t.get("playable") is not True, t.get("key", t["id"]))):
        by_prog.setdefault(t["programme"], []).append(t)
    for name, eps in by_prog.items():
        seen, unique = set(), []
        for t in eps:
            series, number, _, _ = episode_order(t)
            if (series or number) and (series, number) in seen:
                continue
            seen.add((series, number))
            unique.append(t)
        by_prog[name] = sorted(unique, key=episode_order)
    # The news isn't a run to follow: it goes in a pool of its own, shuffled, and a random edition goes out every
    # now and then in the early evening (see NEWS_GAP).
    news = [t for name in [n for n, eps in by_prog.items() if eps[0].get("news")] for t in by_prog.pop(name)]
    random.Random(seed).shuffle(news)
    news_hours = (closes - 3 * 3600, closes) if (opens, closes) != (0, DAY) else NEWS_HOURS
    news_gap = max(NEWS_GAP, NEWS_REPEAT / len(news)) if news else NEWS_GAP
    films = [t for t in good if t["kind"] == "film" and channel in t["channels"]]
    # One copy of each film: several uploaders often have the same one. Prefer a link-checked copy.
    copies = {}
    for f in sorted(films, key=lambda f: f.get("playable") is not True):
        copies.setdefault((re.sub(r"^the|\W", "", f["title"].lower()), f["year"]), f)
    films = list(copies.values())
    rng = random.Random(seed)
    pieces = []
    # Advert reels become the breaks rather than programmes in their own right. A commercial channel
    # without reels of its own yet borrows the other's: UK adverts of the era either way.
    # On the BBC channels, short continuity reels become the junctions between programmes instead.
    reels = [t for t in tapes if AD_REEL.search(t["title"])]
    junctions = [t for t in tapes if t not in reels and JUNCTION_REEL.search(t["title"]) and t["duration"] <= 45 * 60]
    tapes = [t for t in tapes if t not in reels and t not in junctions]
    break_len = BREAK_LEN if commercial else JUNCTION_LEN
    if commercial:
        if not reels:
            reels = [t for t in good if t["kind"] == "tape" and t["channel"] in COMMERCIAL and AD_REEL.search(t["title"])]
        pieces = cut_reels(reels + junctions, rng)   # idents and trailers go in the breaks with the adverts
    else:
        pieces = cut_reels(junctions, rng, JUNCTION_LEN)
    rng.shuffle(films)
    # Each programme is a queue of its episodes, in order; each off-air tape is a queue of one. Every queue
    # loops on its own: a programme that reaches the end of its run starts again from episode one, as a
    # repeat, while longer runs carry on.
    queues = dict(by_prog)
    queues.update({t.get("key", t["id"]): [t] for t in tapes})
    # What suits each programme, within the hours the channel is on air (anything goes on a channel
    # whose hours don't include the programme's usual time, such as a sitcom on the children's channel).
    open_parts = frozenset(daypart(t) for t in range(opens, closes, 1800))
    suits = {name: (parts_for(q[0]) & open_parts) or ANY_TIME for name, q in queues.items()}
    # Made for after the watershed: night only, never anywhere else even if nothing else fits.
    late = {name for name, q in queues.items()
            if name in AFTER_WATERSHED_PROGRAMMES
            or (q[0]["kind"] == "episode" and re.search(AFTER_WATERSHED, q[0]["chapters"][0].get("summary") or "", re.I))}
    for name in late:
        suits[name] = frozenset({"night"})

    def with_breaks(length, parts=1):
        return length + (break_len * parts if pieces else 0)

    def length_with_breaks(f):
        return with_breaks(f["duration"], len(film_slots(f, commercial)))

    run = {name: sum(with_breaks(t["duration"]) for t in q) for name, q in queues.items()}
    # Each programme's share of the airtime is in proportion to the length of its run, but no more than
    # MAX_SHARE, so a giant can't take over. What the giants give up goes to the rest, which then reach
    # the end of their runs sooner and go round again.
    weight = airtime_shares(run, MAX_SHARE)
    # The loop is long enough for every run to be seen through at its share (a year at most), counting
    # only the hours the channel is on air and not the films.
    on_air = closes - opens
    film_day = (DAY / FILM_GAP) * (sum(length_with_breaks(f) for f in films) / len(films) if films else 0)
    programme_day = max(on_air - film_day, on_air / 2)
    need = max([sum(run.values())] + [run[n] / weight[n] for n in run if weight[n]]) / programme_day if run else 1
    days = min(MAX_LOOP_DAYS, max(1, math.ceil(need)))
    # Lay the loop out; if any run isn't seen through (children's shows only get the daytime, say),
    # lengthen the loop and lay it out again, up to MAX_LOOP_DAYS.
    for _attempt in range(5):
        end = days * DAY
        pos = dict.fromkeys(queues, 0)
        rng = random.Random(seed)
        for p in pieces:
            p["used"] = 0
        closed_text = CLOSED_TEXT.get(channel, "This channel has closed down. Transmission resumes shortly.")

        # Lay the days out in order. A film goes in whenever ~16 hours have passed since the last one started
        # (at least one a day and never more than two), choosing one whose rating suits the time; once every
        # film has been shown they go round again. On commercial channels a break of adverts from the same era
        # runs between programmes; on the BBC, a short continuity junction.
        items, film_starts, clock, since = [], [], 0.0, FILM_GAP / 2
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

        def add_break(year, region, always=False):
            if pieces and (always or programme_since_break >= BREAK_EVERY):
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
            if since >= FILM_GAP and films:
                if not film_pool:
                    film_pool = list(films)   # every film has been shown: round again
                film = next((f for f in film_pool if length_with_breaks(f) <= room
                             and film_fits(length_with_breaks(f), watershed(f), clock + gap)), None)
                if film:
                    film_pool.remove(film)
                    era = rng.randint(1990, 2005)   # the year it's "being shown", for the adverts
                    add_break(era, None, always=True)   # always, so the watershed check above holds exactly
                    film_starts.append((clock, film))   # after the opening break, so watershed times are exact
                    since = 0.0
                    for i, part in enumerate(film_slots(film, commercial, loudness)):
                        if i:
                            add_break(era, None, always=True)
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
            best = min(((part not in suits[n], shown_on.get((n, today), 0) >= MAX_PER_DAY,
                         clock - last_shown.get(n, -DAY) < MIN_REPEAT_GAP,
                         round(aired[n] / (weight[n] * aired_total + 1), 1), last_shown.get(n, -DAY), suits[n] == ANY_TIME, n)
                        for n in queues if next_up(n)["duration"] <= room and (n not in late or part == "night")),
                       default=None)
            if not best:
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
        if not unfinished or days >= MAX_LOOP_DAYS:
            break
        days = min(MAX_LOOP_DAYS, math.ceil(days * min(2, max(len(queues[n]) / max(pos[n], 1) for n in unfinished))))

    number = ON_AIR[channel]
    out = SCHEDULES / f"schedule-{number}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"channel": f"Channel {number}", "number": number, "loudness_target": loudness_target,
                               **compact(items)}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    per_day = Counter(int(s // DAY) for s, _ in film_starts)
    n_breaks = sum(1 for it in items if it.get("break"))
    off_air = sum(it["duration"] for it in items if it.get("closedown"))
    episodes = sum(len(q) for q in queues.values())
    unfinished = sorted((n for n in queues if pos[n] < len(queues[n])), key=lambda n: pos[n] - len(queues[n]))
    repeats = sum(1 for n in queues if pos[n] > len(queues[n]))
    print(f"Channel {number} ({channel}): {days} days, {len(queues)} programmes and tapes ({episodes} episodes), "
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
              f"{f['title']} ({f['year']}) {f['duration'] / 3600:.1f}h {watershed(f) or ''}", file=sys.stderr)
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
    out += [{"key": f"Film: {f['title']} ({f['year']})", "name": f["title"], "kind": "film", "year": f["year"], "episodes": 1}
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
