"""The titles owner (plan A4): every kind round-trips, provenance is carried forward, labels and renown are stamped,
and deleting follows the rules."""
import sqlite3

import pytest

from rewind.store.f2 import connect, titles

LABELS = {
    "genres": [{"name": "Sitcom", "role": "genre", "source": "listings"},
               {"name": "Comedy", "role": "genre", "source": "words"}],
    "rating": "PG", "rating_source": "hand", "rerated_from": "horror is rated softer today", "audience": "family",
    "audience_source": "listings", "animated": False, "animated_source": "listings", "first_shown_on": "BBC Two",
    "first_shown_on_source": "listings", "format": "series", "format_source": "listings",
    "countries": [{"name": "GB", "source": "listings"}, {"name": "US", "source": "tmdb:US"}],
    "dayparts": ["morning", "evening"], "seasonal": [],   # (in the lookup's order)
}


def test_a_show_round_trips_with_its_episodes(f2):
    f2.show("tvmaze:1", "Red Dwarf", episodes=[(0, 1), (1, 1), (1, 2)], requested_at="2026-01-01T00:00:00+00:00",
            requested_as="red dwarf", origin="requested")
    got = titles.title("tvmaze:1")
    assert (got["kind"], got["name"], got["year"], got["tvmaze_id"], got["network"], got["first_year"]) == (
        "show", "Red Dwarf", 1988, 1, "BBC Two", 1988)
    assert (got["origin"], got["requested_as"], got["labels"], got["renown"]) == ("requested", "red dwarf", None, None)
    assert got["stamps"] == {"resolve": "1", "tag": None, "renown": None}
    assert [(e["season_number"], e["episode_number"], e["title"]) for e in got["episodes"]] == [
        (0, 1, "Ep 0x1"), (1, 1, "Ep 1x1"), (1, 2, "Ep 1x2")]   # specials (season 0) first, then in order


def test_a_film_and_a_segment_round_trip(f2):
    f2.film("tmdb-film:1", "Hook")
    f2.segment("name:itv-night", "ITV night")
    film, segment = titles.title("tmdb-film:1"), titles.title("name:itv-night")
    assert (film["tmdb_id"], film["release_year"], film["runtime"], film["matched"]) == (1, 1991, 142, "exact")
    assert "episodes" not in film
    assert (segment["role"], segment["recorded_on"], segment["region"], segment["channel"]) == (
        "programme", "1995-01-01", "London", "ITV")
    assert titles.title("nothing") is None


def test_titles_is_a_list_in_and_a_list_out_and_title_keys_filter_by_kind(f2):
    f2.show("tvmaze:1")
    f2.film("tmdb-film:1")
    f2.segment()
    assert sorted(titles.titles(["tvmaze:1", "tmdb-film:1", "missing"])) == ["tmdb-film:1", "tvmaze:1"]
    assert titles.title_keys() == ["name:itv-night", "tmdb-film:1", "tvmaze:1"]
    assert titles.title_keys("film") == ["tmdb-film:1"]
    assert titles.titles([]) == {}


def test_by_request_finds_titles_by_the_name_they_were_requested_as(f2):
    f2.show("tvmaze:1", requested_as="red dwarf")
    f2.film("tmdb-film:1", requested_as="hook")
    f2.film("tmdb-film:2", "Other")
    assert [t["key"] for t in titles.by_request(["hook", "red dwarf", "nothing"])] == ["tmdb-film:1", "tvmaze:1"]
    assert titles.by_request([]) == []


def test_labels_round_trip_with_their_sources_and_order(f2):
    show = f2.show()
    show.update(labels=LABELS, stamps={"resolve": "1", "tag": "7", "renown": None})
    titles.save(show)
    got = titles.title("tvmaze:1")
    labels = got["labels"]
    assert labels == LABELS | {"seasonal": []}
    assert got["stamps"]["tag"] == "7"


def test_a_title_not_yet_tagged_has_no_labels_and_untagged_save_leaves_labels_alone(f2):
    f2.show()
    titles.save_labels("tvmaze:1", LABELS, version="3")
    f2.show(name="Red Dwarf (renamed)")   # a re-resolve: labels None
    got = titles.title("tvmaze:1")
    assert got["name"] == "Red Dwarf (renamed)"
    assert got["labels"]["rating"] == "PG" and got["stamps"]["tag"] == "3"


