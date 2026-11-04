"""Placing uploads on a title: which episode of a show each upload is (the matching rules, in the order tried), and
the copies (with their checks) that say so. A step over explicit input: the title's episodes and the classified
entries of the uploads found for it; it asks nothing of the network and writes nothing.
"""
import re

from ...store.f2.copies import CONFIDENCE_VERSION
from ..copies import episode_order
from ..text import file_label, find_date, fold, norm

PLACE_VERSION = "1"   # the rules stamp stored with a copy's placement (foundations R13)


# ---------- which episode each upload is ----------


# Words that say nothing about which episode it is: the copy, numbering, and small words
WORD_NOISE = re.compile(r"\b(s\d+\s?e\d+|\d+x\d+|e\d+|season|series|episode|ep|part|pt|vhs|dvd|dvdrip|rip|uk|us|tv|full|"
                        r"hd|sd|\d{3,4}[pi]|mp4|avi|mkv|ia|the|and|of|a|an|in|on|to|with|byte|volume|vol|tape"
                        # dates aren't an episode's own name (TVmaze titles a soap's episodes "9th March 1981")
                        r"|\d+(st|nd|rd|th)|jan\w*|feb\w*|mar|march|apr\w*|may|jun\w*|jul\w*|aug\w*|sep\w*|oct\w*"
                        r"|nov\w*|dec\w*|mon\w*|tue\w*|wed\w*|thu\w*|fri\w*|sat\w*|sun\w*)\b")
PART = re.compile(r"\b(?:part|pt)\s*(\d+|i{1,3}|one|two|three)\b|\((\d)\)")
PART_WORDS = {"i": 1, "ii": 2, "iii": 3, "one": 1, "two": 2, "three": 3}
# A production code between dashes: "Gargoyles - 101 - Awakening" is series 1, episode 1 (not "Episode 101", which is
# the 101st: see absolute_number)
PRODUCTION_CODE = re.compile(r"\s[-–]\s([1-9])(\d{2})\s[-–]\s")


def words(text, names=()):
    """The words of a title that say which episode it is: its own name, without the show's name, numbers or noise."""
    t = f" {norm(fold(text or ''))} "
    for n in names:
        t = t.replace(n, " ")
    return {w for w in WORD_NOISE.sub(" ", t).split() if not w.isdigit() and w not in PART_WORDS and len(w) > 1}


def part_of(text):
    """A two-parter's part: "Part 2", "Pt II", "(2)"."""
    m = PART.search((text or "").lower())
    if not m:
        return None
    p = m.group(1) or m.group(2)
    return int(p) if p.isdigit() else PART_WORDS.get(p)


def absolute_number(t):
    """An episode counted through the whole run: "Episode 47", "E047", or a file named "047 - …"."""
    m = (re.search(r"\b(?:episode|ep|e)\.?\s*(\d{1,4})\b", upload_text(t), re.I)
         or re.match(r"(\d{1,4})\b", file_label(t.get("file") or "")))
    n = int(m.group(1)) if m else None
    return None if n and 1900 <= n <= 2099 else n   # a year ("1992 03 09.mp4"), not the 1992nd episode


def upload_text(t):
    label = t["chapters"][0].get("episode", "") if t.get("chapters") else ""
    return " ".join(x for x in (t.get("title"), file_label(t.get("file") or ""), label) if x)


def by_title(text, regular, names):
    """The episode whose own title is in the upload's: every word of it there (and the same part, for a two-parter).
    Unique, and with enough to go on: two words, or one long one in a short upload title."""
    have, part = words(text, names), part_of(text)
    best, score, tied = None, 0, False
    for e in regular:
        want = words(e["title"], names)
        if not want or not want <= have:
            continue
        if part and part_of(e["title"]) not in (None, part):
            continue
        s = len(want) + (0.5 if part and part_of(e["title"]) == part else 0)
        if s > score:
            best, score, tied = e, s, False
        elif s == score:
            tied = True
    if not best or tied:
        return None
    one = next(iter(words(best["title"], names)))
    if len(words(best["title"], names)) < 2 and not (len(one) >= 6 and len(have) <= 3):
        return None
    return best


ROMAN = {"i": 1, "ii": 2, "iii": 3, "iv": 4, "v": 5, "vi": 6, "vii": 7, "viii": 8, "ix": 9, "x": 10, "xi": 11, "xii": 12}


def series_after_name(text, names):
    """A series number straight after the show's name: "Red Dwarf IV: Camille", "Red Dwarf 4 - Camille"."""
    t = f" {norm(fold(text or ''))} "
    for n in names:
        if n in t:
            m = re.match(r"\s*(x{0,1}i{0,3}v?i{0,3}|\d{1,2})\b", t.split(n, 1)[1])
            word = m.group(1) if m else ""
            if word in ROMAN:
                return ROMAN[word]
            if word.isdigit() and 1 <= int(word) <= 30:
                return int(word)
    return None


def by_title_in_season(text, regular, names, season):
    """Within one series (named after the show: "Red Dwarf I"), even a short title will do: the one episode of that
    series whose every title word is in the upload's."""
    have = words(text, names)
    found = [e for e in regular if e["season"] == season and words(e["title"], names)
             and words(e["title"], names) <= have]
    return found[0] if len(found) == 1 else None


def agrees(text, e, names):
    """Whether an upload's own title (if it has one) could be episode `e`: no words of its own, or some in common."""
    have = words(text, names)
    return not have or bool(have & words(e["title"], names))


