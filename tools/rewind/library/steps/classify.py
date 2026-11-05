"""Sorting one archive item into the catalogue: an off-air tape with its listing, episodes of a popular
programme, a film, or a rejection with the reason."""
import re

from .. import lists
from ..adverts import ADVERT, classify_advert
from ..channels import ITV_RE, tape_channel
from ..corroboration import corroborate
from ..films import classify_film, film_people, is_film, trust_tier
from ..language import detect as detect_language
from ..listings import STAMP, estimate_chapters, parse_chapters, parse_run_order
from ..programme_match import (
    EPISODE_MARK,
    EXTRA,
    MODERN_RIP,
    NOT_ENGLISH,
    PROFILE_HINT,
    in_window,
    is_special,
    kept_as_special,
    match_programme,
    one_word,
    title_problem,
)
from ..sources.archive import item_metadata
from ..text import EP_NUMBER, as_list, clean_description, file_label, find_date, norm, programme_name, seconds, years_in

EXCLUDE = re.compile(r"fanmade|full vhs|ident clean|idents clean|logo|dub\b", re.I)
# "Central Television" etc. also match broadcasters elsewhere
NOT_UK = re.compile(r"Korea|KCTV|Australia|Wollongong|New Zealand|Canad|Edmonton|AVHSA|Philippin|Ireland's|RT[EÉ]\b|Comedy Central|O\.J\.|\b[A-Z][a-z]+, (VA|NY|CA|TX|PA|OH|MO|IL)\b", re.I)  # noqa: E501
US_CALLSIGN = re.compile(r"\b[KW][A-Z]{3}\b|\b(NBC|CBS|TNT|HBO|PBS|EDT|EST|CDT|CST|PDT|PST)\b")  # KMOV, WCBS, US time zones…
RETAIL = re.compile(r"\bUK (VHS|DVD)\b|Big-Vid|\bVHS 19\d\d\)|Revisited", re.I)  # shop-bought tapes, not broadcasts
# Tapes that open on a channel this player doesn't carry (cable, satellite, digital, the real Channel 5)
OTHER_FIRST = re.compile(r"^(UK Horizons|Channel 5|Five\b|Sky|Cartoon|Nick|Disney|Discovery|E4|Film ?4|More4|BBC ?(Three|Four|Choice|News|Knowledge|Prime|World|3|4)\b|CBeebies|UK ?Gold|\d+ British)", re.I)  # noqa: E501
# American public-access channels upload whole archives of local shows, some named like British programmes
# ("On the Waterfront", "Real Men"); their uploads start with the channel's own prefix. The same goes for
# The Open Mind, a US public-TV interview show ("openmind_ep778" turned up as Pandora's Box).
PUBLIC_ACCESS = re.compile(r"(cctv\d*vt|datv|pctv\d*|ctv\d+|vcam|orcam|mmctv|gnat|hctv|cat-?tv|openmind)[-_]", re.I)
VIDEO = re.compile(r"\.(mp4|m4v|mkv|avi|mpe?g|mov|wmv|webm|ts|flv|vob)$", re.I)
# Children's programming may go back to 1984; everything else starts in 1990.
CHILDREN = re.compile(r"CITV|Children's ITV|CBBC|Children's BBC|\bkids\b|children's", re.I)
OFF_AIR = re.compile(r"advert|continuity|recording|broadcast|vhs rip|teletext|british television|ad break|commercials|off.air|overnight|\| ", re.I)  # noqa: E501
BOILERPLATE = re.compile(r"enjoy[^\n]*|all rights[^\n]*|copyright[^\n]*|thanks to[^\n]*|let me know[^\n]*", re.I)
UK_HINT = re.compile(r"\bBBC|CBBC|Channel 4|\bC4\b|British|\bUK\b|England|Scotland|Wales|London|off.air|recording|broadcast|VHS",
                     re.I)
EPISODE_LEN = (10 * 60, 3 * 3600)
MAX_EPISODES = 60   # per archive item
PROFILE_SHORTEST = 5 * 60    # a profile's programmes can be short cartoons (I Am Weasel, about 7 minutes)...
PROFILE_MAX_EPISODES = 200   # ...and a whole series in one upload is welcome


def in_period(title, desc, earliest=1990):
    # Use the title's years if it has any, otherwise the description's.
    ys = years_in(title) or years_in(desc)
    return bool(ys) and all(min(earliest, 1985) <= y <= 2005 for y in ys) and any(earliest <= y <= 2005 for y in ys)


