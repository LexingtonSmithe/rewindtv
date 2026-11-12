"""A channel plan (design 6.9, task 32): everything a channel shows gathered into one plain structure, and the
rules for laying it out. Every scheduled profile — Classic included (task 34) — is a version 2 profile, so there is
one route: the **select** route builds the plan from the tagged catalogue through `select.py`, applying the five
settled pitfalls (fair shares, films, dayparts, loop length, news) and the generalised watershed. The old legacy
route (Classic's hard-coded channel string and the version 1 themed path for Alex) was removed with the switch-over.

The plan is a dict of plain data: queues (name -> list of media items in order), the film/news/segment pools, the
break pieces, the hours on air, the layout flags and the layout knobs (`profile_v2.GLOBAL_SETTINGS`, as seconds
where the layout counts in seconds). The layout slots media dicts carrying `duration/chapters/description/…`; the
select route resolves each chosen episode or film or segment to its media item by its best copy's `item` key.
"""
import random

from ..store.copies import meets
from . import layout, select
from .adverts import YEARS as ADVERT_YEARS
from .adverts import suits as advert_suits
from .copies import ranked
from .kinds import episodic
from .text import strip_html

# The layout counts in seconds; the knobs come in as the units a profile hand-edits (hours, fractions, per-day).
HOUR = 3600
DAY = 24 * HOUR


def _channel_knobs(ch):
    """A v2 channel's inherited global settings as the layout wants them: hours -> seconds, per-day left as a count.
    Films are handled by `films_per_day`/`min_film_gap` in the layout, not as a single gap here."""
    return {"max_share": ch["max_share"], "max_per_day": ch["max_per_day"],
            "repeat_gap": ch["repeat_gap"] * HOUR, "max_loop_days": ch["max_loop_days"],
            "films_per_day": ch["films_per_day"], "min_film_gap": ch["min_film_gap"] * HOUR,
            "long_from": ch["long_from"] * 60, "long_per_day": ch["long_per_day"],
            "min_long_gap": ch["min_long_gap"] * HOUR,
            "news_every": ch["news_every"] * HOUR, "double_bills": ch["double_bills"]}


def build_plan(cat, channel, seed=1997, titles=None, copies=None, film_seed=None):
    """A channel plan for a checked version 2 channel (`channel`, from `profile_v2.read`), built from the tagged
    catalogue (`titles`/`copies`) through the select route. `cat` carries the flat crawl items the layout slots.
    `film_seed` shuffles the films (shows keep their run order, so they stay on `seed`); None: `seed`."""
    return _select_plan(cat, channel, titles or [], copies or {}, seed, seed if film_seed is None else film_seed)


def _rated(media, rating):
    """A copy of a resolved media item carrying its effective rating, so the layout's watershed can read it. The
    flat crawl item has no rating of its own; the rating lives on the tagged title/season/episode. A shallow copy
    keeps the shared crawl item untouched. No rating leaves the media unchanged."""
    if not rating:
        return media
    return {**media, "rating": rating}


def _panel(title, episode, media):
    """The `PanelInfo` the schedule writes for one programme (design 7 / scheduler-rebuild R1.2), filled from the
    tagged title, the chosen episode (None for a film/tape/segment) and the picked copy's media item. Absent values
    are left off so the web panel's fallbacks apply (R1.3): a film has no season/episode/episodeTitle; a sparse tape
    has little beyond `show` and `archive`. The show's own `rating` and `tags` are used, not the watershed-effective
    rating `_rated` carries. `titles.summary` is HTML-stripped here as `site_catalogue` does, leaving the stored
    value untouched."""
    info = {"show": title["name"], "archive": {"id": media["id"]}}
    _set(info, "kind", title.get("kind"))
    if episode is not None:
        _set(info, "season", episode.get("season"))
        _set(info, "episode", episode.get("number"))
        _set(info, "episodeTitle", episode.get("title"))
        _set(info, "episodeSummary", episode.get("summary"))
        _set(info, "aired", episode.get("aired"))
    _set(info, "showSummary", strip_html(title["summary"]) or None if title.get("summary") else None)
    _set(info, "year", title.get("year"))
    _set(info, "rating", title.get("rating"))
    # Whether the show's rating was guessed, the same signal site_catalogue shows with a "*" (R1a.1): the title's
    # rating_source, not the episode's. Only carried when a rating is shown and it was a guess.
    if title.get("rating") and title.get("rating_source") == "guess":
        info["ratingEstimated"] = True
    _set(info, "tags", list(title["genres"]) if title.get("genres") else None)
    _set(info, "wikipediaLink", title.get("wikipedia_link"))
    return info


