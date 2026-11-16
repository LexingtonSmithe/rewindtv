"""Placing uploads on a title: which episode of a show each upload is (the matching rules, in the order tried), and
the copies (with their checks) that say so. A step over explicit input: the title's episodes and the classified
entries of the uploads found for it; it asks nothing of the network and writes nothing.
"""
import re
from collections import Counter

from ...store.copies import CONFIDENCE_VERSION, is_settled, outranks, rank_key, score_from_checks
from ..channels import tape_channel
from ..copies import episode_order
from ..text import file_label, find_date, fold, norm
from .classify import NOT_UK, US_CALLSIGN
from .screen import judge

PLACE_VERSION = "3"   # the rules stamp stored with a copy's placement (foundations R13); 2: every check, siblings;
                      # 3: "Episode N" counted within the series its archive item is titled as

# The runtime fit (title-matching R3.6): within RUNTIME_SLACK_MIN minutes of the programme's length, which is the
# slot TVmaze lists, less the time the adverts took out of a recording (AD_ALLOWANCE minutes per slot length).
RUNTIME_SLACK_MIN = 3
AD_ALLOWANCE = (8, 30)   # (minutes of adverts, per this many minutes of slot): scaled to the slot
RUN_YEAR_SLACK = 1       # years either side of a title's run an upload's date may fall (R3.2)
UNPLACED = ("none", "sibling")   # the `how` of an upload that sits on no episode
MIN_WORDS_TO_DISAGREE = 2        # plain words an upload needs, none in the episode's title, to disagree with it (R3.7)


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
        while n in t:   # (the name twice running, "Barney: Barney (1989) E05": one pass would leave the second)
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


# A single series the archive item's own title names: "Quantum Leap Season 5", "Brum - Series 1", "(Season 2)". Not
# a range ("Seasons 1-3", "Series 1 & 2"), "Complete Series", "TV series" or Season 0.
ITEM_SERIES = re.compile(r"\b(?:season|series)\s*(\d{1,2})\b(?!\s*(?:[-–&,+/]|and\b|to\b)\s*\d{1,2}\b)", re.I)


def item_series(t):
    """The series an upload's archive item is titled as, when the upload's own title names none: an item of several
    files ("Quantum Leap Season 5" holding "Episode 1.mp4" … "Episode 22.mp4") numbers its files within that series."""
    m = ITEM_SERIES.search(t.get("item_title") or "")
    n = int(m.group(1)) if m else 0
    return n if n >= 1 else None


def in_item_series(t, season, by_number, in_order):
    """The episode an upload numbered "Episode N" is, inside the series its item is titled as: the series' Nth, or the
    run's Nth when that falls inside the series (an item numbering its files through the whole run). None when
    neither does: the number doesn't fit the series the item says it is."""
    n = absolute_number(t)
    if not n:
        return None
    if (season, n) in by_number:
        return by_number[(season, n)]
    if 1 <= n <= len(in_order) and in_order[n - 1]["season"] == season:
        return in_order[n - 1]
    return None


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


def agrees(text, e, names, family=None):
    """Whether an upload's own title (if it has one) could be episode `e`: not a sibling's (its words carry a
    sibling's marker and not the chosen title's: R3.1, under every placing rule), and either no words of its own or
    some in common with the episode's. An episode whose title has no words of its own once the show's name and the
    short words are dropped ("Barney on TV") can't be contradicted, so it agrees."""
    if family and judge(text, family)[0] == "another":
        return False
    have, want = words(text, names), words(e["title"], names)
    return not have or not want or bool(have & want)


# ---------- the evidence an upload gives about a title's run ----------

def run_of(title):
    """What a title's run is, for the runtime and date fits: {runtime (minutes), first, last (years)}. A film's run
    is its release year."""
    if title["kind"] == "show":
        return {"runtime": title.get("runtime"), "first": title.get("first_year"), "last": title.get("last_year")}
    return {"runtime": title.get("runtime"), "first": title.get("release_year"), "last": title.get("release_year")}


