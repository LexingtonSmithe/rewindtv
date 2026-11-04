"""Hand data in one place (foundations R6): the corrections in catalogue/corrections/ and the content hand lists in
catalogue/lists/, each read through a loader that checks it and names the file and entry when it's wrong."""
import json

import pytest

from rewind.library import corrections, lists, programme_match


def write(path, data):
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def test_the_corrections_in_git_load():
    uploads = corrections.uploads(corrections.DIRECTORY / "uploads.json")   # (conftest points UPLOADS at the test's)
    titles = corrections.titles()
    assert uploads and all(not k.startswith("_") for k in uploads)
    assert titles and all(not k.startswith("_") for k in titles)


def test_upload_corrections_are_keyed_by_identifier_and_notes_are_skipped(tmp_path):
    path = write(tmp_path / "uploads.json", {"_help": ["..."], "abc": {"exclude": "a fan edit", "_why": "note"},
                                             "def": {"broken": {"a.mp4": "no video"}, "nsfw": True}})
    assert corrections.uploads(path) == {"abc": {"exclude": "a fan edit", "_why": "note"},
                                         "def": {"broken": {"a.mp4": "no video"}, "nsfw": True}}


def test_an_unknown_key_is_named_with_its_file_and_entry(tmp_path):
    path = write(tmp_path / "uploads.json", {"abc": {"exclued": "typo"}})
    with pytest.raises(corrections.BadCorrections, match=r"uploads.json, 'abc': unknown key 'exclued'"):
        corrections.uploads(path)


def test_a_value_of_the_wrong_kind_is_named(tmp_path):
    path = write(tmp_path / "titles.json", {"Red Dwarf": {"tvmaze": "152"}})
    with pytest.raises(corrections.BadCorrections, match=r"titles.json, 'Red Dwarf': tvmaze should be a TVmaze show"):
        corrections.titles(path)
    path = write(tmp_path / "uploads.json", {"abc": {"include": "yes"}})
    with pytest.raises(corrections.BadCorrections, match=r"'abc': include should be true or false, not 'yes'"):
        corrections.uploads(path)


def test_an_entry_that_is_not_an_object_is_named(tmp_path):
    path = write(tmp_path / "titles.json", {"Red Dwarf": ["Sitcom"]})
    with pytest.raises(corrections.BadCorrections, match=r"'Red Dwarf': should be an object, not list"):
        corrections.titles(path)


def test_two_names_that_fold_alike_are_named(tmp_path):
    path = write(tmp_path / "titles.json", {"Pokémon": {"tvmaze": 558}, "pokemon": {"tvmaze": 1}})
    with pytest.raises(corrections.BadCorrections, match=r"'pokemon' is listed twice"):
        corrections.titles(path)


def test_title_corrections_match_names_loosely(tmp_path):
    path = write(tmp_path / "titles.json", {"The Queen's Nose": {"wanted": False}})
    assert corrections.titles(path) == {"the queens nose": {"wanted": False}}


def test_a_bad_file_is_named(tmp_path):
    path = tmp_path / "uploads.json"
    path.write_text("{not json", encoding="utf-8")
    with pytest.raises(corrections.BadCorrections, match="not valid JSON"):
        corrections.uploads(path)


def test_the_hand_lists_in_git_hold_what_the_code_did():
    """The lists moved out of code unchanged (R6.2): soaps, news, wanted programmes, favourites, distinct names and
    the after-watershed list."""
    assert dict(lists.soaps())["ITV"] == [("Coronation Street", 1960, 9999), ("Emmerdale", 1972, 9999),
                                          ("Crossroads", 1964, 2003)]
    assert dict(lists.news())["CBBC"] == ["Newsround"] and len(dict(lists.news())["BBC One"]) == 11
    assert lists.hand_programmes() == [("BBC Two", [("Red Dwarf", 1988, 2020)])]
    assert lists.favourites() == {"Red Dwarf"}
    assert lists.distinct_names() == {"EastEnders", "Emmerdale", "Brookside", "Hollyoaks", "Red Dwarf"}
    assert {"Anna Karenina", "The Young Ones"} <= lists.after_watershed() and len(lists.after_watershed()) == 11
    soaps = {p["name"]: p for p in programme_match.soap_programmes()}
    assert soaps["EastEnders"]["distinct"] and "distinct" not in soaps["Crossroads"] and soaps["Eldorado"]["soap"]


@pytest.fixture
def lists_in(tmp_path, monkeypatch):
    monkeypatch.setattr(lists, "DIRECTORY", tmp_path)
    lists.clear()
    yield tmp_path
    lists.clear()


def test_a_list_of_the_wrong_shape_is_named(lists_in):
    write(lists_in / "favourites.json", {"Red Dwarf": True})
    with pytest.raises(lists.BadList, match="favourites.json: should be a list of names"):
        lists.favourites()


def test_a_name_listed_twice_is_named(lists_in):
    write(lists_in / "after_watershed.json", ["Shameless", "Shameless"])
    with pytest.raises(lists.BadList, match="after_watershed.json: 'Shameless' is listed twice"):
        lists.after_watershed()


def test_a_soap_entry_without_its_years_is_named(lists_in):
    write(lists_in / "soaps.json", {"ITV": [{"name": "Emmerdale", "start": 1972}]})
    with pytest.raises(lists.BadList, match=r"soaps.json, 'ITV', entry 1: should be"):
        lists.soaps()
    lists.clear()
    write(lists_in / "soaps.json", {"ITV": [{"name": "Emmerdale", "start": "1972", "end": 9999}]})
    with pytest.raises(lists.BadList, match=r"entry 1 \(Emmerdale\): start and end should be years"):
        lists.soaps()


def test_a_channel_that_is_not_one_is_named(lists_in):
    write(lists_in / "news.json", {"BBC Three": ["Newsround"]})
    with pytest.raises(lists.BadList, match="news.json, 'BBC Three': not a channel"):
        lists.news()


def test_a_missing_list_is_named(lists_in):
    with pytest.raises(lists.BadList, match="distinct_names.json: missing"):
        lists.distinct_names()
