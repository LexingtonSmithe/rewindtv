"""Making the title for a request by link (link-request design 7 and 10, task 12), the network stubbed: each kind
built; a held title loaded, not rebuilt; an event found by its tournament's name; a second request for the same
match the same episode; Wikipedia found and not found, refusing nothing. Nothing is written."""
import json
from pathlib import Path

import pytest

from rewind.library import link_titles
from rewind.library.link_requests import LinkRequest, Listing, Spot
from rewind.library.steps import resolve, tag
from rewind.library.steps.find_links import Divert
from rewind.store import titles

DATA = Path(__file__).parent / "data"
SHOWS = json.loads((DATA / "tvmaze_shows.json").read_text(encoding="utf-8"))
MOVIES = json.loads((DATA / "tmdb_link_events.json").read_text(encoding="utf-8"))["movies"]
FILM = {"id": 879, "title": "Hook", "release_date": "1991-12-11", "genres": ["Adventure", "Fantasy", "Family"],
        "origin_country": ["US"], "ratings": {"GB": "U"}, "keywords": [], "vote_count": 5000, "runtime": 142,
        "overview": "Peter Pan grows up."}
WIKI = {"Red Dwarf": {"summary": "A British sitcom.", "link": "https://en.wikipedia.org/wiki/Red_Dwarf"}}


@pytest.fixture
def web(f2, monkeypatch):
    asked = []

    def show(i, refresh=False):
        asked.append(("tvmaze", int(i)))
        return SHOWS.get(str(i))

    monkeypatch.setattr(resolve, "tvmaze_show", show)
    monkeypatch.setattr(resolve, "tvmaze_search", lambda name, refresh=False: [])
    monkeypatch.setattr(resolve, "choose_tmdb", lambda *a, **k: None)
    monkeypatch.setattr(link_titles, "tvmaze_show", show)
    monkeypatch.setattr(tag, "tvmaze_show", show)
    movies = {**MOVIES, "879": FILM}
    for module in (link_titles, tag):
        monkeypatch.setattr(module, "tmdb_movie", lambda i: movies.get(str(i)))
    monkeypatch.setattr(tag, "details", lambda t: movies.get(str(t["tmdb"])) if t["kind"] == "film" else None)
    monkeypatch.setattr(link_titles, "wikipedia", lambda name, year=None, hint="": WIKI.get(name))
    return asked


def request(**f):
    base = dict(link="https://archive.org/details/up1", identifier="up1", file="a.mp4")
    return LinkRequest(**{**base, **f})


SHOW = dict(kind="show", listing=Listing("tvmaze", 368), spot=Spot(season=1, episode=2))
CONNOLLY = dict(kind="event", listing=Listing("tmdb-movie", 24491), labels={"first_shown_on": "Channel 4"})
MATCH = dict(kind="event", title="1998 FIFA World Cup", spot=Spot(who="Argentina v England (round of 16)",
                                                                 date="1998-06-30"),
             labels={"genres": ["Football"], "first_shown_on": "ITV", "countries": ["gb"]})


def test_a_listed_show_is_built_from_tvmaze_with_its_episodes_and_the_spot(web):
    built = link_titles.build(request(**SHOW), {})
    t = built.title
    assert (t["key"], t["kind"], t["name"], t["tvmaze_id"]) == ("tvmaze:368", "show", "Red Dwarf", 368)
    assert built.spot == (1, 2) and not built.held and built.episode is None
    assert (1, 2) in {(e["season_number"], e["episode_number"]) for e in t["episodes"]}
    assert (t["origin"], t["requested_via"], t["requested_as"]) == ("requested", "link", "red dwarf")
    assert t["labels"]["genres"] and t["labels"]["rating"] and t["stamps"]["tag"] == tag.TAG_VERSION
    assert t["wikipedia_link"] == "https://en.wikipedia.org/wiki/Red_Dwarf"
    assert titles.title("tvmaze:368") is None   # nothing written


def test_a_spot_the_show_doesnt_list_is_refused(web):
    assert link_titles.build(request(**{**SHOW, "spot": Spot(season=9, episode=99)}), {}) == Divert(
        "Red Dwarf has no episode 9x99 listed")