def runtime_range(slot):
    """The shortest and longest a recording of a programme with this slot (minutes) can run (R3.6): the slot less its
    ad time less the slack, to the slot plus the slack."""
    ads = slot * AD_ALLOWANCE[0] / AD_ALLOWANCE[1]
    return slot - ads - RUNTIME_SLACK_MIN, slot + RUNTIME_SLACK_MIN


def runtime_result(t, slot):
    """The `runtime` check: whether the upload's length fits the slot (unknown when either is not known, or for a
    tape of several programmes)."""
    seconds = t.get("duration")
    if not slot or not seconds or t.get("kind") not in ("episode", "film"):
        return "unknown"
    low, high = runtime_range(slot)
    return "agrees" if low <= seconds / 60 <= high else "disagrees"


def upload_year(t):
    """The year an upload says it is from (its own, or its date's), if any."""
    if isinstance(t.get("year"), int):
        return t["year"]
    m = re.match(r"(\d{4})", t.get("date") or "")
    return int(m.group(1)) if m else None


def date_result(t, first, last):
    """The `date` check: whether the upload's year is inside the title's run, within the year slack."""
    year = upload_year(t)
    if year is None or first is None:
        return "unknown"
    return "agrees" if first - RUN_YEAR_SLACK <= year <= (last or first) + RUN_YEAR_SLACK else "disagrees"


def contradicts(t, run):
    """What about an upload (that names no title's marker) contradicts the title: "runtime", "date", or None (R3.2)."""
    if runtime_result(t, run["runtime"]) == "disagrees":
        return "runtime"
    if date_result(t, run["first"], run["last"]) == "disagrees":
        return "date"
    return None


def past_run(t, by_number, count):
    """Whether the number an upload carries is past the title's run: a series and episode the listing lacks, or an
    absolute number beyond the regular episodes (R3.3)."""
    series, number, date, _ = episode_order(t)
    if series and number:
        return (series, number) not in by_number
    n = absolute_number(t) if not series and not (t.get("date") or date) else None
    if n and item_series(t):
        return item_series(t) not in {s for s, _ in by_number}
    return bool(n) and n > count


def match_uploads(items, episodes, names, family=None, run=None):
    """Which episode each upload is: [{"item", "season", "number", "how"}]. The first rule that gives one answer:
    numbers (S01E02, 1x02, Season 1 Episode 2), date (an air date), title (the episode's own title), order (an
    absolute number, "Episode 47", or a production code "101", counted through the regular episodes, as long as the
    upload's own title doesn't say otherwise), else none. A numbered upload whose title names another episode
    outright goes by the title: uploaders get numbers wrong more often than titles.

    For a title with a `family` (resolve.family): an upload whose words carry a sibling's marker is the sibling's
    under every rule (`how: sibling`, R3.1). One that names no marker is placed only when nothing contradicts the
    title (`run`, from run_of: its runtime and date, R3.2); one left unplaced with a number past the run is
    `sibling` too, the number fitting a sibling's longer run (R3.3)."""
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
        verdict = judge(text, family)[0] if family else "it"
        if verdict == "another":
            out.append({"item": t.get("key", t["id"]), "season": None, "number": None, "how": "sibling"})
            continue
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
            within = item_series(t) if not series and not code else None
            if within and n:   # "Episode 9" of an item titled "Season 2": series 2's ninth, not the run's
                target = in_item_series(t, within, by_number, in_order)
            elif not target and n and 1 <= n <= len(in_order):
                target = in_order[n - 1]
            if target and agrees(text, target, names, family):
                found, how = target, "order"
        if verdict == "unspecified":
            if found and run and contradicts(t, run):
                found, how = None, "none"
            if not found and past_run(t, by_number, len(in_order)):
                how = "sibling"
        out.append({"item": t.get("key", t["id"]), "season": found and found["season"],
                    "number": found and found["number"], "how": how})
    return out