def test_save_labels_replaces_and_stamps_and_keeps_a_films_own_fields(f2):
    f2.film("tmdb-film:1")
    labels = {"genres": [{"name": "Drama", "role": "genre", "source": "tmdb:US"}], "rating": "12",
              "rating_source": "tmdb:GB", "rerated_from": None, "audience": None, "audience_source": None,
              "animated": True, "animated_source": "words", "first_shown_on": None, "first_shown_on_source": None,
              "countries": [], "dayparts": [], "seasonal": ["Christmas"]}
    titles.save_labels("tmdb-film:1", labels, version="2")
    got = titles.title("tmdb-film:1")
    assert got["labels"]["seasonal"] == ["Christmas"] and got["labels"]["animated"] is True
    assert "format" not in got["labels"]   # (shows only)
    assert got["stamps"]["tag"] == "2"
    titles.save_labels("tmdb-film:1", labels | {"genres": [], "seasonal": []})
    assert titles.title("tmdb-film:1")["labels"]["genres"] == []


def test_save_labels_for_a_title_that_is_not_there_is_refused(f2):
    with pytest.raises(titles.UnknownTitle, match="tvmaze:9"):
        titles.save_labels("tvmaze:9", LABELS)
    with pytest.raises(titles.UnknownTitle):
        titles.save_renown("tvmaze:9", {})


def test_an_unknown_genre_or_name_fails_the_whole_save(f2):
    f2.show()
    with pytest.raises(KeyError, match="Bogus"):
        titles.save_labels("tvmaze:1", LABELS | {"genres": [{"name": "Bogus", "role": "genre", "source": "hand"}]})
    assert titles.title("tvmaze:1")["labels"] is None   # nothing was half-written
    with pytest.raises(KeyError):
        titles.save_labels("tvmaze:1", LABELS | {"rating": "21"})


def test_episode_ratings_are_replaced_by_save_labels(f2):
    f2.show(episodes=[(1, 1), (1, 2)])
    titles.save_labels("tvmaze:1", LABELS | {"episodes": [
        {"season_number": 1, "episode_number": 2, "rating": "15", "rating_source": "reports"}]})
    ratings = {(e["season_number"], e["episode_number"]): (e["rating"], e["rating_source"])
               for e in titles.title("tvmaze:1")["episodes"]}
    assert ratings == {(1, 1): (None, None), (1, 2): ("15", "reports")}
    titles.save_labels("tvmaze:1", LABELS | {"episodes": []})   # replaced: the old one goes
    assert all(e["rating"] is None for e in titles.title("tvmaze:1")["episodes"])
    titles.save_labels("tvmaze:1", LABELS)   # no `episodes` key: episode ratings left alone
    with pytest.raises(KeyError, match="no episode 9x9"):
        titles.save_labels("tvmaze:1", LABELS | {"episodes": [{"season_number": 9, "episode_number": 9, "rating": "U"}]})


def test_renown_is_stamped_and_absent_before(f2):
    f2.film()
    assert titles.title("tmdb-film:1")["renown"] is None
    titles.save_renown("tmdb-film:1", {"score": 80, "renown_confidence": 0.9, "wikipedia_views": 1000, "tmdb_votes": 50},
                       version="4")
    got = titles.title("tmdb-film:1")
    assert got["renown"] == {"score": 80, "renown_confidence": 0.9, "wikipedia_views": 1000, "tmdb_votes": 50}
    assert got["stamps"]["renown"] == "4"
    f2.film(name="Hook (again)")   # a re-resolve doesn't wipe it
    assert titles.title("tmdb-film:1")["renown"]["score"] == 80


def test_saving_labels_and_renown_inside_a_title_stamps_them_too(f2):
    show = f2.show()
    show.update(labels=LABELS, renown={"score": 5, "renown_confidence": 0.1, "wikipedia_views": None, "tmdb_votes": 2},
                stamps={"resolve": "1", "tag": None, "renown": None})
    titles.save(show)
    got = titles.title("tvmaze:1")
    assert got["stamps"] == {"resolve": "1", "tag": titles.TAG_VERSION, "renown": titles.RENOWN_VERSION}
    assert got["renown"]["score"] == 5


def test_provenance_is_carried_forward_and_origin_never_reverts(f2):
    f2.show(origin="requested", requested_at="2026-01-01T00:00:00+00:00", requested_as="red dwarf",
            links_checked_at="2026-01-02T00:00:00+00:00")
    f2.show(origin="discovered")   # a rebuild from the listings knows none of it
    got = titles.title("tvmaze:1")
    assert (got["origin"], got["requested_at"], got["requested_as"], got["links_checked_at"]) == (
        "requested", "2026-01-01T00:00:00+00:00", "red dwarf", "2026-01-02T00:00:00+00:00")
    f2.show(requested_at="2026-03-03T00:00:00+00:00")   # one set explicitly wins
    assert titles.title("tvmaze:1")["requested_at"] == "2026-03-03T00:00:00+00:00"
    f2.film("tmdb-film:1")
    f2.film("tmdb-film:1", origin="requested")   # and a discovered title can become requested
    assert titles.title("tmdb-film:1")["origin"] == "requested"


