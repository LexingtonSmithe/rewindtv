"""A whole archive.org item the owner pastes on the Titles page (link-request stage 2): each file placed by its own
number, never by a date from the item's description; the vouched reading when the copy search finds nothing in the
item; and an episode whose title has no words of its own not refusing a placement. On archive.org's real answers for
the two worked items (tools/tests/data/archive_link_items.json)."""
# ruff: noqa: F811 (`world` is test_request's fixture, imported to be used as one)
import json
from pathlib import Path

import pytest
from test_request import world  # noqa: F401

from rewind.library.steps import place, whole_item
from rewind.services import request
from rewind.store import archive, copies

ITEMS = json.loads((Path(__file__).parent.parent / "data" / "archive_link_items.json").read_text(encoding="utf-8"))
BARNEY, BATMAN = "barney-the-dog-the-complete-series-1988-89", "batmanbeyond-themovie-ultimate"
BARNEY_EPISODES = ["Barney's Christmas Surprise", "Barney Gets into Mischief", "Barney's Hungry Day",
                   "Barney's Treasure Hunt", "Barney's Forgotten Birthday", "Barney Nabs a Crook",
                   "Barney's Big Spring Clean", "Barney's TV Act", "Barney the TV Director", "Barney's Winter Holiday",
                   "Barney Goes to the Seaside", "Barney Gets a Visitor", "Barney on TV"]
DESCRIBED = "Barney is a British animated series that aired on BBC One from 27 December 1988 to 26 April 1989."


def as_classified(identifier, meta, name="Barney"):
    """What the copy search's classifier gives for a bundle today: the item's description, and the date it finds in
    it, on every file (the date that hid each file's own number)."""
    return [{**e, "description": DESCRIBED, "date": "1988-12-27"}
            for e in whole_item.vouched_entries(identifier, meta, name, "show")]


@pytest.fixture
def barney(world, f2):
    """Barney held from its listing: 13 episodes of series 1, the first aired on the description's date."""
    eps = [{"season_number": 1, "episode_number": n, "title": t, "aired": "1988-12-27" if n == 1 else f"1989-01-{n:02d}",
            "tvmaze_id": None, "special": False, "special_listed": False} for n, t in enumerate(BARNEY_EPISODES, 1)]
    f2.show("tvmaze:48584", "Barney", episodes=(), runtime=5, first_year=1988, last_year=1989)
    from rewind.store import titles
    titles.save({**titles.title("tvmaze:48584"), "episodes": eps})
    return world


def offer(world, identifier, meta, entries):
    """The item as the copy search would read it (`entries`, [] for nothing), with its metadata kept, as a fetch
    would have kept it."""
    if entries:
        world.found.setdefault("Barney", {})[identifier] = entries
    else:
        world.rejects[identifier] = "turned away by the copy search"
    archive.save_raw_metadata(identifier, meta)


def placed(preview):
    return {r["file"]: (r["season"], r["episode"], r["action"]) for r in preview["rows"]}


# ---------- reading the item ----------

def test_the_bundle_is_read_as_one_entry_per_episode_from_its_playable_files():
    got = whole_item.vouched_entries(BARNEY, ITEMS[BARNEY], "Barney", "show")
    assert len(got) == 13 and all(e["file"].endswith(".mp4") for e in got)   # (each .mkv's .mp4 derivative)
    first = got[0]
    assert first["title"] == "Barney: Barney (1989) E01 - Barney's Christmas Surprise"
    assert first["key"] == f"{BARNEY}/{first['file']}" and first["kind"] == "episode" and first["date"] is None
    assert first["vouched"] and first["language"] == "English"


def test_a_vouched_film_is_its_feature_length_video():
    (film,) = whole_item.vouched_entries(BATMAN, ITEMS[BATMAN], "Batman Beyond: The Movie", "film")
    assert film["kind"] == "film" and film["file"] == "BatmanBeyond-TheMovie(UltimateEdition).mp4"
    assert film["duration"] > 4700 and "key" not in film   # (one video: keyed by the item, as classify does)
    short = {"metadata": {"title": "Trailer"}, "files": [{"name": "t.mp4", "source": "original", "length": "120"}]}
    assert whole_item.vouched_entries("t", short, "Batman Beyond: The Movie", "film") == []