# ---------- copies ----------

def episode_rows(title):
    """A Title's episodes as the rules above read them: {season, number, title, aired}."""
    return [{"season": e["season_number"], "number": e["episode_number"], "title": e.get("title"),
             "aired": e.get("aired")} for e in title.get("episodes") or []]


def placements(title, entries, names, family=None):
    """Where each entry goes on `title`: [(entry, season, number, how)]. A show's uploads are matched to its episodes
    by the rules above; every upload of a film is a copy of the film, unless its words carry a sibling's marker
    (`sibling`) or, naming none, its runtime or date contradict the film (`none`). `family` is resolve.family."""
    run = run_of(title)
    if title["kind"] != "show":
        out = []
        for t in entries:
            verdict = judge(upload_text(t), family)[0] if family else "it"
            how = "sibling" if verdict == "another" else "none" if verdict == "unspecified" and contradicts(t, run) \
                else "film"
            out.append((t, None, None, how))
        return out
    found = match_uploads(entries, episode_rows(title), names, family, run)
    return [(t, m["season"], m["number"], m["how"]) for t, m in zip(entries, found)]


def fitting_siblings(entry, family):
    """The siblings whose run an upload's year falls in (all of them when it has no year): the ones a number past
    the chosen title's run may belong to."""
    year = upload_year(entry)
    return [s for s in family["siblings"]
            if year is None or (s.get("year") and s["year"] <= year <= (s.get("end") or s["year"]))]


def run_note(title, placed, family):
    """R3.4: when more than half of the uploads that name no marker were left as a sibling's, the pick was probably
    wrong. Returns {"text", "sibling"} (the sibling most of them fit, or None) for the confirm file, else None."""
    if not family:
        return None
    unspecified = [(t, how) for t, _, _, how in placed if judge(upload_text(t), family)[0] == "unspecified"]
    away = [t for t, how in unspecified if how == "sibling"]
    if not away or 2 * len(away) <= len(unspecified):
        return None
    fits = Counter(s["name"] for t in away for s in fitting_siblings(t, family))
    lead = next((s for s in family["siblings"] if s["name"] == fits.most_common(1)[0][0]), None) if fits else None
    looks = f"look like {lead['name']}" if lead else "fall outside its run"
    return {"text": f"most unspecified uploads ({len(away)} of {len(unspecified)}) {looks}, not {title['name']}"
                    + (f" ({title['year']})" if title.get("year") else ""), "sibling": lead}


# ---------- the checks of a placed copy (R3.7) ----------

def placing_check(how, detail=None):
    """The `placing` check: the rule that placed it. Placed by none of them, or left to a sibling, is unknown."""
    return {"check": "placing", "result": "unknown" if how in UNPLACED else "agrees", "detail": detail or how}


def link_check_result(playable):
    """The `link` check: whether the file loaded when it was checked (unknown if it wasn't, or couldn't be told)."""
    return {"check": "link", "result": "unknown" if playable is None else "agrees" if playable else "disagrees",
            "detail": None}


def check(kind, result, detail=None):
    return {"check": kind, "result": result, "detail": detail}


def marker_check(text, family):
    verdict, sibling = judge(text, family)
    if verdict == "it":
        return check("marker", "agrees", family["marker"])
    if verdict == "another":
        return check("marker", "disagrees", sibling["name"])
    return check("marker", "unknown")


def number_check(entry, title, family):
    """The `number` check: the number the upload carries is inside the title's run (disagrees when past it, naming
    the siblings it may fit)."""
    spots = {(e["season_number"], e["episode_number"]) for e in title.get("episodes") or [] if e["season_number"]}
    series, number, date, _ = episode_order(entry)
    if series and number:
        inside = (series, number) in spots
    else:
        n = absolute_number(entry) if not series and not (entry.get("date") or date) else None
        if not n:
            return check("number", "unknown")
        inside = n <= len(spots)
    if inside:
        return check("number", "agrees")
    fits = ", ".join(s["name"] for s in fitting_siblings(entry, family)) if family else ""
    return check("number", "disagrees", f"past the run; fits {fits}" if fits else "past the run")


