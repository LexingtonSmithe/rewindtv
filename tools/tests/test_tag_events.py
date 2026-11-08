"""tag learns event (link-request design 8, task 11): a listed stand-up special is tagged from its TMDB details as
an event; an unlisted match from the owner's values, its rating and audience guessed; the owner's request values
win over titles.json, are kept through a later tag, and a clash between them is listed in the tag report."""
import json
from pathlib import Path

import pytest

from rewind.library import tag_report
from rewind.library.steps import tag
from rewind.store import owner_requests, titles

MOVIES = json.loads((Path(__file__).parent / "data" / "tmdb_link_events.json").read_text(encoding="utf-8"))["movies"]
NOTHING = {"details": {}, "tvmaze": {}, "programme": {}}


@pytest.fixture
def tmdb(monkeypatch):
    monkeypatch.setattr(tag, "tmdb_movie", lambda movie_id: MOVIES.get(str(movie_id)))
    monkeypatch.setattr(tag.listed, "entry_of", lambda title, *a, **k: {})


def event(f2, key, name, year, episodes, **fields):
    titles.save({"key": key, "kind": "event", "name": name, "year": year, "stamps": {"resolve": "1"},
                 "episodes": [{"title": who, "aired": aired} for who, aired in episodes], **fields})
    for n in range(1, len(episodes) + 1):
        ident = f"{key.split(':')[1]}-{n}"
        f2.place(key, f2.file(ident, f"{ident}.mp4", duration=3600.0), 1, n, how="hand-link")
    return key


def asked(key, labels, **request):
    owner_requests.record("2026-11-08T12:00:00+00:00", "link", {"labels": labels, **request}, key, None, "added")


def sources(labels):
    return {"genres": {g["source"] for g in labels["genres"]}, "countries": {c["source"] for c in labels["countries"]},
            **{k: labels[f"{k}_source"] for k in ("rating", "audience", "first_shown_on", "format")}}


def test_a_listed_stand_up_special_is_tagged_from_its_tmdb_details_as_an_event(f2, tmdb):
    key = event(f2, "event:billy-connolly-live-in-dublin-2002", "Billy Connolly: Live in Dublin 2002", 2002,
                [("Billy Connolly: Live in Dublin 2002", "2002-02-10")], tmdb_movie_id=24491, matched="hand")
    asked(key, {"first_shown_on": "Channel 4"}, overrides={"kind": {"worked_out": "film", "owner": "event"}})
    got = tag.tag_stored(key, hand_map={})["labels"]
    assert got["format"] == "one-off"
    assert got["first_shown_on"] == "Channel 4" and got["first_shown_on_source"] == "hand"   # an override: hand
    assert [c["name"] for c in got["countries"]] == ["GB"] and sources(got)["countries"] == {"listings"}
    assert {g["name"] for g in got["genres"] if g["role"] == "genre"} & {"Comedy", "Stand-up"}
    assert got["rating_source"] == "guess"   # TMDB has only a US "NR"
    stored = titles.title(key)
    assert stored["stamps"]["tag"] == tag.TAG_VERSION
    assert stored["renown"]["tmdb_votes"] == 10


def test_an_unlisted_match_takes_the_owners_values_with_rating_and_audience_guessed(f2, tmdb):
    key = event(f2, "event:1998-fifa-world-cup", "1998 FIFA World Cup", 1998,
                [("England v Tunisia (group G)", "1998-06-15"), ("Argentina v England (round of 16)", "1998-06-30")])
    asked(key, {"genres": ["Football"], "first_shown_on": "ITV", "countries": ["GB"]})
    got = tag.tag_stored(key, hand_map={})["labels"]
    assert [g["name"] for g in got["genres"]] == ["Football"]
    assert (got["first_shown_on"], [c["name"] for c in got["countries"]]) == ("ITV", ["GB"])
    assert (got["rating"], got["rating_source"], got["audience"], got["audience_source"]) == ("U", "guess", "family",
                                                                                                "guess")
    assert got["format"] == "series"   # two matches
    assert sources(got) == {"genres": {"hand-link"}, "countries": {"hand-link"}, "rating": "guess",
                            "audience": "guess", "first_shown_on": "hand-link", "format": "words"}


def test_a_single_unlisted_night_is_a_one_off_and_a_rating_given_is_kept(f2, tmdb):
    key = event(f2, "event:holyfield-v-lewis", "Holyfield v Lewis", 1999, [("Holyfield v Lewis I", "1999-03-13")])
    asked(key, {"genres": ["Boxing"], "first_shown_on": "Sky One", "countries": ["GB"], "rating": "15",
                "audience": "adult"})
    got = tag.tag_stored(key, hand_map={})["labels"]
    assert got["format"] == "one-off"
    assert (got["rating"], got["rating_source"], got["audience"], got["audience_source"]) == ("15", "hand-link",
                                                                                                "adult", "hand-link")


def test_the_owners_override_is_kept_through_a_later_tag_and_beats_titles_json(f2, tmdb):
    f2.show()
    asked("tvmaze:1", {"rating": "15", "first_shown_on": "BBC One"})
    hand_map = {"red dwarf": {"rating": "PG", "genres": ["Sitcom"]}}
    for _ in range(2):   # tagged, then tagged again catalogue-wide: the request's values still win
        got = tag.tag_stored("tvmaze:1", gathered=NOTHING, hand_map=hand_map)["labels"]
        assert (got["rating"], got["rating_source"]) == ("15", "hand")
        assert got["first_shown_on"] == "BBC One"
        assert [g["name"] for g in got["genres"]] == ["Sitcom"]   # a field the request didn't set: the file's


def test_a_clash_between_titles_json_and_a_request_is_listed(f2, tmdb, tmp_path):
    f2.show()
    asked("tvmaze:1", {"rating": "15", "genres": ["Sitcom"]})
    hand_map = {"red dwarf": {"rating": "PG", "genres": ["Sitcom"], "audience": "adult"}}
    rows = {"tvmaze:1": owner_requests.of_title("tvmaze:1")}
    show = {"key": "tvmaze:1", "kind": "show", "name": "Red Dwarf", "year": 1988}
    assert tag.request_clashes([show], hand_map, rows) == {"tvmaze:1": [("rating", "PG", "15")]}   # same genres: fine
    tag_report.write_report([{**show, "genres": ["Sitcom"], "episodes": []}], tmp_path / "tags.md",
                            tag.request_clashes([show], hand_map, rows))
    text = (tmp_path / "tags.md").read_text(encoding="utf-8")
    assert "titles.json values your requests override (1)" in text
    assert "Red Dwarf (1988): rating 'PG' in titles.json, '15' asked for" in text


def test_with_request_lays_the_owners_values_over_the_file():
    merged, clashes = tag.with_request({"genres+": ["Satire"], "rating": "PG", "tvmaze": 7},
                                       {"genres": ["Stand-up"], "rating": "PG"})
    assert merged == {"genres": ["Stand-up"], "rating": "PG", "tvmaze": 7}
    assert clashes == [("genres", {"genres+": ["Satire"]}, ["Stand-up"])]


def test_requested_values_takes_the_label_fields_a_later_request_winning():
    rows = [{"request": {"labels": {"rating": "PG", "year": 1999, "genres": ["Football"]}}},
            {"request": {"labels": {"rating": "12"}}}]
    assert tag.requested_values(rows) == {"rating": "12", "genres": ["Football"]}
