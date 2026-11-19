"""tag learns event (link-request design 8, task 11): a listed stand-up special is tagged from its TMDB details as
an event; an unlisted match from the owner's values, its rating and audience guessed; the owner's values (the
`title_values` table) are kept through a later tag and tag as a hand entry did."""
import json
from pathlib import Path

import pytest

from rewind.library import title_values
from rewind.library.steps import tag
from rewind.store import owner_requests, titles

MOVIES = json.loads((Path(__file__).parent.parent / "data" / "tmdb_link_events.json").read_text(encoding="utf-8"))["movies"]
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


def asked(key, labels, source="hand-link", **request):
    """The owner's request kept, and its values written as the save writes them (title-values R4.1)."""
    request_id = owner_requests.record("2026-11-08T12:00:00+00:00", "link", {"labels": labels, **request}, key, None,
                                       "added")
    title_values.write(key, labels, source, request_id)


def sources(labels):
    return {"genres": {g["source"] for g in labels["genres"]}, "countries": {c["source"] for c in labels["countries"]},
            **{k: labels[f"{k}_source"] for k in ("rating", "audience", "first_shown_on", "format")}}


def test_a_listed_stand_up_special_is_tagged_from_its_tmdb_details_as_an_event(f2, tmdb):
    key = event(f2, "event:billy-connolly-live-in-dublin-2002", "Billy Connolly: Live in Dublin 2002", 2002,
                [("Billy Connolly: Live in Dublin 2002", "2002-02-10")], tmdb_movie_id=24491, matched="hand")
    asked(key, {"first_shown_on": "Channel 4"}, "hand", overrides={"kind": {"worked_out": "film", "owner": "event"}})
    got = tag.tag_stored(key)["labels"]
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
    got = tag.tag_stored(key)["labels"]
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
    got = tag.tag_stored(key)["labels"]
    assert got["format"] == "one-off"
    assert (got["rating"], got["rating_source"], got["audience"], got["audience_source"]) == ("15", "hand-link",
                                                                                                "adult", "hand-link")


def test_the_owners_values_are_kept_through_a_later_tag(f2, tmdb):
    f2.show()
    asked("tvmaze:1", {"rating": "15", "first_shown_on": "BBC One", "genres": ["Sitcom"]}, source="hand")
    for _ in range(2):   # tagged, then tagged again catalogue-wide: the owner's values still win
        got = tag.tag_stored("tvmaze:1", gathered=NOTHING)["labels"]
        assert (got["rating"], got["rating_source"]) == ("15", "hand")
        assert got["first_shown_on"] == "BBC One"
        assert [g["name"] for g in got["genres"]] == ["Sitcom"]


def test_a_stored_value_tags_as_the_same_value_given_by_hand_did(f2, tmdb):
    """Title-values R1.3: the table entry is the shape of the old titles.json entry, and tags the same."""
    f2.show()
    entry = {"rating": "PG", "genres+": ["Satire"], "seasons": {"1": {"rating": "15"}}, "audience": "adult"}
    by_hand = tag.tag_title(titles.title("tvmaze:1"), NOTHING, [], dict(entry))["labels"]
    asked("tvmaze:1", entry, source="hand")
    stored = tag.tag_stored("tvmaze:1", gathered=NOTHING)["labels"]
    assert stored == by_hand
