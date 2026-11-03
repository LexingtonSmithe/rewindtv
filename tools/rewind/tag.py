"""Working out each title's labels (design 4): genres and subjects here, from the listings `match` stored, TMDB's
cached details, the summaries, today's hand lists, and hand corrections in catalogue/shows.json.

Genres go in order, the first that gives an answer: hand, then listings (TVmaze's genres and type, TMDB's genres
and keywords, and what the summary's lead says the programme *is*), then the summary alone. A sub-genre's words in
a summary only narrow a genre the title already has: "football" in a sitcom's summary adds nothing.
"""
import bisect
import html
import re
import sys
from collections import Counter

from . import db, site_catalogue
from .copies import available, copies, only_broken, usable
from .listings_tv import Unavailable, hand_corrections, name_key
from .match import details, film_hand, tmdb_details
from .missing_report import write_report as write_missing
from .programmes import load_programmes
from .schedule import AFTER_WATERSHED_PROGRAMMES, ANY_TIME, PART_RULES
from .tag_report import write_report
from .tags import (  # noqa: F401 (ESTIMATE_NOTE and shown_rating: for whoever shows a title's labels)
    AUDIENCES,
    ENTRIES,
    ESTIMATE_NOTE,
    FIRST_SHOWN_ON,
    FORMATS_OF,
    GENRES,
    PARENT,
    RATINGS,
    TAKES_SUBJECT,
    WORDS,
    most_specific,
    name_of,
    shown_rating,
)
from .text import norm

# ---------- what the listings say ----------

TVMAZE_GENRES = {
    "Action": "Action & Adventure", "Adventure": "Action & Adventure", "Children": "Children's", "Comedy": "Comedy",
    "Crime": "Crime", "DIY": "DIY & Home", "Drama": "Drama", "Espionage": "Spy", "Family": "Family",
    "Fantasy": "Fantasy", "Food": "Cookery", "History": "History", "Horror": "Horror", "Legal": "Legal",
    "Medical": "Medical", "Music": "Music", "Mystery": "Detective", "Nature": "Nature & Wildlife",
    "Science-Fiction": "Science Fiction", "Sports": "Sport", "Supernatural": "Supernatural", "Thriller": "Thriller",
    "Travel": "Travel", "War": "War", "Western": "Western",
}   # (Anime is the animation flag; Romance and Adult say nothing about the kind of programme)
TVMAZE_TYPES = {   # ("Talk Show" is also TVmaze's type for magazines: Grandstand, Top Gear, Match of the Day)
    "Reality": "Reality", "Talk Show": "Entertainment & Variety", "Documentary": "Documentary & Factual",
    "Game Show": "Game Show & Quiz", "News": "News", "Sports": "Sport", "Variety": "Entertainment & Variety",
    "Award Show": "Entertainment & Variety", "Panel Show": "Panel Show",
}   # (Scripted and Animation say nothing about the genre)
TMDB_TV_GENRES = {
    "Action & Adventure": "Action & Adventure", "Comedy": "Comedy", "Crime": "Crime",
    "Documentary": "Documentary & Factual", "Drama": "Drama", "Family": "Family", "Kids": "Children's",
    "Mystery": "Detective", "Reality": "Reality", "Sci-Fi & Fantasy": "Sci-Fi & Fantasy",
    "Talk": "Entertainment & Variety", "Western": "Western",   # (Talk: magazines too, as TVmaze's Talk Show)
}   # (Animation is the flag; War & Politics is either; TMDB's Soap and News are loose (Casualty, Match of the Day):
#    those come from today's lists, TVmaze's type and the lead)
TMDB_FILM_GENRES = {
    "Action": "Action & Adventure", "Adventure": "Action & Adventure", "Comedy": "Comedy", "Crime": "Crime",
    "Documentary": "Documentary & Factual", "Drama": "Drama", "Family": "Family", "Fantasy": "Fantasy",
    "History": "Period", "Horror": "Horror", "Music": "Music", "Mystery": "Detective",
    "Science Fiction": "Science Fiction", "Thriller": "Thriller", "War": "War", "Western": "Western",
}   # (Animation is the flag; Romance and TV Movie say nothing)
OLD_FILM_GENRES = {   # films.GENRES, from Wikipedia's lead and the archive's tags
    "action": "Action & Adventure", "adventure": "Action & Adventure", "war": "War", "western": "Western",
    "drama": "Drama", "comedy": "Comedy", "family": "Family", "thriller": "Thriller", "horror": "Horror",
    "crime": "Crime", "mystery": "Detective", "sci-fi": "Science Fiction",
}
TMDB_KEYWORDS = {   # keywords that name a kind of programme or film (not what it's about)
    "sitcom": "Sitcom", "sketch comedy": "Sketch", "stand-up comedy": "Stand-up", "panel show": "Panel Show",
    "panel game": "Panel Show", "satire": "Satire", "political satire": "Satire", "period drama": "Period",
    "costume drama": "Period", "medical drama": "Medical", "hospital": "Medical", "legal drama": "Legal",
    "courtroom": "Legal", "teen drama": "Teen", "police procedural": "Police",
    "police": "Police", "detective": "Detective", "whodunit": "Detective", "spy": "Spy", "espionage": "Spy",
    "superhero": "Superhero", "martial arts": "Martial Arts", "kung fu": "Martial Arts", "western": "Western",
    "slasher": "Horror", "gothic horror": "Horror", "supernatural": "Supernatural", "game show": "Game Show",
    "quiz show": "Quiz", "quiz": "Quiz", "dating show": "Dating", "talk show": "Chat Show",
    "chat show": "Chat Show", "talent show": "Talent Show", "magic": "Magic", "hidden camera": "Hidden Camera",
    "professional wrestling": "Pro Wrestling", "music video": "Music Videos", "concert": "Live Music",
    "nature documentary": "Nature & Wildlife", "wildlife": "Nature & Wildlife", "cooking": "Cookery",
    "cooking show": "Cookery", "gardening": "Gardening", "antiques": "Antiques", "home improvement": "DIY & Home",
    "travel": "Travel", "fashion": "Fashion & Beauty", "cars": "Motoring", "docusoap": "Docusoap",
    "docuseries": "Documentary & Factual", "reality competition": "Reality Competition",
}

