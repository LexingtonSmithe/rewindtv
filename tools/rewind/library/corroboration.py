"""Corroboration: whether an upload offered as a copy of a requested film is that film, judged by what the upload says
of itself (its title, description and subject tags) against what TMDB says of the film (film-collection-coverage R3).

It judges by **names** and **TMDB's keywords**, never by ordinary words of prose: two plots share "killed" and
"pursue" whatever they are, but a film's people and places (Seymour, Audrey; Chicago, Key West) and its curated
keywords ("carnivorous plant", "florist") are what tell one film from another. Three verdicts:

- `agrees`: no year contradiction, and the upload names someone or somewhere the film does, or carries one of its
  keyword phrases, or two of its single-word keywords;
- `disagrees`: a positive contradiction only (R3.4) — the upload's year is out by more than the slack, or it is a
  description long enough to be prose, naming several people or places of its own and none of the film's (its
  overview's, its keywords', its cast's or crew's), nor any of its keywords, while the film names some of its own. A
  thin description never disagrees;
- `inconclusive`: anything else, and always when nothing is known of the film.

Uploaders describe a film by its cast and crew ("John Wayne, Maureen O'Hara"), TMDB's overview by its characters,
so before saying "disagrees" for want of a shared name the film's cast and crew are asked for (`people`, read only
then: a cached request for the few uploads that get that far). If they can't be had, the verdict is inconclusive.

What a verdict does depends on the upload's collection (the matrix in the spec; applied in steps.classify)."""
import re

from .text import fold, years_in

YEAR_SLACK = 5      # an upload's year this far from the film's release is still the film: uploaders misdate films by
                    # a few years (Creepshow 2 as 1983), while a same-name remake is usually decades apart
LATEST_YEAR = 2010  # a later year on an upload is when it was uploaded or released on disc, not the film's
RICH_WORDS = 25     # a description this long is prose enough to name its own people and places...
RICH_NAMES = 3      # ...and naming this many, none of them the film's, it's another film
REFERENCE_NAMES = 2  # the film's own overview must name at least this many for a mismatch to mean anything
KEYWORD_HITS = 2    # single-word keywords that agree on their own (one is too easily chance)

WORD = re.compile(r"[A-Za-z][A-Za-z'’]*")
# An upload that says it's a recording of a showing: its later year is the showing's, not a remake's.
BROADCAST = re.compile(r"\b(BBC|ITV|Channel ?[45]|C4|Sky|broadcast|off.air|recorded|recording|transmission|"
                       r"airing|aired|shown on)\b", re.I)
# Where a run of names can't continue: a sentence's end (not the stop after "Mr" or "Dr"), a line, a subject tag's
# edge, a dash between parts.
BREAK = re.compile(r"(?<!\bMr)(?<!\bMrs)(?<!\bMs)(?<!\bDr)(?<!\bSt)(?<!\bJr)[.!?;:|•()\[\]\n]+|\s[-–]\s|,")
# Words never a name, though capitalised: articles and the like at a sentence's start, titles of address, numerals,
# months and days, formats and the tags archive.org's uploads carry.
NOT_NAMES = frozenset("""
    a an the and or but of in on at to for with from by as is was are were be his her its their he she it they we you
    this that these those there here when while after before meanwhile then one two three four five six i ii iii iv v
    mr mrs ms dr st jr sr sir lord lady
    january february march april may june july august september october november december
    monday tuesday wednesday thursday friday saturday sunday
    vhs dvd tv uk usa us hd sd movie movies film films feature full version classic collection vol volume
    release date aspect ratio company production studio studios pictures productions distributed distribution
    featuring starring directed director producer produced written writer screenplay music cast crew runtime running
    color colour colorized black white mono stereo audio english language subtitles subtitled theater theatre cinema
    independent artists united american british english french german italian spanish russian japanese chinese
    indian australian canadian irish scottish welsh mexican hollywood
    google drive youtube internet archive facebook twitter instagram tiktok dailymotion vimeo reddit
    """.split())
