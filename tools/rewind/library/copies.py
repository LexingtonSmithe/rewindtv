"""Copies (task 25): each upload the crawl finds is a copy of a title, and of an episode where `match` worked out
which. A title exists because it's wanted; its copies are what's been found of it, and what's known of each:
where it is, whether it plays, when it was last checked, viewers' reports.

The crawl keeps what's known of each upload in its item (playable, checked, fails, nsfw); this gathers them by
title and episode from `matches`, for completeness, the missing report and the catalogue page.
"""
import re
import zlib

from ..store.copies import rank_copy
from .text import EP_NUMBER, file_label

ARCHIVE = "archive.org"


def link(item):
    """Where a copy is: its archive.org page (the source every copy has so far)."""
    return f"https://archive.org/details/{item['id']}"


def copy_of(item, score=None):
    """What's known of one copy, from its item, and its confidence parts when it has been scored (`score`)."""
    got = {"score": score} if score is not None else {}
    return {**got, "item": item.get("key", item["id"]), "source": item.get("source") or ARCHIVE,
            "link": item.get("link") or link(item), "file": item.get("file"), "playable": item.get("playable"),
            "checked": item.get("checked"), "fails": item.get("fails", 0), "nsfw": bool(item.get("nsfw")),
            "broken": item.get("broken"), "wrong_reason": item.get("wrong_reason")}


def usable(copy):
    """A copy that may play: not marked wrong for its title, its file not marked broken, and not known to be
    unplayable (one never checked counts, as the schedule counts it). The pick honours `broken` and `wrong_reason`
    so it agrees with availability (the `usable_copies` view), `place.usable` and a failed link check."""
    return not copy.get("wrong_reason") and not copy.get("broken") and copy["playable"] is not False


def coin(copy):
    """A stable coin flip for a copy: a hash of its file key, the same on every run (not Python's salted `hash`)."""
    return (zlib.crc32(copy["item"].encode()), copy["item"])
def ranked(copy_list):
    """The usable copies of one spot, best first (R4.1): checked-and-playable over never-checked, then higher copy
    confidence (`store.copies.rank_copy`), then the coin flip. Unplayable copies are left out."""
    by_coin = sorted((c for c in copy_list if usable(c)), key=coin)
    return sorted(by_coin, key=lambda c: rank_copy(c["playable"], c.get("score")), reverse=True)
# TODO - Proper tie breaker
def pick(copy_list):
    """The one copy of an episode or film that plays and is linked: the first of `ranked`, or None. The schedule
    (`plan._media_for`) and the catalogue page (`site_catalogue.best_copy`) both choose through this, so they agree.
    Equal confidence is settled by a stable coin flip; there is deliberately no resolution, bitrate, language or
    runtime tie-break (language and runtime already count through their checks in copy confidence)."""
    return next(iter(ranked(copy_list)), None)
def copies(matches, items):
    """Every title's copies: {title_key: {(season, number): [copy, …]}}, an episode's under its season and number and
    a copy matched to no episode (a film, a tape, an episode we couldn't place) under (None, None)."""
    out = {}
    for item_key, m in matches.items():
        item = items.get(item_key)
        if item is None or item.get("status") != "ok":
            continue
        episode = (m["season"], m["number"]) if m.get("number") is not None else (None, None)
        copy = copy_of(item, m.get("score"))
        copy["wrong_reason"] = m.get("wrong_reason")   # the mark lives on the placement (the match), not the file
        out.setdefault(m["title"], {}).setdefault(episode, []).append(copy)
    return out


def available(by_episode):
    """The episodes with a usable copy: {(season, number)}."""
    return {e for e, cs in by_episode.items() if e != (None, None) and any(usable(c) for c in cs)}


def only_broken(by_episode):
    """The episodes whose every copy is known to be unplayable: {(season, number)}."""
    return {e for e, cs in by_episode.items() if e != (None, None) and cs and not any(usable(c) for c in cs)}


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