def title_check(text, title, season, number, names):
    """The `episode_title` check: the upload's own words share words with the placed episode's title (agrees), or
    have some and none in common (disagrees)."""
    episode = next((e for e in title.get("episodes") or []
                    if (e["season_number"], e["episode_number"]) == (season, number)), None) if number else None
    # (a file name like "rd1" or "vid0042" is not the upload's words about the episode: only plain words count)
    have = {w for w in words(text, names) if w.isalpha()}
    want = words(episode["title"], names) if episode else set()
    if not have or not want:
        return check("episode_title", "unknown")
    if have & want:
        return check("episode_title", "agrees")
    # (one stray word, "new" or "video", is too little to say the upload names another episode)
    return check("episode_title", "disagrees" if len(have) >= MIN_WORDS_TO_DISAGREE else "unknown")


def broadcaster_check(entry):
    """The `broadcaster` check: a UK channel named in the title or description (agrees), or somewhere else (disagrees)."""
    text = f"{entry.get('title') or ''} {entry.get('description') or ''}"
    if NOT_UK.search(text) or US_CALLSIGN.search(text):
        return check("broadcaster", "disagrees")
    channel = tape_channel(entry.get("title") or "", entry.get("description") or "")
    return check("broadcaster", "agrees", channel) if channel else check("broadcaster", "unknown")


def language_check(entry):
    """The `language` check, from the language classification found (None until it is known)."""
    language = entry.get("language")
    return check("language", "unknown" if not language else "agrees" if language == "English" else "disagrees", language)


def checks_for(title, entry, season, number, how, family=None, playable=None, names=()):
    """Every check a placed copy records, in the order of R3.7: placing, marker (a title with a family), episode
    title and number (a show), runtime, date, language, broadcaster, link. A check that cannot apply to the kind is
    left out, not counted unknown."""
    text = upload_text(entry)
    run = run_of(title)
    show = title["kind"] == "show"
    checks = [placing_check(how)]
    if family:
        checks.append(marker_check(text, family))
    if show:
        checks.append(title_check(text, title, season, number, names))
        checks.append(number_check(entry, title, family))
    checks.append(check("runtime", runtime_result(entry, run["runtime"])))
    checks.append(check("date", date_result(entry, run["first"], run["last"])))
    checks.append(language_check(entry))
    checks.append(broadcaster_check(entry))
    checks.append(link_check_result(playable))
    return checks


def new_copy(title_key, entry, season, number, how, placed_at):
    """A Copy (no id yet) of the upload `entry` at that spot of the title."""
    return {"id": None, "title_key": title_key, "file_key": (entry["id"], entry["file"]),
            "season_number": season, "episode_number": number, "start_s": None, "end_s": None, "how": how,
            "placed_at": placed_at, "stamps": {"place": PLACE_VERSION, "confidence": CONFIDENCE_VERSION},
            "replaced_by": None}


def spot(copy):
    return (copy["file_key"], copy["season_number"], copy["episode_number"], copy.get("start_s"))


def usable(copy):
    """Whether a held copy may play: it isn't marked wrong for its title, and its file isn't known dead or marked
    broken (as the `usable_copies` view says). A wrong-marked copy drops out, so `request.held` re-opens the spot."""
    if copy.get("wrong_reason"):
        return False
    f = copy.get("file") or {}   # (a copy not yet stored has no file facts: usable until a link check says otherwise)
    return f.get("broken") is None and f.get("playable") is not False


FEATURE_LENGTH_S = 60 * 60   # an upload this long is feature length...
CLASH_MULTIPLE = 3           # ...and this many times a show's slot is no recording of one of its episodes
KIND_CLASH = "kind clash: feature-length upload, fits no episode"


