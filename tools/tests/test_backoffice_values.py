"""The values page's API (title-values design 5, task 8): a held title's labels, what the rules alone work out and the
owner's values; set, clear and notes, the title tagged again; a bad value refused by field; refused only while a
schema command runs."""
import socket

import pytest

from rewind.backoffice import api
from rewind.library.steps import tag
from rewind.store import connect, title_values, titles

DETAILS = {"genres": ["Comedy", "Sci-Fi & Fantasy"], "ratings": {"GB": "12"}, "vote_count": 468,
           "networks": ["BBC Two"], "origin_country": ["GB"], "keywords": ["sitcom"], "overview": "A sitcom."}


@pytest.fixture
def held(f2, monkeypatch):
    api._previews.clear()
    monkeypatch.setattr(tag, "details", lambda t: DETAILS)
    monkeypatch.setattr(tag, "tvmaze_show", lambda i: {"genres": ["Comedy"], "country": "GB"})
    monkeypatch.setattr(tag.listed, "entry_of", lambda title, *a, **k: {})
    f2.show(tmdb_id=326)
    tag.tag_stored("tvmaze:1")
    return "tvmaze:1"


def test_a_held_title_with_its_labels_worked_out_values_and_episodes(held):
    title_values.set(held, "rating", "15", note="the uncut tapes")
    tag.tag_stored(held)
    status, got = api.get_title({"key": held})
    assert status == 200
    assert (got["title"]["name"], got["title"]["kind"]) == ("Red Dwarf", "show")
    assert got["labels"]["rating"] == "15" and got["worked_out"]["rating"] == "12"   # the rules alone: TMDB's GB
    assert got["values"]["rating"] == {"value": "15", "source": "hand", "set_at": got["values"]["rating"]["set_at"],
                                       "note": "the uncut tapes", "from_request": False}
    assert [(e["season"], e["number"]) for e in got["episodes"]] == [(1, 1), (1, 2), (1, 3)]


def test_a_title_not_held_is_a_404(held):
    assert api.get_title({"key": "tvmaze:999"})[0] == 404
    assert api.post_title_values({"key": "tvmaze:999", "set": {"rating": "15"}})[0] == 404


def test_set_with_a_note_writes_it_and_tags_the_title_again(held):
    status, got = api.post_title_values({"key": held, "set": {"rating": "15", "audience": "adult"},
                                         "notes": {"rating": "the uncut tapes"}})
    assert status == 200 and got["labels"]["rating"] == "15" and got["labels"]["audience"] == "adult"
    assert titles.title(held)["labels"]["rating_source"] == "hand"
    assert title_values.details_of(held)["rating"]["note"] == "the uncut tapes"
    assert got["values"]["audience"]["source"] == "hand"


def test_clearing_a_value_puts_the_worked_out_one_back(held):
    api.post_title_values({"key": held, "set": {"rating": "15"}})
    status, got = api.post_title_values({"key": held, "clear": ["rating"]})
    assert status == 200 and got["labels"]["rating"] == "12" and "rating" not in got["values"]


def test_a_season_rating_and_a_special_rate_and_mark_the_episodes(held):
    status, got = api.post_title_values({"key": held, "set": {"seasons": {"1": {"rating": "15"}},
                                                              "special": {"1x3": True}}})
    assert status == 200
    assert {e["rating"] for e in got["episodes"]} == {"15"}
    assert [e["special"] for e in got["episodes"]] == [False, False, True]


def test_a_note_on_a_held_value_keeps_its_source(held):
    title_values.set(held, "genres", ["Sitcom"], "hand-link", None)
    status, got = api.post_title_values({"key": held, "notes": {"genres": "as the BBC listed it"}})
    assert status == 200 and got["values"]["genres"]["source"] == "hand-link"
    assert got["values"]["genres"]["note"] == "as the BBC listed it"


