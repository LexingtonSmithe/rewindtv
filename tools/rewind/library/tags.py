"""Genres, two levels deep (requirement R3, design 4.1): the one table every channel, exclude and request names
genres from, and how a title is matched against an entry.

A title stores the most specific entries that fit it: `["Antiques"]`, not `["Lifestyle", "Antiques"]`; `["Sport"]`
for Grandstand, which is several sports. Parents are worked out when read (`expand`), so moving a sub-genre in the
table never leaves stale tags behind. A sub-genre in TAKES_SUBJECT (Quiz, Panel Show) may also have subjects, what
it's about, named from the same table and stored apart from its genres: A Question of Sport is Quiz with the subject
Sport, and isn't a Sport show.

Channel settings write an entry as a genre ("Sport"), a sub-genre ("Boxing"), or a sub-genre and subject
("Quiz: Sport"). Adding a genre or sub-genre is one line in GENRES; nothing else names them.
"""
import re

from .text import fold, norm

# Each genre: (the words in a summary that suggest it, {sub-genre: its words}), in the order the site shows them.
# Words are regular expressions, matched ignoring case. A sub-genre's words only ever narrow a genre a title already
# has ("football" in a sitcom's summary adds nothing: see tag).
GENRES = {
    "Comedy": (r"\bcomed(y|ies|ic)\b|\bcomic\b|\bhumou?r", {
        "Sitcom": r"\bsit-?com|situation comedy",
        "Sketch": r"\bsketch(es)?\b",
        "Stand-up": r"stand-?up|comedians? (perform|on stage)",
        "Panel Show": r"panel (game|show)|team captains?",
        "Satire": r"\bsatir(e|ical|ises?|izes?)\b|\bspoof|\bparod(y|ies)",
    }),
    "Drama": (r"\bdrama\b", {
        "Period": r"period drama|costume drama|victorian|edwardian|regency|georgian|18th century|19th century",
        "Medical": r"\bhospital\b|\bdoctors?\b|\bnurses?\b|\bsurgeons?|\bmedical\b|\bparamedic",
        "Legal": r"\blawyers?\b|\bbarristers?\b|\bsolicitors?\b|\bcourtroom|\blegal\b|\bjudge",
        "Teen": r"\bteen(age(rs?)?|s)?\b|\bhigh school|sixth form|adolescen",
    }),
    "Romance": (r"\bromance\b|\bromantic\b|\blove stor(y|ies)\b", {}),   # (owner, 19 Nov 2026: the shop's Valentine's)
    "Soap": (r"\bsoap( opera)?s?\b", {}),
    "Crime": (r"\bcrimes?\b|\bcriminals?\b|\bmurders?\b", {
        "Detective": r"\bdetectives?\b|\bsleuth|private (eye|investigator)|\bwhodunn?it",
        "Police": r"\bpolice\b|\bcops?\b|\bconstable|\bsergeant|\bcid\b|\bbeat\b",
        "Spy": r"\bspy\b|\bspies\b|\bespionage|secret agent|\bmi[56]\b|\bkgb\b|\bcia\b",
    }),
    "Sci-Fi & Fantasy": (r"science[- ]fiction|\bsci-?fi\b|\bfantasy\b", {
        "Science Fiction": r"science[- ]fiction|\bsci-?fi\b|\bspace(ship|craft)?\b|\baliens?\b|\bfuture\b|\brobots?\b",
        "Fantasy": r"\bfantasy\b|\bwizards?\b|\bmagical\b|\bdragons?\b|\bsorcer",
        "Supernatural": r"supernatural|\bghosts?\b|\bvampires?\b|\bwitch(es|craft)?\b|\bdemons?\b|\bparanormal",
    }),
    "Action & Adventure": (r"\baction\b|\badventures?\b", {
        "Superhero": r"super-?hero|super-?powers?|\bcostumed (hero|vigilante)",
        "Martial Arts": r"martial arts?|kung[- ]fu|karate|\bninjas?\b|\bsamurai",
        "Western": r"\bwestern\b|\bcowboys?\b|wild west|\bgunslinger|\bsheriff",
        "War": r"\bwar\b|\bwartime|world war|\bsoldiers?\b|\bbattle(field)?s?\b|\barmy\b",
    }),
    "Horror & Thriller": (r"\bhorror\b|\bthriller\b", {
        "Horror": r"\bhorror\b|\bslasher|\bzombies?\b|\bmonsters?\b|\bgore\b",
        "Thriller": r"\bthriller\b|\bsuspense|\bconspiracy|\bpsychological\b",
    }),
    "Children's": (r"children'?s|\bkids?\b|pre-?school|\bcbbc\b|\bcitv\b|\btoddlers?\b", {}),
    "Family": (r"\bfamily (show|film|entertainment|viewing)|all the family", {}),
    "Game Show & Quiz": (r"game ?show|\bquiz", {
        "Quiz": r"\bquiz|\bquestions?\b|general knowledge",
        "Game Show": r"game ?show|contestants?|\bprizes?\b|\bjackpot",
        "Dating": r"\bdating\b|\bblind date|\bromance\b|\bsingles?\b",
    }),
    "Entertainment & Variety": (r"\bentertainment\b|\bvariety\b", {
        "Chat Show": r"chat ?show|talk ?show|\binterviews? (with )?celebrit|\bcelebrity guests?",
        "Talent Show": r"talent (show|contest|search)|\bauditions?\b|\bhopefuls\b",
        "Magic": r"\bmagic(ian)?s?\b|\billusion(ist)?s?\b|conjur",
        "Hidden Camera": r"hidden camera|candid camera|\bpranks?\b|\bwind-?ups?\b",
        "Pro Wrestling": r"\bwwf\b|\bwcw\b|\bwwe\b|\becw\b|professional wrestling|sports entertainment",
    }),
    "Music": (r"\bmusic(al)?\b|\bbands?\b|\bsongs?\b", {
        "Chart Show": r"\bcharts?\b|top (of the pops|40|forty|ten)|\bsingles chart",
        "Live Music": r"\blive (music|performances?|concert|sets?)\b|\bconcerts?\b|\bgigs?\b|\bfestival",
        "Classical": r"\bclassical\b|\borchestra|\bopera\b|\bsymphon|\bproms\b",
        "Music Videos": r"music videos?|\bpromos?\b|\bvideo (show|chart)",
    }),
    "Documentary & Factual": (r"\bdocumentar(y|ies)\b|\bfactual\b", {
        "Nature & Wildlife": r"\bnature\b|\bwildlife\b|\banimals?\b|\bnatural history",
        "History": r"\bhistor(y|ical|ian)\b|\bancient\b|\barchaeolog",
        "Science & Technology": r"\bscien(ce|tific|tists?)\b|\btechnolog|\bcomputers?\b|\binventions?\b",
        "Current Affairs": r"current affairs|\bpolitic(s|al|ians?)\b|\bnews\b|\btopical\b|\bthe week'?s\b",
        "Arts": r"\barts?\b|\bartists?\b|\bpainters?\b|\bliterature\b|\bbooks?\b|\bcinema\b|\bfilm review",
    }),
    "Lifestyle": (r"\blifestyle\b|\bmakeovers?\b", {
        "Cookery": r"\bcook(ery|ing|s)?\b|\bchefs?\b|\brecipes?\b|\bkitchen\b",
        "Gardening": r"\bgarden(s|ing|ers?)?\b|\bplants?\b",
        "Property": r"\bproperty\b|\bhouse[- ]hunt|\bhome[- ]buy|\bestate agents?\b|\bhouses?\b for sale",
        "Antiques": r"\bantiques?\b|\bcollectab|\bauctions?\b|\bheirloom",
        "DIY & Home": r"\bdiy\b|do-it-yourself|\bhome improvement|\binterior|\bdecorat",
        "Travel": r"\btravel(s|ling|ler)?\b|\bholidays?\b|\bjourney\b|\bdestinations?\b",
        "Fashion & Beauty": r"\bfashion\b|\bbeauty\b|\bstyl(e|ist)\b|\bmake-?up\b|\bclothes\b",
        "Motoring": r"\bmotoring\b|\bcars?\b|\bmotorists?\b|\bdriving\b",
    }),
    "Reality": (r"\breality\b|fly-on-the-wall|\bobservational\b", {
        "Docusoap": r"docu-?soap|fly-on-the-wall|\bfollows? (the )?(staff|lives|workers)",
        "Reality Competition": r"\bvoted? off\b|\beviction|\bhousemates?\b|\bcontestants? (live|compete)",
    }),
    "Sport": (r"\bsports?\b|\bsporting\b", {
        "Football": r"\bfootball\b|\bsoccer\b|premier league|\bfa cup\b|\bworld cup\b|\bmatch of the day",
        "Rugby": r"\brugby\b|\bsix nations\b|\bfive nations\b",
        "Cricket": r"\bcricket\b|\btest match\b|\bwickets?\b",
        "Tennis": r"\btennis\b|\bwimbledon\b",
        "Golf": r"\bgolf(ers?)?\b|\bthe open championship\b|\bryder cup\b",
        "Snooker": r"\bsnooker\b|\bpool\b|\bbilliards\b",
        "Darts": r"\bdarts\b",
        "Boxing": r"\bboxing\b|\bboxers?\b|\bheavyweight\b",
        "Wrestling": r"amateur wrestling|olympic wrestling|world of sport wrestling|big daddy|giant haystacks|"
                     r"mick mcmanus|british wrestling",
        "Athletics": r"\bathletics\b|\bmarathon\b|\bsprint(er|ing)?s?\b|\bolympics?\b",
        "Motor Racing": r"\bformula (one|1)\b|\bgrand prix\b|\bmotor ?racing\b|\brally(ing)?\b|\bmotorcycle racing",
        "Horse Racing": r"\bhorse racing\b|\bthe grand national\b|\bderby\b|\bracecourse",
        "Winter Sports": r"\bski(ing)?\b|\bwinter olympics\b|\bice skating\b|\bbobsleigh\b|\bcurling\b",
    }),
    "News": (r"\bnews\b|\bbulletins?\b|\bheadlines\b", {}),
}