# What a summary's lead says the programme is ("… is a British antiques programme"): these name a kind of
# programme plainly enough to stand without a listing genre behind them.
FORMATS = {
    "Sitcom": r"\bsit-?com|situation comedy", "Sketch": r"\bsketch (show|comedy|series)",
    "Stand-up": r"stand-?up comed", "Panel Show": r"panel (game|show)", "Quiz": r"\bquiz",
    "Game Show": r"game ?show", "Dating": r"dating (game|show)", "Chat Show": r"chat ?show|talk ?show",
    "Talent Show": r"talent (show|contest|competition)", "Soap": r"\bsoap opera",
    "Docusoap": r"docu-?soap", "Reality Competition": r"reality (competition|game show)",
    "Chart Show": r"(music|singles|pop|album) charts?\b|chart show", "Music Videos": r"music videos?",
    "Cookery": r"cookery|cooking (programme|show|series)", "Gardening": r"gardening",
    "Antiques": r"\bantiques?\b", "Property": r"property (programme|show|series)", "Motoring": r"\bmotoring\b",
    "DIY & Home": r"\bdiy\b|home improvement", "Pro Wrestling": WORDS["Pro Wrestling"].pattern,
    "Nature & Wildlife": r"nature documentary|wildlife (documentary|programme|series)|natural history",
}
FORMATS = {k: re.compile(v, re.I) for k, v in FORMATS.items()}
SITCOM_MINUTES = 35   # a scripted comedy this short is a sitcom, unless its summary says it's sketches

# ---------- summaries ----------


def plain(text):
    """A summary as text: TVmaze's are HTML."""
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", text or ""))).strip()


def lead(text):
    """The first sentence of a summary: what the programme is, before what it's about."""
    t = plain(text)
    m = re.search(r"(?<!\b[A-Z])(?<!\bMr)(?<!\bMrs)(?<!\bDr)(?<!\bSt)\.\s", t)
    return t[: m.start() + 1] if m else t


def hits(pattern_by_entry, text):
    return [e for e, p in pattern_by_entry.items() if text and p.search(text)]


# Where a lead stops saying what the programme is and starts on what it's about
ABOUT = re.compile(r"\s(about|in which|that|which|who|where|following|follows|set in|featuring|based on|starring|"
                   r"presented by|hosted by|created by|written by|produced by|broadcast|aired|shown|first)\s|[,;(]",
                   re.I)


def kind_phrase(leads):
    """What each lead says the programme is: "Grandstand is a British television sport programme", not what
    follows ("…covering football and racing"); "The Lads is a British sitcom", not "about five friends who…"."""
    out = []
    for sentence in re.split(r"(?<=\.)\s", leads):
        m = re.search(r"\b(is|was|are|were)\s+(an?|the)\b", sentence)
        if m:   # (a lead that doesn't say "is a…", "The adventures of the last human alive…", says nothing here)
            out.append(ABOUT.split(sentence[m.end():], maxsplit=1)[0])
    return " ".join(out)


# ---------- genres ----------


def narrow(genres, leads):
    """Add sub-genres that the leads name to each genre that has none yet (one the listings or the lead already
    narrowed stays as it is: Antiques Roadshow "travels the country" but isn't Travel). Several sports named keep
    Sport alone (Grandstand); in other genres each named sub-genre is kept (a period medical drama is both)."""
    out = set(genres)
    for genre in {g for g in genres if g in GENRES} - {PARENT[g] for g in genres if g in PARENT}:
        named = [s for s in GENRES[genre][1] if WORDS[s].search(leads)]
        if genre == "Sport" and len(named) > 1:
            continue
        out.update(named)
    return out


def listing_genres(tvmaze_genres=(), tvmaze_type=None, tmdb_genres=(), keywords=(), film=False, old_genres=()):
    """The entries the listings give, before any narrowing by the summary."""
    out = {TVMAZE_GENRES[g] for g in tvmaze_genres if g in TVMAZE_GENRES}
    out |= {TVMAZE_TYPES[tvmaze_type]} if tvmaze_type in TVMAZE_TYPES else set()
    table = TMDB_FILM_GENRES if film else TMDB_TV_GENRES
    out |= {table[g] for g in tmdb_genres if g in table}
    out |= {TMDB_KEYWORDS[k.lower()] for k in keywords if k.lower() in TMDB_KEYWORDS}
    out |= {OLD_FILM_GENRES[g] for g in old_genres if g in OLD_FILM_GENRES}
    return out


SUBJECT_GENRES = {"News", "Sport", "Music", "Documentary & Factual"}   # what a quiz or panel game is about
BROAD = {"Reality", "Entertainment & Variety", "Documentary & Factual"}   # kinds of TV, more than genres


def work_out(listed, leads, text_all="", tvmaze_type=None, runtime=None):
    """Genres from what the listings gave (`listed`) and the summaries' leads; [] if neither says anything."""
    formats = set(hits(FORMATS, leads))
    kind = kind_phrase(leads)
    genres = set(listed) | formats | {g for g in GENRES if WORDS[g].search(kind)}
    if not listed:   # the summary alone: the genres its lead names
        genres |= {g for g in GENRES if WORDS[g].search(leads)}
    # A scripted comedy of half an hour is a sitcom (Red Dwarf: "science fiction comedy"); a children's drama isn't
    if ("Comedy" in genres and "Drama" not in genres and tvmaze_type in ("Scripted", "Animation") and runtime
            and runtime <= SITCOM_MINUTES and not ({"Sketch", "Stand-up", "Panel Show"} & genres)
            and not FORMATS["Sketch"].search(text_all)):
        genres.add("Sitcom")
    genres = narrow(genres, leads)
    # The broad kinds of TV give way to what the lead (or a sub-genre) says it is more exactly: Top of the Pops
    # (Reality) is a chart show; Grandstand (TVmaze's Talk Show, its type for magazines too) is a sport programme
    said = formats | {g for g in GENRES if WORDS[g].search(kind)} | {g for g in genres if g in PARENT}
    for broad in BROAD & genres:
        if any(s != broad and PARENT.get(s) != broad for s in said):
            genres.discard(broad)
    # A panel game is neither a quiz nor a game show, and what a quiz or panel game is about is its subject
    if "Panel Show" in genres:
        genres -= {"Quiz", "Game Show", "Game Show & Quiz"}
    if TAKES_SUBJECT & genres:
        genres -= SUBJECT_GENRES | {s for s in genres if PARENT.get(s) in SUBJECT_GENRES - {"Documentary & Factual"}}
    # Wrestling by the WWF and the like is entertainment, not sport
    if "Pro Wrestling" in genres:
        genres -= {"Sport", "Wrestling"}
    # A lifestyle programme (Antiques Roadshow, Top Gear) is that rather than a documentary or reality show
    if any(PARENT.get(g) == "Lifestyle" for g in formats):
        genres -= {"Documentary & Factual", "Reality"} | {g for g in genres if PARENT.get(g) == "Documentary & Factual"}
    # A soap is a soap, not a drama
    if "Soap" in genres:
        genres -= {"Drama"}
    return most_specific(genres)


