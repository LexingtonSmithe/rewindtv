"""teletext-games phase 3: the cast's tables and owner (design 10.2, migration 34), the `cast` service (design 10.3)
and `data-reports cast-missing`."""
import pytest

from rewind.library import quiz_pool
from rewind.library.sources.fetch import Unavailable
from rewind.services import cast as cast_service
from rewind.services import data_reports
from rewind.store import cast as store
from rewind.store import titles
from rewind.store.connect import connection, transaction

STAMP = "2026-11-17T00:00:00Z"


def test_migration_34_makes_the_tables(f2):
    have = {n for (n,) in connection().execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert {"title_cast", "cast_lookups", "hangman_days"} <= have


def test_a_titles_cast_is_saved_in_billing_order_and_replaced(f2):
    f2.show()
    with transaction() as conn:
        assert store.save(conn, "tvmaze:1", [{"name": "Craig Charles", "episodes": 74}, {"name": " "},
                                             {"name": "Chris Barrie"}], STAMP) == 2
    assert store.cast() == {"tvmaze:1": ["Craig Charles", "Chris Barrie"]}
    with transaction() as conn:
        store.save(conn, "tvmaze:1", [{"name": "Robert Llewellyn"}], STAMP)
    assert store.cast() == {"tvmaze:1": ["Robert Llewellyn"]} and store.looked_up() == {"tvmaze:1"}


def test_a_lookup_that_found_nobody_is_still_recorded(f2):
    f2.show()
    with transaction() as conn:
        assert store.save(conn, "tvmaze:1", [], STAMP) == 0
    assert store.cast() == {} and store.looked_up() == {"tvmaze:1"}


def test_a_title_not_held_is_refused(f2):
    with transaction() as conn, pytest.raises(ValueError):
        store.save(conn, "tvmaze:9", [{"name": "Nobody"}], STAMP)


def test_the_cast_goes_with_its_title(f2):
    f2.show()
    with transaction() as conn:
        store.save(conn, "tvmaze:1", [{"name": "Craig Charles"}], STAMP)
    titles.delete("tvmaze:1", force=True)
    assert store.cast() == {} and store.looked_up() == set()


# ---------- the service ----------

def fake_films(people):
    def films(tmdb_id):
        if tmdb_id == 666:
            raise Unavailable("TMDB down")
        return {"cast": people.get(tmdb_id, []), "crew": []} if tmdb_id in people else None
    return films


def fake_shows(people):
    return lambda tmdb_id: {"cast": [{"name": n, "episodes": 10} for n in people.get(tmdb_id, [])]} \
        if tmdb_id in people else None


def test_the_service_saves_each_title_and_says_what_it_did(f2, tmp_path):
    f2.show("tvmaze:1", "Red Dwarf", tmdb_id=326)
    f2.show("tvmaze:2", "Bergerac")                       # no TMDB id
    f2.film("tmdb-film:1", "Hook")
    f2.film("tmdb-film:666", "Down")                      # TMDB out of reach
    f2.film("tmdb-film:2", "Unknown")                     # TMDB has nobody
    f2.segment()
    films = fake_films({1: [f"Actor {i}" for i in range(14)]})
    shows = fake_shows({326: ["Craig Charles", "Chris Barrie"]})
    counts = cast_service.run(keys=["tvmaze:1", "tvmaze:2", "tmdb-film:1", "tmdb-film:666", "tmdb-film:2",
                                    "name:itv-night", "tvmaze:9"], films=films, shows=shows)
    assert counts == {"saved": 2, "no TMDB id": 1, "unavailable": 1, "none on TMDB": 1, "not a show or film": 1,
                      "not held": 1}
    held = store.cast()
    assert held["tvmaze:1"] == ["Craig Charles", "Chris Barrie"] and len(held["tmdb-film:1"]) == cast_service.TOP
    assert store.looked_up() == {"tvmaze:1", "tmdb-film:1", "tmdb-film:2"}   # (not the one TMDB couldn't answer)
    report = cast_service.REPORT.read_text(encoding="utf-8")
    assert "saved: 2" in report and "Down: TMDB out of reach" in report and "Bergerac: no TMDB id" in report


def test_the_service_takes_a_list(f2, tmp_path):
    f2.show("tvmaze:1", "Red Dwarf", tmdb_id=326)
    f2.film("tmdb-film:1", "Red Dwarf")
    wanted = tmp_path / "cast.txt"
    wanted.write_text("Red Dwarf [TV]\n", encoding="utf-8")
    counts = cast_service.run(wanted, films=fake_films({1: ["Someone"]}), shows=fake_shows({326: ["Craig Charles"]}))
    assert counts == {"saved": 1} and store.looked_up() == {"tvmaze:1"}


def test_the_service_needs_a_list(f2):
    with pytest.raises(SystemExit):
        cast_service.run()


def test_the_report_is_written_however_the_run_ends(f2):
    f2.film("tmdb-film:1", "Hook")

    def broken(tmdb_id):
        raise KeyboardInterrupt
    with pytest.raises(KeyboardInterrupt):
        cast_service.run(keys=["tmdb-film:1"], films=broken)
    assert cast_service.REPORT.exists()


def test_the_guard(f2):
    from rewind.store import lock
    lock.acquire("cast")
    try:
        with pytest.raises(SystemExit):
            cast_service.run(keys=["tvmaze:1"])
    finally:
        lock.release("cast")


# ---------- data-reports cast-missing ----------

def test_cast_missing_lists_the_games_titles_not_looked_up(f2, monkeypatch):
    f2.show("tvmaze:1", "Red Dwarf")
    f2.film("tmdb-film:1", "Hook")
    catalogue = [
        {"key": "tvmaze:1", "kind": "show", "name": "Red Dwarf", "year": 1988, "rating": "PG", "tmdb": 326},
        {"key": "tmdb-film:1", "kind": "film", "name": "Hook", "year": 1991, "rating": "PG", "tmdb": 1},
        {"key": "tmdb-film:2", "kind": "film", "name": "Nasty", "year": 1990, "rating": "18", "tmdb": 2},
        {"key": "tvmaze:2", "kind": "show", "name": "Bergerac", "year": 1981, "rating": "PG", "tmdb": None},
        {"key": "tvmaze:3", "kind": "show", "name": "Nothing To Watch", "year": 1990, "rating": "PG", "tmdb": 3}]
    found = {k: {(None, None): [{"item": k, "playable": True}]} for k in ("tvmaze:1", "tmdb-film:1", "tmdb-film:2",
                                                                         "tvmaze:2")}
    monkeypatch.setattr(quiz_pool, "titles_and_copies", lambda: {"titles": catalogue, "found": found})
    with transaction() as conn:
        store.save(conn, "tmdb-film:1", [{"name": "Robin Williams"}], STAMP)
    md, txt = data_reports.run("cast-missing")
    assert txt.read_text(encoding="utf-8").splitlines()[1:] == ["Red Dwarf [TV]"]
    assert "1 shows and films" in md.read_text(encoding="utf-8")
