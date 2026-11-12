"""Rewind Video, the video shop (rewind-video spec): which films go on which week's shelf, and what a tape's
pre-roll is chosen from. Plain data in and out, no database and no files: `services/vhs_schedule` reads and writes.

- **Weeks** start every Friday at 00:00 UK time (R1.2), kept as the UTC instant. The UK's clock change is worked
  out here (BST from the last Sunday of March to the last Sunday of October) rather than through `zoneinfo`, which
  needs the `tzdata` package on Windows.
- **The shelves** (R1.1, R1.3, R1.4): each rating has a queue of its films, shuffled; 3 a week go on its shelf until
  every one has been shown once (a cycle), then the queue is shuffled again. A week that has begun is never
  changed; weeks still to come are planned again on each run, keeping the order already planned and adding new films
  at the end of their rating's queue.
- **The pre-roll pool** (R5): short British adverts, a sample per year; the Looney Tunes cartoons (R5.8); the
  trailers (phase 2). The page chooses a tape's pre-roll from it when a film is rented.
"""
import math
import random
from datetime import date, datetime, timedelta, timezone

from .adverts import suits, tags
from .copies import ranked
from .plan import panel_info
from .select import effective_rating
from .text import strip_html

RATINGS = ("U", "PG", "12", "15", "18")
PER_SHELF = 3            # films of each rating a week (R1.1)
AHEAD = 8                # weeks planned ahead at least, so a site left undeployed still has shelves (design 4)
FRIDAY = 4               # date.weekday()
# The cartoons a tape with no trailers gets in their place (R5.8, owner 12 Nov 2026: Looney Tunes only), by title
# key, so a renamed title still counts. A list, so another can be added without a change of shape.
PREROLL_CARTOONS = ("tvmaze:4533",)   # Looney Tunes
CARTOONS_BEFORE = 1985   # a cartoon from before the trailers' years
CARTOON_LONGEST = 10 * 60
ADVERT_SHORTEST, ADVERT_LONGEST = 10, 90   # one advert, not a reel
ADVERTS_PER_YEAR = 40    # the pool is a sample: the advert catalogue is far bigger than a pre-roll needs
LOUDNESS_HEADROOM = 6    # dB below a typical programme, as the schedules level to
# What opens every tape, before anything else (owner, 12 Nov 2026): "You Wouldn't Steal a Car", the 2004 anti-piracy
# advert (archive.org piac_psa). The browser-playable copy and its length, from the item's metadata.
OPENER = {"id": "piac_psa", "file": "piracy.ia.mp4", "length": 47.86, "name": "You Wouldn't Steal a Car"}


# ---------- weeks (R1.2) ----------

def _last_sunday(year, month):
    d = date(year, month + 1, 1) - timedelta(days=1) if month < 12 else date(year, 12, 31)
    return d - timedelta(days=(d.weekday() - 6) % 7)


def _bst(day):
    """Whether UK clocks are on summer time at midnight starting `day` (never a changeover day: those are Sundays)."""
    return _last_sunday(day.year, 3) < day <= _last_sunday(day.year, 10)


def friday_start(friday):
    """The UTC instant of 00:00 UK time on `friday` (a date)."""
    midnight = datetime(friday.year, friday.month, friday.day, tzinfo=timezone.utc)
    return midnight - timedelta(hours=1) if _bst(friday) else midnight


def iso(instant):
    return instant.strftime("%Y-%m-%dT%H:%M:%SZ")


def current_friday(now):
    """The Friday (a date) whose week `now` (an aware datetime) falls in: the latest Friday 00:00 UK at or before it."""
    day = now.astimezone(timezone.utc).date() + timedelta(days=1)   # (Friday 00:00 BST is Thursday 23:00 UTC)
    friday = day - timedelta(days=(day.weekday() - FRIDAY) % 7)
    while friday_start(friday) > now:
        friday -= timedelta(days=7)
    return friday


# ---------- the shelves (R1) ----------