def subjects_of(genres, text, title=""):
    """What a quiz or panel show is about (R3.4): the most specific entries its summary (or else its title) names,
    from the whole table but its own kind ("comedy" in a panel game's summary is no subject). Several sub-genres
    of one genre give that genre."""
    if not TAKES_SUBJECT & set(genres):
        return []
    own = {"Comedy", "Game Show & Quiz", "Entertainment & Variety"}
    candidates = [e for e in ENTRIES if e not in own and PARENT.get(e) not in own]
    for source in (text, title):
        subs = [e for e in candidates if e in PARENT and WORDS[e].search(source or "")]
        by_genre = Counter(PARENT[s] for s in subs)
        found = {PARENT[s] if by_genre[PARENT[s]] > 1 else s for s in subs}
        if not found:   # no sub-genre named: a genre will do ("a sports quiz", "a music theme")
            found = {g for g in candidates if g in GENRES and WORDS[g].search(source or "")}
        if found:
            return most_specific(found)
    return []


def apply_hand(genres, subjects, hand):
    """shows.json: "genres" replaces, "genres+" and "genres-" add and take away, "subjects" replaces. Names are
    checked against the table; a wrong one raises ValueError."""
    def checked(names):
        out = []
        for n in names:
            e = name_of(n)
            if not e:
                raise ValueError(f"shows.json: {n!r} isn't in the genre table")
            out.append(e)
        return out

    hand = hand or {}
    touched = any(k in hand for k in ("genres", "genres+", "genres-"))
    if "genres" in hand:
        genres = checked(hand["genres"])
    genres = [g for g in genres if g not in set(checked(hand.get("genres-", [])))] + checked(hand.get("genres+", []))
    if "subjects" in hand:
        subjects = checked(hand["subjects"])
    return most_specific(genres), most_specific(subjects), touched or "subjects" in hand


def show_genres(name, *, tvmaze_genres=(), tvmaze_type=None, runtime=None, tmdb_genres=(), keywords=(),
                summaries=(), news=False, soap=False, kids=False, hand=None):
    """A show's (genres, subjects, source). `summaries` are its Wikipedia, TVmaze and TMDB summaries, best first.
    `news`, `soap` and `kids` come from today's lists (the news bulletins, the soaps, Wikipedia's children's lists).
    Source: hand, listings, summary, or none."""
    leads = " ".join(lead(s) for s in summaries if s)
    text_all = " ".join(plain(s) for s in summaries if s)
    listed = listing_genres(tvmaze_genres, tvmaze_type, tmdb_genres, keywords)
    listed |= ({"News"} if news else set()) | ({"Soap"} if soap else set()) | ({"Children's"} if kids else set())
    genres = work_out(listed, leads, text_all, tvmaze_type, runtime)
    source = "listings" if listed else "summary" if genres else "none"
    subjects = subjects_of(genres, leads, name) or subjects_of(genres, text_all, name)
    genres, subjects, by_hand = apply_hand(genres, subjects, hand)
    return genres, subjects, "hand" if by_hand else source


def film_genres(*, tmdb_genres=(), keywords=(), old_genres=(), summaries=(), hand=None):
    """A film's (genres, subjects, source): TMDB's genres and keywords, and today's genres from Wikipedia's lead."""
    leads = " ".join(lead(s) for s in summaries if s)
    listed = listing_genres(tmdb_genres=tmdb_genres, keywords=keywords, film=True, old_genres=old_genres)
    genres = work_out(listed, leads)
    genres, subjects, by_hand = apply_hand(genres, [], hand)
    return genres, subjects, "hand" if by_hand else "listings" if listed else "summary" if genres else "none"


# ---------- the other labels (R4, R11; design 4.2) ----------

# First shown on is one of a short, closed list, so a channel can pick from it easily. Network names as TVmaze and
# TMDB give them (today's names, mostly) fold into it; the first pattern that matches wins.
NETWORK_NAMES = [
    ("CBBC", r"^CBBC|^Children'?s BBC|^CBeebies"),
    ("BBC One", r"^BBC ?(One|1)\b|^BBC Television$|^BBC$|^BBC News"),
    # BBC Two's own, and BBC Three, Four, Choice, Knowledge, iPlayer; and Dave, UKTV and Gold, which mostly showed
    # old BBC programmes again (Red Dwarf, Top Gear)
    ("BBC Two", r"^BBC ?(Two|2|Three|3|Four|4|Choice|Knowledge|iPlayer|America|Prime)\b|^(U ?& ?)?Dave\b|^UK ?TV|"
                r"^(UK )?Gold$|^UK (Gold|Play|Style|Horizons)"),
    ("ITV", r"^ITV|^CITV|^GMTV|^TV-?am|^(Granada|Carlton|LWT|London Weekend|Thames|Central|Yorkshire|Tyne Tees|"
            r"Anglia|HTV|Meridian|TVS|TSW|Border|Grampian|Westcountry|Scottish|STV|Ulster|UTV|Channel Television)\b"),
    ("Channel 4", r"^Channel ?4|^C4$|^All ?4$|^E4\b|^More ?4|^Film ?4|^S4C"),
    ("Channel 5", r"^(Channel )?5$|^Channel 5|^Five\b|^Milkshake"),
    ("Nickelodeon", r"^Nick(elodeon|toons| Jr)"),
    ("Cartoon Network", r"^Cartoon Network|^Boomerang|^Cartoonito"),
    ("Disney Channel", r"^Disney (Channel|XD|Junior)|^Playhouse Disney|^Toon Disney"),
    ("Fox Kids", r"^Fox Kids|^Jetix"),
    # Cable and satellite, British and American: shown here on Sky One, mostly
    ("Sky One", r"^Sky|^Living\b|^Bravo\b|^Challenge\b|^Paramount|^Comedy Central|^FX\b|^HBO|^Showtime|^Starz|"
                r"^AMC\b|^Sci-?Fi|^Syfy|^USA Network|^TNT\b|^TBS\b|^MTV|^VH1|^Nick at Nite|^Lifetime|^A&E|^Bravo|"
                r"^Discovery|^History|^National Geographic|^Adult Swim|^Spike|^Cinemax|^E!$|^Fox Family"),
    ("US Networks", r"^(NBC|CBS|ABC|FOX|The WB|Kids' WB|UPN|PBS|PBS Kids|The CW|Syndication|First-run syndication)$"),
]
NETWORK_NAMES = [(name, re.compile(p, re.I)) for name, p in NETWORK_NAMES]
# Every name in the table folds into one of the closed list (tags.FIRST_SHOWN_ON); anything else is Other.
assert {name for name, _ in NETWORK_NAMES} <= set(FIRST_SHOWN_ON)


