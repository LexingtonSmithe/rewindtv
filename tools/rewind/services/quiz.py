"""The `quiz` command (teletext-games R6-R7, design 5.2): write the games' site data, and nothing else.

It reads the trivia questions kept by `trivia`, makes the questions from the catalogue (`library.quiz`), leaves out
what the owner struck, plans today's quizzes from tomorrow to `days` ahead into `quiz_days` (a day that has begun is
never changed), does the same for No Signal's puzzles into `hangman_days` (design 11.2), and writes web/public/games/
(none of it committed) and reports/function_reports/quiz.txt. It doesn't run `site`, `schedule` or a deploy.
"""
import json
from collections import Counter
from datetime import datetime, timedelta, timezone

from ..config import FUNCTION_REPORTS, ROOT
from ..library import hangman, quiz_pool, uk_time
from ..library import quiz as rules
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
            {**_bounds(d), "questions": qs} for d, qs in sorted(planned.items())]})
        chunks = rules.pool(keep, now.strftime("%Y%m%d%H%M%S"))
        for old in out.glob("quiz_pool_*.json"):
            old.unlink()
        for i, chunk in enumerate(chunks):
            _dump(out / f"quiz_pool_{i}.json", chunk)
        _dump(out / "quiz_pool.json", {"version": VERSION, "files": [f"quiz_pool_{i}.json" for i in range(len(chunks))],
                                       "questions": len(keep)})
        _dump(out / "first_pool.json", rules.first_pool(titles, found))

        # No Signal (design 11.2): planned as Quickfire is, kept apart from each day's Quickfire answers
        puzzles = [p for p in everything["puzzles"] if p["id"] not in struck]
        avoid = {d: hangman.quickfire_text(qs) for d, qs in store.days(tomorrow.isoformat()).items()}
        stored_hm = store.hangman_days((today - timedelta(days=rules.NOT_AGAIN_FOR)).isoformat())
        hm_rows = hangman.plan_hangman(puzzles, stored_hm, today, avoid, days)
        with transaction() as conn:
            store.replace_hangman_from(conn, tomorrow.isoformat(), hm_rows)
        hm_planned = store.hangman_days((today - timedelta(days=1)).isoformat())
        _dump(out / "hangman_days.json", {"version": VERSION, "days": [
            {**_bounds(d), "puzzles": ps} for d, ps in sorted(hm_planned.items())]})
        hm_chunks = hangman.pool(puzzles, now.strftime("%Y%m%d%H%M%S"))
        for old in out.glob("hangman_pool_*.json"):
            old.unlink()
        for i, chunk in enumerate(hm_chunks):
            _dump(out / f"hangman_pool_{i}.json", chunk)
        _dump(out / "hangman_pool.json", {"version": VERSION, "puzzles": len(puzzles),
                                          "files": [f"hangman_pool_{i}.json" for i in range(len(hm_chunks))]})

    by_source = Counter(q["source"] for q in keep)
    by_kind = Counter(q["id"].split(":")[1] for q in made if q["id"] not in struck)
    hm_days = sorted({r["day"] for r in hm_rows})
    no_signal = {"by_kind": Counter(p["kind"] for p in puzzles), "refused": everything["puzzles_refused"],
                 "days": hm_days,
                 "short": [d for d in hm_days if sum(1 for r in hm_rows if r["day"] == d) < len(hangman.MIX)]}
    _report(by_source, by_kind, refused, len(struck), planned, tomorrow, rows, now, no_signal)
    kinds = ", ".join(f"{n} {k}s" for k, n in sorted(no_signal["by_kind"].items()))
    say(f"Quiz: {len(keep)} questions ({by_source['catalogue']} from the catalogue, {by_source['trivia']} trivia), "
        f"{len({r['day'] for r in rows})} days planned; No Signal: {len(puzzles)} puzzles ({kinds}) -> {out}")
    return {"questions": by_source, "days": len({r["day"] for r in rows}), "puzzles": no_signal["by_kind"]}


def _bounds(iso_day):
    """A day's {day, starts, ends}: the UTC instants of 00:00 UK time at either end, so the page needs no time zones."""
    return {"day": iso_day, "starts": uk_time.iso(uk_time.midnight(_date(iso_day))),
            "ends": uk_time.iso(uk_time.midnight(_date(iso_day) + timedelta(days=1)))}


def _date(iso_day):
    return datetime.strptime(iso_day, "%Y-%m-%d").date()


def _report(by_source, by_kind, refused, struck, planned, tomorrow, rows, now, no_signal):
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
    lines += ["", f"No Signal: {sum(no_signal['by_kind'].values())} puzzles"]
    lines += [f"  {k}: {n}" for k, n in sorted(no_signal["by_kind"].items())]
    lines += ["Left out (a name too short or long, letters not A-Z, a second title of one name, an actor not well "
              "known):"] + [f"  {k}: {n}" for k, n in sorted(no_signal["refused"].items())]
    lines.append(f"Days planned from {tomorrow.isoformat()}: {len(no_signal['days'])}")
    if no_signal["short"]:
        lines.append(f"  short of five puzzles: {', '.join(no_signal['short'])}")
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")
