"""Searching again for a held title's copies (back-office R7.8, task 17): the service on the stubbed world of
test_request (a missing episode found, nothing new, a held title left alone), and the back office's job for it."""
# ruff: noqa: F811 (`world` is test_request's fixture, imported to be used as one)
from test_request import entry, fill, world  # noqa: F401
from test_request_one import FORM, red_dwarf

from rewind.backoffice import api, jobs
from rewind.services import request
from rewind.store import copies, titles


def test_a_held_show_with_an_episode_missing_is_searched_again_and_what_is_new_saved(world):
    world.uploads("Red Dwarf", entry("rd-s01e01", "Red Dwarf S01E01"))
    request.request_one(red_dwarf(), {}, FORM)
    before = titles.title("tvmaze:368")
    world.uploads("Red Dwarf", entry("rd-s01e01", "Red Dwarf S01E01"), entry("rd-s01e02", "Red Dwarf S01E02"))
    world.searched.clear()
    got = request.recheck_one("tvmaze:368")
    assert (got["status"], got["copies_added"]) == ("found", 1)
    assert got["coverage"]["by_series"][0] == {"series": 1, "listed": 6, "with_copy": 2}
    assert world.searched[0] == "Red Dwarf"
    after = titles.title("tvmaze:368")
    assert after["origin"] == before["origin"] and after["requested_via"] == before["requested_via"]
    assert after["links_checked_at"] >= before["links_checked_at"]


def test_nothing_new_found_is_said(world):
    world.uploads("Red Dwarf", entry("rd-s01e01", "Red Dwarf S01E01"))
    request.request_one(red_dwarf(), {}, FORM)
    got = request.recheck_one("tvmaze:368")
    assert (got["status"], got["copies_added"]) == ("found", 0)   # (the same upload: playable, nothing added)
    world.uploads("Red Dwarf")
    got = request.recheck_one("tvmaze:368")
    assert (got["status"], got["copies_added"]) == ("checked", 0)
    assert len(copies.of_title("tvmaze:368")) == 1


def test_a_held_title_isnt_searched_again(world, f2):
    request.request_one(red_dwarf(), {}, FORM)
    fill(f2, "tvmaze:368")
    world.searched.clear()
    assert request.recheck_one("tvmaze:368")["status"] == "held" and world.searched == []


# ---------- the back office's job ----------

def test_the_back_office_runs_it_as_a_job(f2, monkeypatch):
    monkeypatch.setattr(api, "JOBS", jobs.Jobs())
    f2.show(key="tvmaze:368", name="Red Dwarf")
    seen = []

    def recheck_one(key, s=None):
        seen.append(key)
        return {"status": "checked", "title_key": key, "copies_added": 0, "files": 3,
                "coverage": {"kind": "show", "listed": 3, "with_copy": 0, "by_series": [], "copies": 0}}

    monkeypatch.setattr(api.request_service, "recheck_one", recheck_one)
    status, got = api.post_recheck({"key": "tvmaze:368"})
    assert status == 202
    job = api.JOBS.get(got["job"])
    assert api.JOBS.wait(job)
    view = api.get_jobs({"id": got["job"]})[1]["job"]
    assert view["state"] == "done" and view["result"]["status"] == "checked" and view["result"]["name"] == "Red Dwarf"
    assert seen == ["tvmaze:368"]


def test_an_unknown_title_or_an_event_isnt_searched(f2, monkeypatch):
    monkeypatch.setattr(api, "JOBS", jobs.Jobs())
    titles.save({"key": "event:x", "kind": "event", "name": "X", "year": 1998, "stamps": {"resolve": "1"},
                 "episodes": [{"title": "A v B", "aired": "1998-06-30"}]})
    assert api.post_recheck({"key": "tvmaze:1"})[0] == 422
    status, got = api.post_recheck({"key": "event:x"})
    assert status == 422 and "only a TV show or a film" in got["problems"][0]["message"]
    assert api.JOBS.running() is None


def test_the_recheck_is_routed():
    assert api.ROUTES[("POST", "/api/recheck")] is api.post_recheck