def channel_name(network, country=None):
    """A network as one of FIRST_SHOWN_ON: "BBC1" is BBC One; ITV1, ITV2, Granada and Carlton are ITV; Dave is BBC
    Two; FX and Comedy Central are Sky One. An American one the table doesn't know is Sky One (cable, mostly);
    anything else, Other."""
    n = (network or "").strip()
    if not n:
        return None
    return next((name for name, p in NETWORK_NAMES if p.search(n)), "Sky One" if country == "US" else "Other")


# Where a revival or a later home is shown now: TVmaze gives a show's current network (Red Dwarf on U&Dave,
# Fireman Sam on Cartoonito), and these never first showed a programme of the era
LATER_HOMES = re.compile(r"^(U ?& ?)?Dave$|iPlayer|^ITVX$|^Netflix$|^Cartoonito$|^Acorn TV$|^Amazon|^Prime Video$|"
                         r"^Disney\+$|^Britbox$|^NOW|^Paramount\+$|^Gold$|^UKTV", re.I)


def first_shown_on(tvmaze_network=None, classic_channel=None, tmdb_networks=(), country=None):
    """Where a show was first shown (once, even if it moved), as one of FIRST_SHOWN_ON: Classic's channel
    (Wikipedia's lists), else TVmaze's network, unless that's a later home, when TMDB's first network (which lists
    the original first) is better. `country` is the show's, for a network the table doesn't know."""
    raw_tmdb = next(iter(tmdb_networks), None)
    later = bool(tvmaze_network and LATER_HOMES.search(tvmaze_network))
    # (Classic's CBBC is where Rewind shows children's programmes; then it was a strand on BBC One and Two, so
    # TVmaze's network says more: Teletubbies was BBC Two)
    if classic_channel and not (classic_channel == "CBBC" and tvmaze_network and not later):
        return classic_channel
    if later and raw_tmdb and not LATER_HOMES.search(raw_tmdb):
        return channel_name(raw_tmdb, country)
    return channel_name(tvmaze_network, country) or channel_name(raw_tmdb, country)


def countries(tvmaze_country=None, tmdb_countries=(), classic=False):
    """Where a show or film is from: TVmaze's network country, else TMDB's origin countries, else GB for one of
    Classic's British programmes."""
    if tvmaze_country:
        return [tvmaze_country]
    if tmdb_countries:
        return list(dict.fromkeys(tmdb_countries))
    return ["GB"] if classic else []


SERIAL = re.compile(r"\bserial\b|mini-?series|\b(two|three|four|five|six)-part\b", re.I)
SHORT_MINUTES = 15


def format_of(*, episodes=None, runtime=None, keywords=(), leads=""):
    """serial (a mini-series, or a lead that says serial), one-off (one episode), short (episodes under 15
    minutes), else series."""
    if "miniseries" in {k.lower() for k in keywords} or SERIAL.search(kind_phrase(leads) or leads[:200]):
        return "serial"
    if episodes == 1:
        return "one-off"
    if runtime and runtime < SHORT_MINUTES:
        return "short"
    return "series"


ANIMATED = re.compile(r"\banimat(ed|ion)\b|\bcartoons?\b|\bstop-motion\b|\bclaymation\b|\bpuppet animation", re.I)


def animated(*, tvmaze_type=None, tvmaze_genres=(), tmdb_genres=(), keywords=(), leads=""):
    """Animated or live action (R11): TVmaze's type Animation or genre Anime, TMDB's Animation, a keyword, or the
    lead's kind phrase ("…is an American animated sitcom")."""
    return bool(tvmaze_type == "Animation" or "Anime" in tvmaze_genres or "Animation" in tmdb_genres
                or {"animation", "cartoon", "stop-motion", "anime", "claymation"} & {k.lower() for k in keywords}
                or ANIMATED.search(kind_phrase(leads)))


PRE_SCHOOL = re.compile(r"pre-?school|\btoddlers?\b|under[- ]fives|\bnursery (rhymes?|children)", re.I)
TEEN = re.compile(r"\bteen(age|agers?|s)?\b|\badolescen|\bhigh school\b|sixth form", re.I)


def audience(genres, *, ratings=None, keywords=(), leads="", rating=None):
    """Who it's for (R11): pre-school (TV-Y, or the lead or keywords say so), children (Children's), teen (Teen, or
    TV-14 with Children's), family (Family, or a U rating), otherwise adult. `ratings` are TMDB's by country;
    `rating` the British one, once worked out (task 17)."""
    g = set(genres) | {PARENT[x] for x in genres if x in PARENT}
    kw = " ".join(keywords)
    us = (ratings or {}).get("US")
    if us == "TV-Y" or PRE_SCHOOL.search(leads) or PRE_SCHOOL.search(kw):
        return "pre-school"
    if "Teen" in g or TEEN.search(kind_phrase(leads)) or (us == "TV-14" and "Children's" in g):
        return "teen"
    if "Children's" in g or us == "TV-Y7":
        return "children"
    if "Family" in g or rating == "U":   # (not PG: most comedy and panel games are PG, and aren't family viewing)
        return "family"
    return "adult"


def dayparts(name, summary="", soap=False, genres=()):
    """The parts of the day a show suits (today's schedule.PART_RULES), worked out once per show from its name,
    summary and genres ("Sitcom" and "Children's" read as the rules' words): soaps the early evening; anything the
    rules don't place, any time."""
    if soap or "Soap" in genres:
        return ["evening"]
    text = f"{name} {plain(summary)} {' '.join(genres)}"
    parts = next((parts for pattern, parts in PART_RULES if re.search(pattern, text, re.I)), ANY_TIME)
    order = ["morning", "lunch", "afternoon", "evening", "night"]
    return [p for p in order if p in parts]


def language(tvmaze_language=None):
    return tvmaze_language or "English"


def show_labels(*, genres, tvmaze=None, details=None, programme=None, episodes=None, runtime=None, rating=None):
    """The other labels of a show (design 4.2): `tvmaze` its stored TVmaze fields (network, country, language,
    type, genres, summary), `details` TMDB's, `programme` its entry in today's lists (programmes.json and the
    news, soap and hand lists), `episodes` how many regular episodes it has."""
    tvmaze, details, programme = tvmaze or {}, details or {}, programme or {}
    summaries = [programme.get("summary"), tvmaze.get("summary"), details.get("overview")]
    leads = " ".join(lead(s) for s in summaries if s)
    keywords = details.get("keywords") or []
    where = countries(tvmaze.get("country"), details.get("origin_country") or [], bool(programme))
    return {
        "countries": where,
        "first_shown_on": first_shown_on(tvmaze.get("network"), programme.get("channel"), details.get("networks") or [],
                                         where[0] if where else None),
        "format": format_of(episodes=episodes, runtime=runtime, keywords=keywords, leads=leads),
        "animated": animated(tvmaze_type=tvmaze.get("tvmaze_type"), tvmaze_genres=tvmaze.get("tvmaze_genres") or [],
                             tmdb_genres=details.get("genres") or [], keywords=keywords, leads=leads),
        "audience": audience(genres, ratings=details.get("ratings"), keywords=keywords, leads=leads, rating=rating),
        "dayparts": dayparts(tvmaze.get("name") or "", " ".join(s for s in summaries if s), bool(programme.get("soap")),
                             genres),
        "language": language(tvmaze.get("language")),
    }