# Words that name a kind of film, not a film: never enough to agree, however they're found.
GENRE_WORDS = frozenset("""
    action adventure animation animated comedy comedies crime documentary drama family fantasy history horror music
    musical mystery romance romantic thriller war western sci fi science fiction cult classic noir
    """.split())
# TMDB keywords too general to tell films apart.
COMMON_KEYWORDS = frozenset("""
    death remake sequel success love friendship murder revenge based duringcreditsstinger aftercreditsstinger
    woman director independent film biography violence money police
    """.split())


def key(word):
    """A word as compared: accents and case folded, a possessive dropped ("Mushnik's" -> "mushnik")."""
    return re.sub(r"['’]s$|['’]", "", fold(word).lower())


def stem(word):
    """Near enough for a keyword: "plants" is "plant", "cops" is "cop"."""
    return word[:-1] if len(word) > 4 and word.endswith("s") and not word.endswith("ss") else word


def title_words(*names):
    return {key(w) for n in names if n for w in WORD.findall(n)}


def capital(word):
    """A capitalised word, not an all-capitals one (VHS, SHOP: shouting or an acronym, not a name)."""
    return word[0].isupper() and not word.isupper()


def is_name_word(k, skip):
    return len(k) > 1 and k not in NOT_NAMES and k not in GENRE_WORDS and k not in skip


def names(text, skip=frozenset()):
    """The people and places a text names: capitalised words other than a sentence's first (unless it starts a run
    of them: "Joey Gazelle", "Rick Moranis" as a subject tag). `skip`: the film's own title words."""
    out = set()
    for piece in BREAK.split(text or ""):
        words = WORD.findall(piece)
        for i, w in enumerate(words):
            if not capital(w):
                continue
            in_run = (i > 0 and capital(words[i - 1])) or (i + 1 < len(words) and capital(words[i + 1]))
            if i == 0 and not in_run:
                continue   # every sentence starts with a capital
            k = key(w)
            if is_name_word(k, skip):
                out.add(k)
    return out


def people_names(people, skip=frozenset()):
    """The surnames of the film's cast and crew ({"cast": [...], "crew": [...]}), as names() gives them: a surname
    is what an upload naming them is surest to carry ("Moranis", "O'Hara" -> "ohara")."""
    out = set()
    for person in [*(people or {}).get("cast", []), *(people or {}).get("crew", [])]:
        words = [key(w) for w in WORD.findall(person)]
        if words and is_name_word(words[-1], skip):
            out.add(words[-1])
    return out


def keyword_terms(keywords, skip=frozenset()):
    """TMDB's keywords as compared: (phrases of several words, single words), each folded, the general ones and the
    film's own title words left out."""
    phrases, singles = set(), set()
    for kw in keywords or []:
        words = [key(w) for w in WORD.findall(kw)]
        words = [w for w in words if w not in NOT_NAMES]
        if not words:
            continue
        joined = " ".join(words)
        if joined in COMMON_KEYWORDS or joined in GENRE_WORDS or all(w in skip for w in words):
            continue
        if len(words) > 1:
            phrases.add(joined)
        elif words[0] not in COMMON_KEYWORDS:
            singles.add(stem(words[0]))
    return phrases, singles


def upload_year(year, title, description, named=()):
    """The film's year as the upload gives it: the one year its title names, else its own year field, else the one
    year its description names. Several years in one place say nothing; a year after LATEST_YEAR is an upload's or a
    disc's date, not the film's; a year in the film's own name (`named`: "2001: A Space Odyssey") isn't a year."""
    names_years = {y for n in named if n for y in years_in(n)}

    def one(found):
        found = {y for y in found if y <= LATEST_YEAR and y not in names_years}
        return found.pop() if len(found) == 1 else None
    return one(years_in(title)) or one([year] if isinstance(year, int) else []) or one(years_in(description))


