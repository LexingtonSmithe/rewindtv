"""Owner of the quiz's tables (teletext-games design 2, migration 33):

- `trivia_questions`: the questions kept from The Trivia API by the `trivia` service, one per API id. A repeat
  changes nothing.
- `quiz_days`: each UK day's ten questions, planned ahead by `quiz`, each kept whole (the question as shown, JSON).
  A day that has begun never changes (R3.4): `replace_from` only replaces days from a given one on.
- `quiz_strikes`: the owner's struck questions (R8), by question id, set on the back office's Quiz page. No Signal's
  puzzles are struck the same way, by their `hm:` ids.
- `hangman_days`: each UK day's No Signal puzzles (design 10.2, migration 34), kept whole as `quiz_days` is, a begun
  day never changed.
"""
import json
from datetime import datetime, timezone

from .connect import connection


def _now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ---------- trivia_questions ----------

def save_trivia(conn, q, fetched_at=None):
    """One question from The Trivia API (its own shape: id, question.text, correctAnswer, incorrectAnswers, category,
    tags, difficulty, hint, explanation), on the caller's connection. True if it was new; a repeat changes nothing."""
    text = ((q.get("question") or {}).get("text") or "").strip()
    wrong = q.get("incorrectAnswers") or []
    if not q.get("id") or not text or not (q.get("correctAnswer") or "").strip() or len(wrong) != 3:
        raise ValueError(f"a trivia question needs an id, its text, a right answer and three wrong ones: {q.get('id')}")
    cur = conn.execute(
        "INSERT OR IGNORE INTO trivia_questions (trivia_id, question_text, right_answer, wrong_answers, category, "
        "tags, difficulty, hint, explanation, fetched_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (q["id"], text, q["correctAnswer"].strip(), json.dumps(wrong), q.get("category") or "",
         json.dumps(q.get("tags") or []), q.get("difficulty"), q.get("hint"), q.get("explanation"),
         fetched_at or _now()))
    return cur.rowcount == 1


def trivia(conn=None):
    """Every stored trivia question, as {trivia_id, text, right, wrong, category, tags, difficulty, hint,
    explanation}, in id order."""
    return [{"trivia_id": i, "text": t, "right": r, "wrong": json.loads(w), "category": c, "tags": json.loads(g),
             "difficulty": d, "hint": h, "explanation": e}
            for i, t, r, w, c, g, d, h, e in (conn or connection()).execute(
                "SELECT trivia_id, question_text, right_answer, wrong_answers, category, tags, difficulty, hint, "
                "explanation FROM trivia_questions ORDER BY trivia_id")]


def trivia_count(conn=None):
    return (conn or connection()).execute("SELECT COUNT(*) FROM trivia_questions").fetchone()[0]


# ---------- quiz_days ----------

# (the two day tables, the one shape: day, position, the item's id, the item whole as JSON)
_DAYS = {"quiz_days": ("question_id", "question"), "hangman_days": ("puzzle_id", "puzzle")}


def _days(table, from_day, conn):
    _id, item = _DAYS[table]
    out = {}
    for day, thing in (conn or connection()).execute(
            f"SELECT day, {item} FROM {table} WHERE day >= ? ORDER BY day, position", (from_day or "",)):
        out.setdefault(day, []).append(json.loads(thing))
    return out


def _replace_from(table, conn, first_day, rows):
    id_col, item = _DAYS[table]
    early = [r for r in rows if r["day"] < first_day]
    if early:
        raise ValueError(f"a day that has begun can't change: {early[0]['day']} is before {first_day}")
    conn.execute(f"DELETE FROM {table} WHERE day >= ?", (first_day,))
    conn.executemany(f"INSERT INTO {table} (day, position, {id_col}, {item}) VALUES (?, ?, ?, ?)",
                     [(r["day"], r["position"], r[item]["id"], json.dumps(r[item])) for r in rows])


def days(from_day=None, conn=None):
    """The planned days from `from_day` (an ISO date, inclusive) on, or all: {day: [question, …]} in position order,
    each question as stored (a dict)."""
    return _days("quiz_days", from_day, conn)


def replace_from(conn, first_day, rows):
    """Replace every day from `first_day` (an ISO date) on with `rows` ({day, position, question}, the question a
    dict with its `id`), on the caller's connection. A row for a day before `first_day` is refused: it has begun."""
    _replace_from("quiz_days", conn, first_day, rows)


# ---------- hangman_days (No Signal) ----------

def hangman_days(from_day=None, conn=None):
    """No Signal's planned days from `from_day` on: {day: [puzzle, …]} in position order."""
    return _days("hangman_days", from_day, conn)


def replace_hangman_from(conn, first_day, rows):
    """As `replace_from`, for No Signal: rows {day, position, puzzle}. A begun day is refused."""
    _replace_from("hangman_days", conn, first_day, rows)


# ---------- quiz_strikes ----------

def strikes(conn=None):
    """The struck questions: {question_id: {why, struck_at}}."""
    return {i: {"why": w, "struck_at": s} for i, w, s in (conn or connection()).execute(
        "SELECT question_id, why, struck_at FROM quiz_strikes")}


def strike(conn, question_id, why):
    """Strike a question (or change why), on the caller's connection. A blank id or reason is refused."""
    question_id, why = (question_id or "").strip(), (why or "").strip()
    if not question_id or not why:
        raise ValueError("a strike needs the question's id and why")
    conn.execute("INSERT INTO quiz_strikes (question_id, why, struck_at) VALUES (?, ?, ?) "
                 "ON CONFLICT (question_id) DO UPDATE SET why = excluded.why", (question_id, why, _now()))


def lift(conn, question_id):
    """Lift a strike. True if there was one."""
    return conn.execute("DELETE FROM quiz_strikes WHERE question_id = ?", (question_id,)).rowcount == 1
