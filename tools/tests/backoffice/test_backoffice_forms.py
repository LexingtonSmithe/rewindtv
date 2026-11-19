"""The back office's form and the request it becomes (back-office design 2, 3, task 4): each kind's form turned into a
request; a missing required field and a bad date refused with their field; and back again."""
import json

import pytest

from rewind.backoffice.forms import from_request, problems_json, rules, to_request
from rewind.config import ROOT
from rewind.library.link_requests import LinkRequest, Listing, Spot, check

SHOW = {"link": "https://archive.org/details/red-dwarf-s01e02", "kind": "show",
        "listing": {"source": "tvmaze", "id": "368"}, "spot": {"season": "1", "episode": "2"}}
FILM = {"link": "https://archive.org/download/hook-1991/Hook.mp4", "kind": "film",
        "listing": {"source": "tmdb-movie", "id": 879}}
SPECIAL = {"link": "0708-1_202607", "kind": "event", "listing": {"source": "tmdb-movie", "id": 24491},
           "labels": {"first_shown_on": "Channel 4"}, "overrides": {"kind": {"worked_out": "film", "owner": "event"}}}
MATCH = {"link": "https://archive.org/details/holyfield-lewis-i", "kind": "event", "listing": None,
         "title": " Holyfield v Lewis ", "spot": {"season": "", "episode": None, "who": "Holyfield v Lewis I",
                                                  "date": "1999-03-13"},
         "labels": {"genres": ["Boxing"], "first_shown_on": "Sky One", "countries": ["GB"], "rating": "",
                    "year": "1999"}, "wikipedia": "  "}
LOOKUPS = {"title_kinds": ["show", "film", "segment", "event"],
           "first_shown_on_channels": ["BBC One", "ITV", "Channel 4", "Sky One", "Other"], "countries": ["GB"],
           "ratings": ["U", "PG", "12", "15", "18"], "audiences": ["family", "adult"],
           "formats": ["series", "one-off"]}


def test_a_show_episode_form_becomes_a_request():
    r, problems = to_request(SHOW)
    assert problems == []
    assert r == LinkRequest(link=SHOW["link"], identifier="red-dwarf-s01e02", file=None, kind="show",
                            listing=Listing("tvmaze", 368), spot=Spot(season=1, episode=2))


def test_a_film_form_takes_the_file_its_download_link_names():
    r, _ = to_request(FILM)
    assert (r.identifier, r.file, r.listing, r.spot) == ("hook-1991", "Hook.mp4", Listing("tmdb-movie", 879), None)


def test_a_file_picked_in_the_form_wins():
    r, _ = to_request({**FILM, "file": "Hook.ia.mp4"})
    assert r.file == "Hook.ia.mp4"


def test_a_stand_up_special_form_keeps_its_override():
    r, _ = to_request(SPECIAL)
    assert (r.kind, r.identifier, r.overrides) == ("event", "0708-1_202607",
                                                   {"kind": {"worked_out": "film", "owner": "event"}})
    assert r.spot is None and r.labels == {"first_shown_on": "Channel 4"}


def test_an_unlisted_match_form_is_trimmed_and_its_blanks_left_out():
    r, _ = to_request(MATCH)
    assert (r.title, r.listing, r.wikipedia) == ("Holyfield v Lewis", None, None)
    assert r.spot == Spot(who="Holyfield v Lewis I", date="1999-03-13")
    assert r.labels == {"genres": ["Boxing"], "first_shown_on": "Sky One", "countries": ["GB"], "year": 1999}


@pytest.mark.parametrize("form", [SHOW, FILM, SPECIAL, MATCH])
def test_every_kinds_request_passes_the_lookup_checks(form):
    assert check(to_request(form)[0], LOOKUPS) == []


def fields(form):
    return sorted(p.field for p in rules(form))


@pytest.mark.parametrize("form, want", [
    ({**SHOW, "link": ""}, ["link"]),
    ({**SHOW, "link": "https://youtube.com/x"}, ["link"]),
    ({**SHOW, "kind": "tape"}, ["kind"]),
    ({**SHOW, "listing": None}, ["listing"]),
    ({**SHOW, "listing": {"source": "tvmaze", "id": "abc"}}, ["listing"]),
    ({**SHOW, "spot": {"season": "1"}}, ["episode"]),
    ({**SHOW, "spot": {"season": "one", "episode": "2"}}, ["season"]),
    ({**FILM, "listing": None}, ["listing"]),
    ({**MATCH, "title": "  "}, ["title"]),
    ({**MATCH, "spot": None}, ["date", "who"]),
    ({**MATCH, "spot": {**MATCH["spot"], "date": "13/03/1999"}}, ["date"]),
    ({**MATCH, "spot": {**MATCH["spot"], "date": "1999-02-30"}}, ["date"]),
    ({**MATCH, "labels": {**MATCH["labels"], "year": "1850"}}, ["year"]),
    ({**MATCH, "labels": {**MATCH["labels"], "year": "nineteen"}}, ["year"]),
])
def test_a_missing_field_or_bad_value_is_refused_with_its_field(form, want):
    assert fields(form) == want
    request, problems = to_request(form)
    assert request is None and problems


def test_a_form_that_isnt_an_object_says_what_to_fill_in():
    assert fields(None) == ["kind", "link"]


def test_a_request_goes_back_to_the_same_form():
    for form in (SHOW, FILM, SPECIAL, MATCH):
        r, _ = to_request(form)
        assert to_request(from_request(r))[0] == r


def test_problems_as_the_api_answers_them():
    assert problems_json(rules({**FILM, "listing": None})) == [{"field": "listing", "message": "choose a listing"}]


SHARED = json.loads((ROOT / "web" / "backoffice" / "rules-cases.json").read_text(encoding="utf-8"))["cases"]


@pytest.mark.parametrize("case", SHARED, ids=[c["name"] for c in SHARED])
def test_the_rules_match_the_page_case_for_case(case):
    """rules-cases.json is run by the page's rules.test.ts too: the page and the server can't drift."""
    got = rules(case["form"])
    assert sorted(p.field for p in got) == case["fields"]
    if "messages" in case:
        assert [p.message for p in got] == case["messages"]