def test_saving_again_keeps_the_title_row_so_its_copies_stay(f2):
    f2.show(episodes=[(1, 1)])
    key = f2.file()
    f2.place("tvmaze:1", key, 1, 1)
    before = connect.connection().execute("SELECT id FROM titles WHERE key = 'tvmaze:1'").fetchone()
    f2.show(name="Renamed", episodes=[(1, 1)])
    assert connect.connection().execute("SELECT id FROM titles WHERE key = 'tvmaze:1'").fetchone() == before
    assert connect.connection().execute("SELECT COUNT(*) FROM copies").fetchone()[0] == 1


def test_a_resave_updates_episodes_and_keeps_what_tagging_set(f2):
    show = f2.show(episodes=[(1, 1), (1, 2)])
    show["episodes"][0].update(seasonal=["Christmas", "Halloween"], rating="15", rating_source="reports",
                               special_kind="regular", aired_in_season=1)
    titles.save(show)
    got = titles.title("tvmaze:1")["episodes"][0]
    assert got["seasonal"] == ["Christmas", "Halloween"] and got["rating"] == "15" and got["special_kind"] == "regular"
    f2.show(episodes=[(1, 1), (1, 2)])   # the listing again: no tag fields on the episodes
    again = titles.title("tvmaze:1")["episodes"][0]
    assert (again["seasonal"], again["rating"], again["rating_source"], again["special_kind"]) == (
        ["Christmas", "Halloween"], "15", "reports", "regular")
    f2.show(episodes=[(1, 1)])   # an episode the listing dropped goes…
    assert [(e["season_number"], e["episode_number"]) for e in titles.title("tvmaze:1")["episodes"]] == [(1, 1)]
    explicit = f2.show(episodes=[(1, 1)])
    explicit["episodes"][0]["seasonal"] = "Halloween"   # (a bare name is taken too)
    titles.save(explicit)
    assert titles.title("tvmaze:1")["episodes"][0]["seasonal"] == "Halloween"


def test_an_episode_with_a_copy_is_not_dropped_by_a_shorter_listing(f2):
    f2.show(episodes=[(1, 1), (1, 2)])
    f2.place("tvmaze:1", f2.file(), 1, 2)
    f2.show(episodes=[(1, 1)])
    assert [e["episode_number"] for e in titles.title("tvmaze:1")["episodes"]] == [1, 2]


def test_an_episode_listed_twice_is_refused_and_nothing_changes(f2):
    show = f2.show(episodes=[(1, 1)])
    show["episodes"].append(dict(show["episodes"][0]))
    show["name"] = "Changed"
    with pytest.raises(ValueError, match="1x1 listed twice"):
        titles.save(show)
    assert titles.title("tvmaze:1")["name"] == "Red Dwarf"


def test_a_resolve_stamp_is_needed_and_a_keys_kind_never_changes(f2):
    with pytest.raises(ValueError, match="stamps.resolve"):
        titles.save({"key": "tmdb-film:5", "kind": "film", "name": "X", "stamps": {}})
    f2.film("tmdb-film:1")
    with pytest.raises(ValueError, match="another kind"):
        titles.save({"key": "tmdb-film:1", "kind": "show", "name": "X", "stamps": {"resolve": "1"}})


def test_an_extension_must_match_the_kind_the_database_enforces_it_too(f2):
    f2.film("tmdb-film:1")
    with pytest.raises(sqlite3.IntegrityError, match="kind show"):
        connect.connection().execute("INSERT INTO shows (title_id) SELECT id FROM titles WHERE key = 'tmdb-film:1'")


def test_deleting_a_title_takes_its_episodes_labels_and_copies(f2):
    f2.show(episodes=[(1, 1)])
    titles.save_labels("tvmaze:1", LABELS)
    first = f2.place("tvmaze:1", f2.file("up1", "a.mp4"), 1, 1)
    f2.place("tvmaze:1", f2.file("up2", "b.mp4"), 1, 1, how="title")
    from rewind.store.f2 import copies
    copies.replace(first, f2.copy("tvmaze:1", f2.file("up3", "c.mp4"), 1, 1))
    assert titles.delete("tvmaze:1") is True
    conn = connect.connection()
    for table in ("titles", "shows", "episodes", "title_genres", "title_countries", "title_dayparts", "copies",
                  "copy_checks"):
        assert conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0, table
    assert conn.execute("SELECT COUNT(*) FROM media_files").fetchone()[0] == 3   # the files stay: they are archive.org's
    assert titles.delete("tvmaze:1") is False   # (gone)


def test_a_requested_title_is_deleted_only_with_force(f2):
    f2.film("tmdb-film:1", origin="requested")
    f2.film("tmdb-film:2")
    assert titles.delete("tmdb-film:1") is False
    assert titles.title("tmdb-film:1") is not None
    assert titles.delete("tmdb-film:2") is True
    assert titles.delete("tmdb-film:1", force=True) is True
    assert titles.title_keys() == []