def film_labels(*, genres, details=None, old_genres=(), summaries=(), rating=None):
    """A film's labels: countries from TMDB, animated from TMDB or today's genres, and its audience. (Films are
    English already: the crawl keeps only those; first shown on is the cinema.)"""
    details = details or {}
    leads = " ".join(lead(s) for s in summaries if s)
    return {
        "countries": countries(None, details.get("origin_country") or []),
        "animated": animated(tmdb_genres=details.get("genres") or [], keywords=details.get("keywords") or [],
                             leads=leads) or "animation" in old_genres,
        "audience": audience(genres, ratings=details.get("ratings"), keywords=details.get("keywords") or [],
                             leads=leads, rating=rating),
        "language": "English",
    }


# ---------- ratings (R5, design 4.3) ----------

GB_RATINGS = {"U": "U", "UC": "U", "PG": "PG", "12": "12", "12A": "12", "15": "15", "18": "18", "R18": "18"}
US_RATINGS = {"TV-Y": "U", "TV-Y7": "U", "TV-Y7-FV": "U", "TV-G": "U", "G": "U", "TV-PG": "PG", "PG": "PG",
              "TV-14": "12", "PG-13": "12", "R": "15", "TV-MA": "18", "NC-17": "18"}
TWELVE = {"Drama", "Crime", "Sci-Fi & Fantasy", "Action & Adventure", "Horror & Thriller"}   # guessed 12 (else PG)
# What makes a guessed 18: today's AFTER_WATERSHED without its bare "sex" and "sexual", which is enough to send a
# programme to the night but not to make it adult (Blind Date's innuendo, Jeremy Kyle's paternity tests)
EIGHTEEN = re.compile(r"erotic|explicit|nudity|graphic (sex|violence|scenes)|sex scenes|post-watershed", re.I)


def check_rating(r):
    """A hand rating as stored ("12a" -> "12"); raises ValueError for one that isn't British."""
    got = GB_RATINGS.get(str(r).strip().upper())
    if not got:
        raise ValueError(f"shows.json: rating {r!r} isn't one of {', '.join(RATINGS)}")
    return got


def guess_rating(genres, *, name="", summary="", nudity=None, film=False, keywords=(), leads="", ratings=None):
    """A rating worked out when TMDB has none (design 4.3): children's and pre-school U; family PG; today's
    watershed rules 18 (the AFTER_WATERSHED words in the summary, or the after-watershed list); a film's heavy
    nudity 18, light nudity or horror 15; News a mild default (U for a children's audience like Newsround, PG
    otherwise), so it flows through as a normal programme rather than going unrated; otherwise 12 for drama, crime,
    sci-fi, action and thrillers, PG for the rest (comedy, entertainment, lifestyle, factual, sport)."""
    g = set(genres) | {PARENT[x] for x in genres if x in PARENT}
    if "Children's" in g:
        return "U"
    if "Family" in g:
        return "PG"
    if name in AFTER_WATERSHED_PROGRAMMES or EIGHTEEN.search(plain(summary)):
        return "18"
    if film and nudity == "heavy":
        return "18"
    if (film and nudity == "light") or "Horror" in g:
        return "15"
    if "News" in g:   # a children's news show (Newsround) is U, other news PG; only News defaults this way for now
        return "U" if audience(genres, ratings=ratings, keywords=keywords, leads=leads) in ("children", "pre-school") \
            else "PG"
    return "12" if g & TWELVE else "PG"


def rating_of(genres, *, ratings=None, hand=None, name="", summary="", nudity=None, film=False, keywords=(), leads=""):
    """A show's or film's British rating and where it came from: (rating, source). In order: by hand; TMDB's
    British rating; TMDB's American one converted (only the British is kept: source tmdb:US); else worked out
    (guess). `ratings` are TMDB's by country ({"GB": "12", "US": "TV-PG"}); `keywords` and `leads` only help the
    guess work out a News show's audience."""
    if hand and hand.get("rating"):
        return check_rating(hand["rating"]), "hand"
    ratings = ratings or {}
    if GB_RATINGS.get(str(ratings.get("GB", "")).upper()):
        return GB_RATINGS[str(ratings["GB"]).upper()], "tmdb:GB"
    if US_RATINGS.get(str(ratings.get("US", "")).upper()):
        return US_RATINGS[str(ratings["US"]).upper()], "tmdb:US"
    return guess_rating(genres, name=name, summary=summary, nudity=nudity, film=film,
                        keywords=keywords, leads=leads, ratings=ratings), "guess"


SOFTER_HORROR_BEFORE = 2000   # horror from before this: an 18 then is a 15 now


def as_today(rating, genres, *, year=None, nudity=None):
    """A rating as it would be given today (the owner's call, task 22): horror has grown softer, so an 18 for horror
    made before 2000 is a 15 now (unless the crawl found heavy nudity in it); casual nudity outside horror has
    grown harder (it usually comes with a consent problem: Porky's), so a non-horror film with nudity is 18.
    (rating, why it changed or None). Not used on a hand rating."""
    horror = "Horror" in genres or ("Horror & Thriller" in genres and "Thriller" not in genres)
    if horror and rating == "18" and year and year < SOFTER_HORROR_BEFORE and nudity != "heavy":
        return "15", "horror is rated softer today"
    if not horror and nudity in ("light", "heavy") and rating != "18":
        return "18", "nudity outside horror is rated harder today"
    return rating, None


def season_ratings(hand):
    """A show's seasons rated differently by hand: shows.json {"seasons": {"3": {"rating": "15"}}} -> {3: "15"}.
    Otherwise a season is its show's rating (R5.1)."""
    out = {}
    for number, fix in ((hand or {}).get("seasons") or {}).items():
        if isinstance(fix, dict) and fix.get("rating"):
            out[int(number)] = check_rating(fix["rating"])
    return out


def nsfw_episodes(matches, items):
    """The episodes viewers reported as NSFW (R5.4): every matched episode of an upload with `nsfw` (set from
    overrides.json by reports) -> rated 18. {(title_key, season, number)}. An unmatched upload keeps its own flag."""
    return {(m["title"], m["season"], m["number"]) for item, m in matches.items()
            if m.get("number") is not None and (items.get(item) or {}).get("nsfw")}


