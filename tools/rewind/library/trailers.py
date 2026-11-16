"""Film trailers for Rewind Video's pre-roll (rewind-video R6, design 3): which uploads are trailers as they went out
on tape or TV, which film each advertises, and how that film is rated. No network here: the `trailers` service
fetches and saves, and passes in what it found.

- **A trailer** (R6.4, R6.5): an upload called a trailer, teaser or preview, 30 seconds to 4 minutes long, in
  English, and of its era: not an HD re-upload, a remaster, a fan-made or recut trailer, a reaction or review, or a
  video game's. A file taller than 576 lines didn't come off a tape.
- **Several trailers in one upload** (a file each) are a trailer each, named by the file. A reel of trailers in one
  long file is turned away (R6.6: task 14 closed, 16 Nov 2026, as none found had a timed listing to split by).
- **The film it advertises**: the upload's (or file's) title with the trailer words taken off, and its year.
- **Its rating** (R6.3): the held film's, else TMDB's GB certificate, else its US one converted, else 15 (open
  question 1: so it plays only before 15 and 18 films).
"""
import re

from .films import film_name
from .language import detect
from .programme_match import NOT_ENGLISH
from .steps.files import video_files
from .steps.tag import GB_RATINGS, US_RATINGS
from .text import file_label, years_in

SHORTEST, LONGEST = 30, 4 * 60   # a trailer, not a clip or a reel
TALLEST = 576                    # PAL's lines: anything taller is a modern upload, not off a tape
LATEST = 2010                    # trailers for films up to 2005, and five years after (R5.2)
MAX_FILES = 40                   # trailers taken from one upload
UNKNOWN_RATING = "15"            # a trailer whose film's rating can't be found (open question 1)

TRAILER = re.compile(r"\btrailers?\b|\bteasers?\b|\bpreviews?\b|\btv spots?\b", re.I)
NOT_OF_ERA = re.compile(
    r"\b(4k|uhd|f?hd|1080p|720p|2160p|remaster(ed)?|restored|upscaled?|fan[ -]?made|fan trailer|re-?cut|recut|mashup|"
    r"concept trailer|reaction|review|recap|explained|breakdown|parody|honest trailers?|youtube|vimeo|blu-?ray)\b",
    re.I)
# Not a film's trailer: an episode's, a game's, a product demo or a channel's own promotion (the first full run kept
# g4tv.com game previews, HDTV "Demo World" reels and episode previews, 12 Nov 2026)
NOT_A_TRAILER = re.compile(
    r"\b(full (movie|film|episode)|episodes? \d+|ep\.? ?\d+|making of|behind the scenes|featurette|interview|"
    r"music video|soundtrack|video ?game|gameplay|ps[1-5]|playstation|psp|xbox|wii|nintendo|n64|"
    r"gamecube|gba|game ?boy|sega|dreamcast|pc game|sims|g4(tv)?|e3|demo|demo world|hdtv|windows|software|"
    r"sing-?along|kidsongs|karaoke|workout|exercise|cinemas? signature)\b", re.I)
# Subtitled or dubbed into another language: not the English version
NOT_IN_ENGLISH = re.compile(r"\b(subbed|subtitled|dubbed|deu|ger|esp|fra|ita|vostfr|legendado)\b", re.I)
# A TV station's stamp on an off-air promotion: "CBS/WOIO 19 1997-02-12", "WB/WPIX 11 2000-11-16"
STATION = re.compile(r"\b[A-Z]{2,4}/[A-Z]{3,5}\s+\d{1,2}\b.*$")
# What an uploader adds to a film's name to say it's a trailer, or where the copy came from (never words a title
# might have: "US Marshals", "The Final Countdown", "New Jack City", "Gumby: The Movie")
TRAILER_WORDS = re.compile(
    r"^disney'?s\s+|\bmovie (?=promo|trailer)|"
    r"\b(official|original|theatrical|international|domestic|uk|vhs|dvd|vhs/dvd|hq|lq|home video|capture|"
    r"on regular|tv|35 ?mm|usa video|promo clip|promo|version|directors cut|special edition)\b|"
    r"\btrailers?\b|\bteasers?\b|\bpreviews?\b|\btv spots?\b|#\s*\d+", re.I)
# A copy's size ("360p", "480x270") and a note in quotes ("In Production") are no part of a film's name
RESOLUTION = re.compile(r"\b\d{3,4}p\b|\b\d{3,4}x\d{3,4}\b", re.I)
QUOTED = re.compile(r'"[^"]*"')
AKA = re.compile(r"\s+a\.?k\.?a\.?\s+", re.I)
# A file named by a code, not by what's on it ("M4V10012", "mcmi5", "frontier ftdvd"): the upload's own title stands in
CODE_NAME = re.compile(r"^(?=(?:\S*?\d){3})\S+$|\bftdvd\b|^[a-z]+\d$", re.I)   # (one word with 3+ digits in it)