@pytest.mark.parametrize("body, field", [
    ({"set": {"rating": "R"}}, "rating"),
    ({"set": {"genres": ["Sitcm"]}}, "genres"),
    ({"set": {"wanted": False}}, "wanted"),
    ({"set": {"rating": "15"}, "clear": ["rating"]}, "rating"),
    ({"clear": ["tvmaze"]}, "tvmaze"),
    ({"notes": {"audience": "no value to note"}}, "audience"),
])
def test_a_bad_change_is_refused_by_field_and_nothing_written(held, body, field):
    before = titles.title(held)["labels"]
    status, got = api.post_title_values({"key": held, **body})
    assert status == 422 and got["problems"][0]["field"] == field
    assert title_values.all_values() == {} and titles.title(held)["labels"] == before


def test_refused_while_a_schema_command_runs(held):
    with connect.transaction() as conn:
        conn.execute("INSERT INTO run_locks (command, pid, host, since) VALUES ('migrate-schema', 1, ?, 'then')",
                     (socket.gethostname() + "-elsewhere",))
    status, got = api.post_title_values({"key": held, "set": {"rating": "15"}})
    assert status == 409 and got["holder"]["command"] == "migrate-schema"
    assert title_values.all_values() == {}


# ---------- the report: GET /api/titles ----------

@pytest.fixture
def several(held, f2):
    f2.show("tvmaze:2", "Blake's 7", episodes=((1, 1),))
    f2.film("tmdb-film:14433", "Zulu", year=1964, tmdb_id=14433, release_year=1964)
    f2.show("tvmaze:3", "Red Dwarf Smeg Ups", episodes=((1, 1),))
    return held


def test_the_report_is_every_held_title_by_name_with_its_labels(several):
    title_values.set("tvmaze:1", "rating", "15")
    status, got = api.get_titles({})
    assert status == 200
    assert [r["name"] for r in got["rows"]] == ["Blake's 7", "Red Dwarf", "Red Dwarf Smeg Ups", "Zulu"]
    rd = got["rows"][1]
    assert (rd["key"], rd["kind"], rd["copies"], rd["values"]) == ("tvmaze:1", "show", 0, ["rating"])
    assert rd["rating"] == "12" and rd["first_shown_on"] == "BBC Two"   # (as stored: tagged before the value was set)
    assert rd["genres"] and rd["subjects"] == []
    assert [r["kind"] for r in got["rows"]] == ["show", "show", "show", "film"]


def test_each_row_says_when_its_title_was_added_and_its_newest_copy_placed(several, f2):
    """Added is when it was requested, else when its first copy (still in use) was placed; worked out, not stored."""
    f2.place("tvmaze:2", f2.file("b7a", "a.mp4"), 1, 1, placed_at="2026-11-04T10:00:00+00:00")
    f2.place("tvmaze:2", f2.file("b7b", "b.mp4"), 1, 1, placed_at="2026-11-09T10:00:00+00:00")
    f2.show("tvmaze:4", "Bergerac", episodes=((1, 1),), origin="requested", requested_at="2026-11-10T08:00:00+00:00")
    rows = {r["name"]: r for r in api.get_titles({})[1]["rows"]}
    assert (rows["Blake's 7"]["added"], rows["Blake's 7"]["last_copy"]) == ("2026-11-04T10:00:00+00:00",
                                                                           "2026-11-09T10:00:00+00:00")
    assert (rows["Bergerac"]["added"], rows["Bergerac"]["last_copy"]) == ("2026-11-10T08:00:00+00:00", None)
    assert (rows["Zulu"]["added"], rows["Zulu"]["last_copy"]) == (None, None)


def test_after_the_watershed_is_set_through_the_page_and_shown_in_the_report(several):
    """retire-hand-lists R1.1, R5: the owner's value, saved like any other; the rules give false."""
    status, got = api.post_title_values({"key": "tvmaze:2", "set": {"after_watershed": True}, "clear": [],
                                         "notes": {}})
    assert status == 200 and got["values"]["after_watershed"]["value"] is True
    assert api.get_title({"key": "tvmaze:2"})[1]["worked_out"]["after_watershed"] is False
    rows = {r["key"]: r["after_watershed"] for r in api.get_titles({})[1]["rows"]}
    assert rows["tvmaze:2"] is True and rows["tvmaze:1"] is False
    assert api.post_title_values({"key": "tvmaze:2", "set": {"after_watershed": "yes"}, "clear": [],
                                  "notes": {}})[0] == 422