def content_problem(title, desc, stamped, run_order):
    """Why an item isn't a usable ITV off-air recording from 1990-2005, or None if it is."""
    if EXCLUDE.search(title):
        return "fan-made, ident or logo reel"
    if RETAIL.search(title):
        return "shop-bought tape"
    if NOT_UK.search(title + " " + desc):
        return "not British TV"
    if US_CALLSIGN.search(title + " " + desc):
        return "American channel"
    if OTHER_FIRST.search(title):
        return "starts on another channel"
    channel = tape_channel(title, desc)
    if not channel:
        return "no UK channel mention"
    if not in_period(title, desc, 1984 if channel == "CBBC" or CHILDREN.search(title) else 1990):
        return "not from 1990-2005 (1984 for children's)"
    if not stamped and not tape_channel(title):
        return "no timed listing and no channel in the title"  # the description's channel may be a passing mention
    described = len(BOILERPLATE.sub("", desc).strip()) >= 60
    # A title with an air date ("BBC1 - Continuity - 5th May 1997") is as good a sign of a recording as "off-air".
    if not (stamped or run_order or (described and (OFF_AIR.search(title) or find_date(title)))):
        return "no listing or description"
    return None


def classify(identifier, override, progs, profile_progs=()):
    """Catalogue entries for one archive item: an accepted tape with its listing, a film, one or more
    episodes of a popular programme, or a rejection with the reason. None if it couldn't be fetched.
    `profile_progs` are the profiles' hand-picked programmes (see profiles): an upload Classic turns away
    gets a second look as one of those, under their looser rules."""
    try:
        meta = item_metadata(identifier)
    except Exception:
        return None  # unreachable just now; try again next crawl
    md = meta.get("metadata", {})
    title = md.get("title") or identifier
    title = title[0] if isinstance(title, list) else title
    desc = clean_description(md.get("description", ""))
    kind = "film" if is_film(md) else "tape"

    def reject(reason):
        return {"id": identifier, "kind": kind, "title": title, "status": "rejected", "reason": reason}

    if override.get("exclude"):
        return [reject(f"excluded by override: {override['exclude']}")]
    if kind == "film":
        return [classify_film(identifier, md, meta.get("files", []), title, desc, reject)]
    # Uploads of adverts go in the advert catalogue every profile's breaks come from (see adverts); a programme
    # recorded with its adverts, or a tape of programmes, carries on as below.
    # (one that names a programme is a recording of it with its adverts: "Channel 4 Archive 1997 (Brookside) and ads")
    if ADVERT.search(title) and not override.get("include") and not match_programme(title, progs):
        ads = classify_advert(identifier, md, meta.get("files", []), title, desc)
        if isinstance(ads, list):
            return ads
    stamped = len(STAMP.findall(desc)) >= 3
    run_order = [] if stamped else parse_run_order(desc)
    forced = override.get("include")
    problem = None if forced else content_problem(title, desc, stamped, run_order)
    # Uploads of a single programme (not a tape with a listing) are catalogued as episodes.
    prog = None if stamped or run_order or forced else match_programme(title, progs)
    episodes = None
    if prog:
        episodes = classify_episode(identifier, md, meta.get("files", []), title, desc, prog)
        if isinstance(episodes, list):
            return episodes
    if problem:   # not for Classic: perhaps a profile's programme
        picked = None if stamped or run_order or forced else match_programme(title, profile_progs)
        if picked:
            mine = classify_episode(identifier, md, meta.get("files", []), title, desc, picked)
            if isinstance(mine, list):
                return mine
            if not prog:
                return [reject(mine)]   # the reason it isn't the hand-picked programme it's named after
        return [reject(episodes if prog else problem)]
    return [classify_tape(identifier, meta, title, desc, stamped, run_order, forced, reject)]


