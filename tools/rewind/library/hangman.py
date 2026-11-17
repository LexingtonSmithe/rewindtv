"""No Signal's rules (teletext-games R12-R13, design 11.1): the puzzles made from the catalogue and its cast, each
day's five planned ahead, and the practice pool. Plain data in and out, no database, no network: `services/quiz`
reads and writes.

A puzzle as shown: {id, kind: show | film | actor, answer, clue?, link?}. The answer is the name as the catalogue has
it; the page folds accents when it's guessed (É is E).
"""
import random
import re
import statistics
from datetime import timedelta

from .quiz import NOT_AGAIN_FOR, askable
from .site_catalogue import slug
from .text import fold, name_key

# ---------- what makes a good answer (R13.1) ----------

SHORTEST, LONGEST, MOST_WORDS = 4, 30, 5   # letters, letters, words
SHOWN = "'&-:,.!?/"                        # shown from the start, with spaces and digits (and curly apostrophes)
ANSWER = re.compile(rf"^[A-Za-z0-9 {re.escape(SHOWN)}]+$")


def answer_ok(name):
    """Why a name won't do as an answer, or None: "letters" (something not A-Z once accents are off), "short",
    "long" or "words"."""
    name = re.sub("[’‘]", "'", (name or "").strip())
    plain = fold(name)
    if not plain or not ANSWER.match(plain) or len(plain) != len(name):
        return "letters"
    letters = sum(c.isalpha() for c in plain)
    if letters < SHORTEST:
        return "short"
    if letters > LONGEST:
        return "long"
    if len(plain.split()) > MOST_WORDS:
        return "words"
    return None


# ---------- the puzzles (R13) ----------

TOP_BILLED = 5     # an actor is billed this high in a title, at least
STAR_BILLED = 3    # or this high in one of the best-known quarter
CLUE_TITLES = 2


def _renown(t):
    return (t.get("renown") or {}).get("score") or 0


def _clue(t):
    genres = t.get("genres") or []
    genre = genres[0].split(":")[0].strip() if genres else None
    year = t.get("year") if isinstance(t.get("year"), int) else None
    parts = [t.get("first_shown_on") if t.get("kind") == "show" else None, genre, str(year) if year else None]
    return " · ".join(p for p in parts if p) or None


def _puzzle(pid, kind, answer, clue=None, link=None):
    p = {"id": pid, "kind": kind, "answer": answer.strip()}
    if clue:
        p["clue"] = clue
    if link:
        p["link"] = link
    return p


