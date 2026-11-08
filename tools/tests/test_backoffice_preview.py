"""The back office's preview (back-office design 3, task 6), the network stubbed: a listed show, a listed film with an
override (its worked-out value beside it), a stand-up special suggested as an event, an unlisted match reaching
preset 1's Sport channel; missing fields listed; an invalid value refused with its field; nothing written; a repeat
answered from the few minutes' cache."""
import json
from pathlib import Path

import pytest

from rewind.backoffice import api
from rewind.library import link_titles
from rewind.library.steps import resolve, tag
from rewind.store import connect, titles

DATA = Path(__file__).parent / "data"
SHOWS = json.loads((DATA / "tvmaze_shows.json").read_text(encoding="utf-8"))
MOVIES = json.loads((DATA / "tmdb_link_events.json").read_text(encoding="utf-8"))["movies"]
FILM = {"id": 879, "title": "Hook", "release_date": "1991-12-11", "genres": ["Adventure", "Family"],
        "origin_country": ["US"], "ratings": {"GB": "U"}, "keywords": [], "vote_count": 5000, "runtime": 142,
        "overview": "Peter Pan grows up."}
SPECIAL = {"id": 900, "title": "Jack Dee Live at the Bohemia Club", "release_date": "1992-12-25",
           "genres": ["Comedy"], "origin_country": ["GB"], "ratings": {}, "keywords": ["stand-up comedy"],
           "vote_count": 3, "runtime": 53, "overview": "Jack Dee's stand-up show, recorded live in London."}
BARE = {**FILM, "id": 880, "title": "Nowhere Film", "genres": [], "origin_country": [], "ratings": {}}


@pytest.fixture
def web(f2, monkeypatch):
    api._previews.clear()
    show = lambda i, refresh=False: SHOWS.get(str(i))  # noqa: E731
    for module in (resolve, link_titles, tag):
        monkeypatch.setattr(module, "tvmaze_show", show)
    monkeypatch.setattr(resolve, "tvmaze_search", lambda name, refresh=False: [])
    monkeypatch.setattr(resolve, "choose_tmdb", lambda *a, **k: None)
    movies = {**MOVIES, "879": FILM, "880": BARE, "900": SPECIAL}
    for module in (link_titles, tag):
        monkeypatch.setattr(module, "tmdb_movie", lambda i: movies.get(str(i)))
    monkeypatch.setattr(tag, "details", lambda t: movies.get(str(t["tmdb"])) if t["kind"] == "film" else None)
    monkeypatch.setattr(link_titles, "wikipedia", lambda *a, **k: None)
    monkeypatch.setattr(api, "hand_corrections", lambda: {})


SHOW = {"link": "https://archive.org/details/rd", "kind": "show", "listing": {"source": "tvmaze", "id": 368},
        "spot": {"season": 1, "episode": 2}}
HOOK = {"link": "https://archive.org/details/hook", "kind": "film", "listing": {"source": "tmdb-movie", "id": 879}}
MATCH = {"link": "https://archive.org/details/ea", "kind": "event", "title": "1998 FIFA World Cup",
         "spot": {"who": "Argentina v England (round of 16)", "date": "1998-06-30"},
         "labels": {"genres": ["Football"], "first_shown_on": "ITV", "countries": ["GB"]}}


def rows():
    conn = connect.connection()
    return [conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("titles", "episodes", "copies")]


def test_a_listed_show_with_its_episodes_labels_and_channels(web):
    status, got = api.post_preview(SHOW)
    assert status == 200
    assert (got["title"]["key"], got["title"]["kind"], got["title"]["held"]) == ("tvmaze:368", "show", False)
    assert got["spot"] == [1, 2] and {"season": 1, "number": 2} in [
        {"season": e["season"], "number": e["number"]} for e in got["episodes"]]
    assert got["labels"]["genres"] and got["labels"]["rating_shown"]
    assert got["channels"] and {"profile", "profile_name", "number", "name", "takes", "why"} <= set(got["channels"][0])
    assert all(c["takes"] is (c["why"] is None) for c in got["channels"])
    assert rows() == [0, 0, 0]   # nothing written


