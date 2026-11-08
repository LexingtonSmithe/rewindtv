"""The back office's search job (back-office design 11.2, task 16): a show's information saved and its copies searched
for in the background, its progress and result asked for; a second refused while one runs; the write lock held
elsewhere refused; a failure reported with the lock given back; only a listed show or film searched."""
import socket
import threading

import pytest
from test_backoffice_preview import SHOWS

from rewind.backoffice import api, jobs
from rewind.library import link_titles
from rewind.library.steps import resolve, tag
from rewind.store import connect, lock, owner_requests, titles

SHOW = {"kind": "show", "listing": {"source": "tvmaze", "id": 368}, "labels": {}, "overrides": {}}


@pytest.fixture
def web(f2, monkeypatch):
    """The listing stubbed as in the preview tests; the copy search itself stubbed, held open by `gate`."""
    api._previews.clear()
    monkeypatch.setattr(api, "JOBS", jobs.Jobs())
    show = lambda i, refresh=False: SHOWS.get(str(i))  # noqa: E731
    for module in (resolve, link_titles, tag):
        monkeypatch.setattr(module, "tvmaze_show", show)
    monkeypatch.setattr(resolve, "tvmaze_search", lambda name, refresh=False: [])
    monkeypatch.setattr(resolve, "choose_tmdb", lambda *a, **k: None)
    monkeypatch.setattr(link_titles, "wikipedia", lambda *a, **k: None)
    monkeypatch.setattr(api, "hand_corrections", lambda: {})
    gate = threading.Event()
    gate.set()
    searched = []

    def request_one(title, hand, request=None, s=None):
        searched.append(title["key"])
        s.count(40, "uploads")
        s.uploads = 40
        s.tick(12)
        assert gate.wait(5)
        titles.save({**title, "origin": "requested", "requested_via": "name"})
        owner_requests.record("2026-11-08T12:00:00+00:00", "name", request, title["key"], None, "added")
        return {"status": "found", "title_key": title["key"], "copies_added": 2,
                "coverage": {"kind": "show", "listed": 52, "with_copy": 2, "by_series": [], "copies": 2}}

    monkeypatch.setattr(api.request_service, "request_one", request_one)
    return gate, searched


def finished(job_id):
    job = api.JOBS.get(job_id)
    assert api.JOBS.wait(job, 10)
    return api.get_jobs({"id": job_id})[1]["job"]


def test_a_search_starts_in_the_background_and_reports_its_result(web):
    status, got = api.post_request(SHOW)
    assert status == 202
    job = finished(got["job"])
    assert job["state"] == "done" and job["error"] is None
    assert job["result"]["title_key"] == "tvmaze:368" and job["result"]["name"] == "Red Dwarf"
    assert job["result"]["copies_added"] == 2 and job["result"]["coverage"]["with_copy"] == 2
    assert job["lines"][0] == "Getting the listing" and job["lines"][-1] == "Done"
    assert (job["progress"]["uploads"], job["progress"]["done"], job["progress"]["total"]) == (40, 12, 40)
    assert lock.holder() is None   # given back when it ended
    [kept] = owner_requests.of_title("tvmaze:368")
    assert kept["request"]["listing"] == {"source": "tvmaze", "id": 368}


def test_while_it_runs_its_progress_can_be_asked_and_a_second_is_refused(web):
    gate, searched = web
    gate.clear()
    first = api.post_request(SHOW)[1]["job"]
    running = api.get_jobs({})[1]["job"]
    assert running["id"] == first and running["state"] == "running"
    assert lock.holder()["command"] == jobs.LOCK_NAME
    status, got = api.post_request({**SHOW, "listing": {"source": "tvmaze", "id": 491}})
    assert status == 409 and got["job"] == first
    gate.set()
    assert finished(first)["state"] == "done"
    assert searched == ["tvmaze:368"] and api.get_jobs({})[1]["job"] is None


def test_a_schema_command_running_refuses_a_search_and_nothing_starts(web):
    """Another command running doesn't stop a search now (write-lock R1.1); a schema command does (R1.3)."""
    with connect.transaction() as conn:
        conn.execute("INSERT INTO run_locks (command, pid, host, since) VALUES ('migrate-schema', 1, ?, 'then')",
                     (socket.gethostname() + "-elsewhere",))
    status, got = api.post_request(SHOW)
    assert status == 409 and got["holder"]["command"] == "migrate-schema"
    assert api.JOBS.running() is None


def test_a_failure_is_reported_and_the_lock_given_back(web, monkeypatch):
    def broken(*a, **k):
        raise RuntimeError("archive.org fell over")
    monkeypatch.setattr(api.request_service, "request_one", broken)
    job = finished(api.post_request(SHOW)[1]["job"])
    assert (job["state"], job["error"]) == ("failed", "archive.org fell over")
    assert lock.holder() is None and api.JOBS.running() is None


def test_a_listing_that_cant_be_had_is_a_failure_with_its_reason(web):
    job = finished(api.post_request({**SHOW, "listing": {"source": "tvmaze", "id": 999999}})[1]["job"])
    assert job["state"] == "failed" and "TVmaze has no show" in job["error"]


@pytest.mark.parametrize("form, field", [
    ({**SHOW, "kind": "event"}, "kind"),
    ({**SHOW, "listing": None}, "listing"),
    ({**SHOW, "labels": {"rating": "R"}}, "rating"),
    ({**SHOW, "labels": {"year": "1850"}}, "year"),
])
def test_only_a_listed_show_or_film_with_good_values_is_searched(web, form, field):
    status, got = api.post_request(form)
    assert status == 422 and field in [p["field"] for p in got["problems"]]
    assert api.JOBS.running() is None and lock.holder() is None


def test_no_link_or_episode_is_asked_for(web):
    assert api.post_request(SHOW)[0] == 202


def test_an_unknown_job_is_a_404(web):
    assert api.get_jobs({"id": "99"})[0] == 404


def test_the_search_is_routed():
    assert api.ROUTES[("POST", "/api/request")] is api.post_request
    assert api.ROUTES[("GET", "/api/jobs")] is api.get_jobs


def test_a_search_runs_alongside_another_command(web):
    """A `request` run elsewhere doesn't stop a back-office search (write-lock R1.1): each holds its own guard."""
    with connect.transaction() as conn:
        conn.execute("INSERT INTO run_locks (command, pid, host, since) VALUES ('request', 1, ?, 'then')",
                     (socket.gethostname() + "-elsewhere",))
    status, got = api.post_request(SHOW)
    assert status == 202
    assert finished(got["job"])["state"] == "done"
    assert [h["command"] for h in lock.holders()] == ["request"]
