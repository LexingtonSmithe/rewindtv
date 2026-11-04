"""Copies (task 25): each upload the crawl finds is a copy of a title, and of an episode where `match` worked out
which. A title exists because it's wanted; its copies are what's been found of it, and what's known of each:
where it is, whether it plays, when it was last checked, viewers' reports.

The crawl keeps what's known of each upload in its item (playable, checked, fails, nsfw); this gathers them by
title and episode from `matches`, for completeness, the missing report and the catalogue page.
"""
import re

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
            "checked": item.get("checked"), "fails": item.get("fails", 0), "nsfw": bool(item.get("nsfw"))}


def usable(copy):
    """A copy that may play: not known to be unplayable (one never checked counts, as the schedule counts it)."""
    return copy["playable"] is not False


def copies(matches, items):
    """Every title's copies: {title_key: {(season, number): [copy, …]}}, an episode's under its season and number and
    a copy matched to no episode (a film, a tape, an episode we couldn't place) under (None, None)."""
    out = {}
    for item_key, m in matches.items():
        item = items.get(item_key)
        if item is None or item.get("status") != "ok":
            continue
        episode = (m["season"], m["number"]) if m.get("number") is not None else (None, None)
        out.setdefault(m["title"], {}).setdefault(episode, []).append(copy_of(item, m.get("score")))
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