# ---------- seasonal, completeness, renown (R11, R12; design 4.2, 4.5) ----------

# (Noel the name isn't Christmas: Noel Edmonds, Noel Fielding, Noel Coward…)
CHRISTMAS = re.compile(r"(?<!jarred )christmas|\bx-?mas\b|\bnoel\b(?!'s| (edmonds|fielding|coward|gallagher|harrison|clarke))"
                       r"|\bsanta\b|\bnativity\b|\byuletide\b", re.I)
HALLOWEEN = re.compile(r"hallowe'?en|treehouse of horror", re.I)
CHRISTMAS_KEYWORDS = {"christmas", "christmas party", "christmas eve", "santa claus", "christmas tree", "holiday"}
HALLOWEEN_KEYWORDS = {"halloween", "trick or treating"}


def episode_seasonal(episode):
    """When an episode belongs (R11): ["Christmas"] for "Christmas", "Xmas" or "Noel" in its title, or a special
    aired 20–26 December; ["Halloween"] for "Halloween" (or Treehouse of Horror) in its title, or a special aired on
    31 October. (By date, only a special: a regular episode that happened to air then isn't seasonal, as Antiques
    Roadshow on 31 October.) A seasonal regular episode stays a regular episode: Treehouse of Horror isn't a
    special."""
    title, aired, special = episode.get("title") or "", episode.get("aired") or "", episode.get("special")
    out = []
    if CHRISTMAS.search(title) or (special and "-12-20" <= aired[4:] <= "-12-26"):
        out.append("Christmas")
    if HALLOWEEN.search(title) or (special and aired[4:] == "-10-31"):
        out.append("Halloween")
    return out


def film_seasonal(keywords=(), title=""):
    """A whole film's season, from TMDB's keywords (or its title: "Santa Claus: The Movie")."""
    kw = {k.lower() for k in keywords}
    out = []
    if kw & CHRISTMAS_KEYWORDS - {"holiday"} or ("holiday" in kw and CHRISTMAS.search(title)) or CHRISTMAS.search(title):
        out.append("Christmas")
    if kw & HALLOWEEN_KEYWORDS or HALLOWEEN.search(title):
        out.append("Halloween")
    return out


def completeness(episodes, matched, listed=True):
    """How much of a show there is to play (R12, task 26): for the show and each season, the regular episodes
    available (a copy not known to be broken: see copies), over the regular episodes listed. `matched` is those
    {(season, number)}. A wanted show with nothing found is 0. None for a show not on TVmaze (`listed` False),
    which has no list to measure against."""
    if not listed:
        return None
    regular = [(e["season"], e["number"]) for e in episodes if e["season"] and not e.get("special")]
    if not regular:
        return None
    by_season = {}
    for s, n in regular:
        by_season.setdefault(s, []).append((s, n) in matched)
    have = sum(1 for k in regular if k in matched)
    return {"show": round(have / len(regular), 3),
            "seasons": {s: round(sum(v) / len(v), 3) for s, v in sorted(by_season.items())}}


def renown(details=None, programme=None):
    """How well known a title is from outside sources (R12), kept per source: TMDB's vote count, and Wikipedia's
    pageviews where Classic's list has them. ("Popularity" is kept for the site's own viewers' votes.) A
    consolidated `score` and `confidence` are added across all titles by `score_renown`."""
    return {"tmdb_votes": (details or {}).get("vote_count") if details else None,
            "wikipedia_views": (programme or {}).get("views") or None}   # (the hand lists' 0 means not known)


# How well known a title is, 0–100, from several sources on different scales. Each source is ranked among the
# titles that have it (a percentile, so the long tail and the different ranges don't matter), then weighted by how
# much it rests on: Wikipedia pageviews are a big sample, so full weight; TMDB votes count in proportion to how
# many, half-weight at VOTE_HALF. The score is the weighted mean of the sources a title has; confidence is how much
# weight they carried. A title with no source scores 0 at confidence 0.
VOTE_HALF = 30   # TMDB votes count for half their weight at this many


def _percentiles(values):
    """value -> its rank among `values` as 0–1 (the share of values at or below it). Ties share the higher rank."""
    ranked = sorted(values)
    n = len(ranked)
    return {v: bisect.bisect_right(ranked, v) / n for v in set(values)}


def score_renown(titles):
    """Give every title a consolidated renown `score` (0–100) and `confidence` (0–1), in place, from the raw
    sources already on it. Ranks each source across the titles that have it, weights Wikipedia views fully and TMDB
    votes by sample size (VOTE_HALF), and takes the weighted mean."""
    views = [t["renown"]["wikipedia_views"] for t in titles if (t.get("renown") or {}).get("wikipedia_views")]
    votes = [t["renown"]["tmdb_votes"] for t in titles if (t.get("renown") or {}).get("tmdb_votes")]
    view_pct = _percentiles(views) if views else {}
    vote_pct = _percentiles(votes) if votes else {}
    for t in titles:
        r = t.setdefault("renown", {"tmdb_votes": None, "wikipedia_views": None})
        contributions = []   # (percentile 0–1, weight 0–1)
        if r.get("wikipedia_views"):
            contributions.append((view_pct[r["wikipedia_views"]], 1.0))   # a large sample: full weight
        if r.get("tmdb_votes"):
            n = r["tmdb_votes"]
            contributions.append((vote_pct[n], n / (n + VOTE_HALF)))
        weight = sum(w for _, w in contributions)
        r["score"] = round(100 * sum(p * w for p, w in contributions) / weight) if weight else 0
        r["confidence"] = round(weight / len(contributions), 2) if contributions else 0.0


# ---------- hand corrections to labels (task 19) ----------

LABEL_CHECKS = {   # shows.json key -> how a hand value is checked and stored
    "first_shown_on": lambda v: _one_of(v, FIRST_SHOWN_ON, "first_shown_on"),
    "countries": lambda v: _countries(v),
    "format": lambda v: _one_of(v, FORMATS_OF, "format"),
    "animated": lambda v: _flag(v, "animated"),
    "audience": lambda v: _one_of(v, AUDIENCES, "audience"),
}


def _one_of(v, allowed, key):
    got = next((a for a in allowed if str(v).strip().lower() == a.lower()), None)
    if got is None:
        raise ValueError(f"shows.json: {key} {v!r} isn't one of {', '.join(allowed)}")
    return got


def _countries(v):
    codes = [v] if isinstance(v, str) else list(v or [])
    if not codes or not all(isinstance(c, str) and re.fullmatch(r"[A-Za-z]{2}", c) for c in codes):
        raise ValueError(f"shows.json: countries {v!r} should be two-letter codes, as [\"GB\"]")
    return [c.upper() for c in codes]


