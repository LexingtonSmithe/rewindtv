"""Programme summaries for a tape's chapters, from TVmaze and Wikipedia (see sources), cached in the database."""
import re

from .listings import FILLER
from .sources.tvmaze import tvmaze_summary
from .sources.wikipedia import wikipedia
from .text import find_date, programme_name


def summarise(chapter, length, tape_title):
    name = programme_name(chapter["title"])
    if length < 120:
        return  # individual adverts and stings
    if not name or len(name) < 3 or FILLER.search(name) or re.search(r"\bnews\b|^start of tape$", name, re.I):
        return
    film_year = re.search(r"\((19\d\d|20\d\d)\)", chapter["title"])
    if film_year:
        name = re.sub(r"\s*\((19\d\d|20\d\d)\)", "", name).strip()
        info = wikipedia(name, film_year.group(1))
    else:
        date = find_date(chapter["title"]) or find_date(tape_title)
        info = tvmaze_summary(name, date) or wikipedia(name)
        if not info and length >= 60 * 60:  # only something feature-length can be a film
            info = wikipedia(name, hint="film")
        if info and info["source"] == "Wikipedia" and length < 60 * 60 and re.search(r"\bfilm\b", info["summary"][:120]):
            info = None
    if info:
        chapter.update(info)


def add_summaries(t):
    ch = t["chapters"]
    for i, c in enumerate(ch):
        end = ch[i + 1]["at"] if i + 1 < len(ch) else t["duration"]
        summarise(c, end - c["at"], t["title"])
