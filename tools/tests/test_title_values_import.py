"""Migration 18, the move (title-values design 6): titles.json's entries and the owner's request values into
`title_values` and `name_pins`, through the library step migrate-schema is given as a hook."""
import json

import pytest

from rewind.library import corrections
from rewind.library.steps import tag
from rewind.library.steps import title_values_import as move
from rewind.store import owner_requests, title_values, titles
from rewind.store.connect import connection, transaction

NOTHING = {"details": {}, "tvmaze": {}, "programme": {}}
FILE = {
    "_help": ["a note for whoever edits the file"],
    "Red Dwarf": {"rating": "PG", "genres+": ["Satire"], "countries": "GB", "tvmaze": 368, "_why": "series 1 is mild"},
    "Zulu (1964)": {"rating": "PG", "tmdb": 14433},
    "The Queen's Nose": {"wanted": False},
    "Nothing We Hold": {"rating": "15", "audience": "adult"},
}


@pytest.fixture
def held(f2, monkeypatch, tmp_path):
    """Red Dwarf and Zulu held; titles.json pointed at a file of the test's own."""
    monkeypatch.setattr(tag, "tmdb_movie", lambda movie_id: None)
    monkeypatch.setattr(tag.listed, "entry_of", lambda title, *a, **k: {})
    f2.show()
    f2.film("tmdb-film:14433", "Zulu", year=1964, tmdb_id=14433, release_year=1964)
    path = tmp_path / "titles.json"
    path.write_text(json.dumps(FILE), encoding="utf-8")
    monkeypatch.setattr(move, "TITLES_JSON", path)
    return path


def run():
    with transaction() as conn:
        return move.apply_move(conn)


def asked(key, labels, **request):
    return owner_requests.record("2026-11-08T12:00:00+00:00", "link", {"labels": labels, **request}, key, None,
                                 "added")


def test_the_plan_counts_and_lists_without_writing(held):
    text = move.plan_move(connection())
    assert text.startswith("4 values on 2 titles (0 from the owner's requests), 2 name pins.")
    assert "`wanted` dropped (1): The Queen's Nose" in text
    assert "Entries that find no title, not moved (1):\n  Nothing We Hold: audience, rating" in text
    assert title_values.all_values() == {} and title_values.pins("red dwarf") == {}


def test_the_move_writes_values_notes_and_pins_and_drops_wanted(held):
    assert run() == (4, 2)
    got = title_values.details_of("tvmaze:1")
    assert {f: d["value"] for f, d in got.items()} == {"rating": "PG", "genres+": ["Satire"], "countries": ["GB"]}
    assert {(d["source"], d["note"], d["request_id"]) for d in got.values()} == {("hand", "series 1 is mild", None)}
    assert title_values.of_title("tmdb-film:14433") == {"rating": "PG"}   # found as "Title (Year)"
    assert title_values.pins("red dwarf") == {"tvmaze": 368} and title_values.pins("zulu 1964") == {"tmdb": 14433}
    assert title_values.pins("the queens nose") == {}   # wanted: dropped
    assert run() == (4, 2) and title_values.of_title("tmdb-film:14433") == {"rating": "PG"}   # idempotent


def test_a_request_value_wins_and_is_listed_and_its_genres_take_the_files_away(held):
    request_id = asked("tvmaze:1", {"rating": "15", "genres": ["Sitcom"], "year": 1988},
                       listing={"source": "tvmaze", "id": 368})
    assert "Red Dwarf (tvmaze:1): rating 'PG' in titles.json, '15' asked for" in move.plan_move(connection())
    run()
    got = title_values.details_of("tvmaze:1")
    assert {f: d["value"] for f, d in got.items()} == {"rating": "15", "genres": ["Sitcom"], "countries": ["GB"]}
    assert (got["rating"]["source"], got["rating"]["request_id"]) == ("hand", request_id)
    assert got["countries"]["request_id"] is None   # (the file's, untouched by the request)


def test_an_unlisted_events_request_values_are_hand_link(held, f2):
    titles.save({"key": "event:holyfield-v-lewis", "kind": "event", "name": "Holyfield v Lewis", "year": 1999,
                 "stamps": {"resolve": "1"}, "episodes": [{"title": "Holyfield v Lewis I", "aired": "1999-03-13"}]})
    request_id = asked("event:holyfield-v-lewis", {"genres": ["Boxing"], "first_shown_on": "Sky One"}, listing=None)
    run()
    got = title_values.details_of("event:holyfield-v-lewis")
    assert {(f, d["source"], d["request_id"]) for f, d in got.items()} == {
        ("genres", "hand-link", request_id), ("first_shown_on", "hand-link", request_id)}


def test_a_value_that_fails_the_checks_stops_the_move_and_writes_nothing(held):
    held.write_text(json.dumps({"Red Dwarf": {"rating": "R", "tvmaze": 368}}), encoding="utf-8")
    assert "Red Dwarf (tvmaze:1): rating:" in move.plan_move(connection())
    with pytest.raises(ValueError, match="fail the checks"):
        run()
    assert title_values.all_values() == {} and title_values.pins("red dwarf") == {}


def test_tag_gives_the_same_labels_after_the_move(held):
    """The check the live move is made with (title-values R5.3): the labels from the file entry and from the table."""
    before = tag.tag_title(titles.title("tvmaze:1"), NOTHING, [], dict(FILE["Red Dwarf"]))["labels"]
    run()
    assert tag.tag_stored("tvmaze:1", gathered=NOTHING)["labels"] == before


def test_with_no_file_and_no_requests_there_is_nothing_to_move(held):
    held.unlink()
    assert "nothing to move" in move.plan_move(connection())
    assert run() == (0, 0)


# ---------- the file's own checks (as its loader made them) ----------

def write(path, data):
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def test_the_titles_json_in_git_loads():
    entries = move.load_entries()
    assert entries and all(not k.startswith("_") for k in entries)


def test_a_value_of_the_wrong_kind_is_named(tmp_path):
    with pytest.raises(corrections.BadCorrections, match=r"titles.json, 'Red Dwarf': tvmaze should be a TVmaze show"):
        move.load_entries(write(tmp_path / "titles.json", {"Red Dwarf": {"tvmaze": "152"}}))


def test_an_entry_that_is_not_an_object_is_named(tmp_path):
    with pytest.raises(corrections.BadCorrections, match=r"'Red Dwarf': should be an object, not list"):
        move.load_entries(write(tmp_path / "titles.json", {"Red Dwarf": ["Sitcom"]}))


def test_two_names_that_fold_alike_are_named(tmp_path):
    with pytest.raises(corrections.BadCorrections, match=r"'pokemon' is listed twice"):
        move.load_entries(write(tmp_path / "titles.json", {"Pokémon": {"tvmaze": 558}, "pokemon": {"tvmaze": 1}}))
