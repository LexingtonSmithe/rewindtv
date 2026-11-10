"""Hand data in one place (foundations R6): the content hand lists in catalogue/lists/, each read through a loader
that checks it and names the file and entry when it's wrong. (The corrections files have moved into the database:
test_upload_excludes, test_title_values_import.)"""
import json

import pytest

from rewind.library import lists, programme_match


def write(path, data):
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def test_the_hand_lists_in_git_hold_what_the_code_did():
    """The lists still files (R6.2): the hand programmes and favourites. (Soaps, news, after-watershed and distinct
    names are retired: retire-hand-lists.)"""
    assert lists.hand_programmes() == [("BBC Two", [("Red Dwarf", 1988, 2020)])]
    assert lists.favourites() == {"Red Dwarf"}
    assert [p["name"] for p in programme_match.hand_programmes()] == ["Red Dwarf"]
    assert not hasattr(lists, "soaps") and not hasattr(lists, "news") and not hasattr(lists, "after_watershed")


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
    write(lists_in / "favourites.json", ["Red Dwarf", "Red Dwarf"])
    with pytest.raises(lists.BadList, match="favourites.json: 'Red Dwarf' is listed twice"):
        lists.favourites()


def test_a_hand_programme_without_its_years_is_named(lists_in):
    write(lists_in / "hand_programmes.json", {"BBC Two": [{"name": "Red Dwarf", "start": 1988}]})
    with pytest.raises(lists.BadList, match=r"hand_programmes.json, 'BBC Two', entry 1: should be"):
        lists.hand_programmes()


def test_a_channel_that_is_not_one_is_named(lists_in):
    write(lists_in / "hand_programmes.json", {"BBC Three": []})
    with pytest.raises(lists.BadList, match="hand_programmes.json, 'BBC Three': not a channel"):
        lists.hand_programmes()


def test_a_missing_list_is_named(lists_in):
    with pytest.raises(lists.BadList, match="favourites.json: missing"):
        lists.favourites()
