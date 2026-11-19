"""The find step for a request by link (link-request design 5, task 9), on saved archive.org metadata: the item a
link names, and the one file of it the copy will be; every way it can't go on gives a reason, not an exception."""
import json
import urllib.error
from pathlib import Path

import pytest

from rewind.library.sources import archive
from rewind.library.steps.find_links import Divert, Item, item, linked_file

ITEMS = json.loads((Path(__file__).parent.parent / "data" / "archive_link_events.json").read_text(encoding="utf-8"))
F1 = "f1-1994-full-race-replys-grand-prix-highlights-and-reviews"


def saved(identifier):
    return ITEMS.get(identifier, {"metadata": {}, "files": []})   # archive.org's answer for one it doesn't have


def got(identifier, file_name=None):
    it = item(identifier, fetch=saved)
    return it if isinstance(it, Divert) else linked_file(it, file_name)


def test_an_item_of_one_video_takes_it():
    f = got("holyfield-lewis-i")
    assert (f["file"], f["original"], round(f["length"])) == ("HolyfieldLewisI.ia.mp4", "HolyfieldLewisI.mp4", 13441)
    assert f["link"] == "https://archive.org/download/holyfield-lewis-i/HolyfieldLewisI.ia.mp4"


def test_the_item_carries_its_title_and_description():
    it = item("0708-1_202607", fetch=saved)
    assert isinstance(it, Item) and it.title == ITEMS["0708-1_202607"]["metadata"]["title"]


def test_one_file_is_picked_from_the_f1_season_by_its_name_or_its_originals():
    by_pick = got(F1, "S1994E03 - 1994 British Grand Prix.ia.mp4")
    by_original = got(F1, "S1994E03 - 1994 British Grand Prix.mp4")
    assert by_pick == by_original
    assert by_pick["file"] == "S1994E03 - 1994 British Grand Prix.ia.mp4" and round(by_pick["length"]) == 8006
    assert by_pick["link"].endswith("/S1994E03%20-%201994%20British%20Grand%20Prix.ia.mp4")


def test_several_videos_and_no_file_named_asks_for_the_file_with_the_download_links():
    d = got(F1)
    assert isinstance(d, Divert) and d.reason == f"{F1} has 22 videos: link the file"
    assert len(d.links) == 22 and d.links[0].startswith(f"https://archive.org/download/{F1}/S1994E01")


def test_an_unknown_file_is_refused():
    d = got(F1, "S1994E99 - Imaginary Grand Prix.mp4")
    assert d == Divert(f"no file S1994E99 - Imaginary Grand Prix.mp4 in {F1}")


def test_a_named_file_with_no_playable_copy_says_so():
    files = [{"name": "tape.avi", "source": "original"}, {"name": "x.mp4", "source": "original", "length": "60"}]
    it = item("tape", fetch=lambda i: {"metadata": {"title": "t", "mediatype": "movies"}, "files": files})
    assert linked_file(it, "tape.avi") == Divert("tape.avi in tape has no browser-playable copy")


def test_an_item_with_no_playable_video_is_refused():
    it = item("tape", fetch=lambda i: {"metadata": {"title": "t"}, "files": [{"name": "t.avi", "source": "original"}]})
    assert linked_file(it) == Divert("no browser-playable video in tape")


def test_no_such_item():
    assert got("no-such-upload-anywhere") == Divert("no item no-such-upload-anywhere on archive.org")


def test_a_collection_is_refused():
    d = item("bbc-archive", fetch=lambda i: {"metadata": {"mediatype": "collection", "title": "BBC"}, "files": []})
    assert d == Divert("bbc-archive is a collection: link an item or a file")


@pytest.mark.parametrize("error", [urllib.error.URLError("down"), TimeoutError(),
                                   urllib.error.HTTPError("u", 503, "busy", {}, None)])
def test_archive_org_not_answering(error):
    def down(identifier):
        raise error
    assert item("holyfield-lewis-i", fetch=down) == Divert("archive.org isn't answering just now: try again later")


def test_a_4xx_from_archive_org_is_no_such_item():
    def gone(identifier):
        raise urllib.error.HTTPError("u", 404, "not found", {}, None)
    assert item("x", fetch=gone) == Divert("no item x on archive.org")


def test_an_empty_answer_is_not_kept_but_a_real_one_is(f2, monkeypatch):
    """archive.org answers {} for an identifier it doesn't have: a mistyped link mustn't leave an item behind."""
    from rewind.store import archive as store
    answers = {"typo-item": {}, "holyfield-lewis-i": ITEMS["holyfield-lewis-i"]}
    monkeypatch.setattr(archive, "fetch_json", lambda url: answers[url.rsplit("/", 1)[1]])
    monkeypatch.setattr(archive, "METADATA_PAUSE", 0)
    assert archive.item_metadata("typo-item") == {"metadata": {}, "files": []}
    assert store.raw_metadata("typo-item") is None
    archive.item_metadata("holyfield-lewis-i")
    assert store.raw_metadata("holyfield-lewis-i")["files"]