TITLE_YEAR_SLACK = 1   # a release date and a country's first showing can fall either side of New Year


def titled_year(title, film_name, reference, released):
    """Why the upload's title is evidence enough when its description is thin, or "": it names the film and the
    year the film came out ("Madagascar (2005)"). Owner decision (5 Nov 2026), with community uploads untrusted:
    such a title is how most honest copies there are labelled, and a concert or an episode under the film's name
    rarely carries its year too ("1969 Dark Star Symphony" isn't the 1974 Dark Star)."""
    if not released:
        return ""
    named = {y for n in (film_name, reference.get("title")) if n for y in years_in(n)}
    found = {y for y in years_in(title) if y not in named}
    def words(s):
        return " " + " ".join(key(w) for w in WORD.findall(s or "")) + " "
    names = [words(n) for n in (film_name, reference.get("title")) if words(n).strip()]
    if len(found) == 1 and abs(found.pop() - released) <= TITLE_YEAR_SLACK and any(n in words(title) for n in names):
        return "its title names the film and its year"
    return ""


def corroborate(upload, reference, film_name="", people=None):
    """(verdict, why) for an upload — {"title", "description", "subjects", "year"} — offered as a copy of the film
    `reference` describes (films.film_reference: overview, keywords, genres, year, title), or None when nothing is
    known of it. `film_name` is the requested film's name (its words aren't evidence: they're how it was found).
    `people`: called with no arguments, the film's cast and crew ({"cast", "crew"}) or None if they can't be had;
    asked only before a "disagrees" for want of a shared name."""
    if not reference:
        return "inconclusive", "nothing known of the film"
    title, description = upload.get("title") or "", upload.get("description") or ""
    subjects = upload.get("subjects") or []
    text = "\n".join([title, description, *subjects])
    year = upload_year(upload.get("year"), title, description, (film_name, reference.get("title")))
    released = reference.get("year")
    # (a later year on an off-air recording is when it was shown: "from BBC One on New Year's Eve 2004")
    if year and released and (year < released - YEAR_SLACK
                              or year > released + YEAR_SLACK and not BROADCAST.search(text)):
        return "disagrees", f"year {year}, the film is {released}"

    skip = title_words(film_name, reference.get("title"))
    theirs = names(text, skip)
    phrases, singles = keyword_terms(reference.get("keywords"), skip)
    overview_names = names(reference.get("overview"), skip)
    ours = overview_names | {w for p in phrases for w in p.split()} | singles
    words = {stem(key(w)) for w in WORD.findall(text)}
    folded = " " + " ".join(key(w) for w in WORD.findall(text)) + " "

    shared = sorted(theirs & ours)
    phrase_hits = sorted(p for p in phrases if f" {p} " in folded)
    single_hits = sorted(singles & words)
    if shared or phrase_hits or len(single_hits) >= KEYWORD_HITS:
        return "agrees", "; ".join(x for x in (
            shared and f"names {', '.join(shared)}", phrase_hits and f"keywords {', '.join(phrase_hits)}",
            single_hits and f"keywords {', '.join(single_hits)}") if x)
    rich = len(WORD.findall(description)) >= RICH_WORDS and len(theirs) >= RICH_NAMES
    titled = titled_year(title, film_name, reference, released)
    if not (rich and len(overview_names) >= REFERENCE_NAMES and not single_hits):
        return ("agrees", titled) if titled else ("inconclusive", "too little to judge by")
    cast = people() if people else None
    if cast is None:
        if titled:
            return "agrees", titled
        return "inconclusive", "names none of the film's, and its cast and crew can't be had"
    named = sorted(theirs & people_names(cast, skip))
    if named:
        return "agrees", f"names {', '.join(named)} (cast and crew)"
    return "disagrees", f"names {', '.join(sorted(theirs)[:6])}, none of the film's"