def classify_episode(identifier, md, files, title, desc, prog):
    """Entries for each episode-length video in an upload named after a popular programme,
    or the reason it doesn't qualify."""
    text = title + " " + desc
    # A profile's hand-picked programme (the crawl/match seed in profiles.py) can be from anywhere, in any copy
    # (a DVD rip will do), short cartoons included.
    picked = bool(prog.get("profile"))
    # (a favourite's shop-bought releases are welcome too: Red Dwarf's BBC Video tapes, Smeg Ups)
    if EXCLUDE.search(title) or (RETAIL.search(title) and not picked and prog.get("name") not in lists.favourites()):
        return "shop-bought, fan-made or a logo reel"
    if PUBLIC_ACCESS.match(identifier) or (not picked and (NOT_UK.search(text) or US_CALLSIGN.search(text))):
        return "not British TV"
    problem = title_problem(title, prog, desc)
    if problem:
        return problem
    languages = " ".join(as_list(md.get("language"))).lower()
    if languages and not re.search(r"\beng|english", languages):
        return "dubbed or not in English"
    if not picked and one_word(prog) and not years_in(title) and not (UK_HINT.search(text) or ITV_RE.search(text)):
        return "programme name too common to trust without a UK mention"
    # A re-uploaded YouTube video ("Doctors To Be SILENCED By New California Law…", a 2022 commentary channel,
    # turned up as BBC Two's Doctors to Be) needs a year from the programme's run or a UK mention to count.
    if picked:
        if identifier.startswith("youtube-") and not (in_window(text[:1500], prog) or PROFILE_HINT.search(title)
                                                       or EPISODE_MARK.search(title)):
            return "YouTube re-upload with nothing to show it's the programme"
    elif identifier.startswith("youtube-") and not (in_window(text[:1500], prog) or UK_HINT.search(text)
                                                    or ITV_RE.search(text)):
        return "YouTube re-upload with nothing to show it's the British programme"
    shortest = PROFILE_SHORTEST if picked else EPISODE_LEN[0]

    videos = [f for f in files if VIDEO.search(f["name"])]
    picks = []
    originals = [f for f in videos if f.get("source") == "original"]
    # An upload of two programmes in a folder each ("Street Sharks & Extreme Dinosaurs"): where some folders are
    # named after a hand-picked programme, the files in the other folders aren't it.
    def folder(f):
        return f" {norm(f['name'].rsplit('/', 1)[0])} " if "/" in f["name"] else None

    named = picked and any(prog["norm"] in (folder(f) or "") for f in originals)
    for orig in originals:
        pick = next((f for f in videos if f.get("source") == "derivative" and f.get("original") == orig["name"]
                     and f["name"].lower().endswith(".mp4")), None)
        if not pick and orig["name"].lower().endswith((".mp4", ".m4v")):
            pick = orig
        length = seconds((pick or {}).get("length") or orig.get("length") or 0)
        label = file_label(orig["name"])
        # In a series upload each file is checked too: uploaders mix in extras and things from other years.
        if ((EXTRA.search(label) and not kept_as_special(label, prog)) or (MODERN_RIP.search(label) and not picked)
                or NOT_ENGLISH.search(label) or (years_in(label) and not in_window(label, prog))):
            continue
        # ...and in an upload of several files, each should look like an episode of it, not a stray extra.
        if len(originals) > 1 and not (prog["norm"] in f" {norm(label)} " or EPISODE_MARK.search(label)
                                       or EP_NUMBER[1].search(label) or re.match(r"\d", label)):
            continue
        if named and folder(orig) and prog["norm"] not in folder(orig):
            continue
        if pick and shortest <= length <= EPISODE_LEN[1]:
            picks.append((pick, length))
    if not picks:
        return "no browser-playable episode-length video"
    picks.sort(key=lambda p: p[0]["name"])
    many = len(picks) > 1
    year = (years_in(title) or [None])[0]
    name = prog.get("show", prog["name"])   # a profile's programme goes by the name it's listed under
    entries = []
    for pick, length in picks[:PROFILE_MAX_EPISODES if picked else MAX_EPISODES]:
        label = (file_label(pick["name"]) if many
                 else programme_name(re.sub(re.escape(prog["name"]), "", title, flags=re.I)).strip(" -–:|,"))
        chapter = {"at": 0, "title": name}
        if label:
            chapter["episode"] = label
        if prog.get("summary"):
            chapter.update(summary=prog["summary"], link=prog.get("link"), source="Wikipedia")
        region = ITV_RE.search(text) if prog["channel"] == "ITV" else None
        entries.append({
            "id": identifier,
            "key": f"{identifier}/{pick['name']}" if many else identifier,
            "kind": "episode",
            "status": "ok",
            "title": f"{name}: {label}" if many and label else title,
            "programme": name,
            "channel": prog["channel"],
            **({"news": True} if prog.get("news") else {}),
            **({"soap": True} if prog.get("soap") else {}),
            # a making-of, or a favourite's Smeg Ups: kept, but only for channels that show specials
            **({"special": True} if is_special(title, prog) or is_special(file_label(pick["name"]), prog) else {}),
            "region": region.group(0) if region else None,
            "date": find_date(title) or find_date(desc[:600]),
            "year": year,
            "file": pick["name"],
            "duration": round(length, 2),
            "description": desc[:4000],
            "timing": "exact",
            "chapters": [chapter],
        })
    return entries


