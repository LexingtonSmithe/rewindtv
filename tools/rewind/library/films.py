"""Feature films on archive.org: where a copy is trusted from, names, cheap checks, and genres from Wikipedia."""
import re

from .corroboration import upload_year
from .sources.fetch import Unavailable
from .sources.tmdb import details as tmdb_details
from .sources.tmdb import tmdb_credits
from .sources.wikipedia import wikipedia
from .text import as_list, seconds

# Each channel shows films of its own kind; a film can suit more than one channel.
CHANNEL_GENRES = {
    "BBC One": {"drama", "romance"},
    "BBC Two": {"comedy", "family"},
    "ITV": {"action", "adventure", "war", "western"},
    "Channel 4": {"thriller", "horror", "crime", "mystery", "sci-fi"},
    "CBBC": {"animation", "family"},
}
GENRES = {
    "action": r"\baction\b|martial arts|kung fu|karate",
    "adventure": r"adventure|swashbuckl",
    "war": r"\bwar film\b|^war$",
    "western": r"\bwestern\b",
    "drama": r"\bdrama",
    "romance": r"romanc|romantic",
    "comedy": r"comed|parody|spoof",
    "family": r"\bfamily\b|children",
    "animation": r"animat|cartoon",
    "thriller": r"thriller|suspense|chiller",
    "horror": r"horror|zombie|vampire|slasher",
    "crime": r"\bcrime\b|gangster|heist|\bnoir\b",
    "mystery": r"mystery|detective",
    "sci-fi": r"sci-?fi|science fiction",
}
NOT_FOR_CHILDREN = {"drama", "crime", "horror", "thriller", "war", "romance"}
PORN = re.compile(r"porn|xxx|hardcore|\badult film", re.I)
EXPERIMENTAL = re.compile(r"experimental|avant.garde", re.I)
# Nudity is guessed from the archive's subject tags and description; films can be re-rated by override.
HEAVY_NUDITY = re.compile(r"erotic|softcore|sexploitation|sex comedy|\bsex\b|adults? only|nudist|\bnaked\b|\bnude\b", re.I)
LIGHT_NUDITY = re.compile(r"nudity|topless|exploitation|grindhouse|giallo|mondo\b", re.I)
FOREIGN = re.compile(r"argentin|mexic|turk|espaÃ±ol|espanol|comedia|clasico|\bcine\b|bollywood|hindi|tamil|telugu|soviet|russian|german (cinema|film)|italian sex", re.I)  # noqa: E501
ENGLISH_LEAD = re.compile(r"\b(American|British|English|Scottish|Welsh|Irish|Canadian|Australian|New Zealand|English-language)\b")


def film_reference(title):
    """What we know of a requested film, for judging an upload's description against it (film-collection-coverage
    R4): {"overview", "keywords", "genres", "year", "title", "tmdb"} from TMDB's details, or None when there's
    nothing to judge by (no TMDB id, nothing in the overview or keywords, or TMDB can't be asked now; R4.2: never a
    crash).

    The details are asked through sources.tmdb.details, exactly as tag asks for them, so they're cached under one key:
    tag's later read of the same details costs no request (R4.1)."""
    if not title.get("tmdb_id"):
        return None
    try:
        d = tmdb_details({"tmdb": title["tmdb_id"], "kind": "film"})
    except Unavailable:
        return None
    if not d or not (d.get("overview") or d.get("keywords")):
        return None
    released = (d.get("release_date") or "")[:4]
    year = int(released) if released.isdigit() else title.get("release_year") or title.get("year")
    return {"overview": d.get("overview") or "", "keywords": list(d.get("keywords") or []),
            "genres": list(d.get("genres") or []), "year": year, "title": d.get("title") or title.get("name"),
            "tmdb": title["tmdb_id"]}


def film_people(tmdb_id):
    """A film's cast and crew by name ({"cast", "crew"}), cached; None if TMDB hasn't them or can't be asked now.
    Asked for only when an upload's description names nobody the film's overview does (corroboration)."""
    try:
        people = tmdb_credits(tmdb_id)
    except Unavailable:
        return None
    return people if people and (people.get("cast") or people.get("crew")) else None


def collections(md):
    """An upload's archive.org collections, as a list (archive.org gives one as a bare string)."""
    coll = md.get("collection") or []
    return [coll] if isinstance(coll, str) else list(coll)