def test_an_override_comes_with_its_worked_out_value(web):
    form = {**HOOK, "labels": {"rating": "15"}, "overrides": {"rating": {"worked_out": "U", "owner": "15"}}}
    status, got = api.post_preview(form)
    assert status == 200
    assert (got["labels"]["rating"], got["worked_out"]["rating"]) == ("15", "U")
    assert got["missing"] == [] and got["suggested_kind"] is None


def test_a_stand_up_special_listed_as_a_film_is_suggested_as_an_event(web):
    status, got = api.post_preview({**HOOK, "listing": {"source": "tmdb-movie", "id": 900}})
    assert status == 200 and "Stand-up" in got["worked_out"]["genres"]
    assert got["suggested_kind"] == "event" and "stand-up" in got["suggested_why"]


def test_an_unlisted_match_reaches_preset_1s_sport_channel(web):
    status, got = api.post_preview(MATCH)
    assert status == 200 and got["missing"] == []
    assert got["episode"] == {"title": "Argentina v England (round of 16)", "aired": "1998-06-30"}
    sport = next(c for c in got["channels"] if c["profile"] == "preset_1" and c["name"] == "Sport")
    assert sport["takes"], sport
    turned = [c for c in got["channels"] if not c["takes"]]
    assert turned and all(c["why"] for c in turned)


def test_what_the_schedule_lacks_is_listed(web):
    status, got = api.post_preview({**HOOK, "listing": {"source": "tmdb-movie", "id": 880}})
    assert status == 200 and {"genres", "countries"} <= set(got["missing"])


@pytest.mark.parametrize("form, field", [
    ({**HOOK, "labels": {"rating": "R"}}, "rating"),
    ({**MATCH, "labels": {"genres": ["Football"], "first_shown_on": "ITV"}}, "countries"),
    ({**SHOW, "spot": {"season": 1}}, "episode"),
    ({**HOOK, "link": "https://youtube.com/x"}, "link"),
])
def test_an_invalid_value_is_refused_with_its_field(web, form, field):
    status, got = api.post_preview(form)
    assert status == 422 and field in [p["field"] for p in got["problems"]]


def test_a_spot_the_show_doesnt_list_is_a_problem_on_the_listing(web):
    status, got = api.post_preview({**SHOW, "spot": {"season": 9, "episode": 99}})
    assert status == 422 and got["problems"][0]["field"] == "listing"


def test_the_same_form_again_comes_from_the_cache(web, monkeypatch):
    api.post_preview(HOOK)
    monkeypatch.setattr(api.link_titles, "build", lambda *a: pytest.fail("built again"))
    assert api.post_preview(HOOK)[0] == 200


def test_a_held_title_is_marked_held(web):
    titles.save(link_titles.build(api.to_request(HOOK)[0], {}).title)
    assert api.post_preview(HOOK)[1]["title"]["held"] is True


def test_the_preview_is_routed():
    assert api.ROUTES[("POST", "/api/preview")] is api.post_preview


def test_a_show_can_be_previewed_before_its_episode_is_chosen(web):
    """The page chooses the episode from the list the preview brings; Save still needs one."""
    status, got = api.post_preview({**SHOW, "spot": None})
    assert status == 200 and got["spot"] is None and len(got["episodes"]) > 10
    assert api.post_save({**SHOW, "spot": None})[0] == 422


def test_the_channels_follow_their_films_setting(web):
    """An event never on a films-only channel; a film never on a films-off one."""
    _, event = api.post_preview(MATCH)
    _, film = api.post_preview(HOOK)
    family = lambda got: next(c for c in got["channels"] if c["profile"] == "preset_4" and c["name"] == "Family Films")  # noqa: E731
    assert (family(event)["takes"], family(event)["why"]) == (False, "films only")
    assert family(film)["why"] != "films only"
    corner = next(c for c in film["channels"] if c["profile"] == "preset_4" and c["name"] == "Brother's Corner")
    assert (corner["takes"], corner["why"]) == (False, "no films")


def test_a_title_can_be_previewed_before_any_link_is_given(web):
    """R7: the page starts from the listing; the link comes last (or a search finds the copies)."""
    status, got = api.post_preview({**HOOK, "link": ""})
    assert status == 200 and got["title"]["key"] == "tmdb-film:879"
    status, got = api.post_preview({**MATCH, "link": None})
    assert status == 200 and got["missing"] == []
    assert api.post_save({**HOOK, "link": ""})[0] == 422   # (Save still needs it)