def classify_tape(identifier, meta, title, desc, stamped, run_order, forced, reject):
    files = [f for f in meta.get("files", []) if VIDEO.search(f["name"])]
    originals = [f for f in files if f.get("source") == "original"]
    if not originals:
        return reject("no video file")
    if len(originals) > 1:
        return reject("several video files")  # timestamps can't be matched to a file reliably
    orig = originals[0]
    # The archive's h.264 mp4 copy plays everywhere; an mp4 original is the fallback.
    pick = next((f for f in files if f.get("source") == "derivative" and f.get("original") == orig["name"]
                 and f["name"].lower().endswith(".mp4")), None)
    if not pick:
        if not orig["name"].lower().endswith((".mp4", ".m4v")):
            return reject("no browser-playable copy")
        pick = orig
    duration = seconds(pick.get("length") or orig.get("length") or 0)
    if duration < 3 * 60:
        return reject("under 3 minutes")

    if stamped:
        chapters, timing = parse_chapters(desc, duration), "exact"
    elif run_order:
        chapters, timing = estimate_chapters(run_order, duration, tape_channel(title, desc) or "ITV"), "estimated"
    else:
        chapters, timing = [], "none"
    if timing != "none" and not chapters:
        if not forced:
            return reject("listing couldn't be read")
        timing = "none"

    channel = tape_channel(title, desc) or "ITV"   # only an override's include can get here without one
    region = (ITV_RE.search(title) or ITV_RE.search(desc)) if channel == "ITV" else None
    return {
        "id": identifier,
        "kind": "tape",
        "status": "ok",
        "title": title,
        "channel": channel,
        "region": region.group(0) if region else None,
        "date": find_date(title) or find_date(desc[:600]),
        "year": (years_in(title) or years_in(desc) or [None])[0],
        "file": pick["name"],
        "duration": round(duration, 2),
        "description": desc[:4000],
        "timing": timing,
        "chapters": chapters,
    }


def apply_override(t, override):
    """Hand corrections from catalogue/corrections/uploads.json. Chapter fixes are keyed by chapter number
    (from 0); a value of null removes that field, e.g. a wrong summary.
    From viewers' reports (see reports): "nsfw": true keeps the upload off children's channels and before the
    watershed; "broken": {"file": "why"} drops those files of it."""
    for key in ("title", "channel", "channels", "nudity", "nsfw", "region", "date", "description", "timing"):
        if key in override:
            t[key] = override[key]
    broken = override.get("broken") or {}
    if t.get("file") in broken:
        t["status"], t["reason"] = "rejected", f"reported broken: {broken[t['file']]}"
    fixes = override.get("chapters")
    if isinstance(fixes, list):
        t["chapters"] = fixes
    elif isinstance(fixes, dict):
        for idx, fields in fixes.items():
            if int(idx) < len(t["chapters"]):
                c = t["chapters"][int(idx)]
                for k, v in fields.items():
                    if v is None:
                        c.pop(k, None)
                    else:
                        c[k] = v


# ---------- a requested title's uploads ----------

COPY_KINDS = ("episode", "film")   # what a requested title's copies are (a tape is a segment: its own way in)