def test_a_held_show_is_loaded_not_rebuilt(web, f2, monkeypatch):
    f2.show(key="tvmaze:368", name="Red Dwarf", episodes=((1, 1), (1, 2)), origin="discovered")

    def rebuilt(*a, **k):
        raise AssertionError("a held show is loaded, not resolved again")
    monkeypatch.setattr(link_titles, "match_one", rebuilt)
    built = link_titles.build(request(**SHOW), {})
    assert built.held and built.title["origin"] == "discovered"   # keeps its own provenance (R3.4)
    assert len(built.title["episodes"]) == 2   # the held listing, not TVmaze's 70-odd


def test_a_film_is_pinned_on_its_tmdb_id(web):
    built = link_titles.build(request(kind="film", listing=Listing("tmdb-movie", 879)), {})
    t = built.title
    assert (t["key"], t["kind"], t["name"], t["year"], t["tmdb_id"]) == ("tmdb-film:879", "film", "Hook", 1991, 879)
    assert t["labels"]["rating"] == "U" and built.spot is None and built.missing == []


def test_a_listed_stand_up_special_is_an_event_with_the_special_as_its_episode(web):
    built = link_titles.build(request(**CONNOLLY), {})
    t = built.title
    assert (t["key"], t["kind"], t["tmdb_movie_id"]) == ("event:billy-connolly-live-in-dublin-2002", "event",
                                                          24491)
    assert built.episode == {"title": "Billy Connolly: Live in Dublin 2002", "aired": "2002-02-10"}
    assert t["labels"]["format"] == "one-off" and t["labels"]["first_shown_on"] == "Channel 4"
    assert built.missing == []


def test_an_unlisted_event_takes_the_requests_labels_and_is_found_by_its_name_next_time(web, f2):
    built = link_titles.build(request(**MATCH), {})
    t = built.title
    assert (t["key"], t["year"]) == ("event:1998-fifa-world-cup", 1998)
    assert [g["name"] for g in t["labels"]["genres"]] == ["Football"]
    assert [c["name"] for c in t["labels"]["countries"]] == ["GB"]   # stored upper-case
    assert (t["labels"]["rating"], t["labels"]["rating_source"]) == ("U", "guess")
    titles.save(t)   # (what the service does)
    again = link_titles.build(request(**{**MATCH, "spot": Spot(who="England v Tunisia (group G)",
                                                               date="1998-06-15")}), {})
    assert again.held and again.title["key"] == "event:1998-fifa-world-cup"
    assert [e["title"] for e in again.title["episodes"]] == ["Argentina v England (round of 16)",
                                                             "England v Tunisia (group G)"]


def test_a_second_request_for_the_same_match_is_the_same_episode(web):
    titles.save(link_titles.build(request(**MATCH), {}).title)
    same = link_titles.build(request(**{**MATCH, "spot": Spot(who="argentina v ENGLAND (Round of 16)",
                                                              date="1998-06-30")}), {})
    assert len(same.title["episodes"]) == 1


def test_wikipedia_not_found_refuses_nothing(web, monkeypatch):
    def down(*a, **k):
        raise OSError("no connection")
    monkeypatch.setattr(link_titles, "wikipedia", down)
    built = link_titles.build(request(**SHOW), {})
    assert isinstance(built, link_titles.Built) and "wikipedia_link" not in built.title


def test_an_article_named_in_the_form_is_the_link(web):
    built = link_titles.build(request(**CONNOLLY, wikipedia="https://en.wikipedia.org/wiki/Billy_Connolly"), {})
    assert built.title["wikipedia_link"] == "https://en.wikipedia.org/wiki/Billy_Connolly"


def test_what_the_schedule_lacks_is_said(web):
    lacking = {**MATCH, "labels": {"genres": ["Football"], "first_shown_on": "ITV"}}   # no countries
    assert link_titles.build(request(**lacking), {}).missing == ["countries"]


def test_a_listing_service_not_answering_is_a_divert(web, monkeypatch):
    def down(i):
        raise link_titles.Unavailable("TMDB is down")
    monkeypatch.setattr(link_titles, "tmdb_movie", down)
    got = link_titles.build(request(kind="film", listing=Listing("tmdb-movie", 879)), {})
    assert isinstance(got, Divert) and "isn't answering" in got.reason


def test_event_keys_are_slugged_names():
    assert link_titles.event_key("1998 FIFA World Cup") == "event:1998-fifa-world-cup"
    assert link_titles.event_key("Billy Connolly: Live in Dublin", 2002) == "event:billy-connolly-live-in-dublin-2002"
    assert link_titles.event_key("Live in Dublin 2002", 2002) == "event:live-in-dublin-2002"
