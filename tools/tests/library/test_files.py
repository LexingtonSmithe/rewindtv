"""The playable pick for each of an item's videos (link-request design 5, task 8), on saved archive.org metadata:
the derivative .mp4 over its original, an original .mp4 when there's no derivative, nothing for an original a
browser can't play. classify_episode and the adverts use it; their own tests pin that their output is unchanged."""
import json
from pathlib import Path

from rewind.library.steps.files import video_files

ITEMS = json.loads((Path(__file__).parent.parent / "data" / "archive_link_events.json").read_text(encoding="utf-8"))


def names(files):
    return [(v["file"]["name"], v["original"]["name"], round(v["length"])) for v in video_files(files)]


def test_the_derivative_mp4_is_picked_over_its_original():
    assert names(ITEMS["holyfield-lewis-i"]["files"]) == [("HolyfieldLewisI.ia.mp4", "HolyfieldLewisI.mp4", 13441)]


def test_an_original_mp4_with_no_derivative_is_its_own_pick():
    item = ITEMS["england-vs-argentina-fifa-world-cup-1998-full-match-itv-central"]
    name = "England VS Argentina Fifa World Cup 1998 Full Match - ITV (Central).mp4"
    assert names(item["files"]) == [(name, name, 11057)]


def test_each_original_in_a_season_item_gets_its_own_pick_in_the_items_order():
    picks = video_files(ITEMS["f1-1994-full-race-replys-grand-prix-highlights-and-reviews"]["files"])
    assert len(picks) == 22
    assert picks[2]["file"]["name"] == "S1994E03 - 1994 British Grand Prix.ia.mp4"
    assert all(p["file"]["source"] == "derivative" for p in picks)


def test_an_original_a_browser_cant_play_and_without_an_mp4_copy_gives_nothing():
    files = [{"name": "tape.avi", "source": "original", "length": "1800"},
             {"name": "tape.ogv", "source": "derivative", "original": "tape.avi", "length": "1800"},
             {"name": "tape_thumb.jpg", "source": "derivative", "original": "tape.avi"},
             {"name": "notes.txt", "source": "original"}]
    assert video_files(files) == []


def test_an_avi_with_an_mp4_derivative_plays_the_derivative_and_takes_the_originals_length_if_it_has_none():
    files = [{"name": "tape.avi", "source": "original", "length": "00:30:00"},
             {"name": "tape.mp4", "source": "derivative", "original": "tape.avi"}]
    assert names(files) == [("tape.mp4", "tape.avi", 1800)]


def test_an_m4v_original_plays_as_it_is():
    assert names([{"name": "ep.m4v", "source": "original", "length": "60"}]) == [("ep.m4v", "ep.m4v", 60)]