def classify_requested_film(identifier, override, reference=None, name=""):
    """One upload as a copy of a requested *film*, whatever its collection (film-collection-coverage R2.1): turned
    away if its collection is refused, else held to the film checks (films.classify_film), then corroborated against
    what we know of the film (`reference`, films.film_reference, read once per title; None if nothing is known) and
    kept or turned away by the matrix (R3.5):

        trusted:    agrees or inconclusive -> kept; disagrees -> turned away
        untrusted:  agrees -> kept; inconclusive or disagrees -> turned away

    An accepted entry carries its `tier` and `corroboration` verdict. `name` is the requested film's name (its words
    are how the upload was found, not evidence it's the film). [] if it couldn't be fetched."""
    try:
        meta = item_metadata(identifier)
    except Exception:
        return []   # unreachable just now; the next run tries again
    md = meta.get("metadata", {})
    title = md.get("title") or identifier
    title = title[0] if isinstance(title, list) else title
    desc = clean_description(md.get("description", ""))

    def reject(reason):
        return {"id": identifier, "kind": "film", "title": title, "status": "rejected", "reason": reason}

    if override.get("exclude"):
        return [reject(f"excluded by override: {override['exclude']}")]
    tier = trust_tier(md)
    if tier == "refused":
        return [reject("film: refused collection")]
    entry = classify_film(identifier, md, meta.get("files", []), title, desc, reject, trusted=tier == "trusted")
    if entry.get("status") != "ok":
        return [entry]
    upload = {"title": title, "description": desc, "subjects": entry["subjects"], "year": entry["year"]}
    verdict, why = corroborate(upload, reference, name,
                               lambda: film_people(reference["tmdb"]) if reference and reference.get("tmdb") else None)
    if verdict == "disagrees" or (verdict == "inconclusive" and tier == "untrusted"):
        return [reject(f"corroboration: {verdict} ({tier}): {why}")]
    entry["tier"], entry["corroboration"] = tier, verdict
    return [entry]


def classify_found(identifier, prog, override=None, kind="show", reference=None, rejected=None):
    """Classify one archive upload for a requested title: the episode(s) or film it holds, or [] if it's not a
    usable copy of the title. A requested film's uploads go to the film checks by the title's `kind`
    (classify_requested_film, judged against the film's `reference`), never by their collection; a show's go through
    classify unchanged.

    For a show, the requested prog is passed as `progs` so classify's unconditional match
    (`match_programme(title, progs)`) catches a clean, in-period copy, and as `profile_progs` so a copy that trips the
    quality gate still gets the second look under the looser rules asked-for names get.

    `override` is the upload's hand correction from catalogue/corrections/uploads.json: given to classify (an
    `exclude` rejects it, an `include` forces it in), then laid over each entry (field and chapter fixes, and viewers'
    `nsfw` marks; a file marked broken is dropped). `rejected`, if given, is a dict the reason an upload was turned
    away is put in, by identifier (a requested film's are logged: film-collection-coverage R3.5)."""
    override = override or {}
    if kind == "film":
        entries = classify_requested_film(identifier, override, reference, prog["show"])
    else:
        entries = classify(identifier, override, [prog], [prog]) or []
    for e in entries:
        if e.get("status") == "ok":
            apply_override(e, override)   # can reject it: a file viewers reported broken
    found = [e for e in entries if e.get("status") == "ok" and e.get("file") and e.get("kind") in COPY_KINDS]
    if rejected is not None and not found:
        reasons = [e["reason"] for e in entries if e.get("status") == "rejected" and e.get("reason")]
        if reasons:
            rejected[identifier] = "; ".join(dict.fromkeys(reasons))
    if found:
        md = item_metadata(identifier).get("metadata", {})
        for e in found:
            e["language"], e["language_mismatch"] = detect_language(md.get("language"), e.get("title"), e.get("description"))
    return found


def stored(identifier, entries):
    """The store's ArchiveItem and MediaFiles for one upload's classified `entries` (from classify_found). The item
    is the upload as archive.org describes it; each file is one entry, titled only where its title differs from the
    upload's."""
    md = item_metadata(identifier).get("metadata", {})
    title = md.get("title") or identifier
    title = title[0] if isinstance(title, list) else title
    first = entries[0]
    item = {"identifier": identifier, "title": title, "description": first.get("description"),
            "date": first.get("date"), "year": first.get("year") if isinstance(first.get("year"), int) else None,
            "region": first.get("region"), "added_at": (md.get("addeddate") or "")[:10] or None, "status": "ok",
            "reason": None, "recorded_from": None}
    files = [{"identifier": identifier, "file_name": e["file"], "kind": e["kind"],
              "title": e["title"] if e["title"] != title else None,
              "year": e.get("year") if isinstance(e.get("year"), int) else None, "duration": e.get("duration"),
              "chapters": e.get("chapters") or [], "timing": e.get("timing"), "nudity": e.get("nudity"),
              "nsfw": bool(e.get("nsfw")), "language": e.get("language"),
              "language_mismatch": e.get("language_mismatch")} for e in entries]
    return item, files
