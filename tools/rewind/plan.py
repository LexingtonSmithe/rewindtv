"""A channel plan (design 6.9, task 32): everything a channel shows gathered into one plain structure, and the
rules for laying it out. `build_plan` has two routes that both emit the same plan, so the layout in `schedule.py`
reads a single shape and needn't know where any of it came from:

- the **legacy** route (Classic's channel string, or a version 1 themed `spec`) reproduces today's `schedule()`
  setup exactly, so Classic and Alex schedule bit-for-bit as before. Task 33 removes this once Classic is a preset.
- the **select** route (a checked version 2 channel from `profile_v2.read`) builds the plan from the tagged
  catalogue through `select.py`, applying the five settled pitfalls (fair shares, films, dayparts, loop length,
  news) and the generalised watershed.

The plan is a dict of plain data: queues (name -> list of media items in order), the film/news/segment pools, the
break pieces, the hours on air, the layout flags and the layout knobs (`profile_v2.GLOBAL_SETTINGS`, as seconds
where the layout counts in seconds). The layout slots media dicts carrying `duration/chapters/description/…`; the
select route resolves each chosen episode or film or segment to its media item by its best copy's `item` key.
"""
import random
import re

from . import select
from .adverts import YEARS as ADVERT_YEARS
from .adverts import suits as advert_suits
from .channels import ON_AIR
from .copies import usable
from .profiles import CLASSIC

# The layout counts in seconds; the knobs come in as the units a profile hand-edits (hours, fractions, per-day).
HOUR = 3600
DAY = 24 * HOUR


def _legacy_knobs():
    """Classic's knobs, from today's module constants in `schedule.py`. A themed channel shares them."""
    from . import schedule
    return {"max_share": schedule.MAX_SHARE, "max_per_day": schedule.MAX_PER_DAY,
            "repeat_gap": schedule.MIN_REPEAT_GAP, "max_loop_days": schedule.MAX_LOOP_DAYS}


def _channel_knobs(ch):
    """A v2 channel's inherited global settings as the layout wants them: hours -> seconds, per-day left as a count.
    Films are handled by `films_per_day`/`min_film_gap` in the layout, not as a single gap here."""
    return {"max_share": ch["max_share"], "max_per_day": ch["max_per_day"],
            "repeat_gap": ch["repeat_gap"] * HOUR, "max_loop_days": ch["max_loop_days"],
            "films_per_day": ch["films_per_day"], "min_film_gap": ch["min_film_gap"] * HOUR,
            "news_every": ch["news_every"] * HOUR}


def build_plan(cat, channel, seed=1997, spec=None, titles=None, copies=None):
    """A channel plan. `channel` is Classic's channel string or a v2 theme name; `spec` a v1 themed channel (legacy
    route); `titles`/`copies` the tagged catalogue when a v2 channel takes the select route (not wired to a profile
    yet — task 33). `cat` carries the flat crawl items the layout slots."""
    if isinstance(channel, dict):
        return _select_plan(cat, channel, titles or [], copies or {}, seed)
    return _legacy_plan(cat, channel, seed, spec)


