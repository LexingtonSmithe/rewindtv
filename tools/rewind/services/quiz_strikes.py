"""The owner's struck quiz questions, set and lifted from the back office's Quiz page (teletext-games R8, design 7). No
command: the back office calls it per save, as it does `upload_excludes`. A struck question is left out of every day
not yet begun and of the practice pool at the next `quiz`; a day begun keeps it (R3.4).

- `questions()`: every question there is now (trivia and catalogue) and every No Signal puzzle (source `hangman`), each
  with whether it's struck and why.
- `strike(question_id, why)` and `lift(question_id)`: one transaction each.
"""
from ..library import quiz_pool
from ..store import quiz as store
from ..store.connect import transaction


def questions():
    """[{id, source, text, answer, struck: {why, struck_at} | None}], trivia first then the catalogue's, each in id
    order. A struck question no longer made (its title gone) is listed too, so its strike can be lifted."""
    everything = quiz_pool.gather()
    struck = store.strikes()
    rows = [{"id": q["id"], "source": q["source"], "text": q["text"], "answer": q["answers"][q["right"]],
             "struck": struck.get(q["id"])}
            for q in sorted(everything["trivia"], key=lambda q: q["id"])
            + sorted(everything["catalogue"], key=lambda q: q["id"])]
    rows += [{"id": p["id"], "source": "hangman",
              "text": f"No Signal: {p['kind']}" + (f" ({p['clue']})" if p.get("clue") else ""),
              "answer": p["answer"], "struck": struck.get(p["id"])} for p in everything["puzzles"]]
    known = {r["id"] for r in rows}
    rows += [{"id": i, "source": _source_of(i), "text": "(no longer made)",
              "answer": "", "struck": s} for i, s in sorted(struck.items()) if i not in known]
    return rows


def _source_of(question_id):
    return "trivia" if question_id.startswith("tta:") else "hangman" if question_id.startswith("hm:") else "catalogue"


def strike(question_id, why):
    """Strike a question. Raises ValueError for a blank id or reason."""
    with transaction() as conn:
        store.strike(conn, question_id, why)


def lift(question_id):
    """Lift a strike. Whether there was one."""
    with transaction() as conn:
        return store.lift(conn, question_id)