def plan_weeks(films, stored, now, ahead=AHEAD):
    """The weeks to write from the first one not yet begun: (that week's start as ISO text, rows).

    `films` is {title key: rating} for every film that can be shown (a playable copy and a rating); `stored` the rows
    already planned (`store.vhs_shelves.weeks`). The weeks to come cover every film still waiting in its rating's
    current cycle, and at least `ahead` weeks. The same arguments always give the same plan."""
    now = now.astimezone(timezone.utc)
    this_friday = current_friday(now)
    begun = {r["week_start"] for r in stored if r["week_start"] <= iso(friday_start(this_friday))}
    first = this_friday if iso(friday_start(this_friday)) not in begun else this_friday + timedelta(days=7)
    first_iso = iso(friday_start(first))
    queues = {r: _queue(r, films, stored, first_iso) for r in RATINGS}
    weeks = max([ahead] + [math.ceil(len(q["queue"]) / PER_SHELF) for q in queues.values()])
    rows = []
    for i in range(weeks):
        start = iso(friday_start(first + timedelta(days=7 * i)))
        for rating in RATINGS:
            for position, (key, cycle) in enumerate(_draw(queues[rating])):
                rows.append({"week_start": start, "rating": rating, "position": position, "title_key": key,
                             "cycle": cycle})
    return first_iso, rows


def _queue(rating, films, stored, first_iso):
    """A rating's queue as it stands at `first_iso`: the films planned already (in their order), then films new to
    this cycle, shuffled. A film no longer showable is dropped (R1.4, R1.5)."""
    eligible = sorted(k for k, r in films.items() if r == rating)
    mine = [r for r in stored if r["rating"] == rating]
    begun = [r for r in mine if r["week_start"] < first_iso]
    cycle = max((r["cycle"] for r in begun), default=0)
    shown = {r["title_key"] for r in begun if r["cycle"] == cycle}
    ok = set(eligible) - shown
    planned = []
    for r in sorted((r for r in mine if r["week_start"] >= first_iso and r["cycle"] == cycle),
                    key=lambda r: (r["week_start"], r["position"])):
        if r["title_key"] in ok and r["title_key"] not in planned:
            planned.append(r["title_key"])
    new = [k for k in eligible if k in ok and k not in planned]
    random.Random(f"vhs:{rating}:{cycle}:new").shuffle(new)
    return {"rating": rating, "eligible": eligible, "cycle": cycle, "queue": planned + new}


def _draw(q):
    """One week's films for a rating's shelf, as [(key, cycle)]: up to PER_SHELF, never one twice in a week. An empty
    queue starts the next cycle, every film of the rating shuffled again."""
    picked = []
    want = min(PER_SHELF, len(q["eligible"]))
    while len(picked) < want:
        keys = [k for k, _ in picked]
        at = next((i for i, k in enumerate(q["queue"]) if k not in keys), None)
        if at is None:
            q["cycle"] += 1
            q["queue"] = q["queue"] + _shuffled(q["eligible"], q["rating"], q["cycle"])
            continue
        picked.append((q["queue"].pop(at), q["cycle"]))
    return picked


def _shuffled(keys, rating, cycle):
    out = list(keys)
    random.Random(f"vhs:{rating}:{cycle}").shuffle(out)
    return out


# ---------- copies, boxes and the pre-roll pool ----------

def media_for(copy_list, items):
    """The media item of a title's best copy that resolves (`copies.ranked`, the same order the schedule and the
    catalogue page use), or None."""
    for c in ranked(copy_list):
        it = items.get(c["item"])
        if it is not None and (it.get("duration") or 0) > 0:
            return it
    return None


def lufs(loudness, item):
    return loudness.get(f"{item['id']}/{item['file']}")


def _piece(item, loudness):
    out = {"id": item["id"], "file": item["file"], "length": round(item["duration"], 2)}
    level = lufs(loudness, item)
    if level is not None:
        out["lufs"] = level
    return out


