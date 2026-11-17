"""teletext-games phase 3: No Signal's puzzles and days (design 11.1) and what `quiz` writes for it (design 11.2)."""
import json
from datetime import date, datetime, timedelta, timezone

import pytest

from rewind.library import hangman, quiz_pool
from rewind.services import quiz as quiz_service
from rewind.store import cast as cast_store
from rewind.store import quiz as store
from rewind.store.connect import transaction


def show(key, name, year=1990, channel="BBC One", genres=("Sitcom",), rating="PG", renown=10.0):
    return {"key": key, "kind": "show", "name": name, "year": year, "first_shown_on": channel, "genres": list(genres),
            "rating": rating, "episodes": [], "renown": {"score": renown}}


def film(key, name, year=1991, rating="PG", renown=10.0):
    return {"key": key, "kind": "film", "name": name, "year": year, "first_shown_on": None, "genres": ["Adventure"],
            "rating": rating, "episodes": [], "renown": {"score": renown}}


def watchable(*titles):
    return {t["key"]: {(None, None): [{"item": t["key"], "playable": True}]} for t in titles}


@pytest.mark.parametrize("name, why", [
    ("Red Dwarf", None),
    ("Pokémon", None),                                 # (é is guessed as E)
    ("The Queen’s Nose", None),                        # (a curly apostrophe is shown)
    ("Mr. Bean", None),
    ("ER", "short"),
    ("Byker", None),
    ("Jeux sans frontières", None),
    ("東京", "letters"),
    ("Blackadder Goes Forth: The Very Long Special Edition", "long"),
    ("A B C D E F", "words"),
])
def test_what_makes_a_good_answer(name, why):
    assert hangman.answer_ok(name) == why


def test_shows_and_films_make_puzzles_with_a_clue_and_a_link():
    titles = [show("tvmaze:1", "Red Dwarf", 1988, "BBC Two"), film("tmdb-film:1", "Hook"),
              show("tvmaze:2", "Gladiators", rating="18"), show("tvmaze:3", "ER"),
              {**show("name:x", "Unwatchable"), "key": "name:x"}]
    found = watchable(*titles[:4])
    made, refused = hangman.puzzles(titles, found, {})
    by_id = {p["id"]: p for p in made}
    assert set(by_id) == {"hm:show:tvmaze:1", "hm:film:tmdb-film:1"}
    assert by_id["hm:show:tvmaze:1"] == {"id": "hm:show:tvmaze:1", "kind": "show", "answer": "Red Dwarf",
                                         "clue": "BBC Two · Sitcom · 1988", "link": "title.html?t=tvmaze-1"}
    assert by_id["hm:film:tmdb-film:1"]["clue"] == "Adventure · 1991"   # (a film: no first channel)
    assert refused == {"show short": 1}


def test_two_titles_of_one_name_make_one_puzzle_the_better_known():
    titles = [show("tvmaze:1", "Heartbeat", renown=5), show("tvmaze:2", "Heartbeat", renown=50)]
    made, refused = hangman.puzzles(titles, watchable(*titles), {})
    assert [p["id"] for p in made] == ["hm:show:tvmaze:2"] and refused == {"show same name": 1}


def test_actors_are_in_two_titles_or_a_star_of_a_better_known_one():
    titles = [show("tvmaze:1", "Red Dwarf", renown=90), show("tvmaze:2", "Blackadder", renown=80),
              show("tvmaze:3", "Byker Grove", renown=5), show("tvmaze:4", "Grange Hill", renown=1),
              film("tmdb-film:1", "Nasty", rating="18", renown=99)]
    cast = {"tvmaze:1": ["Craig Charles", "Chris Barrie", "Robert Llewellyn", "Danny John-Jules", "Hattie Hayridge",
                         "Norman Lovett"],
            "tvmaze:2": ["Rowan Atkinson", "Tony Robinson", "Chris Barrie"],
            "tvmaze:3": ["Ant McPartlin", "Declan Donnelly"],
            "tvmaze:4": ["Todd Carty", "Ant McPartlin"],
            "tmdb-film:1": ["Someone Grim", "Craig Charles"]}
    made, refused = hangman.puzzles(titles, watchable(*titles), cast)
    actors = {p["answer"]: p for p in made if p["kind"] == "actor"}
    # Chris Barrie and Ant McPartlin are in two; the Red Dwarf and Blackadder stars top 3 in a well-known one; Norman
    # Lovett is billed sixth; Declan and Todd Carty are in one little-known title; the 18-rated film's cast left out
    assert set(actors) == {"Chris Barrie", "Ant McPartlin", "Craig Charles", "Robert Llewellyn", "Rowan Atkinson",
                           "Tony Robinson"}
    assert actors["Chris Barrie"] == {"id": "hm:actor:chris-barrie", "kind": "actor", "answer": "Chris Barrie",
                                      "clue": "In Red Dwarf and Blackadder"}
    assert actors["Ant McPartlin"]["clue"] == "In Byker Grove and Grange Hill"
    assert actors["Craig Charles"]["clue"] == "In Red Dwarf"
    assert "Someone Grim" not in actors and refused["actor not well known"] == 4


