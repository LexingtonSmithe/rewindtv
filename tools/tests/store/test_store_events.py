"""Events in the titles owner, and the owner of owner_requests (link-request design 2 and 7, tasks 4 and 5): an event
round-trips with its listing ids, format and episodes; its episodes are found by who played and the date, so an
earlier-dated one renumbers the rest without moving a copy; requested_via is set once; a deleted title's requests are
kept as history."""
import pytest

from rewind.store import copies, owner_requests, titles

LABELS = {
    "genres": [{"name": "Stand-up", "role": "genre", "source": "hand-link"}],
    "rating": "15", "rating_source": "tmdb:GB", "audience": "adult", "audience_source": "guess",
    "first_shown_on": "Channel 4", "first_shown_on_source": "hand-link", "format": "one-off", "format_source": "guess",
    "countries": [{"name": "GB", "source": "hand-link"}], "dayparts": ["evening"], "seasonal": [],
}


def event(key="event:1998-fifa-world-cup", name="1998 FIFA World Cup", episodes=(), **fields):
    t = {"key": key, "kind": "event", "name": name, "year": 1998, "stamps": {"resolve": "1"},
         "episodes": [{"title": who, "aired": aired} for who, aired in episodes]}
    t.update(fields)
    titles.save(t)
    return titles.title(key)


def spots(key):
    return [(e["season_number"], e["episode_number"], e["title"], e["aired"]) for e in titles.title(key)["episodes"]]


def test_an_event_round_trips_with_its_listing_format_and_episodes(f2):
    got = event("event:billy-connolly-live-in-dublin-2002", "Billy Connolly: Live in Dublin 2002",
                [("Billy Connolly: Live in Dublin 2002", "2002-02-10")], tmdb_movie_id=24491, matched="hand",
                labels=LABELS, origin="requested", requested_via="link", requested_as="billy connolly live in dublin 2002")
    assert (got["kind"], got["tmdb_movie_id"], got["tmdb_tv_id"], got["tvmaze_id"], got["matched"]) == (
        "event", 24491, None, None, "hand")
    assert (got["labels"]["format"], got["labels"]["genres"][0]["source"]) == ("one-off", "hand-link")
    assert (got["origin"], got["requested_via"]) == ("requested", "link")
    assert spots(got["key"]) == [(1, 1, "Billy Connolly: Live in Dublin 2002", "2002-02-10")]


def test_an_unlisted_event_has_an_events_row_with_no_ids(f2):
    got = event(episodes=[("Argentina v England (round of 16)", "1998-06-30")])
    assert (got["tmdb_movie_id"], got["tvmaze_id"]) == (None, None)


def test_event_episodes_are_numbered_by_date_and_an_earlier_one_renumbers_without_moving_a_copy(f2):
    key = event(episodes=[("Argentina v England (round of 16)", "1998-06-30")])["key"]
    file_key = f2.file("england-vs-argentina", "match.mp4")
    copy_id = f2.place(key, file_key, 1, 1, how="hand-link")
    event(episodes=[("England v Tunisia (group G)", "1998-06-15"), ("Brazil v France (final)", "1998-07-12")])
    assert spots(key) == [(1, 1, "England v Tunisia (group G)", "1998-06-15"),
                          (1, 2, "Argentina v England (round of 16)", "1998-06-30"),
                          (1, 3, "Brazil v France (final)", "1998-07-12")]
    held = {c["id"]: (c["season_number"], c["episode_number"]) for c in copies.of_title(key)}
    assert held[copy_id] == (1, 2)   # the copy followed its match, not its old number


def test_the_same_match_written_again_is_the_same_episode_and_one_on_another_day_is_another(f2):
    key = event(episodes=[("Argentina v England (round of 16)", "1998-06-30")])["key"]
    event(episodes=[("argentina  v  ENGLAND (Round of 16)", "1998-06-30"), ("Argentina v England (round of 16)",
                                                                           "1998-07-01")])
    assert [(n, aired) for _, n, _, aired in spots(key)] == [(1, "1998-06-30"), (2, "1998-07-01")]
    assert titles.event_episode(key, "Argentina v England (round of 16)", "1998-06-30") == (1, 1)
    assert titles.event_episode(key, "Argentina v England", "1998-06-30") is None


def test_an_event_episode_is_never_deleted_by_a_save(f2):
    key = event(episodes=[("A v B", "1998-06-30")])["key"]
    event(episodes=[])
    assert len(spots(key)) == 1


def test_requested_via_is_set_once_and_never_changed(f2):
    f2.show("tvmaze:1", requested_via="name", origin="requested")
    f2.show("tvmaze:1", requested_via="link")
    f2.show("tvmaze:1")
    assert titles.title("tvmaze:1")["requested_via"] == "name"
    f2.film("tmdb-film:1")
    assert titles.title("tmdb-film:1")["requested_via"] is None   # before the column, or not requested


def test_event_titles_finds_held_tournaments_by_name(f2):
    event(episodes=[("A v B", "1998-06-30")])
    event("event:1994-formula-one-world-championship", "1994 Formula One World Championship")
    assert [t["key"] for t in titles.event_titles("world cup")] == ["event:1998-fifa-world-cup"]
    assert titles.event_titles("FIFA")[0]["episodes"] == 1
    assert len(titles.event_titles()) == 2


def test_a_kind_never_changes(f2):
    event()
    with pytest.raises(ValueError, match="another kind"):
        titles.save({"key": "event:1998-fifa-world-cup", "kind": "show", "name": "x", "stamps": {"resolve": "1"}})


def test_a_request_is_recorded_and_kept_as_history_when_its_title_goes(f2):
    key = event(episodes=[("A v B", "1998-06-30")], origin="requested")["key"]
    copy_id = f2.place(key, f2.file("ab", "ab.mp4"), 1, 1, how="hand-link")
    rid = owner_requests.record("2026-11-08T10:00:00+00:00", "link", {"link": "ab", "kind": "event"}, key, copy_id,
                                "added")
    got = owner_requests.of_title(key)
    assert [(r["id"], r["via"], r["request"]["link"], r["copy_id"], r["outcome"]) for r in got] == [
        (rid, "link", "ab", copy_id, "added")]
    assert [r["id"] for r in owner_requests.since("2026-11-08T09:00:00+00:00")] == [rid]
    assert owner_requests.since("2026-11-08T11:00:00+00:00") == []
    assert titles.delete(key, force=True)
    assert owner_requests.of_title(key) == []
    kept = owner_requests.since("2026-01-01")
    assert [(r["id"], r["title_key"], r["copy_id"]) for r in kept] == [(rid, None, None)]


def test_a_request_needs_a_known_outcome_and_title(f2):
    key = event()["key"]
    with pytest.raises(ValueError, match="outcome"):
        owner_requests.record("2026-11-08", "link", {}, key, None, "maybe")
    with pytest.raises(KeyError):
        owner_requests.record("2026-11-08", "link", {}, "event:nothing", None, "added")
