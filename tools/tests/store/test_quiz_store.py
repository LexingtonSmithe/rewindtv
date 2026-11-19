"""teletext-games: UK days (design 3) and the quiz's tables and their owner (design 2, migration 33)."""
from datetime import date, datetime, timezone

import pytest

from rewind.library import uk_time
from rewind.store import quiz as store
from rewind.store.connect import connection, transaction


@pytest.mark.parametrize("day, starts", [
    (date(2026, 1, 15), "2026-01-15T00:00:00Z"),
    (date(2026, 3, 29), "2026-03-29T00:00:00Z"),    # the March change is at 01:00 UTC: midnight is still GMT
    (date(2026, 3, 30), "2026-03-29T23:00:00Z"),
    (date(2026, 10, 25), "2026-10-24T23:00:00Z"),   # the October change is at 01:00 UTC: midnight is still BST
    (date(2026, 10, 26), "2026-10-26T00:00:00Z"),
])
def test_midnight_in_the_uk_either_side_of_both_changes(day, starts):
    assert uk_time.iso(uk_time.midnight(day)) == starts


@pytest.mark.parametrize("now, day", [
    (datetime(2026, 1, 15, 23, 59, tzinfo=timezone.utc), date(2026, 1, 15)),
    (datetime(2026, 1, 16, 0, 0, tzinfo=timezone.utc), date(2026, 1, 16)),
    (datetime(2026, 7, 15, 22, 59, tzinfo=timezone.utc), date(2026, 7, 15)),
    (datetime(2026, 7, 15, 23, 0, tzinfo=timezone.utc), date(2026, 7, 16)),
])
def test_today_is_the_uk_date(now, day):
    assert uk_time.today(now) == day


def trivia_q(i="q1", **kw):
    return {"id": i, "question": {"text": "Who presented Blockbusters?"}, "correctAnswer": "Bob Holness",
            "incorrectAnswers": ["Bob Monkhouse", "Les Dennis", "Jim Bowen"], "category": "film_and_tv",
            "tags": ["era:1990s"], "difficulty": "easy", "hint": "Bob", **kw}


def test_migration_33_makes_the_tables(f2):
    have = {n for (n,) in connection().execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert {"trivia_questions", "quiz_days", "quiz_strikes"} <= have


def test_a_trivia_question_is_saved_once(f2):
    with transaction() as conn:
        assert store.save_trivia(conn, trivia_q()) is True
        assert store.save_trivia(conn, trivia_q(correctAnswer="Someone else")) is False
    [q] = store.trivia()
    assert (q["trivia_id"], q["right"], q["wrong"][0], q["tags"], q["hint"]) == (
        "q1", "Bob Holness", "Bob Monkhouse", ["era:1990s"], "Bob")
    assert store.trivia_count() == 1


def test_a_trivia_question_without_three_wrong_answers_is_refused(f2):
    with transaction() as conn, pytest.raises(ValueError):
        store.save_trivia(conn, trivia_q(incorrectAnswers=["One"]))


def row(day, position, qid):
    return {"day": day, "position": position, "question": {"id": qid, "text": qid}}


def test_days_are_replaced_only_from_the_first_not_begun(f2):
    with transaction() as conn:
        store.replace_from(conn, "2026-11-17", [row("2026-11-17", 0, "a"), row("2026-11-18", 0, "b")])
    with transaction() as conn:
        store.replace_from(conn, "2026-11-18", [row("2026-11-18", 0, "c")])
        with pytest.raises(ValueError, match="has begun"):
            store.replace_from(conn, "2026-11-18", [row("2026-11-17", 0, "x")])
    assert store.days() == {"2026-11-17": [{"id": "a", "text": "a"}], "2026-11-18": [{"id": "c", "text": "c"}]}
    assert list(store.days("2026-11-18")) == ["2026-11-18"]


def test_a_strike_and_its_lifting(f2):
    with transaction() as conn:
        store.strike(conn, "tta:q1", "about 2012")
        store.strike(conn, "tta:q1", "about the 2012 Olympics")
    assert store.strikes()["tta:q1"]["why"] == "about the 2012 Olympics"
    with transaction() as conn:
        assert store.lift(conn, "tta:q1") is True
        assert store.lift(conn, "tta:q1") is False
        with pytest.raises(ValueError):
            store.strike(conn, "tta:q2", " ")
    assert store.strikes() == {}
