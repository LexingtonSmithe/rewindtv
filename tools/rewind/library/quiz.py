"""The quiz's rules (teletext-games design 4): which trivia questions suit the era, the questions made from our own
catalogue, today's quizzes planned ahead, and the practice pool. Plain data in and out, no database, no network:
`services/trivia` and `services/quiz` read and write.

A question as shown (R7.3): {id, source, text, answers: [4], right: 0-3, hint?, explanation?, link?}. Every choice
made for a question (its wrong answers, where the right one goes) is seeded by its id, so the same catalogue makes the
same question on every run.
"""
import random
import re
from datetime import timedelta

from .site_catalogue import playable, slug
from .tags import PARENT
from .text import name_key, strip_html

# ---------- the era filter (R9.2) ----------

LATE_ERAS = ("era:2010s", "era:2020s")
LATE_YEAR = re.compile(r"(?<!\d)(20(?:0[6-9]|[1-9]\d))(?!\d)")   # 2006-2099


def suits_era(q):
    """Why a question from The Trivia API (its own shape) is turned away, or None if it's kept."""
    if q.get("type", "text_choice") != "text_choice" or len(q.get("incorrectAnswers") or []) != 3:
        return "type"
    if q.get("isNiche"):
        return "niche"
    if any(t in LATE_ERAS for t in q.get("tags") or []):
        return "era"
    words = [(q.get("question") or {}).get("text") or "", q.get("correctAnswer") or "", *q["incorrectAnswers"]]
    if any(LATE_YEAR.search(str(w)) for w in words):
        return "year"
    return None


# ---------- a question as shown (R7.3) ----------

def shown(qid, source, text, right_answer, wrong, hint=None, explanation=None, link=None):
    """The question as the page has it: the four answers shuffled by the id's seed, `right` the right one's place."""
    answers = [right_answer, *wrong]
    random.Random(f"answers:{qid}").shuffle(answers)
    q = {"id": qid, "source": source, "text": text, "answers": answers, "right": answers.index(right_answer)}
    for k, v in (("hint", hint), ("explanation", explanation), ("link", link)):
        if v:
            q[k] = v
    return q


def from_trivia(row):
    """A stored trivia question (store.quiz.trivia's shape) as shown."""
    return shown(f"tta:{row['trivia_id']}", "trivia", row["text"], row["right"], row["wrong"], row.get("hint"),
                 row.get("explanation"))


# ---------- questions from the catalogue (R5) ----------

UK_CHANNELS = ("BBC One", "BBC Two", "ITV", "Channel 4", "Channel 5", "CBBC")
BEGAN_FROM, BEGAN_TO = 1984, 2005
NEAREST = 12               # alike titles shuffled before three are taken (design 4.3)
SHORTEST_SUMMARY = 40
LONGEST_SUMMARY = 220   # a question to read at a glance
LONGEST_EPISODE_WORDS = 8
DULL_EPISODE = re.compile(r"^(episode|part|programme|show|edition|week|day|chapter)\s*[\d ]+$|^\d[\d\s./-]*$", re.I)
DATE_WORDS = re.compile(r"\b(19|20)\d\d\b|\b(january|february|march|april|may|june|july|august|september|october|"
                        r"november|december|monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b", re.I)
GAP = "…"


def askable(t, found):
    """A title the quiz may ask about: a show or a film, something of it to watch (so its page link shows it), and not
    rated 18 (R5.2)."""
    return (t.get("kind") in ("show", "film") and bool((t.get("name") or "").strip())
            and (t.get("rating") or "") != "18" and playable(found.get(t["key"], {})))


def _link(t):
    return f"title.html?t={slug(t['key'])}"


def _hint(t):
    year = t.get("year")
    decade = f"the {year // 10 * 10}s" if isinstance(year, int) else None
    genres = t.get("genres") or []
    if t.get("kind") == "film":
        what = "A film"
    elif genres:
        g = genres[0].split(":")[0].strip().lower()   # (its own name: "sitcom", not "comedy › sitcom")
        what = f"{'An' if g[:1] in 'aeiou' else 'A'} {g}"
    else:
        what = None
    if what and decade:
        return f"{what} from {decade}"
    return what or (f"From {decade}" if decade else None)


def _families(t):
    """A title's genres as their top-level genres ("Sitcom" is Comedy), for telling alike titles."""
    return {PARENT.get(g, g) for g in t.get("genres") or []}