def year_of(md):
    """The year archive.org has for an upload, or None. A field may be a list: its first value counts."""
    for field in ("year", "date"):
        v = md.get(field)
        if isinstance(v, list):
            v = next((x for x in v if x), None)
        try:
            return int(str(v or "")[:4])
        except ValueError:
            continue
    return None


def film_from(label, year=None):
    """The film a trailer advertises, from its title: (name, year). 'Jurassic Park (1993) Theatrical Trailer' ->
    ('Jurassic Park', 1993). The year is the title's own, else the upload's."""
    years = [y for y in years_in(label) if 1900 < y <= LATEST]
    cleaned = QUOTED.sub(" ", RESOLUTION.sub(" ", STATION.sub(" ", label)))
    name = film_name(TRAILER_WORDS.sub(" ", cleaned))
    return re.sub(r"\s+", " ", name).strip(" -:|.,/"), (years[0] if years else year)


def names_of(film):
    """The names a film may be found under on TMDB: as given, then each side of an "aka" ("Freaky Fairy-Tales aka
    Deadtime Stories")."""
    parts = [p.strip(" -:,") for p in AKA.split(film) if p.strip(" -:,")]
    return [film] + [p for p in parts if p != film] if len(parts) > 1 else [film]


def label_problem(label):
    """Why a title (an upload's, or one file's in it) isn't a film's trailer of its era in English, or None."""
    if NOT_A_TRAILER.search(label):
        return "not a film's trailer: an episode's, a game's, a demo or an extra"
    if NOT_OF_ERA.search(label):
        return "not of its era: a modern, HD, fan-made or recut upload"
    if any(y > LATEST for y in years_in(label)):
        return f"a trailer from after {LATEST}"
    if NOT_ENGLISH.search(label) or NOT_IN_ENGLISH.search(label):
        return "not in English"
    return None


def _height(pick):
    for f in (pick["file"], pick["original"]):
        try:
            return int(float(f.get("height") or 0))
        except (TypeError, ValueError):
            continue
    return 0


def trailer_problem(title, desc, language):
    """Why an upload isn't a trailer of its era, or None if it is."""
    if not TRAILER.search(title):
        return "not a trailer"
    if language and language != "English":
        return "not in English"
    return label_problem(title)


def classify_trailer(identifier, md, files, title, desc):
    """The trailers in an upload: [{file, length, label, film, year}], one per video file that is one; or why the
    upload isn't any (a string)."""
    language, _ = detect(md.get("language"), title, desc)
    problem = trailer_problem(title, desc, language)
    if problem:
        return problem
    videos = video_files(files)
    if not videos:
        return "no browser-playable video"
    if any(_height(v) > TALLEST for v in videos):
        return f"not off a tape: taller than {TALLEST} lines"
    many = len(videos) > 1
    year = year_of(md)
    out, short, long_ = [], 0, 0
    for v in sorted(videos, key=lambda v: v["file"]["name"])[:MAX_FILES]:
        if v["length"] < SHORTEST:
            short += 1
            continue
        if v["length"] > LONGEST:
            long_ += 1
            continue
        label = file_label(v["file"]["name"]) if many else title
        if many and CODE_NAME.search(label.strip()):
            label = title   # (a file named by a code: the upload's title says what it is)
        if many and label_problem(label):
            continue
        film, film_year = film_from(label, year)
        if not film or film_year is None:
            continue
        out.append({"file": v["file"]["name"], "length": round(v["length"], 2), "label": label, "film": film,
                    "year": film_year})
    if out:
        return out
    if long_ and not short:
        return "a reel of trailers in one file"
    if short and not long_:
        return f"shorter than {SHORTEST} seconds"
    return "no trailer with a film name and year"


def rate(tmdb_id, held, details):
    """A trailer's rating and where it came from (R6.3): the held film's (`held`: {tmdb id: rating}), else TMDB's
    certificates (`details(tmdb_id)`, `sources.tmdb.tmdb_movie`), GB first, then US converted; else 15, unknown."""
    if tmdb_id is not None and held.get(tmdb_id):
        return held[tmdb_id], "title"
    certs = ((details(tmdb_id) or {}).get("ratings") or {}) if tmdb_id is not None else {}
    gb = GB_RATINGS.get((certs.get("GB") or "").strip().upper())
    if gb:
        return gb, "tmdb-gb"
    us = US_RATINGS.get((certs.get("US") or "").strip().upper())
    if us:
        return us, "tmdb-us"
    return UNKNOWN_RATING, "unknown"