def kind_clash(title, entry, how):
    """Whether an upload placed on a show is a feature film, not the show (film-collection-coverage R6.1): it fits no
    episode (`how` none), it's feature length, and it runs more than CLASH_MULTIPLE times the show's slot. A long
    special that places on its episode or special, or a show with no known slot, is never one (decision 6)."""
    if title["kind"] != "show" or how != "none":
        return False
    slot, seconds = run_of(title)["runtime"], entry.get("duration") or 0
    return bool(slot) and seconds >= FEATURE_LENGTH_S and seconds > CLASH_MULTIPLE * slot * 60


def without_kind_clashes(title, placed):
    """placements()'s answer split into (kept, clashes): the uploads that are a feature film attached to a show are
    turned away before any copy is planned (R6.2). It changes no placement and no check, only which unplaced uploads
    become copies."""
    kept, clashes = [], []
    for p in placed:
        (clashes if kind_clash(title, p[0], p[3]) else kept).append(p)
    return kept, clashes


def plan_copies(title, placed, held, playable, placed_at, family=None, scores=None, strengths=None, names=()):
    """What to do about each placement given the title's copies already held (R3.5), in this order: skip one already
    there; skip an episode that already has a settled usable copy (kept, no backups); replace a copy of the same file
    that now sits somewhere else (the better placement displaces the old); replace the lowest-ranked weak usable copy
    of the episode if the new copy outranks it, else skip; else add. A dead copy never blocks an add.
    `title` is the Title; `placed` is placements()'s; `held` the title's Copys; `playable` {file_key: True/False/None}
    from the link checks; `scores` {copy id: Score} of the held copies (a copy without one counts as settled);
    `strengths` {match method: strength}; `names` as for match_uploads.
    Returns (adds, replaces): [(copy, checks)] and [(old copy id, copy, checks)]."""
    scores, strengths = scores or {}, strengths or {}
    here = {spot(c) for c in held}
    of_file, of_episode = {}, {}
    for c in held:
        of_file.setdefault(c["file_key"], []).append(c)
        if c["episode_number"] is not None and usable(c):
            of_episode.setdefault((c["season_number"], c["episode_number"]), []).append(c)
    # A held copy whose own file is placed elsewhere this time is on its way out: it doesn't hold its old episode
    # against the copy that belongs there (whichever of the two is planned first).
    goes_to = {}
    for entry, season, number, how in placed:
        goes_to.setdefault(new_copy(title["key"], entry, season, number, how, placed_at)["file_key"], set()).add(
            (season, number))
    moving = {c["id"] for c in held if c["file_key"] in goes_to
              and (c["season_number"], c["episode_number"]) not in goes_to[c["file_key"]]}
    adds, replaces, taken, displaced = [], [], set(), set()
    for entry, season, number, how in placed:
        copy = new_copy(title["key"], entry, season, number, how, placed_at)
        if spot(copy) in here or spot(copy) in taken:
            continue
        mates = [c for c in of_episode.get((season, number), []) if c["id"] not in displaced | moving] \
            if number is not None else []
        if any(is_settled(scores.get(c["id"])) for c in mates):
            continue
        taken.add(spot(copy))
        checks = checks_for(title, entry, season, number, how, family, playable.get(copy["file_key"]), names)
        old = next((c for c in of_file.get(copy["file_key"], []) if c["id"] not in displaced), None)
        if old is None and mates:   # only weak copies hold the episode: replace the lowest only if this outranks it
            weakest = min(mates, key=lambda c: rank_key(scores[c["id"]]))
            new_score = score_from_checks(checks, strengths.get(how, 1.0))
            if playable.get(copy["file_key"]) is False or not outranks(new_score, scores[weakest["id"]]):
                taken.discard(spot(copy))
                continue
            old = weakest
        if old:
            displaced.add(old["id"])
            replaces.append((old["id"], copy, checks))
        else:
            adds.append((copy, checks))
    return adds, replaces