def _flag(v, key):
    if not isinstance(v, bool):
        raise ValueError(f"shows.json: {key} should be true or false, not {v!r}")
    return v


def apply_label_hand(labels, hand):
    """A title's labels with its shows.json corrections (R1.6, R10.3): each given label replaces the worked-out
    one, checked. Returns (labels, the keys set by hand), so the report can mark them. Raises ValueError for a
    wrong value."""
    labels, by_hand = dict(labels), []
    for key, check in LABEL_CHECKS.items():
        if key in (hand or {}):
            labels[key] = check(hand[key])
            by_hand.append(key)
    return labels, by_hand


EPISODE_KEY = re.compile(r"^(\d+)x(\d+)$")


def episode_specials(hand):
    """Episodes made special or regular by hand: shows.json {"special": {"0x2": true, "3x4": false}} ->
    {(0, 2): True, (3, 4): False}. A special by hand is one exactly as a TVmaze special is (design 4.4)."""
    out = {}
    for k, v in ((hand or {}).get("special") or {}).items():
        m = EPISODE_KEY.match(str(k).strip())
        if not m or not isinstance(v, bool):
            raise ValueError(f"shows.json: special {k!r}: {v!r} should be \"<season>x<episode>\": true or false")
        out[(int(m.group(1)), int(m.group(2)))] = v
    return out


def check_hand(hand):
    """Every problem with one shows.json entry, so the tag command can list them all at once: [] if it's fine."""
    problems = []
    if "wanted" in hand and not isinstance(hand["wanted"], bool):
        problems.append(f"shows.json: wanted should be true or false, not {hand['wanted']!r}")
    for check in (lambda: apply_hand([], [], hand), lambda: apply_label_hand({}, hand),
                  lambda: season_ratings(hand), lambda: episode_specials(hand),
                  lambda: check_rating(hand["rating"]) if hand.get("rating") else None):
        try:
            check()
        except ValueError as e:
            problems.append(str(e))
    return problems


# ---------- the tag command (task 20) ----------

def tag_show(t, d, p, hand, found, nsfw):
    """One show's labels, rating and measures, set on the row and its seasons and episodes (in place). `found` is
    its copies by episode (copies.copies)."""
    matched = available(found)
    summaries = [p.get("summary"), t.get("summary"), d.get("overview")]
    genres, subjects, source = show_genres(
        t["name"], tvmaze_genres=t.get("tvmaze_genres") or [], tvmaze_type=t.get("tvmaze_type"),
        runtime=t.get("runtime"), tmdb_genres=d.get("genres") or [], keywords=d.get("keywords") or [],
        summaries=summaries, news=bool(p.get("news")), soap=bool(p.get("soap")), kids=bool(p.get("kids")), hand=hand)
    rating, rating_source = rating_of(genres, ratings=d.get("ratings"), hand=hand, name=t["name"],
                                      summary=" ".join(s for s in summaries if s),
                                      keywords=d.get("keywords") or [],
                                      leads=" ".join(lead(s) for s in summaries if s))
    rerated = None
    if rating_source != "hand":
        rating, rerated = as_today(rating, genres, year=t.get("year"))
    t["rerated"] = rerated
    specials = episode_specials(hand)   # (first: what's a special changes what's regular, and so completeness)
    for e in t["episodes"]:
        e.setdefault("special_listed", bool(e.get("special")))   # TVmaze's, kept apart from a hand correction
        e["special"] = specials.get((e["season"], e["number"]), e["special_listed"])
    regular = sum(1 for e in t["episodes"] if e["season"] and not e.get("special"))
    labels = show_labels(genres=genres, tvmaze=t, details=d, programme=p, episodes=regular or None,
                         runtime=t.get("runtime"), rating=rating)
    labels, by_hand = apply_label_hand(labels, hand)
    measured = completeness(t["episodes"], matched, bool(t.get("tvmaze")))
    t.update(genres=genres, subjects=subjects, genres_source=source, rating=rating, rating_source=rating_source,
             **labels, completeness=measured["show"] if measured else None, renown=renown(d or None, p or None),
             hand=sorted({*by_hand, *(k for k in ("genres", "genres+", "genres-", "subjects", "rating")
                                      if k in (hand or {}))}))
    by_season = season_ratings(hand)
    for s in t["seasons"]:
        s.pop("rating", None)
        if s["number"] in by_season:
            s["rating"] = by_season[s["number"]]   # only where it differs from the show's, by hand
        s["completeness"] = (measured or {}).get("seasons", {}).get(s["number"])
    regular = [e for e in t["episodes"] if e["season"] and not e.get("special")]
    t.update(episodes_listed=len(regular) if t.get("tvmaze") else None,
             episodes_available=sum(1 for e in regular if (e["season"], e["number"]) in matched),
             copies=sum(len(cs) for cs in found.values()), only_broken=len(only_broken(found)))
    for e in t["episodes"]:
        e["seasonal"] = episode_seasonal(e)
        here = found.get((e["season"], e["number"]), [])
        e["copies"], e["available"] = len(here), (e["season"], e["number"]) in matched
        e.pop("rating", None)
        if (t["key"], e["season"], e["number"]) in nsfw:
            e["rating"], e["rating_source"] = "18", "reports"   # viewers' NSFW reports (R5.4)
        else:
            e.pop("rating_source", None)


def tag_film(t, d, uploads, hand):
    """One film's labels, rating and measures, set on the row (in place)."""
    old = sorted({g for i in uploads for g in i.get("genres", [])})
    nudity = next((i.get("nudity") for i in uploads if i.get("nudity")), None)
    wiki = next((c.get("summary") for i in uploads for c in i.get("chapters") or [] if c.get("summary")), None)
    genres, subjects, source = film_genres(tmdb_genres=d.get("genres") or [], keywords=d.get("keywords") or [],
                                           old_genres=old, summaries=[wiki, d.get("overview")], hand=hand)
    rating, rating_source = rating_of(genres, ratings=d.get("ratings"), hand=hand, name=t["name"],
                                      summary=wiki or "", nudity=nudity, film=True)
    rerated = None
    if rating_source != "hand":
        rating, rerated = as_today(rating, genres, year=t.get("year"), nudity=nudity)
    t["rerated"] = rerated
    labels, by_hand = apply_label_hand(film_labels(genres=genres, details=d, old_genres=old,
                                                   summaries=[wiki, d.get("overview")], rating=rating), hand)
    t.update(genres=genres, subjects=subjects, genres_source=source, rating=rating, rating_source=rating_source,
             **labels, seasonal=film_seasonal(d.get("keywords") or [], t["name"]), renown=renown(d or None),
             hand=sorted({*by_hand, *(k for k in ("genres", "genres+", "genres-", "rating") if k in (hand or {}))}))