def match_uploads(items, episodes, names):
    """Which episode each upload is: [{"item", "season", "number", "how"}]. The first rule that gives one answer:
    numbers (S01E02, 1x02, Season 1 Episode 2), date (an air date), title (the episode's own title), order (an
    absolute number, "Episode 47", or a production code "101", counted through the regular episodes, as long as the
    upload's own title doesn't say otherwise), else none. A numbered upload whose title names another episode
    outright goes by the title: uploaders get numbers wrong more often than titles."""
    regular = [e for e in episodes if e["season"]]
    by_number = {(e["season"], e["number"]): e for e in regular}
    by_date = {}
    for e in episodes:
        if e["aired"]:
            by_date.setdefault(e["aired"], []).append(e)
    in_order = sorted(regular, key=lambda e: (e["season"], e["number"]))
    out = []
    for t in items:
        if t.get("special"):   # a making-of or Smeg Ups (see programmes.kept_as_special): not one of the run's episodes
            out.append({"item": t.get("key", t["id"]), "season": 0, "number": None, "how": "special"})
            continue
        text = upload_text(t)
        series, number, date, _ = episode_order(t)
        number = number if series else None   # (on its own, episode_order's number may be a part: see absolute_number)
        found, how = None, "none"
        titled = by_title(text, regular, names)
        if series and number and (series, number) in by_number:
            found, how = by_number[(series, number)], "numbers"
            if titled and titled is not found and not agrees(text, found, names):
                found, how = titled, "title"
        if not found:
            dated = by_date.get(t.get("date") or find_date(t.get("description", "")[:600]) or date or "", [])
            # "(Episode 2)" of a day the listing has fewer episodes of: a soap's second that day, not a copy
            nth = re.search(r"\bepisode (\d)\b", t["title"], re.I)
            n = int(nth.group(1)) if nth else None
            if len(dated) == 1 and not (n and n > 1):
                found, how = dated[0], "date"
            elif len(dated) > 1 and n and n <= len(dated):   # two that day: "(Episode 2)" is the second
                found, how = sorted(dated, key=lambda e: (e["season"], e["number"]))[n - 1], "date"
        if not found and titled:
            found, how = titled, "title"
        if not found:
            season = series_after_name(t["title"], names)
            in_season = by_title_in_season(text, regular, names, season) if season else None
            if in_season:
                found, how = in_season, "title"
        if not found:
            code = PRODUCTION_CODE.search(f" {file_label(t.get('file') or '')} ") or PRODUCTION_CODE.search(f" {t['title']} ")
            target = by_number.get((int(code.group(1)), int(code.group(2)))) if code else None
            # (not for an upload with an air date: dated episodes are counted by date, a soap's by thousands)
            n = absolute_number(t) if not series and not (t.get("date") or date) else None
            if not target and n and 1 <= n <= len(in_order):
                target = in_order[n - 1]
            if target and agrees(text, target, names):
                found, how = target, "order"
        out.append({"item": t.get("key", t["id"]), "season": found and found["season"],
                    "number": found and found["number"], "how": how})
    return out


# ---------- copies ----------

def episode_rows(title):
    """A Title's episodes as the rules above read them: {season, number, title, aired}."""
    return [{"season": e["season_number"], "number": e["episode_number"], "title": e.get("title"),
             "aired": e.get("aired")} for e in title.get("episodes") or []]


def placements(title, entries, names):
    """Where each entry goes on `title`: [(entry, season, number, how)]. A show's uploads are matched to its episodes
    by the rules above; every upload of a film is a copy of the film."""
    if title["kind"] != "show":
        return [(t, None, None, "film") for t in entries]
    found = match_uploads(entries, episode_rows(title), names)
    return [(t, m["season"], m["number"], m["how"]) for t, m in zip(entries, found)]


def placing_check(how):
    """The `placing` check: the rule that placed it. Placed by none of them is unknown."""
    return {"check": "placing", "result": "unknown" if how == "none" else "agrees", "detail": how}


def link_check_result(playable):
    """The `link` check: whether the file loaded when it was checked (unknown if it wasn't, or couldn't be told)."""
    return {"check": "link", "result": "unknown" if playable is None else "agrees" if playable else "disagrees",
            "detail": None}


def new_copy(title_key, entry, season, number, how, placed_at):
    """A Copy (no id yet) of the upload `entry` at that spot of the title."""
    return {"id": None, "title_key": title_key, "file_key": (entry["id"], entry["file"]),
            "season_number": season, "episode_number": number, "start_s": None, "end_s": None, "how": how,
            "placed_at": placed_at, "stamps": {"place": PLACE_VERSION, "confidence": CONFIDENCE_VERSION},
            "replaced_by": None}


def spot(copy):
    return (copy["file_key"], copy["season_number"], copy["episode_number"], copy.get("start_s"))


def plan_copies(title_key, placed, held, playable, placed_at):
    """What to do about each placement given the title's copies already held: skip one already there, replace a copy
    of the same file that now sits somewhere else (the better placement displaces the old), else add it.
    `placed` is placements()'s; `held` the title's Copys; `playable` {file_key: True/False/None} from the link checks.
    Returns (adds, replaces): [(copy, checks)] and [(old copy id, copy, checks)]."""
    here = {spot(c) for c in held}
    of_file = {}
    for c in held:
        of_file.setdefault(c["file_key"], []).append(c)
    adds, replaces, taken = [], [], set()
    for entry, season, number, how in placed:
        copy = new_copy(title_key, entry, season, number, how, placed_at)
        if spot(copy) in here or spot(copy) in taken:
            continue
        taken.add(spot(copy))
        checks = [placing_check(how), link_check_result(playable.get(copy["file_key"]))]
        old = next((c for c in of_file.get(copy["file_key"], []) if c["id"] not in {r[0] for r in replaces}), None)
        (replaces.append((old["id"], copy, checks)) if old else adds.append((copy, checks)))
    return adds, replaces