def alike(t, pool, rng, n=3):
    """`n` names of titles like `t` for wrong answers (design 4.3): the same kind, never the same name; within ten
    years first, then sharing a genre, then the same first channel, then nearest in year. The nearest NEAREST are
    shuffled. None if there aren't `n`."""
    own = name_key(t["name"])
    year = t.get("year") if isinstance(t.get("year"), int) else None
    families = _families(t)

    def gap(o):
        return abs(o["year"] - year) if year and isinstance(o.get("year"), int) else 99

    def tier(o):   # (how alike: within ten years, then a genre shared)
        return gap(o) > 10, not (families & _families(o))

    seen, near = {own}, []
    for o in sorted((o for o in pool if o["kind"] == t["kind"]),
                    key=lambda o: (*tier(o), o.get("first_shown_on") != t.get("first_shown_on"), gap(o),
                                   name_key(o["name"]))):
        k = name_key(o["name"])
        if k not in seen:
            seen.add(k)
            near.append(o)
        if len(near) == NEAREST:
            break
    if len(near) < n:
        return None
    # Only as far down as the nth best: three of a shared genre aren't watered down by the rest
    near = [o["name"] for o in near if tier(o) <= tier(near[n - 1])]
    rng.shuffle(near)
    return near[:n]


def _years_near(year, rng):
    near = [y for d in range(1, 6) for y in (year - d, year + d)]
    rng.shuffle(near)
    return [str(y) for y in near[:3]]


ABBREVIATIONS = {"mr", "mrs", "ms", "dr", "st", "jr", "sr", "vs", "no", "prof", "rev", "lt", "sgt", "capt"}
# A sentence's end: . ! or ? then a space or an opening quote, then a capital (a quote may close the sentence first)
SENTENCE_END = re.compile(r"(?<=[.!?])[\"”’']?(?=\s+[\"“‘']?[A-Z0-9]|[\"“‘][A-Z])")


def first_sentence(text):
    """The summary's opening sentence (not ended by "Mr." and the like). Empty if there's no text."""
    text = re.sub(r"\s+", " ", strip_html(text or "")).strip()
    for m in SENTENCE_END.finditer(text):
        word = re.search(r"(\w+)\W*$", text[:m.start() - 1] if m.start() else "")
        if word and word.group(1).lower() in ABBREVIATIONS:
            continue
        return text[:m.end()].strip()
    return text


SMALL_WORDS = {"the", "and", "for", "with", "from"}


def _name_words(name):
    return {w for w in name_key(name).split() if len(w) >= 3 and w not in SMALL_WORDS}


def masked(sentence, name):
    """The sentence with the title's name taken out (R5.1 Summary): the whole name, then each of its words of three
    letters or more (a possessive too: "Hill's"), each a "…". None if anything of the name is still there."""
    words = _name_words(name)
    out = re.sub(rf"(?<!\w){re.escape(name)}(?!\w)", GAP, sentence, flags=re.I)

    def gap(m):
        k = name_key(m.group())
        return GAP if k in words or (k.endswith("s") and k[:-1] in words) else m.group()

    out = re.sub(r"[\w'’]+", gap, out)
    out = re.sub(rf"{GAP}(\s*{GAP})+", GAP, out)
    key, left = name_key(name), name_key(out)
    if not key or f" {key} " in f" {left} " or any(w in left.split() for w in words):
        return None
    return out


def _distinctive(title, show_name):
    title = (title or "").strip()
    words = name_key(title).split()
    if not words or DULL_EPISODE.match(title) or DATE_WORDS.search(title):
        return False
    if "," in title or len(words) > LONGEST_EPISODE_WORDS:
        return False   # (a list of guests or contestants, not a title: "Michael McIntyre, Jan Ravens")
    if name_key(show_name) and name_key(show_name) in name_key(title):
        return False   # (the show's own name in it gives the answer away)
    return len(words) >= 2 or len(words[0]) >= 5