def is_film(md):
    """Whether an upload is in archive.org's feature films: how `classify` routes an upload it finds for a *show*
    (a requested film goes to the film checks by its kind instead: see trust_tier)."""
    return "feature_films" in collections(md)


# How far a requested film's copy is trusted by where it was uploaded (film-collection-coverage R2): a mapping rule,
# kept in code like NETWORK_NAMES. Trusted collections are curated film homes; refused ones are public-access and
# social-media buckets, never a film's copy; everything else is untrusted (VHS rips, community uploads, TV buckets).
#
# opensource_movies is archive.org's open "Community Video" bucket, where anyone's upload lands: untrusted (owner
# decision, 5 Nov 2026, after it let concert recordings and a drama episode in as films). Its honest copies mostly
# name the film and its year in the title, which corroboration counts as agreeing (corroboration.titled_year).
TRUSTED_COLLECTIONS = frozenset({
    "feature_films", "feature_films_unsorted", "moviesandfilms", "SciFi_Horror", "Comedy_Films",
    "film_scifi", "Film_Noir", "colorized-movies",
})
# A title in another script ("فيلم مدغشقر (Madagascar) 2005 مدبلج") is a dubbed or foreign release: any letter past
# Latin Extended (Greek, Cyrillic, Arabic, Hebrew, CJK…).
NON_LATIN = re.compile(r"[^\W\d_\u0000-ɏḀ-ỿ]")
REFUSED_COLLECTIONS = frozenset({"mnnny", "asdk12ak", "twitchstreams"})
REFUSED_PREFIXES = ("dailymotion-",)


def trust_tier(md):
    """"trusted" if any of the upload's collections is trusted, else "refused" if any is refused, else "untrusted"
    (R2.3: an umbrella collection beside a specific one is common)."""
    found = collections(md)
    if any(c in TRUSTED_COLLECTIONS for c in found):
        return "trusted"
    if any(c in REFUSED_COLLECTIONS or c.startswith(REFUSED_PREFIXES) for c in found):
        return "refused"
    return "untrusted"


DISC_RIP = re.compile(r"\b(BD|DVD|BR)[ -]?RIP\b|Blu-?Ray|WEB-?DL|x26[45]|snyder cut", re.I)  # modern releases, not TV prints
NOISE = re.compile(r"\b(HD|SD|(1080|720|480)p|full\W+(movie|version)|version|full$|remastered|colou?ri[sz]ed|[SK]?VCD(-\d+)?|DivX|Xvid|upscaled?|restored)\b", re.I)  # noqa: E501


def film_name(title):
    """'MADAME AND HER NIECE(1969)' -> 'Madame and Her Niece'; 'Rio Lobo (1970 John Wayne Western)' -> 'Rio Lobo'"""
    name = re.sub(r"\s*[\(\[][^\)\]]*(?:[\)\]]|$)", " ", title)   # anything in brackets, even unclosed
    name = NOISE.sub(" ", re.sub(r"\b(19|20)\d\d\b", " ", name))
    name = re.split(r"\s+[-â€“|]\s+", name)[0]
    name = re.sub(r"\s+", " ", name).strip(" -â€“:|.,")
    if name.isupper():
        name = re.sub(r"\b(And|Of|The|A|An|In|On|To|For)\b", lambda m: m.group(0).lower(), name.title())
        name = name[0].upper() + name[1:]
    return name


