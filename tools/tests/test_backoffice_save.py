"""The back office's save and replace (back-office design 2, 3, task 7), the network stubbed: a full save of each kind;
an invalid override refused; the write lock held by another command gives 409 and writes nothing; the lock taken for
the one save only; replace shows what would go without `confirm`, and deletes and saves with it; each save recorded
with its overrides."""
import json
import socket
from pathlib import Path

import pytest

from rewind.backoffice import api
from rewind.library import link_titles
from rewind.library.steps import find_links, link_check, resolve, tag
from rewind.services import link_request
from rewind.store import connect, copies, lock, owner_requests, titles

DATA = Path(__file__).parent / "data"
ITEMS = json.loads((DATA / "archive_link_events.json").read_text(encoding="utf-8"))
SHOWS = json.loads((DATA / "tvmaze_shows.json").read_text(encoding="utf-8"))
MOVIES = json.loads((DATA / "tmdb_link_events.json").read_text(encoding="utf-8"))["movies"]
FILM = {"id": 879, "title": "Hook", "release_date": "1991-12-11", "genres": ["Adventure", "Family"],
        "origin_country": ["US"], "ratings": {"GB": "U"}, "keywords": [], "vote_count": 5000, "runtime": 142,
        "overview": "Peter Pan grows up."}
OTHER_FILM = {**FILM, "id": 878, "title": "Hook, Line and Sinker", "release_date": "1969-01-01"}
ONE_VIDEO = lambda name: {"metadata": {"title": name, "mediatype": "movies", "language": "eng"},  # noqa: E731
                          "files": [{"name": f"{name}.mp4", "source": "original", "length": "1800"}]}


@pytest.fixture
def web(f2, monkeypatch):
    api._previews.clear()
    items = {**ITEMS, "red-dwarf-s01e02": ONE_VIDEO("red-dwarf-s01e02"), "hook-1991": ONE_VIDEO("hook-1991")}
    monkeypatch.setattr(link_request, "item", lambda i: find_links.item(i, fetch=lambda x: items.get(
        x, {"metadata": {}, "files": []})))
    real = link_check.check
    monkeypatch.setattr(link_check, "check", lambda f, at: real(f, at, probe=lambda i, n: "ok"))
    show = lambda i, refresh=False: SHOWS.get(str(i))  # noqa: E731
    for module in (resolve, link_titles, tag):
        monkeypatch.setattr(module, "tvmaze_show", show)
    monkeypatch.setattr(resolve, "tvmaze_search", lambda name, refresh=False: [])
    monkeypatch.setattr(resolve, "choose_tmdb", lambda *a, **k: None)
    movies = {**MOVIES, "879": FILM, "878": OTHER_FILM}
    for module in (link_titles, tag):
        monkeypatch.setattr(module, "tmdb_movie", lambda i: movies.get(str(i)))
    monkeypatch.setattr(tag, "details", lambda t: movies.get(str(t["tmdb"])) if t["kind"] == "film" else None)
    monkeypatch.setattr(link_titles, "wikipedia", lambda *a, **k: None)
    monkeypatch.setattr(api, "hand_corrections", lambda: {})


SHOW = {"link": "https://archive.org/details/red-dwarf-s01e02", "kind": "show",
        "listing": {"source": "tvmaze", "id": 368}, "spot": {"season": 1, "episode": 2}}
HOOK = {"link": "https://archive.org/details/hook-1991", "kind": "film", "listing": {"source": "tmdb-movie", "id": 879}}
SPECIAL = {"link": "https://archive.org/details/0708-1_202607", "kind": "event",
           "listing": {"source": "tmdb-movie", "id": 24491}, "labels": {"first_shown_on": "Channel 4"},
           "overrides": {"kind": {"worked_out": "film", "owner": "event"}}}
MATCH = {"link": "https://archive.org/details/holyfield-lewis-i", "kind": "event", "title": "Holyfield v Lewis",
         "spot": {"who": "Holyfield v Lewis I", "date": "1999-03-13"},
         "labels": {"genres": ["Boxing"], "first_shown_on": "Sky Box Office", "countries": ["GB"]}}


def rows():
    conn = connect.connection()
    return {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
            for t in ("titles", "episodes", "copies", "media_files", "owner_requests")}


@pytest.mark.parametrize("form, key, spot", [
    (SHOW, "tvmaze:368", [1, 2]),
    (HOOK, "tmdb-film:879", [None, None]),
    (SPECIAL, "event:billy-connolly-live-in-dublin-2002", [1, 1]),
    (MATCH, "event:holyfield-v-lewis", [1, 1]),
])
def test_a_full_save_of_each_kind(web, form, key, spot):
    status, got = api.post_save(form)
    assert status == 200, got
    assert (got["title_key"], got["spot"], got["outcome"]) == (key, spot, "added")
    assert titles.title(key) and len(copies.of_title(key)) == 1
    [kept] = owner_requests.of_title(key)
    assert kept["request"]["overrides"] == form.get("overrides", {})
    assert lock.holder() is None   # the write lock was for the one save only