def _legacy_plan(cat, channel, seed, spec):
    """Today's `schedule()` setup, returned as the plan dict rather than laid out: Classic's channels and a version
    1 themed `spec`. Reproduces the old behaviour bit-for-bit."""
    from . import schedule as s

    good = [t for t in cat["items"] if t["status"] == "ok" and t.get("playable") is not False and not t.get("special")]
    themed = spec is not None
    # Uploads viewers reported NSFW never go on a children's channel; elsewhere they wait for the night.
    children = channel == "CBBC" or (themed and spec.get("adverts") == "children")
    if children:
        good = [t for t in good if not t.get("nsfw")]
    commercial = themed or channel in s.COMMERCIAL
    opens, closes = (0, DAY) if themed else s.ON_AIR_HOURS.get(channel, (0, DAY))
    tapes = [] if themed else [t for t in good if t["kind"] == "tape" and t["channel"] == channel]
    # Every episode of each programme, in order; uploads of the same numbered episode count once.
    if themed:
        by_prog = s.themed_programmes(good, spec["progs"], spec["exclude"])
        films = s.themed_films(cat["items"], by_prog, spec["progs"], spec["exclude"])
        films = [f for f in films if not (children and f.get("nsfw"))]   # (these come from every item, not `good`)
        news = []
    else:
        by_prog = {}
        for t in sorted((t for t in good if t["kind"] == "episode" and t["channel"] == channel),
                        key=lambda t: (t.get("playable") is not True, t.get("key", t["id"]))):
            by_prog.setdefault(t["programme"], []).append(t)
        for name, eps in by_prog.items():
            by_prog[name] = sorted(s.unique_episodes(eps), key=s.episode_order)
        # The news isn't a run to follow: it goes in a pool of its own, shuffled, and a random edition goes out
        # every now and then in the early evening (see NEWS_GAP).
        news = [t for name in [n for n, eps in by_prog.items() if eps[0].get("news")] for t in by_prog.pop(name)
                if not t.get("nsfw")]   # (the news goes out in the evening, before the watershed)
        films = [t for t in good if t["kind"] == "film" and channel in t["channels"]]
    random.Random(seed).shuffle(news)
    news_hours = (closes - 3 * HOUR, closes) if (opens, closes) != (0, DAY) else s.NEWS_HOURS
    news_gap = max(s.NEWS_GAP, s.NEWS_REPEAT / len(news)) if news else s.NEWS_GAP
    # One copy of each film: several uploaders often have the same one. Prefer a link-checked copy.
    film_copies = {}
    for f in sorted(films, key=lambda f: f.get("playable") is not True):
        film_copies.setdefault((re.sub(r"^the|\W", "", f["title"].lower()), f["year"]), f)
    films = list(film_copies.values())
    # A themed channel has only a few films: each comes round about once a week rather than every 16 hours
    film_gap = max(s.FILM_GAP, s.FILM_REPEAT / len(films)) if themed and films else s.FILM_GAP
    rng = random.Random(seed)
    pieces = []
    # Advert reels become the breaks rather than programmes in their own right; on the BBC, short continuity reels
    # become the junctions between programmes instead.
    reels = [t for t in tapes if s.AD_REEL.search(t["title"])]
    junctions = [t for t in tapes if t not in reels and s.JUNCTION_REEL.search(t["title"]) and t["duration"] <= 45 * 60]
    tapes = [t for t in tapes if t not in reels and t not in junctions]
    break_len = s.BREAK_LEN if commercial else s.JUNCTION_LEN
    if commercial:
        rule = spec.get("adverts", "general") if themed else "general"
        pool = s.break_reels(good, ADVERT_YEARS if themed else (ADVERT_YEARS[0], 2005), not themed, rule,
                             random.Random(seed + (spec["number"] if themed else ON_AIR[channel])))
        pieces = [p for p in s.cut_reels(pool + ([] if themed else junctions), rng) if advert_suits(p, rule)]
    else:
        pieces = s.cut_reels(junctions, rng, s.JUNCTION_LEN)
    pieces = [p for p in pieces if not p["reel"].get("nsfw")]   # breaks go out at any time of day
    rng.shuffle(films)
    # Each programme is a queue of its episodes; each off-air tape is a queue of one.
    queues = dict(by_prog)
    queues.update({t.get("key", t["id"]): [t] for t in tapes})
    number = spec["number"] if themed else ON_AIR[channel]
    pid = spec["profile"] if themed else CLASSIC
    closed_text = s.CLOSED_TEXT.get(channel, "This channel has closed down. Transmission resumes shortly.")
    return {
        "queues": queues, "by_prog": by_prog, "tapes": tapes, "films": films, "news": news, "segments": [],
        "pieces": pieces, "commercial": commercial, "children": children, "themed": themed,
        "watershed": not themed,        # Classic keeps the watershed; a themed channel has none (NSFW aside)
        "rating": s.themed_watershed if themed else s.watershed,
        "dayparts_filter": None, "films_mode": "yes", "break_len": break_len,
        "opens": opens, "closes": closes, "news_hours": news_hours, "news_gap": news_gap, "film_gap": film_gap,
        "number": number, "profile": pid, "label": channel, "closed_text": closed_text, "knobs": _legacy_knobs(),
    }


def _rated(media, rating):
    """A copy of a resolved media item carrying its effective rating, so the layout's watershed can read it. The
    flat crawl item has no rating of its own; the rating lives on the tagged title/season/episode. A shallow copy
    keeps the shared crawl item untouched. No rating leaves the media unchanged."""
    if not rating:
        return media
    return {**media, "rating": rating}


def _media_for(copy_list, items):
    """The media item for a title's best copy: the link-checked one first, resolved by the copy's `item` key against
    the flat crawl items. None if none is usable or none resolves."""
    for c in sorted((c for c in copy_list if usable(c)), key=lambda c: c["playable"] is not True):
        it = items.get(c["item"])
        if it is not None:
            return it
    return None


