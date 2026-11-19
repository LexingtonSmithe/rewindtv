"""Rewind Video, the video shop (rewind-video spec): which films go on which week's shelf, and what a tape's
pre-roll is chosen from. Plain data in and out, no database and no files: `services/vhs_schedule` reads and writes.

- **Weeks** start every Friday at 00:00 UK time (R1.2), kept as the UTC instant. The UK's clock change is worked
  out in `library/uk_time`.
- **The shelves** (R1.1, R1.3, R1.4; owner, 19 Nov 2026): each rating has a queue of its films, shuffled, and a share of
  the week's slots in proportion to its stock (`per_week`: enough to show them all in a year, at least 2), until
  every one has been shown once (a cycle), then the queue is shuffled again. The site carries a year (`YEAR` weeks,
  the current one included). A week that has begun is never changed; weeks still to come are planned again on each
  run, keeping the order already planned and adding new films at the end of their rating's queue.
- **Seasons** (`SEASONS`): a week in Valentine's, Easter, the summer holidays, October (Spooktober) or December gives
  some or all of each shelf to films that suit it. A film tagged for a season (Christmas, Halloween) is held for it and
  never shown the rest of the year; a film of the season's genres is just brought forward in its queue.
- **The pre-roll pool** (R5): short British adverts, a sample per year; the Looney Tunes cartoons (R5.8); the
  trailers (phase 2). The page chooses a tape's pre-roll from it when a film is rented.
"""
import hashlib
import math
import random
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

from . import uk_time
from .adverts import suits, tags
from .copies import ranked
from .plan import panel_info
from .select import effective_rating
from .tags import expand
from .text import strip_html

RATINGS = ("U", "PG", "12", "15", "18")
YEAR = 52                # weeks on the site, the current one included (owner, 19 Nov 2026: was every cycle's end)
LEAST_PER_SHELF = 2      # a rating's films a week at least, however few it has (if it has that many)
SEASON_GAP = 26          # weeks since a film was last shown before a season may pick it (once a season, not weekly)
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

def friday_start(friday):
    """The UTC instant of 00:00 UK time on `friday` (a date)."""
    return uk_time.midnight(friday)


iso = uk_time.iso


def current_friday(now):
    """The Friday (a date) whose week `now` (an aware datetime) falls in: the latest Friday 00:00 UK at or before it."""
    day = now.astimezone(timezone.utc).date() + timedelta(days=1)   # (Friday 00:00 BST is Thursday 23:00 UTC)
    friday = day - timedelta(days=(day.weekday() - FRIDAY) % 7)
    while friday_start(friday) > now:
        friday -= timedelta(days=7)
    return friday


# ---------- the shelves (R1) ----------

def per_week(count):
    """A rating's films a week: enough that `count` films are each shown once in a year, at least LEAST_PER_SHELF
    (but never more than it has)."""
    return min(count, max(LEAST_PER_SHELF, math.ceil(count / YEAR)))


def plan_weeks(films, stored, now, labels=None, weeks=None):
    """The weeks to write from the first one not yet begun: (that week's start as ISO text, rows).

    `films` is {title key: rating} for every film that can be shown (a playable copy and a rating); `stored` the rows
    already planned (`store.vhs_shelves.weeks`); `labels` {title key: {"genres": [...], "seasonal": [...]}}, for the
    seasons. The weeks to come run to a year from the current one (`weeks` to plan, for tests). The same arguments
    always give the same plan."""
    labels = labels or {}
    now = now.astimezone(timezone.utc)
    this_friday = current_friday(now)
    begun = {r["week_start"] for r in stored if r["week_start"] <= iso(friday_start(this_friday))}
    first = this_friday if iso(friday_start(this_friday)) not in begun else this_friday + timedelta(days=7)
    first_iso = iso(friday_start(first))
    held = {k for k in films if held_for(labels.get(k))}
    regular = {k: r for k, r in films.items() if k not in held}
    queues = {r: _queue(r, regular, stored, first_iso) for r in RATINGS}
    slots = {r: per_week(len(q["eligible"])) for r, q in queues.items()}
    last = {}   # each film's last week shown, as a week number (_week_no), kept up to date as weeks are planned
    for r in stored:
        if r["week_start"] < first_iso:
            last[r["title_key"]] = max(last.get(r["title_key"], -1), _week_no(friday_of(r["week_start"])))
    count = weeks if weeks is not None else YEAR - (first - this_friday).days // 7
    rows = []
    for i in range(count):
        friday = first + timedelta(days=7 * i)
        start = iso(friday_start(friday))
        season = season_of(friday)
        for rating in RATINGS:
            picked = _seasonal(season, rating, slots[rating], films, held, labels, last, friday, queues[rating])
            picked += _draw(queues[rating], slots[rating] - len(picked), [k for k, _ in picked])
            for position, (key, cycle) in enumerate(picked):
                last[key] = _week_no(friday)
                rows.append({"week_start": start, "rating": rating, "position": position, "title_key": key,
                             "cycle": cycle})
    return first_iso, rows


def _queue(rating, films, stored, first_iso):
    """A rating's queue as it stands at `first_iso`: the films planned already (in their order), then films new to
    this cycle, shuffled. A film no longer showable (or now held for a season) is dropped (R1.4, R1.5)."""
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