def test_a_stand_up_special_saved_as_an_event_from_its_tmdb_film_listing(web):
    api.post_save(SPECIAL)
    t = titles.title("event:billy-connolly-live-in-dublin-2002")
    assert (t["kind"], t["tmdb_movie_id"], t["labels"]["first_shown_on"]) == ("event", 24491, "Channel 4")


def test_an_invalid_override_is_refused_and_nothing_written(web):
    before = rows()
    status, got = api.post_save({**HOOK, "labels": {"rating": "R"},
                                 "overrides": {"rating": {"worked_out": "U", "owner": "R"}}})
    assert status == 422 and "rating" in [p["field"] for p in got["problems"]]
    assert rows() == before


def test_the_lock_held_by_another_command_gives_409_and_writes_nothing(web):
    with connect.transaction() as conn:
        conn.execute("INSERT INTO run_locks (command, pid, host, since) VALUES ('migrate-schema', 1, ?, 'then')",
                     (socket.gethostname() + "-elsewhere",))
    before = rows()
    status, got = api.post_save(HOOK)
    assert status == 409 and got["holder"] == {"command": "migrate-schema", "since": "then"}
    assert rows() == before and lock.holder()["command"] == "migrate-schema"   # (not taken over, not released)


def test_a_wrong_titles_json_refuses_the_save(web, monkeypatch):
    monkeypatch.setattr(api, "hand_corrections", lambda: {"hook": {"rating": "R"}})
    status, got = api.post_save(HOOK)
    assert status == 422 and got["problems"][0]["field"] == "corrections"


def test_a_refusal_from_the_service_is_a_problem_to_show(web, monkeypatch):
    monkeypatch.setattr(link_check, "check", lambda f, at: {"playable": False, "checked_at": at, "fail_count": 1,
                                                            "dropped": True})
    status, got = api.post_save(HOOK)
    assert status == 422 and "doesn't play" in got["problems"][0]["message"] and lock.holder() is None


def test_replace_without_confirm_shows_what_would_go_and_deletes_nothing(web):
    api.post_save({**HOOK, "listing": {"source": "tmdb-movie", "id": 878}})   # the wrong film
    before = rows()
    status, got = api.post_replace({"replace": "tmdb-film:878", "form": HOOK})
    assert status == 200 and got["deleted"] is False
    assert (got["would_delete"]["name"], got["would_delete"]["copies"]) == ("Hook, Line and Sinker", 1)
    assert rows() == before


def test_replace_with_confirm_deletes_the_wrong_title_and_saves_the_right_one(web):
    api.post_save({**HOOK, "listing": {"source": "tmdb-movie", "id": 878}})
    status, got = api.post_replace({"replace": "tmdb-film:878", "form": HOOK, "confirm": True})
    assert status == 200 and got["title_key"] == "tmdb-film:879" and got["deleted"]["key"] == "tmdb-film:878"
    assert titles.title("tmdb-film:878") is None and titles.title("tmdb-film:879")
    assert len(copies.of_title("tmdb-film:879")) == 1
    assert [r["title_key"] for r in owner_requests.since("")] == [None, "tmdb-film:879"]   # the old one kept, detached


def test_replacing_a_title_with_itself_is_refused(web):
    api.post_save(HOOK)
    before = rows()
    status, got = api.post_replace({"replace": "tmdb-film:879", "form": HOOK, "confirm": True})
    assert status == 422 and "same title" in got["problems"][0]["message"] and rows() == before


def test_replacing_nothing_is_refused(web):
    assert api.post_replace({"replace": "tmdb-film:1", "form": HOOK})[0] == 422


def test_save_and_replace_are_routed():
    assert api.ROUTES[("POST", "/api/save")] is api.post_save
    assert api.ROUTES[("POST", "/api/replace")] is api.post_replace


def test_a_save_goes_ahead_while_another_command_runs(web, monkeypatch):
    """A long `loudness` or `request` run no longer refuses a save (write-lock R2.3): it's one short transaction."""
    with connect.transaction() as conn:
        conn.execute("INSERT INTO run_locks (command, pid, host, since) VALUES ('loudness', 1, ?, 'then')",
                     (socket.gethostname() + "-elsewhere",))
    status, got = api.post_save(HOOK)
    assert status == 200 and got["outcome"] == "added"
    assert [h["command"] for h in lock.holders()] == ["loudness"]   # (its guard left alone; the save took none)