def catalogue_questions(titles, found, summaries):
    """Every question the catalogue makes (R5): titles (`catalogue.titles`' shape), `found` ({key: {(season, number):
    [copies]}}), `summaries` ({key: the title's summary text, Wikipedia's else TVmaze's}). Returns (questions,
    refused: {kind: count})."""
    pool = [t for t in titles if askable(t, found)]
    out, refused = [], {}

    def no(kind):
        refused[kind] = refused.get(kind, 0) + 1

    episode_owners = {}
    for t in pool:
        if t["kind"] == "show":
            for e in t.get("episodes") or []:
                if e.get("title"):
                    episode_owners.setdefault(name_key(e["title"]), set()).add(t["key"])

    for t in pool:
        key, name, year, link = t["key"], t["name"], t.get("year"), _link(t)
        hint = _hint(t)
        # Which channel first showed it
        if t["kind"] == "show":
            qid = f"cat:channel:{key}"
            if t.get("first_shown_on") in UK_CHANNELS:
                rng = random.Random(qid)
                wrong = rng.sample([c for c in UK_CHANNELS if c != t["first_shown_on"]], 3)
                out.append(shown(qid, "catalogue", f"Which channel first showed {name}?", t["first_shown_on"],
                                 wrong, link=link))
            else:
                no("channel")
        # The year it began, or was released
        if t["kind"] == "show":
            qid = f"cat:began:{key}"
            if isinstance(year, int) and BEGAN_FROM <= year <= BEGAN_TO:
                out.append(shown(qid, "catalogue", f"In which year did {name} begin?", str(year),
                                 _years_near(year, random.Random(qid)), hint, link=link))
            else:
                no("began")
        else:
            qid = f"cat:film:{key}"
            if isinstance(year, int):
                out.append(shown(qid, "catalogue", f"In which year was the film {name} released?", str(year),
                                 _years_near(year, random.Random(qid)), hint, link=link))
            else:
                no("film")
        # An episode's title: one a show, its own and no other show's
        if t["kind"] == "show":
            eps = [e for e in t.get("episodes") or [] if _distinctive(e.get("title"), name)
                   and episode_owners.get(name_key(e["title"])) == {key}]
            if eps:
                rng = random.Random(f"cat:episode:{key}")
                e = rng.choice(sorted(eps, key=lambda x: (x.get("season") or 0, x.get("number") or 0)))
                qid = f"cat:episode:{key}:{e.get('season') or 0}x{e.get('number') or 0}"
                wrong = alike(t, pool, random.Random(qid))
                if wrong:
                    out.append(shown(qid, "catalogue", f"Which programme had an episode called '{e['title']}'?",
                                     name, wrong, hint, link=link))
                else:
                    no("episode")
            else:
                no("episode")
        # Which programme (or film) a summary describes
        qid = f"cat:summary:{key}"
        sentence = masked(first_sentence(summaries.get(key)), name) if summaries.get(key) else None
        wrong = (alike(t, pool, random.Random(qid))
                 if sentence and SHORTEST_SUMMARY <= len(sentence) <= LONGEST_SUMMARY else None)
        if wrong:
            what = "film" if t["kind"] == "film" else "programme"
            out.append(shown(qid, "catalogue", f"Which {what} is this? “{sentence}”", name, wrong, hint, link=link))
        else:
            no("summary")
    return out, refused


def first_pool(titles, found):
    """For "Which came first?" (R10.3): every askable title with a year."""
    return [{"name": t["name"], "kind": t["kind"], "year": t["year"], "first_shown_on": t.get("first_shown_on"),
             "link": _link(t)}
            for t in sorted(titles, key=lambda t: t["key"]) if askable(t, found) and isinstance(t.get("year"), int)]


# ---------- today's quizzes (R3, R6.2-R6.3) ----------

PER_DAY = {"catalogue": 6, "trivia": 4}
NOT_AGAIN_FOR = 60   # days
AHEAD = 28


def plan_days(questions, stored, today, days=AHEAD):
    """The days from tomorrow to `today + days` (dates), each ten questions: six from the catalogue and four trivia,
    made up from the other kind when one is short, none used in the NOT_AGAIN_FOR days before. `stored` ({ISO day:
    [question, ...]}) gives the days already planned: those up to today are kept (and count as used). Returns the
    rows to save from tomorrow: [{day, position, question}]."""
    used = {d: {q["id"] for q in qs} for d, qs in stored.items() if d <= today.isoformat()}
    by_source = {}
    for q in sorted(questions, key=lambda q: q["id"]):
        by_source.setdefault(q["source"], []).append(q)
    rows = []
    for i in range(1, days + 1):
        day = today + timedelta(days=i)
        since = (day - timedelta(days=NOT_AGAIN_FOR)).isoformat()
        recent = set().union(*(ids for d, ids in used.items() if since <= d < day.isoformat()))
        rng = random.Random(f"day:{day.isoformat()}")
        fresh = {s: [q for q in qs if q["id"] not in recent] for s, qs in by_source.items()}
        for qs in fresh.values():
            rng.shuffle(qs)
        picked = []
        for source, n in PER_DAY.items():
            picked += fresh.get(source, [])[:n]
        if len(picked) < sum(PER_DAY.values()):   # one kind short: made up from the rest of either
            spare = [q for s in PER_DAY for q in fresh.get(s, [])[PER_DAY[s]:]]
            picked += spare[:sum(PER_DAY.values()) - len(picked)]
        if not picked:
            continue
        rng.shuffle(picked)
        used[day.isoformat()] = {q["id"] for q in picked}
        rows += [{"day": day.isoformat(), "position": p, "question": q} for p, q in enumerate(picked)]
    return rows


# ---------- the practice pool (R4, R7.2) ----------

POOL_FILE = 250


def pool(questions, seed):
    """Every question, shuffled by `seed`, in lists of POOL_FILE."""
    qs = sorted(questions, key=lambda q: q["id"])
    random.Random(f"pool:{seed}").shuffle(qs)
    return [qs[i:i + POOL_FILE] for i in range(0, len(qs), POOL_FILE)]