TAKES_SUBJECT = {"Quiz", "Panel Show"}   # sub-genres that may have a subject (R3.4)

# A channel-filter keyword, not a real genre: "All" matches every title. It is for a channel's settings only
# (`exclude_genres: ["All"]` to take nothing by filter — an explicit includes-only channel; `genres: ["All"]` would
# take everything). It is valid wherever a genre is written (genres, exclude_genres) and is accepted by check_entry,
# but it is NOT in GENRES, so tag.py never writes it onto a title and it has no parent or summary words.
ALL_GENRE = "All"

# The fixed sets a channel, a hand correction or a profile picks from (shared by tag.py and profile_v2.py).
AUDIENCES = ("pre-school", "children", "teen", "family", "adult")
FORMATS_OF = ("series", "serial", "one-off", "short")
RATINGS = ("U", "PG", "12", "15", "18")   # British, BBFC-style; only these are stored
# What a show was first shown on, a closed list (design 4.2); tag.py's NETWORK_NAMES fold every network into one.
FIRST_SHOWN_ON = ("BBC One", "BBC Two", "ITV", "Channel 4", "Channel 5", "CBBC", "Sky One", "Nickelodeon",
                  "Cartoon Network", "Disney Channel", "Fox Kids", "US Networks", "Other")


def key(name):
    """How entry names are compared: "sci-fi & fantasy", "Sci-Fi & Fantasy" and "SCI FI & FANTASY" are one."""
    return norm(fold(name or ""))