def panel_info(title, episode, media):
    """`PanelInfo` for one programme, for a reader outside the plan (the video shop's boxes, rewind-video design 6):
    the same fields and fallbacks the schedule writes."""
    return _panel(title, episode, media)


def _set(info, key, value):
    """Set only a value that's there: an absent field is left off `PanelInfo` (R1.3)."""
    if value is not None:
        info[key] = value


def _with_info(media, info, title=None):
    """A shallow copy of the media carrying its `PanelInfo`, so the layout slots the same dict shape and the shared
    crawl item is untouched (as `_rated`). The schedule stamps `info` onto the programme's chapters. With its
    `title`, the title's tagged dayparts go too: the layout's soft target for when it airs (schedule.parts_for)."""
    out = {**media, "info": info}
    if title is not None and title.get("dayparts"):
        out["dayparts"] = list(title["dayparts"])
    return out


def _media_for(copy_list, items, floor=None):
    """The media item for a title's best copy: the link-checked one first, resolved by the copy's `item` key against
    the flat crawl items. None if none is usable or none resolves. With a `floor` (a channel's `min_copy_confidence`,
    R6.7) a copy scored below it is left out; a copy with no score passes. Of the copies left, the best plays: the same
    order as the catalogue page's link (`copies.pick`), the first that resolves to an item."""
    for c in ranked([c for c in copy_list if meets(c.get("score"), floor)]):
        it = items.get(c["item"])
        if it is not None:
            return it
    return None


