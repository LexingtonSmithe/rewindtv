"""The `quiz` command (teletext-games R6-R7, design 5.2): write the games' site data, and nothing else.

It reads the trivia questions kept by `trivia`, makes the questions from the catalogue (`library.quiz`), leaves out
what the owner struck, plans today's quizzes from tomorrow to `days` ahead into `quiz_days` (a day that has begun is
never changed), and writes web/public/games/ (none of it committed) and reports/function_reports/quiz.txt. It doesn't
run `site`, `schedule` or a deploy.
"""
import json
from collections import Counter
from datetime import datetime, timedelta, timezone

from ..config import FUNCTION_REPORTS, ROOT
from ..library import quiz as rules
from ..library import quiz_pool, uk_time
from ..library.progress import say
from ..store import quiz as store
from ..store.connect import transaction
from ._run import writing

OUT = ROOT / "web" / "public" / "games"
REPORT = FUNCTION_REPORTS / "quiz.txt"
VERSION = 1


def _dump(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def run(out=None, days=rules.AHEAD, now=None):
    """Plan and write. `now` (an aware datetime) for tests. Returns {"questions": Counter by source, "days": n}."""
    now = now or datetime.now(timezone.utc)
    out = out or OUT
    with writing("quiz"):
        everything = quiz_pool.gather()
        made, refused, trivia = everything["catalogue"], everything["refused"], everything["trivia"]
        titles, found = everything["titles"], everything["found"]
        struck = store.strikes()
        keep = [q for q in trivia + made if q["id"] not in struck]
        today = uk_time.today(now)
        tomorrow = today + timedelta(days=1)
        stored = store.days((today - timedelta(days=rules.NOT_AGAIN_FOR)).isoformat())
        rows = rules.plan_days(keep, stored, today, days)
        with transaction() as conn:
            store.replace_from(conn, tomorrow.isoformat(), rows)
        planned = store.days((today - timedelta(days=1)).isoformat())

        out.mkdir(parents=True, exist_ok=True)
        _dump(out / "quiz_days.json", {"version": VERSION, "days": [
            {"day": d, "starts": uk_time.iso(uk_time.midnight(_date(d))),
             "ends": uk_time.iso(uk_time.midnight(_date(d) + timedelta(days=1))), "questions": qs}
            for d, qs in sorted(planned.items())]})
        chunks = rules.pool(keep, now.strftime("%Y%m%d%H%M%S"))
        for old in out.glob("quiz_pool_*.json"):
            old.unlink()
        for i, chunk in enumerate(chunks):
            _dump(out / f"quiz_pool_{i}.json", chunk)
        _dump(out / "quiz_pool.json", {"version": VERSION, "files": [f"quiz_pool_{i}.json" for i in range(len(chunks))],
                                       "questions": len(keep)})
        _dump(out / "first_pool.json", rules.first_pool(titles, found))

    by_source = Counter(q["source"] for q in keep)
    by_kind = Counter(q["id"].split(":")[1] for q in made if q["id"] not in struck)
    _report(by_source, by_kind, refused, len(struck), planned, tomorrow, rows, now)
    say(f"Quiz: {len(keep)} questions ({by_source['catalogue']} from the catalogue, {by_source['trivia']} trivia), "
        f"{len({r['day'] for r in rows})} days planned -> {out}")
    return {"questions": by_source, "days": len({r["day"] for r in rows})}


def _date(iso_day):
    return datetime.strptime(iso_day, "%Y-%m-%d").date()


def _report(by_source, by_kind, refused, struck, planned, tomorrow, rows, now):
    lines = ["quiz", f"Run {uk_time.iso(now)}", "",
             f"Questions: {sum(by_source.values())} ({by_source['catalogue']} from the catalogue, "
             f"{by_source['trivia']} trivia); {struck} struck by you, left out", ""]
    lines += ["From the catalogue, by kind:"] + [f"  {k}: {n}" for k, n in sorted(by_kind.items())]
    lines += ["", "Titles a kind couldn't ask about (no first channel, a year out of era, no distinctive episode, "
                  "no summary or too few alike titles):"] + [f"  {k}: {n}" for k, n in sorted(refused.items())]
    days = sorted({r["day"] for r in rows})
    lines += ["", f"Days planned from {tomorrow.isoformat()}: {len(days)}"
              + (f" (to {days[-1]})" if days else " (nothing to ask)")]
    short = [d for d in days if sum(1 for r in rows if r["day"] == d) < sum(rules.PER_DAY.values())]
    if short:
        lines.append(f"  short of ten questions: {', '.join(short)}")
    kept = [d for d in sorted(planned) if d < tomorrow.isoformat()]
    if kept:
        lines.append(f"Days begun, kept as they were: {', '.join(kept)}")
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")