def tag_segment(t, tape, shows, hand):
    """One off-air tape's rough genres and guessed rating, set on the row (in place)."""
    genres, source = segment_genres(t, tape, shows, hand)
    rating = check_rating(hand["rating"]) if (hand or {}).get("rating") else (
        "18" if tape.get("nsfw") else guess_rating(genres, summary=tape.get("description") or ""))
    labels, by_hand = apply_label_hand({"countries": ["GB"], "audience": audience(genres, rating=rating)}, hand)
    t.update(genres=genres, subjects=[], genres_source=source, rating=rating,
             rating_source="hand" if (hand or {}).get("rating") else "reports" if tape.get("nsfw") else "guess",
             **labels, hand=by_hand + (["genres"] if source == "hand" else []))


def run(out=None, keys=None):
    """Work out every title's labels, rating and measures from what `match` stored and TMDB's cached details, and
    save them. Anything not yet fetched from TMDB is fetched first; otherwise it asks nothing. Re-running is cheap,
    so it simply redoes everything. Then writes reports/tags.md (or `out`).

    `keys` narrows the run to just those title keys (the requestor's new/updated titles, R2b.6): their labels are
    worked out and saved, but the whole catalogue is not re-saved and the reports and catalogue page are not
    rebuilt. The mutable-data guards keep untouched titles' tags durable, so a narrow tag is safe; rebuilding
    everything is a future enrichment-cleanup service's job. Returns the titles it tagged."""
    hand = hand_corrections()
    problems = {k: v for k, v in ((k, check_hand(h)) for k, h in hand.items()) if v}
    if problems:
        for k, v in problems.items():
            print(f"catalogue/shows.json, {k!r}:", *(f"\n  {p}" for p in v), file=sys.stderr)
        sys.exit("Fix catalogue/shows.json, then tag again")
    titles = db.load_titles()
    skipped = tmdb_details(titles)
    items = {t.get("key", t["id"]): t for t in db.load_items()}
    matches = db.load_matches()
    progs = {name_key(p["name"]): p for p in load_programmes()}
    found, nsfw = copies(matches, items), nsfw_episodes(matches, items)

    def cached(t):
        try:
            return details(t) or {}
        except Unavailable:   # (not fetched, and TMDB can't be asked now: tagged without it, and again next time)
            return {}

    shows = [t for t in titles if t["kind"] == "show"]
    for t in shows:
        tag_show(t, cached(t), progs.get(name_key(t["name"]), {}), hand.get(name_key(t["name"])),
                 found.get(t["key"], {}), nsfw)
    by_name = {norm(t["name"]): t["genres"] for t in shows if t["genres"]}
    for t in titles:
        if t["kind"] == "film":
            tag_film(t, cached(t), [items[k] for k in t.get("uploads", []) if k in items],
                     film_hand(hand, t["name"], t["year"]))
        elif t["kind"] == "segment":
            tag_segment(t, items.get(t["key"].split(":", 1)[1], {}), by_name, hand.get(name_key(t["name"])))
        if t["kind"] in ("film", "segment"):   # one piece: there or not
            mine = [c for cs in found.get(t["key"], {}).values() for c in cs]
            t.update(copies=len(mine), available=any(usable(c) for c in mine))
    score_renown(titles)   # a consolidated score across every title, once they all have their raw sources
    # A narrow run saves only the new/updated titles the requestor touched (R2b.6); everything was still worked out
    # above so cross-title references (segment genres, the renown score) stay right, but untouched rows are left as
    # they are — their tags are durable through the mutable-data guards.
    want = set(keys) if keys is not None else None
    saved = [t for t in titles if want is None or t["key"] in want]
    for t in saved:
        seasons, episodes = t.pop("seasons"), t.pop("episodes")
        db.save_title(t, seasons, episodes)
        t["seasons"], t["episodes"] = seasons, episodes
    counts = Counter(t["kind"] for t in saved)
    print(f"Tagged {counts['show']} shows, {counts['film']} films and {counts['segment']} segments"
          + (f" ({skipped} without TMDB's details for now)" if skipped else ""), file=sys.stderr)
    if want is not None:   # a narrow run doesn't rebuild the whole-catalogue reports or catalogue page (R2b.6)
        return saved
    print(f"Report -> {write_report(titles, out)}", file=sys.stderr)
    missing = (out.parent / "missing.md") if out else None
    print(f"Report -> {write_missing(titles, missing)}", file=sys.stderr)
    # The catalogue page's data: every title, and each one's own page (task 28)
    site = (out.parent / "public") if out else None
    n = site_catalogue.write(titles, found, progs, site)
    print(f"Catalogue page: {n} titles -> {site or site_catalogue.OUT}", file=sys.stderr)
    return titles


# ---------- segments ----------

MUSIC_CHANNELS = re.compile(r"\bMTV\b|\bKerrang\b|\bVH-?1\b|\bThe Box\b|\bQ (TV|channel)\b|\bSmash Hits\b", re.I)
MOST_FROM_PROGRAMMES = 3


def named_programmes(text, shows):
    """The shows whose names are in `text` (an off-air tape's title, description or chapter titles). `shows` maps
    norm(name) -> genres; names of one short word are left out ("News", "Neighbours" would match too much)."""
    t = f" {norm(text or '')} "
    return [k for k in shows if (" " in k or len(k) >= 8) and f" {k} " in t]


def segment_genres(segment, tape, shows, hand=None):
    """An off-air tape's rough genres (task 15): (genres, source). By hand; a music channel's tape is Music Videos;
    else the genres of the programmes it names, the commonest first (at most three); else the words in its title,
    description and chapters. A tape cut into breaks or junctions has none."""
    if hand and any(k in hand for k in ("genres", "genres+", "genres-")):
        return apply_hand([], [], hand)[0], "hand"
    if segment.get("role") != "programme":
        return [], "none"
    text = " ".join([tape.get("title") or "", tape.get("description") or "",
                     *(c.get("title") or "" for c in tape.get("chapters") or [])])
    if MUSIC_CHANNELS.search(f"{segment.get('first_shown_on') or ''} {tape.get('title') or ''}"):
        return ["Music Videos"], "channel"
    counts = Counter(g for k in named_programmes(text, shows) for g in shows[k])
    if counts:
        return most_specific([g for g, _ in counts.most_common(MOST_FROM_PROGRAMMES)]), "programmes"
    genres = work_out(set(), lead(text) + " " + (tape.get("title") or ""))
    return genres, "words" if genres else "none"
