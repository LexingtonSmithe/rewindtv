"""The lookups owner and the web cache (plan A2)."""
import pytest

from rewind.store import caches, connect, lookups


def test_names_are_in_sort_order(f2):
    assert lookups.names("ratings") == ["U", "PG", "12", "15", "18"]
    assert lookups.names("title_kinds") == ["show", "film", "segment", "event"]   # (event: migration 15)


def test_only_a_lookup_can_be_asked_for(f2):
    with pytest.raises(ValueError, match="not a lookup"):
        lookups.names("titles")


def test_a_name_turns_into_an_id_and_back_and_a_stranger_is_refused(f2):
    conn = connect.connection()
    rating_id = lookups.id_of(conn, "ratings", "15")
    assert lookups.name_of(conn, "ratings", rating_id) == "15"
    assert lookups.id_of(conn, "ratings", None) is None
    with pytest.raises(lookups.UnknownName, match="'20' is not in ratings"):
        lookups.id_of(conn, "ratings", "20")


def test_the_genre_table_gives_parents_subjects_and_words(f2):
    table = {g["name"]: g for g in lookups.genre_table()}
    assert table["Sitcom"]["parent"] == "Comedy"
    assert table["Comedy"]["parent"] is None
    assert table["Quiz"]["takes_subject"] is True
    assert table["Sitcom"]["patterns"]
    order = [g["name"] for g in lookups.genre_table()]
    assert order.index("Comedy") < order.index("Sitcom")   # a genre before its subs


def test_the_web_cache_remembers_answers_and_asked_but_found_nothing(f2):
    assert caches.web_cache_get("tvmaze:search:red dwarf") is caches.MISSING
    caches.web_cache_put("tvmaze:search:red dwarf", [{"id": 1}])
    caches.web_cache_put("tvmaze:search:nothing", None)
    assert caches.web_cache_get("tvmaze:search:red dwarf") == [{"id": 1}]
    assert caches.web_cache_get("tvmaze:search:nothing") is None   # asked, found nothing: not MISSING
    row = connect.connection().execute("SELECT value, fetched_at FROM web_cache WHERE key = 'tvmaze:search:nothing'")
    value, fetched = row.fetchone()
    assert value is None and fetched.endswith("+00:00")


def test_a_cached_answer_is_replaced_and_restamped(f2):
    caches.web_cache_put("k", {"v": 1})
    connect.connection().execute("UPDATE web_cache SET fetched_at = '2000-01-01T00:00:00+00:00'")
    caches.web_cache_put("k", {"v": 2})
    assert caches.web_cache_get("k") == {"v": 2}
    assert connect.connection().execute("SELECT fetched_at FROM web_cache").fetchone()[0] > "2020"
