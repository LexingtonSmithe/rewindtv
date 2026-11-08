"""What the plan and the schedule both lay out with: break and news lengths, the watershed for films, and the break
reels cut from the adverts and off-air tapes that are only breaks."""
import random

from .adverts import AD_REEL, COMMERCIAL, FOR_CHILDREN, is_break_reel, tags
from .adverts import SHORTEST as ADVERT_SHORTEST
from .adverts import suits as advert_suits
from .kinds import episodic
from .text import norm

BREAK_LEN = 180                      # a typical ITV break of the time: about three minutes
JUNCTION_LEN = 90                    # (The BBC had no adverts: its continuity, trailers and idents run between programmes
#                                      instead, briefly.)
NEWS_REPEAT = 14 * 24 * 3600   # a channel with few news editions doesn't repeat one within a fortnight
NEWS_HOURS = (17 * 3600, 22 * 3600)   # news goes out in the early evening (UTC), or a channel's last hours on air
BREAK_POOL_HOURS = 30   # what a channel's breaks are cut from: a sample of this much of the advert catalogue
SHORTEST_NAME = 4       # a programme name shorter than this (in letters and digits) isn't taken to be named in a tape's title


def no_watershed(f):
    """A channel with the watershed off still keeps films viewers reported as NSFW to the night (see reports)."""
    return "light" if f.get("nsfw") else None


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


def might_suit(upload, rule):
    """Whether some of an upload of adverts could suit a channel (each piece cut from it is checked again by suits):
    for children, nothing unsuitable named in it and either a children's source or something for children in it."""
    if rule == "children":
        return not upload["unsuitable"] and (upload["audience"] == "children" or bool(upload["categories"] & FOR_CHILDREN))
    return advert_suits(upload, rule)


def programme_names(titles):
    """The names of the catalogue's shows and events, as compared (norm), for telling whether a tape's title names
    one."""
    return {norm(t["name"]) for t in titles or [] if episodic(t.get("kind")) and len(norm(t["name"])) >= SHORTEST_NAME}


def names_a_programme(title, names):
    """Whether a tape's title names one of the catalogue's shows ("Channel 4 Archive 1997 (Brookside) and ads"): then
    it's a recording of that, not just breaks. `names` is `programme_names(titles)`: whole words, in order."""
    words = norm(title).split()
    return any(" ".join(words[i:j]) in names for i in range(len(words)) for j in range(i + 1, len(words) + 1))


def break_reels(good, years, british, rule="general", rng=None, titles=None):
    """What breaks are cut from: the adverts catalogued from `years` (British only if `british`), and off-air tapes of
    breaks from the commercial channels that are only breaks, not programmes with adverts between (a tape whose title
    names one of the catalogue's `titles` is a recording of that). The catalogue is far bigger than a channel needs,
    so it's a sample of about BREAK_POOL_HOURS of those that might suit the channel (`rule`; see adverts.suits): a year
    at a time in turn, so every year has some, link-checked first."""
    lo, hi = years
    names = programme_names(titles)
    ads = [t for t in good if t["kind"] == "advert" and lo <= (t.get("year") or 0) <= hi
           and (t.get("country") == "uk" or not british)]
    reels = [t for t in good if t["kind"] == "tape" and t["channel"] in COMMERCIAL and AD_REEL.search(t["title"])
             and is_break_reel(t) and not names_a_programme(t["title"], names) and (not t.get("year") or lo <= t["year"] <= hi)]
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