def check_table(genres, takes_subject):
    """Raise ValueError if the table is wrong: a sub-genre under two genres, two entries with one name (folded), a
    TAKES_SUBJECT that isn't a sub-genre in the table, or a pattern that doesn't compile."""
    seen = {}
    for genre, (words, subs) in genres.items():
        for name, pattern, parent in [(genre, words, None)] + [(s, w, genre) for s, w in subs.items()]:
            k = key(name)
            if k in seen:
                other = seen[k]
                where = f"under {other} and {parent}" if other and parent else "twice"
                raise ValueError(f"genre table: {name!r} is {where}")
            seen[k] = parent
            try:
                re.compile(pattern)
            except re.error as e:
                raise ValueError(f"genre table: {name!r}'s words don't compile: {e}") from None
    for name in takes_subject:
        if seen.get(key(name)) is None:   # missing, or a genre rather than a sub-genre
            raise ValueError(f"genre table: TAKES_SUBJECT names {name!r}, which isn't a sub-genre in the table")


check_table(GENRES, TAKES_SUBJECT)

PARENT = {sub: genre for genre, (_, subs) in GENRES.items() for sub in subs}   # sub-genre -> genre
ENTRIES = [e for genre, (_, subs) in GENRES.items() for e in (genre, *subs)]  # in the site's order
_BY_KEY = {key(e): e for e in ENTRIES}
WORDS = {**{g: re.compile(w, re.I) for g, (w, _) in GENRES.items()},
         **{s: re.compile(w, re.I) for _, (_, subs) in GENRES.items() for s, w in subs.items()}}


def name_of(entry):
    """An entry as the table writes it ("sci fi & fantasy" -> "Sci-Fi & Fantasy"), or None if it isn't one."""
    return _BY_KEY.get(key(entry))


def expand(entries):
    """The entries with their parents: ["Antiques"] -> {"Lifestyle", "Antiques"}. Names not in the table are dropped
    (a sub-genre taken out of the table since)."""
    out = set()
    for e in entries or ():
        name = name_of(e)
        if name:
            out.add(name)
            if name in PARENT:
                out.add(PARENT[name])
    return out


def most_specific(entries):
    """Only the most specific of `entries`: a genre is dropped when one of its sub-genres is there too
    (["Lifestyle", "Antiques"] -> ["Antiques"]). In the table's order."""
    names = {name_of(e) for e in entries or ()} - {None}
    return [e for e in ENTRIES if e in names and not any(PARENT.get(s) == e for s in names)]