def puzzle(kind, n, answer=None):
    return {"id": f"hm:{kind}:{n}", "kind": kind, "answer": answer or f"{kind.title()} Number {n}"}


PUZZLES = [puzzle("show", i) for i in range(20)] + [puzzle("film", i) for i in range(20)] + \
          [puzzle("actor", i) for i in range(10)]
TODAY = date(2026, 11, 17)


def test_a_day_is_two_shows_two_films_and_an_actor():
    rows = hangman.plan_hangman(PUZZLES, {}, TODAY, days=3)
    days = {}
    for r in rows:
        days.setdefault(r["day"], []).append(r["puzzle"]["kind"])
    assert sorted(days) == ["2026-11-18", "2026-11-19", "2026-11-20"]
    assert all(sorted(k) == ["actor", "film", "film", "show", "show"] for k in days.values())
    assert rows == hangman.plan_hangman(PUZZLES, {}, TODAY, days=3)   # (the same plan twice)


def test_a_kind_short_is_made_up_from_the_others():
    rows = hangman.plan_hangman([puzzle("show", i) for i in range(10)] + [puzzle("film", 1)], {}, TODAY, days=1)
    assert sorted(r["puzzle"]["kind"] for r in rows) == ["film", "show", "show", "show", "show"]


def test_begun_days_are_kept_and_count_as_used():
    begun = {"2026-11-17": PUZZLES[:5]}
    rows = hangman.plan_hangman(PUZZLES, begun, TODAY, days=8)
    assert all(r["day"] > "2026-11-17" for r in rows)
    assert not {p["id"] for p in PUZZLES[:5]} & {r["puzzle"]["id"] for r in rows}


def test_nothing_again_within_60_days():
    rows = hangman.plan_hangman(PUZZLES[:12], {}, TODAY, days=3)   # (enough for two days, then nothing)
    ids = [r["puzzle"]["id"] for r in rows]
    assert len(ids) == len(set(ids)) == 12


def test_an_answer_in_the_days_quickfire_is_left_out():
    avoid = {"2026-11-18": hangman.quickfire_text([
        {"text": "Which channel first showed Show Number 1?", "answers": ["BBC One", "ITV"], "right": 0},
        {"text": "Who played Lister?", "answers": ["Actor Number 2", "Someone"], "right": 0}])}
    for _ in range(3):
        rows = hangman.plan_hangman(PUZZLES[:2] + [puzzle("show", 9)] + PUZZLES[20:23] + PUZZLES[40:43], {}, TODAY,
                                    avoid, days=1)
        answers = {r["puzzle"]["answer"] for r in rows}
        assert "Show Number 1" not in answers and "Actor Number 2" not in answers


def test_the_pool_is_every_puzzle_in_files_of_500():
    many = [puzzle("show", i) for i in range(1200)]
    files = hangman.pool(many, "s")
    assert [len(f) for f in files] == [500, 500, 200] and files == hangman.pool(many, "s")


# ---------- what `quiz` writes for No Signal ----------

CATALOGUE = [show(f"tvmaze:{i}", f"Programme {chr(65 + i)}{chr(65 + i)}", 1985 + i, renown=i) for i in range(8)] + \
            [film(f"tmdb-film:{i}", f"Picture {chr(65 + i)}{chr(65 + i)}", 1985 + i, renown=i) for i in range(8)]