def film_box(title, item, loudness):
    """What the shop's box and the VCR's panel show of a film (R2.2, R2.3, R3.6), and its copy (None: out of stock)."""
    box = {"key": title["key"], "name": title["name"], "year": title.get("year"), "rating": title.get("rating")}
    if title.get("rating") and title.get("rating_source") == "guess":
        box["ratingEstimated"] = True
    if title.get("summary"):
        box["summary"] = strip_html(title["summary"])
    for field in ("genres", "countries"):
        if title.get(field):
            box[field] = list(title[field])
    if item is None:
        box["copy"] = None
        return box
    box["runtime"] = round(item["duration"] / 60)
    box["copy"] = _piece(item, loudness)
    box["info"] = panel_info(title, None, item)
    return box


def advert_pool(items, loudness, seed=1997):
    """Single British adverts that may play (R5.5), up to ADVERTS_PER_YEAR a year, each with its year and whether it
    suits a children's film (`adverts.suits`, as `children_adverts` channels choose)."""
    by_year = {}
    for t in sorted(items, key=lambda t: (t.get("key", t["id"]), t.get("file") or "")):
        if (t["kind"] != "advert" or t.get("status") != "ok" or t.get("country") != "uk"
                or not isinstance(t.get("year"), int) or t.get("playable") is False or t.get("broken")
                or not ADVERT_SHORTEST <= (t.get("duration") or 0) <= ADVERT_LONGEST):
            continue
        by_year.setdefault(t["year"], []).append(t)
    rng = random.Random(seed)
    out = []
    for year in sorted(by_year):
        pool = by_year[year]
        rng.shuffle(pool)
        for t in pool[:ADVERTS_PER_YEAR]:
            out.append({**_piece(t, loudness), "year": year, "children": suits(tags(t), "children")})
    return out


def cartoon_pool(titles, found, items, loudness):
    """The cartoons a tape gets when no trailer suits (R5.8): copies of PREROLL_CARTOONS from before 1985 that play
    and run 10 minutes or less, with their effective rating. An episode's best copy is one cartoon; a copy put to no
    episode (most of Looney Tunes': shorts the listing doesn't name as the upload does) is a cartoon of its own, dated
    by the title's year and rated as the title. A cartoon goes by its show alone: the uploads' own names are too
    rough to show (owner, 12 Nov 2026)."""
    out = []
    for t in titles:
        if t["key"] not in PREROLL_CARTOONS:
            continue
        by_episode = found.get(t["key"], {})
        for e in t.get("episodes", []):
            year = int(e["aired"][:4]) if e.get("aired") else t.get("year")
            item = media_for(by_episode.get((e["season"], e["number"]), []), items)
            piece = _cartoon(t, item, year, effective_rating(e, t), loudness)
            if piece:
                out.append(piece)
        for c in ranked(by_episode.get((None, None), [])):
            piece = _cartoon(t, items.get(c["item"]), t.get("year"), t.get("rating"), loudness)
            if piece:
                out.append(piece)
    return out


def _cartoon(title, item, year, rating, loudness):
    """One cartoon for the pool, or None if it doesn't qualify (R5.8)."""
    if (item is None or year is None or year >= CARTOONS_BEFORE or not rating
            or not 0 < (item.get("duration") or 0) <= CARTOON_LONGEST):
        return None
    return {**_piece(item, loudness), "rating": rating, "year": year, "show": title["name"]}


def trailer_pool(trailers, loudness):
    """The trailers (phase 2: `store.trailers.pool`), with their levels."""
    out = []
    for t in trailers:
        piece = {"id": t["id"], "file": t["file"], "length": round(t["length"], 2), "rating": t["rating"],
                 "year": t["film_year"], "film": t["film_name"]}
        level = loudness.get(f"{t['id']}/{t['file']}")
        if level is not None:
            piece["lufs"] = level
        out.append(piece)
    return out


def opener(loudness):
    """What opens every tape (OPENER), with its level if it has been measured."""
    piece = dict(OPENER)
    level = loudness.get(f"{OPENER['id']}/{OPENER['file']}")
    if level is not None:
        piece["lufs"] = level
    return piece


def loudness_target(loudness):
    """What the VCR levels each video to: the median measured level less the headroom, as the schedules do."""
    levels = sorted(v for v in loudness.values() if v is not None)
    return round(levels[len(levels) // 2] - LOUDNESS_HEADROOM, 1) if levels else None
