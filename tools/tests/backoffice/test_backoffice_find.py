"""The back office's first step, find (back-office R7.1, R7.2, task 18), with saved answers: a name found on TVmaze and
TMDB together, each with its kind; held titles marked (a TMDB film held as an event too); held titles no listing
matched; held events; nothing found said as searched, so the page can offer to add it manually."""
import json
from pathlib import Path

import pytest

from rewind.backoffice import api
from rewind.store import titles

DATA = Path(__file__).parent.parent / "data"
TV = json.loads((DATA / "tvmaze_searches.json").read_text(encoding="utf-8"))
FILMS = {**json.loads((DATA / "tmdb_film_searches.json").read_text(encoding="utf-8")),
         "Red Dwarf": [{"id": 555, "title": "Red Dwarf", "original_title": "Red Dwarf", "release_date": "1999-05-01"}]}


@pytest.fixture
def web(f2, monkeypatch):
    monkeypatch.setattr(api, "tvmaze_search", lambda name, refresh=False: TV.get(name, []))
    monkeypatch.setattr(api, "tmdb_search_movie", lambda q, year=None: FILMS.get(q, []))
    return f2


def test_a_name_on_both_services_comes_back_with_each_kind(web):
    status, got = api.get_find({"name": "Red Dwarf"})
    assert status == 200 and got["searched"] is True
    kinds = [(c["source"], c["id"], c["kind"]) for c in got["candidates"] if c["exact"]]
    assert ("tvmaze", 368, "show") in kinds and ("tmdb-movie", 555, "film") in kinds
    assert got["candidates"][0]["exact"] and got["candidates"][0]["years"][0] == 1988   # exact first, oldest first


def test_shows_come_before_films(web, monkeypatch):
    """TMDB lists a show's specials as films, and older films of the same name sorted above the show itself."""
    monkeypatch.setitem(FILMS, "Red Dwarf", [
        {"id": 1, "title": "Red Dwarf", "original_title": "Red Dwarf", "release_date": "1950-01-01"},
        {"id": 2, "title": "Red Dwarf: Smeg Ups", "original_title": "Red Dwarf: Smeg Ups", "release_date": "1980-01-01"}])
    _, got = api.get_find({"name": "Red Dwarf"})
    assert [(c["source"], c["id"]) for c in got["candidates"]] == [("tvmaze", 368), ("tmdb-movie", 1),
                                                                  ("tmdb-movie", 2)]


def test_a_show_whose_listed_name_holds_the_name_is_found(web, monkeypatch):
    """TVmaze lists Andromeda as "Gene Roddenberry's Andromeda": find offers it, loose (a request still wouldn't)."""
    monkeypatch.setitem(TV, "Andromeda", [
        {"id": 486, "name": "Gene Roddenberry's Andromeda", "premiered": "2000-10-02", "ended": "2005-05-13"},
        {"id": 9, "name": "Andromedan Tales", "premiered": "1999-01-01", "ended": "1999-12-31"}])
    _, got = api.get_find({"name": "Andromeda", "year": "2000"})
    assert [(c["id"], c["kind"], c["exact"]) for c in got["candidates"]] == [(486, "show", False)]
    from rewind.library.steps import resolve
    assert resolve.show_candidates("Andromeda", (2000, 2000), lambda n: TV["Andromeda"]) == []


def test_a_show_tvmaze_found_by_another_name_is_found_when_it_shares_a_word(web, monkeypatch):
    """TVmaze answers "Thomas the Tank Engine" with "Thomas & Friends" (by its other names): find offers it, loose;
    sharing only a function word ("The Tank") is not enough, and a request still wouldn't take it."""
    monkeypatch.setitem(TV, "Thomas the Tank Engine", [
        {"id": 1300, "name": "Thomas & Friends", "premiered": "1984-10-09", "ended": "2021-01-01"},
        {"id": 7, "name": "The Engine of the Night", "premiered": "1990-01-01", "ended": "1990-12-31"}])
    _, got = api.get_find({"name": "Thomas the Tank Engine"})
    assert [(c["id"], c["kind"], c["exact"]) for c in got["candidates"]] == [(1300, "show", False), (7, "show", False)]
    monkeypatch.setitem(TV, "Thomas the Tank Engine", [
        {"id": 8, "name": "Of the Sea", "premiered": "1990-01-01", "ended": "1990-12-31"}])
    _, got = api.get_find({"name": "Thomas the Tank Engine"})
    assert got["candidates"] == []
    from rewind.library.steps import resolve
    assert resolve.show_candidates("Thomas the Tank Engine", None, lambda n: [
        {"id": 1300, "name": "Thomas & Friends", "premiered": "1984-10-09", "ended": "2021-01-01"}]) == []