def check_entry(entry):
    """An entry as a channel, exclude or request writes it, checked and written as the table does: "Sport",
    "Boxing", "Quiz: Sport". Raises ValueError for a name not in the table, or "X: Y" whose X doesn't take a
    subject."""
    if key(entry) == key(ALL_GENRE):
        return ALL_GENRE   # the "match everything" filter keyword, valid in genres/exclude_genres
    if ":" in entry:
        sub, subject = (part.strip() for part in entry.split(":", 1))
        sub_name, subject_name = name_of(sub), name_of(subject)
        if not sub_name:
            raise ValueError(f"{entry!r}: {sub!r} isn't in the genre table")
        if sub_name not in TAKES_SUBJECT:
            raise ValueError(f"{entry!r}: {sub_name} doesn't take a subject (only {', '.join(sorted(TAKES_SUBJECT))})")
        if not subject_name:
            raise ValueError(f"{entry!r}: {subject!r} isn't in the genre table")
        return f"{sub_name}: {subject_name}"
    name = name_of(entry)
    if not name:
        raise ValueError(f"{entry!r} isn't in the genre table")
    return name


def matches(title, entry):
    """Whether a title (with "genres" and "subjects") is `entry` (R3.7, R3.8). "Sport" or "Boxing": in its genres,
    with parents; subjects aren't looked at, so excluding Sport keeps A Question of Sport. "Quiz: Sport": Quiz in
    its genres and Sport in its subjects, with parents (a football quiz is a sport quiz)."""
    entry = check_entry(entry)
    if entry == ALL_GENRE:
        return True   # the "All" filter keyword matches every title (channel settings only)
    genres = expand(title.get("genres"))
    if ":" in entry:
        sub, subject = entry.split(": ", 1)
        return sub in genres and subject in expand(title.get("subjects"))
    return entry in genres


def qualifies(title, chosen, excluded=()):
    """Whether a title goes on a channel by genre: it has any chosen entry and no excluded one (an empty choice
    takes everything). Includes by name are the caller's (R8.2)."""
    if any(matches(title, e) for e in excluded):
        return False
    return not chosen or any(matches(title, e) for e in chosen)


# ---------- how labels are shown ----------
# A rating worked out rather than given (source "guess") is shown with an asterisk, and this note goes with it: in
# the tag report now, and in the site's descriptions of shows later.
ESTIMATE_MARK = "*"
ESTIMATE_NOTE = "Any data with this symbol is not guaranteed to reflect actual value, viewer discretion is advised."


def shown_rating(title):
    """A title's rating as shown: "18*" when it was guessed, "12" when TMDB or the owner gave it."""
    rating = title.get("rating")
    if not rating:
        return ""
    return f"{rating}{ESTIMATE_MARK}" if title.get("rating_source") == "guess" else rating


# ---------- the parts of the day a programme suits ----------

ANY_TIME = frozenset({"morning", "lunch", "afternoon", "evening", "night"})
# When a programme suits, from its Wikipedia summary; the first rule that matches wins.
# Television made for after the 9pm watershed goes out only at night: what its summary says about it, or the owner's
# `after_watershed` value for those whose summaries don't.
AFTER_WATERSHED = r"\bsex(ual|ually)?\b|erotic|explicit|nudity|graphic (sex|violence|scenes)|post-watershed"
PART_RULES = [
    (r"\bbreakfast\b", {"morning"}),
    (r"children'?s|pre-?school|\bkids\b|\bCBBC\b|\bCITV\b|cartoon|animated", {"morning", "afternoon"}),
    (r"daytime|chat show|talk show|magazine|antiques?|auction|cookery|cooking|makeover|property|home improvement|gardening"
     r"|consumer", {"morning", "lunch", "afternoon"}),
    (r"late[- ]night|overnight|satir|adult (animated|animation|comedy)", {"night"}),
    (r"soap opera", {"evening"}),
    (r"game show|quiz", {"afternoon", "evening"}),
    (r"sitcom|comedy|drama|crime|detective|police|thriller|documentary|music|talent|reality|entertainment"
     r"|science fiction|adaptation|serial|mini-?series", {"evening", "night"}),
]
# ...and for off-air tapes, from the title
TAPE_PART_RULES = [
    (r"breakfast|morning|\bGMTV\b|TV-am|\bschools?\b", {"morning"}),
    (r"overnight|night|late|closedown", {"night"}),
    (r"\bCITV\b|\bCBBC\b|children", {"morning", "afternoon"}),
    (r"afternoon", {"afternoon"}),
    (r"evening", {"evening"}),
]
