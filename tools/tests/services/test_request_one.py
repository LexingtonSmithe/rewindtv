"""The back office's request by name for one title (back-office R7.4, design 11.2, task 15), every outside service
stubbed as in test_request: the title pinned to its listing is searched for, saved with what was found and tagged with
the owner's values; kept with no copy; left alone when already held; the same title and copies the command makes."""
# ruff: noqa: F811 (`world` is test_request's fixture, imported to be used as one)
from test_request import entry, fill, world  # noqa: F401

from rewind.library.progress import step
from rewind.library.steps import resolve as resolver
from rewind.services import request
from rewind.store import copies, owner_requests, title_values, titles

FORM = {"link": "", "kind": "show", "listing": {"source": "tvmaze", "id": 368}, "labels": {}, "overrides": {}}


def red_dwarf():
    """Red Dwarf pinned to its TVmaze listing, as link_titles.build gives it to the page (no spot)."""
    row, _, episodes = resolver.match_one({"name": "Red Dwarf", "years": set(), "british": False}, {"tvmaze": 368})
    return resolver.to_title(row, episodes, "Red Dwarf", resolver.RESOLVE_VERSION)


def spots(key):
    return sorted((c["file_key"], c["season_number"], c["episode_number"]) for c in copies.of_title(key))


def test_it_searches_saves_what_it_found_and_records_the_request(world):
    world.uploads("Red Dwarf", entry("rd-s01e01", "Red Dwarf S01E01"), entry("rd-s01e02", "Red Dwarf S01E02"))
    got = request.request_one(red_dwarf(), FORM)
    assert (got["status"], got["title_key"], got["copies_added"]) == ("found", "tvmaze:368", 2)
    assert got["coverage"]["with_copy"] == 2 and got["coverage"]["listed"] > 30
    assert got["coverage"]["by_series"][0] == {"series": 1, "listed": 6, "with_copy": 2}
    t = titles.title("tvmaze:368")
    assert (t["origin"], t["requested_via"], t["requested_as"]) == ("requested", "name", "red dwarf")
    assert t["links_checked_at"] and t["labels"]["genres"]
    [kept] = owner_requests.of_title("tvmaze:368")
    assert (kept["via"], kept["outcome"], kept["request"]) == ("name", "added", FORM)
    assert world.searched[0] == "Red Dwarf"   # (then more terms, as the command does for a thin show)


def test_a_title_with_no_copies_found_is_kept(world):
    got = request.request_one(red_dwarf(), FORM)
    assert (got["status"], got["copies_added"], got["coverage"]["with_copy"]) == ("resolved", 0, 0)
    assert titles.title("tvmaze:368")["origin"] == "requested"


def test_the_owners_values_are_tagged_on_the_title(world):
    request.request_one(red_dwarf(), {**FORM, "labels": {"rating": "15"},
                                          "overrides": {"rating": {"worked_out": "12", "owner": "15"}}})
    labels = titles.title("tvmaze:368")["labels"]
    assert (labels["rating"], labels["rating_source"]) == ("15", "hand")
    [kept] = owner_requests.of_title("tvmaze:368")
    got = title_values.details_of("tvmaze:368")   # (title-values R4.1: written with the request that set it)
    assert set(got) == {"rating"} and (got["rating"]["value"], got["rating"]["source"], got["rating"]["request_id"]) == (
        "15", "hand", kept["id"])


def test_an_already_held_title_isnt_searched(world, f2):
    request.request_one(red_dwarf(), FORM)
    fill(f2, "tvmaze:368")
    world.searched.clear()
    got = request.request_one(red_dwarf(), FORM)
    assert got["status"] == "held" and world.searched == []
    assert [r["outcome"] for r in owner_requests.of_title("tvmaze:368")] == ["added", "held"]


def test_it_saves_the_same_title_and_copies_the_command_does(world):
    world.uploads("Red Dwarf", entry("rd-s01e01", "Red Dwarf S01E01"), entry("rd-s01e03", "Red Dwarf S01E03"))
    request.handle_human({"name": "Red Dwarf", "aliases": ["Red Dwarf"], "years": (1990, 2005), "kind": None,
                          "line": "Red Dwarf"}, {})
    by_command = titles.title("tvmaze:368")
    command_spots = spots("tvmaze:368")
    titles.delete("tvmaze:368", force=True)   # (its files and archive items stay)
    request.request_one(red_dwarf(), FORM)
    by_page = titles.title("tvmaze:368")
    assert spots("tvmaze:368") == command_spots
    for field in ("name", "year", "tvmaze_id", "origin"):
        assert by_page[field] == by_command[field], field
    assert by_page["labels"]["genres"] == by_command["labels"]["genres"]
    assert by_page["labels"]["rating"] == by_command["labels"]["rating"]


def test_it_reports_through_a_progress_step(world):
    world.uploads("Red Dwarf", entry("rd-s01e01", "Red Dwarf S01E01"))
    with step("Searching", quiet=True) as s:
        request.request_one(red_dwarf(), FORM, s)
        seen = s.snapshot()
    assert seen["uploads"] == 1 and seen["what"] and seen["seconds"] >= 0