def _select_plan(cat, ch, titles, copies, seed):
    """A v2 channel's plan from the tagged catalogue (design 6.1-6.9). Builds queues from `select` + `episodes_for`,
    the film/news/segment pools from the tags, and the break pieces from the channel's advert settings. Resolves
    every chosen copy to its media item so the layout slots the same dicts as the legacy route."""
    from . import schedule as s

    items = {t.get("key", t["id"]): t for t in cat["items"]}
    chosen = select.select(ch, titles)
    classic_style = bool(ch.get("first_shown_on"))
    films_mode = ch["films"]

    queues, by_prog = {}, {}
    if films_mode != "only":
        for t in chosen:
            if t["kind"] != "show" or "News" in (t.get("genres") or []):
                continue
            eps = []
            for e in select.episodes_for(t, ch):
                media = _media_for((copies.get(t["key"]) or {}).get((e["season"], e["number"]), []), items)
                if media is not None:
                    # Carry the episode's effective rating (episode -> season -> show) onto the media the layout
                    # slots, so the generalised watershed can hold an 18 back — the crawl item has no rating of its
                    # own.
                    eps.append(_rated(media, select.effective_rating(e, t)))
            if eps:
                queues[t["name"]] = eps
                by_prog[t["name"]] = eps

    def pool(kind, role=None):
        out = []
        for t in chosen:
            # A segment with no role recorded is shown whole, like one tagged "programme" (match.segment_role).
            if t["kind"] != kind or (role is not None and (t.get("role") or "programme") != role):
                continue
            media = _media_for((copies.get(t["key"]) or {}).get((None, None), []), items)
            if media is not None:
                # A film or segment's effective rating is its own; carry it so the watershed holds an 18 back.
                out.append(_rated(media, t.get("rating")))
        return out

    # The news pool: titles with the News genre (not News as a subject), picked like any other show.
    news = []
    if films_mode != "only":
        for t in chosen:
            if t["kind"] == "show" and "News" in (t.get("genres") or []):
                for e in select.episodes_for(t, ch):
                    media = _media_for((copies.get(t["key"]) or {}).get((e["season"], e["number"]), []), items)
                    if media is not None and not media.get("nsfw"):
                        news.append(_rated(media, select.effective_rating(e, t)))
    random.Random(seed).shuffle(news)

    films = [] if films_mode == "no" else pool("film")
    children = not ch["nsfw"]
    if children:
        news = [t for t in news if not t.get("nsfw")]
        films = [f for f in films if not f.get("nsfw")]
    # Segments (off-air blocks, shown whole like films): only on a Classic-style channel that asks for them. Each is
    # a queue of one, like a legacy tape, so the layout shows it whole. Only `programme`-role segments go whole; a
    # tape's `breaks` or `junctions` become break pieces below, as the legacy route cuts them. A films-"only"
    # channel shows nothing but films back-to-back, so segments are suppressed too (they'd interleave between films).
    segments = pool("segment", role="programme") if ch["segments"] and classic_style and films_mode != "only" else []
    for seg in segments:
        queues[seg.get("key", seg["id"])] = [seg]

    opens, closes = ch["hours"][0] * HOUR, ch["hours"][1] * HOUR
    commercial = ch["breaks"] and classic_style
    rng = random.Random(seed)
    pieces = []
    if commercial:
        good = [t for t in cat["items"] if t["status"] == "ok" and t.get("playable") is not False]
        rule = "children" if ch["children_adverts"] else "general"
        pool_reels = s.break_reels(good, (ADVERT_YEARS[0], 2005), True, rule, random.Random(seed + ch["number"]))
        pieces = [p for p in s.cut_reels(pool_reels, rng) if advert_suits(p, rule)]
        pieces = [p for p in pieces if not p["reel"].get("nsfw")]
        break_len = s.BREAK_LEN
    elif ch.get("junctions") and classic_style:
        # The BBC had no adverts: short continuity reels (segments tagged `junctions`, first shown on this channel)
        # become the junctions between programmes, cut to JUNCTION_LEN as the legacy route does. Non-commercial, so
        # the layout labels them continuity junctions rather than ad breaks.
        junctions = pool("segment", role="junctions")
        pieces = [p for p in s.cut_reels(junctions, rng, s.JUNCTION_LEN) if not p["reel"].get("nsfw")]
        break_len = s.JUNCTION_LEN
    else:
        break_len = s.BREAK_LEN

    knobs = _channel_knobs(ch)
    news_hours = (closes - 3 * HOUR, closes) if (opens, closes) != (0, DAY) else s.NEWS_HOURS
    news_gap = max(knobs["news_every"], s.NEWS_REPEAT / len(news)) if news else knobs["news_every"]
    rng.shuffle(films)
    return {
        "queues": dict(queues), "by_prog": by_prog, "tapes": segments, "films": films, "news": news,
        "segments": segments, "pieces": pieces, "commercial": commercial, "children": children, "themed": False,
        "watershed": ch["watershed"],
        "rating": _rating_18 if ch["watershed"] else s.themed_watershed,
        "dayparts_filter": frozenset(ch["dayparts"]) if ch.get("dayparts") else None,
        "films_mode": films_mode, "break_len": break_len,
        "opens": opens, "closes": closes, "news_hours": news_hours, "news_gap": news_gap,
        "number": ch["number"], "profile": ch["profile"],
        "label": ch.get("name") or f"Channel {ch['number']}",
        "closed_text": "This channel has closed down. Transmission resumes shortly.", "knobs": knobs,
    }


def _rating_18(item):
    """The generalised watershed (design 6.9): anything rated 18 waits for the night, like today's nudity. Reads the
    effective rating `_select_plan` stamped onto the media (episode -> season -> show via `select.effective_rating`,
    a film/segment's own rating), since the flat crawl item carries no rating itself. Returns a `schedule.WATERSHED`
    key ("light") for an 18, else None, so `film_fits` can hold it to 21:00-05:30."""
    if item.get("nsfw"):
        return "light"
    return "light" if item.get("rating") == "18" else None