@pytest.fixture
def catalogue(f2, monkeypatch):
    for t in CATALOGUE:
        if t["kind"] == "show":
            f2.show(t["key"], t["name"])
        else:
            f2.film(t["key"], t["name"])
    items = {t["key"]: {"id": t["key"], "file": "f.mp4", "kind": "film", "status": "ok", "duration": 1800.0,
                        "playable": True} for t in CATALOGUE}
    matches = {t["key"]: {"title": t["key"], "season": None, "number": None, "score": None} for t in CATALOGUE}
    monkeypatch.setattr(quiz_pool.catalogue, "files_by_key", lambda: items)
    monkeypatch.setattr(quiz_pool.copy_store, "placements", lambda: matches)
    monkeypatch.setattr(quiz_pool.catalogue, "titles", lambda **kw: CATALOGUE)
    monkeypatch.setattr(quiz_pool.wikipedia, "entries", lambda: {})
    monkeypatch.setattr(quiz_pool.listed, "hand_entries", lambda: {})
    with transaction() as conn:
        cast_store.save(conn, "tvmaze:7", [{"name": "Craig Charles"}, {"name": "Chris Barrie"}], "2026-11-17T00:00:00Z")
        cast_store.save(conn, "tvmaze:6", [{"name": "Chris Barrie"}], "2026-11-17T00:00:00Z")
    return CATALOGUE


NOW = datetime(2026, 11, 17, 12, 0, tzinfo=timezone.utc)


def test_quiz_writes_no_signals_days_and_pool(catalogue, tmp_path):
    out = tmp_path / "games"
    result = quiz_service.run(out=out, days=3, now=NOW)
    assert result["puzzles"] == {"show": 8, "film": 8, "actor": 2}
    days = json.loads((out / "hangman_days.json").read_text(encoding="utf-8"))["days"]
    assert [d["day"] for d in days] == ["2026-11-18", "2026-11-19", "2026-11-20"]
    assert days[0]["starts"] == "2026-11-18T00:00:00Z" and all(len(d["puzzles"]) == 5 for d in days)
    index = json.loads((out / "hangman_pool.json").read_text(encoding="utf-8"))
    pooled = [p for f in index["files"] for p in json.loads((out / f).read_text(encoding="utf-8"))]
    assert len(pooled) == index["puzzles"] == 18
    report = quiz_service.REPORT.read_text(encoding="utf-8")
    assert "No Signal: 18 puzzles" in report and "  actor: 2" in report


def test_a_begun_day_is_kept_and_struck_puzzles_are_left_out(catalogue, tmp_path):
    out = tmp_path / "games"
    quiz_service.run(out=out, days=3, now=NOW)
    first = store.hangman_days("2026-11-18")["2026-11-18"]
    with transaction() as conn:
        store.strike(conn, first[0]["id"], "too hard")
    quiz_service.run(out=out, days=3, now=NOW + timedelta(days=1))
    assert store.hangman_days("2026-11-18")["2026-11-18"] == first
    later = [p["id"] for ps in store.hangman_days("2026-11-19").values() for p in ps]
    assert first[0]["id"] not in later
    index = json.loads((out / "hangman_pool.json").read_text(encoding="utf-8"))
    assert index["puzzles"] == 17


def test_the_back_office_lists_the_puzzles(catalogue):
    from rewind.services import quiz_strikes
    rows = [r for r in quiz_strikes.questions() if r["source"] == "hangman"]
    actor = next(r for r in rows if r["id"] == "hm:actor:chris-barrie")
    assert actor["answer"] == "Chris Barrie" and actor["text"].startswith("No Signal: actor")
    quiz_strikes.strike("hm:gone:x", "gone")
    assert next(r for r in quiz_strikes.questions() if r["id"] == "hm:gone:x")["source"] == "hangman"


def test_hangman_days_refuse_a_begun_day(f2):
    with transaction() as conn, pytest.raises(ValueError):
        store.replace_hangman_from(conn, "2026-11-18", [{"day": "2026-11-17", "position": 0,
                                                          "puzzle": {"id": "hm:show:x"}}])