def test_a_film_whose_title_holds_the_name_is_found(web, monkeypatch):
    """TMDB lists "The Fool of the World and the Flying Ship": find offers it for "Fool of the World", loose; a
    request still wouldn't take it."""
    ship = {"id": 61, "title": "The Fool of the World and the Flying Ship",
            "original_title": "The Fool of the World and the Flying Ship", "release_date": "1990-09-28"}
    other = {"id": 62, "title": "The Flying Ship", "original_title": "The Flying Ship", "release_date": "1979-12-25"}
    monkeypatch.setitem(FILMS, "Fool of the World", [ship, other])
    _, got = api.get_find({"name": "Fool of the World"})
    assert [(c["id"], c["kind"], c["exact"]) for c in got["candidates"]] == [(61, "film", False)]
    from rewind.library.steps import resolve
    assert resolve.film_candidates("Fool of the World", None, lambda q: [ship, other]) == []


def test_held_titles_are_marked_with_their_copies(web):
    web.show(key="tvmaze:368", name="Red Dwarf")
    web.place("tvmaze:368", web.file("rd1", "a.mp4"), 1, 1)
    web.film(key="tmdb-film:14433", name="Zulu", year=1964)
    _, got = api.get_find({"name": "Red Dwarf"})
    show = next(c for c in got["candidates"] if c["id"] == 368)
    assert (show["held"], show["copies"]) == ("tvmaze:368", 1)
    _, zulu = api.get_find({"name": "Zulu", "year": "1964"})
    assert [(c["id"], c["held"]) for c in zulu["candidates"]] == [(14433, "tmdb-film:14433")]


def test_a_tmdb_film_held_as_an_event_is_marked_as_the_event(web):
    titles.save({"key": "event:red-dwarf-1999", "kind": "event", "name": "Red Dwarf", "year": 1999,
                 "tmdb_movie_id": 555, "stamps": {"resolve": "1"}, "episodes": [{"title": "Red Dwarf",
                                                                                  "aired": "1999-05-01"}]})
    _, got = api.get_find({"name": "Red Dwarf"})
    film = next(c for c in got["candidates"] if c["id"] == 555)
    assert (film["held"], film["kind"]) == ("event:red-dwarf-1999", "event")


def test_held_titles_no_listing_matched_are_listed_and_events_too(web):
    web.show(key="name:red dwarf smeg ups", name="Red Dwarf Smeg Ups", tvmaze_id=None)
    titles.save({"key": "event:red-dwarf-night", "kind": "event", "name": "Red Dwarf Night", "year": 1998,
                 "stamps": {"resolve": "1"}, "episodes": [{"title": "Red Dwarf Night", "aired": "1998-02-14"}]})
    _, got = api.get_find({"name": "red dwarf"})
    assert [(h["key"], h["kind"]) for h in got["held"]] == [("name:red dwarf smeg ups", "show")]
    assert [e["key"] for e in got["events"]] == ["event:red-dwarf-night"]


def test_nothing_found_is_said_as_searched(web):
    assert api.get_find({"name": "Nowhere Programme"}) == (200, {"candidates": [], "held": [], "events": [],
                                                                  "searched": True})


def test_a_short_name_asks_nothing(web):
    assert api.get_find({"name": "R"})[1]["searched"] is False


def test_find_is_routed():
    assert api.ROUTES[("GET", "/api/find")] is api.get_find
