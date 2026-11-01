"""Sorting one archive item into the catalogue: an off-air tape with its listing, episodes of a popular
programme, a film, or a rejection with the reason."""
import re

from .archive import item_metadata
from .channels import ITV_RE, tape_channel
from .films import classify_film, is_film
from .listings import STAMP, estimate_chapters, parse_chapters, parse_run_order
from .programmes import EPISODE_MARK, EXTRA, MODERN_RIP, NOT_ENGLISH, in_window, match_programme, one_word, title_problem
from .text import EP_NUMBER, as_list, clean_description, file_label, find_date, norm, programme_name, seconds, years_in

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


def classify(identifier, override, progs):
    """Catalogue entries for one archive item: an accepted tape with its listing, a film, one or more
    episodes of a popular programme, or a rejection with the reason. None if it couldn't be fetched."""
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
    stamped = len(STAMP.findall(desc)) >= 3
    run_order = [] if stamped else parse_run_order(desc)
    forced = override.get("include")
    problem = None if forced else content_problem(title, desc, stamped, run_order)
    # Uploads of a single programme (not a tape with a listing) are catalogued as episodes.
    prog = None if stamped or run_order or forced else match_programme(title, progs)
    if prog:
        episodes = classify_episode(identifier, md, meta.get("files", []), title, desc, prog)
        if isinstance(episodes, list) or problem:
            return episodes if isinstance(episodes, list) else [reject(episodes)]
    if problem:
        return [reject(problem)]
    return [classify_tape(identifier, meta, title, desc, stamped, run_order, forced, reject)]


def classify_episode(identifier, md, files, title, desc, prog):
    """Entries for each episode-length video in an upload named after a popular programme,
    or the reason it doesn't qualify."""
    text = title + " " + desc
    if EXCLUDE.search(title) or RETAIL.search(title):
        return "shop-bought, fan-made or a logo reel"
    if NOT_UK.search(text) or US_CALLSIGN.search(text) or PUBLIC_ACCESS.match(identifier):
        return "not British TV"
    problem = title_problem(title, prog, desc)
    if problem:
        return problem
    languages = " ".join(as_list(md.get("language"))).lower()
    if languages and not re.search(r"\beng|english", languages):
        return "dubbed or not in English"
    if one_word(prog) and not years_in(title) and not (UK_HINT.search(text) or ITV_RE.search(text)):
        return "programme name too common to trust without a UK mention"
    # A re-uploaded YouTube video ("Doctors To Be SILENCED By New California Law…", a 2022 commentary channel,
    # turned up as BBC Two's Doctors to Be) needs a year from the programme's run or a UK mention to count.
    if identifier.startswith("youtube-") and not (in_window(text[:1500], prog) or UK_HINT.search(text) or ITV_RE.search(text)):
        return "YouTube re-upload with nothing to show it's the British programme"

    videos = [f for f in files if VIDEO.search(f["name"])]
    picks = []
    originals = [f for f in videos if f.get("source") == "original"]
    for orig in originals:
        pick = next((f for f in videos if f.get("source") == "derivative" and f.get("original") == orig["name"]
                     and f["name"].lower().endswith(".mp4")), None)
        if not pick and orig["name"].lower().endswith((".mp4", ".m4v")):
            pick = orig
        length = seconds((pick or {}).get("length") or orig.get("length") or 0)
        label = file_label(orig["name"])
        # In a series upload each file is checked too: uploaders mix in extras and things from other years.
        if (EXTRA.search(label) or MODERN_RIP.search(label) or NOT_ENGLISH.search(label)
                or (years_in(label) and not in_window(label, prog))):
            continue
        # ...and in an upload of several files, each should look like an episode of it, not a stray extra.
        if len(originals) > 1 and not (prog["norm"] in f" {norm(label)} " or EPISODE_MARK.search(label)
                                       or EP_NUMBER[1].search(label) or re.match(r"\d", label)):
            continue
        if pick and EPISODE_LEN[0] <= length <= EPISODE_LEN[1]:
            picks.append((pick, length))
    if not picks:
        return "no browser-playable episode-length video"
    picks.sort(key=lambda p: p[0]["name"])
    many = len(picks) > 1
    year = (years_in(title) or [None])[0]
    entries = []
    for pick, length in picks[:MAX_EPISODES]:
        label = (file_label(pick["name"]) if many
                 else programme_name(re.sub(re.escape(prog["name"]), "", title, flags=re.I)).strip(" -–:|,"))
        chapter = {"at": 0, "title": prog["name"]}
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
            "title": f"{prog['name']}: {label}" if many and label else title,
            "programme": prog["name"],
            "channel": prog["channel"],
            **({"news": True} if prog.get("news") else {}),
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
    """Hand corrections from catalogue/overrides.json. Chapter fixes are keyed by chapter number
    (from 0); a value of null removes that field, e.g. a wrong summary."""
    for key in ("title", "channel", "channels", "nudity", "region", "date", "description", "timing"):
        if key in override:
            t[key] = override[key]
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