def puzzles(titles, found, cast):
    """Every puzzle the catalogue makes now: ([puzzle], {why refused: n}). `cast` is {title key: [person, …]} in
    billing order (store.cast.cast)."""
    refused = {}

    def refuse(why):
        refused[why] = refused.get(why, 0) + 1

    usable = sorted((t for t in titles if askable(t, found)), key=lambda t: (-_renown(t), t["key"]))
    out, seen = [], set()
    for t in usable:
        why = answer_ok(t["name"])
        if why:
            refuse(f"{t['kind']} {why}")
            continue
        if (t["kind"], name_key(t["name"])) in seen:   # (two of one name: the better known only)
            refuse(f"{t['kind']} same name")
            continue
        seen.add((t["kind"], name_key(t["name"])))
        out.append(_puzzle(f"hm:{t['kind']}:{t['key']}", t["kind"], t["name"], _clue(t), f"title.html?t={slug(t['key'])}"))

    # Actors (R13.2, tightened 17 Nov 2026 by the owner: too many were unknowns): billed in the top five of usable
    # titles, two of them in the better-known half; or a star (top three) of one in the best-known quarter
    scores = sorted(_renown(t) for t in usable)
    median = statistics.median(scores) if scores else 0
    top_quarter = scores[(len(scores) * 3) // 4] if scores else 0
    roles = {}
    for t in usable:
        for billing, person in enumerate(cast.get(t["key"], [])[:TOP_BILLED], 1):
            roles.setdefault(name_key(person), {"name": person, "in": []})["in"].append((t, billing))
    for key in sorted(roles):
        person = roles[key]
        titles_in = {t["key"]: (t, b) for t, b in person["in"]}.values()
        known = (sum(1 for t, _ in titles_in if _renown(t) >= median) >= 2
                 or any(b <= STAR_BILLED and _renown(t) >= top_quarter for t, b in titles_in))
        if not known:
            refuse("actor not well known")
            continue
        why = answer_ok(person["name"])
        if why:
            refuse(f"actor {why}")
            continue
        best = sorted(titles_in, key=lambda tb: (-_renown(tb[0]), tb[0]["key"]))[:CLUE_TITLES]
        out.append(_puzzle(f"hm:actor:{key.replace(' ', '-')}", "actor", person["name"],
                           "In " + " and ".join(t["name"] for t, _ in best)))
    return sorted(out, key=lambda p: p["id"]), refused


# ---------- each day's five (R12.6, R13.4) ----------

MIX = ("show", "film", "show", "film", "actor")
AHEAD = 28


def _mentions(text_key, answer):
    k = name_key(answer)
    return bool(k) and f" {k} " in f" {text_key} "


def plan_hangman(puzzles, stored, today, avoid=None, days=AHEAD):
    """The days from tomorrow to `today + days`, each five puzzles (MIX, made up from the other kinds when one is
    short), none used in the NOT_AGAIN_FOR days before, and none whose answer `avoid[day]` (that day's Quickfire, as
    text) names. `stored` ({ISO day: [puzzle]}) gives the days already planned; those up to today are kept. Returns
    the rows to save from tomorrow: [{day, position, puzzle}]."""
    avoid = avoid or {}
    used = {d: {p["id"] for p in ps} for d, ps in stored.items() if d <= today.isoformat()}
    by_kind = {}
    for p in sorted(puzzles, key=lambda p: p["id"]):
        by_kind.setdefault(p["kind"], []).append(p)
    rows = []
    for i in range(1, days + 1):
        day = today + timedelta(days=i)
        since = (day - timedelta(days=NOT_AGAIN_FOR)).isoformat()
        recent = set().union(*(ids for d, ids in used.items() if since <= d < day.isoformat()))
        quickfire = name_key(avoid.get(day.isoformat(), ""))
        rng = random.Random(f"hangman:{day.isoformat()}")
        fresh = {k: [p for p in ps if p["id"] not in recent and not _mentions(quickfire, p["answer"])]
                 for k, ps in by_kind.items()}
        for ps in fresh.values():
            rng.shuffle(ps)
        picked = []
        for kind in MIX:
            if fresh.get(kind):
                picked.append(fresh[kind].pop(0))
        spare = [p for k in sorted(fresh) for p in fresh[k]]
        rng.shuffle(spare)
        picked += spare[:len(MIX) - len(picked)]
        if not picked:
            continue
        rng.shuffle(picked)
        used[day.isoformat()] = {p["id"] for p in picked}
        rows += [{"day": day.isoformat(), "position": n, "puzzle": p} for n, p in enumerate(picked)]
    return rows


def quickfire_text(questions):
    """A day's Quickfire as one text (its questions and their right answers), for `plan_hangman`'s `avoid`."""
    return " ".join(f"{q.get('text', '')} {(q.get('answers') or [''])[q.get('right', 0)]}" for q in questions)


# ---------- the practice pool (R12.7) ----------

POOL_FILE = 500


def pool(puzzles, seed):
    """Every puzzle, shuffled by `seed`, in lists of POOL_FILE."""
    ps = sorted(puzzles, key=lambda p: p["id"])
    random.Random(f"hangman-pool:{seed}").shuffle(ps)
    return [ps[i:i + POOL_FILE] for i in range(0, len(ps), POOL_FILE)]