def _select_plan(cat, ch, titles, copies, seed, film_seed):
    """A v2 channel's plan from the tagged catalogue (design 6.1-6.9). Builds queues from `select` + `episodes_for`,
    the film/news/segment pools from the tags, and the break pieces from the channel's advert settings. Resolves
    every chosen copy to its media item so the layout slots the same dicts as the legacy route."""
    items = {t.get("key", t["id"]): t for t in cat["items"]}
    chosen = select.select(ch, titles)
    classic_style = bool(ch.get("first_shown_on"))
    floor = ch.get("min_copy_confidence")
    films_mode = ch["films"]
    # A children's channel (nsfw false, e.g. CBBC) never shows an upload viewers reported NSFW; elsewhere such an
    # upload waits for the night (the layout's `late` set and `_rating_18`).
    children = not ch["nsfw"]

    queues, by_prog = {}, {}
    if films_mode != "only":
        for t in chosen:
            if not episodic(t["kind"]) or "News" in (t.get("genres") or []):   # a show's or an event's episodes
                continue
            eps = []
            for e in select.episodes_for(t, ch):
                media = _media_for((copies.get(t["key"]) or {}).get((e["season"], e["number"]), []), items, floor)
                if media is not None and not (children and media.get("nsfw")):
                    # Carry the episode's effective rating (episode -> season -> show) onto the media the layout
                    # slots, so the generalised watershed can hold an 18 back — the crawl item has no rating of its
                    # own — and the chosen episode's fields as a PanelInfo for the panel (R1.4).
                    eps.append(_with_info(_rated(media, select.effective_rating(e, t)), _panel(t, e, media), t))
            if eps:
                queues[t["name"]] = eps
                by_prog[t["name"]] = eps

    # A channel's max_rating caps the film/segment pool the same way it caps a show's episodes (select.episodes_for
    # via _too_strong): a film/segment's effective rating is its own, so drop any whose rating is in RATINGS and
    # above the cap. min_rating is the mirror — a floor — dropping any whose rating is in RATINGS and below it;
    # together they form a band [min, max], and when min_rating == max_rating only that exact rating passes. An
    # unrated film/segment is kept by both, matching episodes_for's keep-unrated behaviour (an unrated episode has
    # rating not in RATINGS, so _too_strong/_too_weak return False) — the band is about known ratings, not about
    # treating "unknown" as too strong or too weak. The watershed (18/nsfw held to night) is separate from this.
    cap = select.RATINGS.index(ch["max_rating"]) if ch.get("max_rating") else None
    rating_floor = select.RATINGS.index(ch["min_rating"]) if ch.get("min_rating") else None

    def pool(kind, role=None):
        out = []
        for t in chosen:
            # A segment with no role recorded is shown whole, like one tagged "programme" (match.segment_role).
            if t["kind"] != kind or (role is not None and (t.get("role") or "programme") != role):
                continue
            rating = t.get("rating")
            if cap is not None and rating in select.RATINGS and select.RATINGS.index(rating) > cap:
                continue
            if rating_floor is not None and rating in select.RATINGS and select.RATINGS.index(rating) < rating_floor:
                continue
            media = _media_for((copies.get(t["key"]) or {}).get((None, None), []), items, floor)
            if media is not None:
                # A film or segment's effective rating is its own; carry it so the watershed holds an 18 back, and
                # a PanelInfo built from the title alone (no episode) for the panel (R1.2-R1.3).
                out.append(_with_info(_rated(media, rating), _panel(t, None, media), t))
        return out

    # The news pool: titles with the News genre (not News as a subject), picked like any other show.
    news = []
    if films_mode != "only":
        for t in chosen:
            if episodic(t["kind"]) and "News" in (t.get("genres") or []):
                for e in select.episodes_for(t, ch):
                    media = _media_for((copies.get(t["key"]) or {}).get((e["season"], e["number"]), []), items, floor)
                    if media is not None and not media.get("nsfw"):
                        news.append(_with_info(_rated(media, select.effective_rating(e, t)), _panel(t, e, media)))
    random.Random(seed).shuffle(news)

    films = [] if films_mode == "no" else pool("film")
    if children:
        news = [t for t in news if not t.get("nsfw")]
        films = [f for f in films if not f.get("nsfw")]
    # Segments (off-air blocks, shown whole like films): only on a Classic-style channel that asks for them. Each is
    # a queue of one, like a legacy tape, so the layout shows it whole. Only `programme`-role segments go whole; a
    # tape's `breaks` or `junctions` become break pieces below, as the legacy route cuts them. A films-"only"
    # channel shows nothing but films back-to-back, so segments are suppressed too (they'd interleave between films).
    segments = pool("segment", role="programme") if ch["segments"] and classic_style and films_mode != "only" else []
    if children:
        segments = [sg for sg in segments if not sg.get("nsfw")]
    for seg in segments:
        queues[seg.get("key", seg["id"])] = [seg]

    opens, closes = ch["hours"][0] * HOUR, ch["hours"][1] * HOUR
    # Adverts are any channel's with `breaks` on: they don't belong to a channel of origin (a channel that takes
    # every network, first_shown_on unset, once lost its breaks this way). Junctions and segments are a channel's own,
    # so they still need first_shown_on.
    commercial = ch["breaks"]
    rng = random.Random(seed)
    pieces = []
    if commercial:
        good = [t for t in cat["items"] if t["status"] == "ok" and t.get("playable") is not False]
        rule = "children" if ch["children_adverts"] else "general"
        pool_reels = layout.break_reels(good, (ADVERT_YEARS[0], 2005), True, rule, random.Random(seed + ch["number"]), titles)
        pieces = [p for p in layout.cut_reels(pool_reels, rng) if advert_suits(p, rule)]
        pieces = [p for p in pieces if not p["reel"].get("nsfw")]
        break_len = layout.BREAK_LEN
    elif ch.get("junctions") and classic_style:
        # The BBC had no adverts: short continuity reels (segments tagged `junctions`, first shown on this channel)
        # become the junctions between programmes, cut to JUNCTION_LEN as the legacy route does. Non-commercial, so
        # the layout labels them continuity junctions rather than ad breaks.
        junctions = pool("segment", role="junctions")
        pieces = [p for p in layout.cut_reels(junctions, rng, layout.JUNCTION_LEN) if not p["reel"].get("nsfw")]
        break_len = layout.JUNCTION_LEN
    else:
        break_len = layout.BREAK_LEN

    knobs = _channel_knobs(ch)
    news_hours = (closes - 3 * HOUR, closes) if (opens, closes) != (0, DAY) else layout.NEWS_HOURS
    news_gap = max(knobs["news_every"], layout.NEWS_REPEAT / len(news)) if news else knobs["news_every"]
    random.Random(film_seed).shuffle(films)
    return {
        "queues": dict(queues), "by_prog": by_prog, "tapes": segments, "films": films, "news": news,
        "segments": segments, "pieces": pieces, "commercial": commercial, "children": children, "themed": False,
        "watershed": ch["watershed"],
        "rating": _rating_18 if ch["watershed"] else layout.no_watershed,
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