def _seasonal(season, rating, slots, films, held, labels, last, friday, q):
    """A season week's picks for one shelf, as [(key, cycle)], up to the season's share of it: first the films held for
    the season, then films of its genres, any not shown for SEASON_GAP weeks. Of those, films still waiting in this
    cycle's queue go first (taken out of it: this is their showing), then the longest unseen; so a season late in a
    cycle still has its films, shown again a little early."""
    if season is None or rating not in season.ratings:
        return []
    week = _week_no(friday)

    def ready(k):
        return films[k] == rating and week - last.get(k, -SEASON_GAP) >= SEASON_GAP

    held_now = sorted((k for k in held if ready(k) and season.seasonal in held_for(labels.get(k))),
                      key=lambda k: (last.get(k, -1), _stable(k)))
    want = min(slots, max(1, round(slots * season.share))) if slots else min(LEAST_PER_SHELF, len(held_now))
    picked = held_now[:want]
    waiting = {k: i for i, k in enumerate(q["queue"])}
    others = sorted((k for k in q["eligible"] if ready(k) and fits_genres(season, labels.get(k))),
                    key=lambda k: (k not in waiting, waiting.get(k, 0), last.get(k, -1), _stable(k)))
    for k in others[:want - len(picked)]:
        if k in waiting:
            q["queue"].remove(k)
        picked.append(k)
    return [(k, q["cycle"]) for k in picked]


def _draw(q, want, taken=()):
    """Up to `want` more films for a rating's shelf this week, as [(key, cycle)], never one already `taken` this week.
    An empty queue starts the next cycle, every film of the rating shuffled again."""
    picked = []
    want = min(want, len(q["eligible"]))
    while len(picked) < want:
        keys = set(taken) | {k for k, _ in picked}
        at = next((i for i, k in enumerate(q["queue"]) if k not in keys), None)
        if at is None:
            if not set(q["eligible"]) - keys:
                break   # (every film of the rating is on the shelf already)
            q["cycle"] += 1
            q["queue"] = q["queue"] + _shuffled(q["eligible"], q["rating"], q["cycle"])
            continue
        picked.append((q["queue"].pop(at), q["cycle"]))
    return picked


def _shuffled(keys, rating, cycle):
    out = list(keys)
    random.Random(f"vhs:{rating}:{cycle}").shuffle(out)
    return out


def _stable(key):
    """A fixed order for films otherwise alike (one that doesn't change from run to run)."""
    return hashlib.sha1(key.encode("utf-8")).hexdigest()


def _week_no(friday):
    return (friday - date(1970, 1, 2)).days // 7   # (1 January 1970 was a Thursday)


def friday_of(week_start):
    """The Friday (a date) of a week's start as stored (the UTC instant of 00:00 UK time)."""
    return current_friday(datetime.fromisoformat(week_start.replace("Z", "+00:00")))


# ---------- seasons (owner, 19 Nov 2026) ----------

@dataclass(frozen=True)
class Season:
    """A time of year the shop dresses for. `window(year)` gives its first and last days; a week is in season when its
    middle day (Monday) falls in that window, or it holds `key_day(year)`. `seasonal` names the season tag a film is
    held for (shown only in season); `genres` the genres brought forward; `share` how much of each shelf of `ratings`
    goes to the season."""
    id: str
    name: str
    window: object
    key_day: object
    genres: tuple
    share: float
    seasonal: str = None
    ratings: tuple = RATINGS


def easter(year):
    """Easter Sunday (Gregorian), by the anonymous algorithm (Meeus/Jones/Butcher)."""
    a, b, c = year % 19, year // 100, year % 100
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    m = (32 + 2 * e + 2 * i - h - k) % 7
    n = (a + 11 * h + 22 * m) // 451
    month, day = divmod(h + m - 7 * n + 114, 31)
    return date(year, month, day + 1)


SEASONS = (
    Season("valentines", "Valentine's", lambda y: (date(y, 2, 14), date(y, 2, 14)), lambda y: date(y, 2, 14),
           ("Romance",), 1.0),
    Season("easter", "Easter", lambda y: (easter(y) - timedelta(days=2), easter(y) + timedelta(days=1)), easter,
           ("Family", "Fantasy"), 1.0, ratings=("U", "PG", "12")),
    Season("summer", "Summer Blockbusters", lambda y: (date(y, 7, 20), date(y, 8, 31)), lambda y: None,
           ("Action & Adventure", "Science Fiction", "Superhero"), 0.5),
    Season("spooktober", "Spooktober", lambda y: (date(y, 10, 1), date(y, 10, 31)), lambda y: date(y, 10, 31),
           ("Horror", "Supernatural"), 1.0, seasonal="Halloween"),
    Season("christmas", "Christmas", lambda y: (date(y, 12, 1), date(y, 12, 31)), lambda y: date(y, 12, 25),
           ("Family",), 1.0, seasonal="Christmas"),
)
HELD_TAGS = {s.seasonal for s in SEASONS if s.seasonal}


def season_of(friday):
    """The season the week from `friday` (a date) is in, or None."""
    middle = friday + timedelta(days=3)
    days = {friday + timedelta(days=i) for i in range(7)}
    for s in SEASONS:
        first, last = s.window(middle.year)
        if first <= middle <= last or any(s.key_day(y) in days for y in {friday.year, middle.year + 1}):
            return s
    return None


def held_for(label):
    """The season tags a film is held for (shown only then): its Christmas or Halloween."""
    return HELD_TAGS & set((label or {}).get("seasonal") or ())


def fits_genres(season, label):
    return bool(set(season.genres) & expand((label or {}).get("genres")))


def fits(season, label):
    """A film suits `season`: held for it, or of its genres."""
    return season is not None and (season.seasonal in held_for(label) or fits_genres(season, label))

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