def classify_film(identifier, md, files, title, desc, reject, trusted=False):
    """Cheap checks only; the Wikipedia lookup that settles language and genre happens in film_details.

    The film's year is the one its title names, else archive.org's `year`/`date`, else the one its description names
    (corroboration.upload_year): `date` is often when it was uploaded ("Quadrophenia (1979)", dated 2026), so a year
    after 2010 is never taken for the film's. An upload with no year is turned away, unless it comes from a `trusted`
    collection (film-collection-coverage R5.3): there it goes on with no year, to be judged by its description. A
    modern disc rip is spotted in the title, the subject tags or the video files' names (R5.2): the marker is often
    only in the file name."""
    given = str(md.get("year") or md.get("date") or "")[:4]
    year = upload_year(int(given) if given.isdigit() else None, title, desc)
    if year is None and not trusted:
        return reject("film: no year")
    if year is not None and not 1960 <= year <= 2005:
        return reject("film: not from 1960-2005")
    subjects = [s.strip() for v in as_list(md.get("subject")) for s in v.split(";") if s.strip()]
    tags = title + " " + " ".join(subjects)
    if PORN.search(tags + " " + desc):
        return reject("film: pornographic")
    if EXPERIMENTAL.search(tags):
        return reject("film: experimental")
    if DISC_RIP.search(" ".join([tags, *(f["name"] for f in files)])):
        return reject("film: modern disc rip")
    if re.search(r"documentar", tags, re.I):
        return reject("film: documentary")
    rating = ("heavy" if HEAVY_NUDITY.search(tags + " " + desc)
              else "light" if LIGHT_NUDITY.search(tags + " " + desc) else None)
    languages = " ".join(as_list(md.get("language"))).lower()
    if NON_LATIN.search(title):
        return reject("film: not in English (title in another script)")
    if languages and not re.search(r"\beng|english", languages):
        return reject("film: not in English")
    if not languages and FOREIGN.search(" ".join(subjects)):
        return reject("film: not in English")
    mp4s = [f for f in files if f["name"].lower().endswith(".mp4") and seconds(f.get("length") or 0) > 0]
    if not mp4s:
        return reject("film: no browser-playable copy")
    # The longest mp4 is the whole film (multi-part uploads have no single long file);
    # among equals, the h.264 copy is better quality than the old 512kb one.
    pick = max(mp4s, key=lambda f: (round(seconds(f["length"]) / 60),
                                    f.get("format") == "h.264" or f["name"].endswith(".ia.mp4")))
    duration = seconds(pick["length"])
    if not 60 * 60 <= duration <= 4 * 3600:
        return reject("film: not feature length in one file")
    return {
        "id": identifier,
        "kind": "film",
        "status": "ok",
        "title": film_name(title),
        "year": year,
        "english": bool(languages),
        "nudity": rating,
        "subjects": subjects[:20],
        "file": pick["name"],
        "duration": round(duration, 2),
        "description": desc[:4000],
    }


def old_genres(subjects, lead):
    """A film's genres from the archive's subject tags and the lead of its Wikipedia article (or of the upload's own
    description): the words GENRES recognises. What tagging reads again from the stored metadata."""
    text = "\n".join(subjects + [lead])
    genres = sorted(g for g, pattern in GENRES.items() if re.search(pattern, text, re.I | re.M))
    if "horror" in genres or "thriller" in genres:
        genres = [g for g in genres if g not in ("family", "animation")]
    return genres


def archive_subjects(md):
    """The subject tags an archive upload's metadata lists (split at semicolons), as classify_film reads them."""
    return [s.strip() for v in as_list(md.get("subject")) for s in v.split(";") if s.strip()]


def film_details(t):
    """Summary and genres from Wikipedia ('â€¦ is a 1973 American martial arts film'), plus the archive's
    own subject tags. Films not in English, or with no genre at all, are rejected."""
    info = wikipedia(t["title"], t["year"]) or {}
    lead = info.get("summary", "").split(". ")[0]
    if not lead:
        # Uploaders often paste Wikipedia's own lead into the description.
        first = re.sub(r"\s+", " ", t["description"]).split(". ")[0]
        lead = first if re.search(r"\bis an? (\d{4} )?[\w\s-]*\bfilm\b", first) else ""
    tagged_english = t.pop("english", False) or any(s.lower() in ("english", "english language") for s in t["subjects"])
    dubbed = re.search(r"\bdub(bed)?\b", " ".join(t["subjects"]) + " " + t["description"][:600], re.I)
    # Wikipedia's "a 1980 Japanese epic film" beats an archive tag that may only mean English subtitles.
    english = (ENGLISH_LEAD.search(lead) or dubbed) if lead else tagged_english
    if not english:
        t.update(status="rejected", reason="film: language unknown or not English")
        return
    if re.search(r"documentar", lead, re.I):
        t.update(status="rejected", reason="film: documentary")
        return
    t["genres"] = old_genres(t["subjects"], lead)
    t["channels"] = [ch for ch, wanted in CHANNEL_GENRES.items() if wanted & set(t["genres"])]
    if t.get("nudity") or NOT_FOR_CHILDREN & set(t["genres"]):
        t["channels"] = [ch for ch in t["channels"] if ch != "CBBC"]   # "a family drama" isn't a children's film
    if not t["channels"]:
        t.update(status="rejected", reason="film: genre unknown")
        return
    label = f"{t['title']} ({t['year']})"
    t["timing"] = "exact"
    t["chapters"] = [{"at": 0, "title": label, **info}]