def test_placing_drops_the_items_description_and_its_date_but_keeps_a_files_own():
    e = {"title": "Barney: Barney (1989) E01", "file": "E01.mp4", "description": DESCRIBED, "date": "1988-12-27"}
    assert whole_item.for_placing(e)["date"] is None and whole_item.for_placing(e)["description"] == ""
    own = {"title": "Coronation Street 12 March 1995", "file": "cs.mp4", "description": DESCRIBED, "date": "1995-03-12"}
    assert whole_item.for_placing(own)["date"] == "1995-03-12"


# ---------- placing it ----------

def test_every_file_of_the_bundle_goes_by_its_own_number_not_the_descriptions_date(barney):
    """R2a.2, R2a.3: the description's date would put E01 on episode 1 by date and stop E08 and E13 (titles too alike
    to tell apart) going by their numbers."""
    offer(barney, BARNEY, ITEMS[BARNEY], as_classified(BARNEY, ITEMS[BARNEY]))
    got = placed(request.item_preview("tvmaze:48584", BARNEY))
    assert sorted(got.values()) == [(1, n, "add") for n in range(1, 14)]
    assert got["Barney (1989) E13 - Barney on TV.mp4"] == (1, 13, "add")


def bundle(*labels):
    return {"metadata": {"title": "Barney: The Complete Series", "description": DESCRIBED},
            "files": [{"name": f"Barney (1989) {lb}.mp4", "source": "original", "length": "300"} for lb in labels]}


def test_a_gap_is_a_gap_and_a_number_past_the_run_is_left_unplaced(barney):
    """R2a.2, R2a.4: E05 is episode 5 with no E04; E14, past the 13-episode run, goes nowhere by number."""
    meta = bundle("E01", "E02", "E03", "E05", "E14")
    offer(barney, "barney-gappy", meta, as_classified("barney-gappy", meta))
    got = placed(request.item_preview("tvmaze:48584", "barney-gappy"))
    assert got["Barney (1989) E05.mp4"] == (1, 5, "add")
    assert got["Barney (1989) E14.mp4"] == (None, None, "unplaced")
    assert (1, 4, "add") not in got.values()


def test_an_item_the_copy_search_turns_away_is_read_as_vouched_for(barney, f2):
    """The Batman fan edit: the film checks turn it away (nothing known of the film), so its feature-length video is
    offered as the film's copy, and saved like any other row."""
    f2.film("tmdb-film:16234", "Batman Beyond: The Movie", year=1999, release_year=1999, runtime=75)
    offer(barney, BATMAN, ITEMS[BATMAN], [])
    got = placed(request.item_preview("tmdb-film:16234", BATMAN))
    assert got == {"BatmanBeyond-TheMovie(UltimateEdition).mp4": (None, None, "add")}
    saved = request.item_save("tmdb-film:16234", BATMAN, [
        {"file": "BatmanBeyond-TheMovie(UltimateEdition).mp4", "season": None, "episode": None, "how": "hand-link",
         "replaces": None}])
    assert [s["file"] for s in saved["saved"]] == ["BatmanBeyond-TheMovie(UltimateEdition).mp4"]
    assert [c["file_key"] for c in copies.of_title("tmdb-film:16234")] == [
        (BATMAN, "BatmanBeyond-TheMovie(UltimateEdition).mp4")]


def test_the_bundle_saves_on_the_episodes_its_files_are_numbered_for(barney):
    offer(barney, BARNEY, ITEMS[BARNEY], as_classified(BARNEY, ITEMS[BARNEY]))
    rows = [{"file": r["file"], "season": r["season"], "episode": r["episode"], "how": r["how"], "replaces": None}
            for r in request.item_preview("tvmaze:48584", BARNEY)["rows"]]
    request.item_save("tvmaze:48584", BARNEY, rows)
    got = {c["episode_number"]: c["file_key"][1] for c in copies.of_title("tvmaze:48584")}
    assert got[8] == "Barney (1989) E08 - Barney's TV Act.mp4" and got[13] == "Barney (1989) E13 - Barney on TV.mp4"
    assert len(got) == 13


# ---------- place.agrees ----------

def test_the_shows_name_twice_running_is_taken_off_both_times():
    assert place.words("Barney: Barney (1989) E05", [" barney "]) == set()


def test_an_episode_title_with_no_words_of_its_own_doesnt_refuse_a_placement():
    names = [" barney "]
    on_tv = {"title": "Barney on TV"}
    assert place.agrees("Barney (1989) E13 - Barney on TV", on_tv, names)
    assert not place.agrees("Barney (1989) E12 - Barney Gets a Visitor", {"title": "Barney's Treasure Hunt"}, names)
