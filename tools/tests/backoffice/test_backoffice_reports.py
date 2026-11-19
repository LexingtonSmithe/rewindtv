"""The back office's Reports page API: viewers' reports reviewed by upload and reason, pulled, checked and measured as
background jobs (nothing written), and resolved by the owner, one upload's reason at a time, refused by field when it
can't be made."""
import time

import pytest

from rewind.backoffice import api, jobs
from rewind.services import viewer_reports
from rewind.store import archive, loudness
from rewind.store import viewer_reports as kept


def report(n, identifier, kind, reporter="r1"):
    return {"n": n, "id": identifier, "file": "a.mp4", "profile": "preset_0", "channel": 3, "report": kind,
            "video_timestamp": 60, "report_timestamp": "2026-11-02T12:00:00Z", "reporter": reporter}


@pytest.fixture
def held(f2, monkeypatch):
    monkeypatch.setattr(api, "JOBS", jobs.Jobs())
    api._measured.clear()
    for name in ("gone", "loud"):
        f2.file(name, "a.mp4", duration=1800.0)
    loudness.save_level(("loud", "a.mp4"), -30.0, False, "1")
    kept.save_reports([report(1, "gone", "broken:never_loads"), report(2, "loud", "quality:sound")])
    yield
    end = time.time() + 10
    while (api.JOBS.running() or api.JOBS.waiting()) and time.time() < end:
        time.sleep(0.01)
    assert api.JOBS.running() is None and not api.JOBS.waiting(), "a job outlived its test"


def finished(job_id):
    job = api.JOBS.get(job_id)
    assert api.JOBS.wait(job, 10)
    return api.get_jobs({"id": job_id})[1]["job"]


def test_the_reports_open_first_with_what_can_be_done(held):
    status, got = api.get_reports({})
    assert status == 200 and got["resolutions"] == ["remove", "nsfw", "level", "wrong", "dismiss"]
    assert {u["id"]: (u["open"], u["measured"]) for u in got["uploads"]} == {"gone": (1, None), "loud": (1, None)}


def test_pulling_is_a_job_and_a_failure_says_why(held, monkeypatch):
    monkeypatch.setattr(viewer_reports, "pull", lambda: 3)
    job = finished(api.post_reports_pull({})[1]["job"])
    assert job["state"] == "done" and job["result"] == {"pulled": 3}

    def fail():
        raise viewer_reports.PullFailed("is wrangler logged in?")
    monkeypatch.setattr(viewer_reports, "pull", fail)
    job = finished(api.post_reports_pull({})[1]["job"])
    assert job["state"] == "failed" and "wrangler" in job["error"]


def test_checking_writes_nothing(held, monkeypatch):
    monkeypatch.setattr(viewer_reports, "verify_broken", lambda t: ("broken", "archive.org answers 404"))
    job = finished(api.post_report_check({"id": "gone", "file": "a.mp4"})[1]["job"])
    assert job["result"] == {"verdict": "broken", "why": "archive.org answers 404"}
    assert archive.file("gone", "a.mp4")["broken"] is None and len(kept.pending_reports()) == 2
    assert api.post_report_check({"file": "a.mp4"})[0] == 422


def test_the_level_is_set_only_from_a_measurement_made_here(held, monkeypatch):
    body = {"id": "loud", "file": "a.mp4", "reason": "quality", "action": "level"}
    status, got = api.post_report_resolve(body)
    assert status == 422 and got["problems"][0]["field"] == "lufs"
    monkeypatch.setattr(viewer_reports, "louder_reading", lambda t, moments: -18.0)
    job = finished(api.post_report_measure({"id": "loud", "file": "a.mp4"})[1]["job"])
    assert job["result"] == {"lufs": -18.0, "on_file": -30.0}
    assert loudness.levels()[("loud", "a.mp4")][0] == -30.0   # measured, not yet kept
    assert next(u for u in api.get_reports({})[1]["uploads"] if u["id"] == "loud")["measured"] == -18.0
    status, got = api.post_report_resolve(body)
    assert status == 200 and got["resolved"] == [2] and loudness.levels()[("loud", "a.mp4")][0] == -18.0
    assert next(u for u in got["uploads"] if u["id"] == "loud")["open"] == 0


def test_resolving_marks_the_file_and_a_bad_request_is_refused_by_field(held):
    assert api.post_report_resolve({"id": "gone", "file": "a.mp4", "reason": "broken", "action": "wrong",
                                    "copy_id": "1"})[1]["problems"][0]["field"] == "copy_id"
    assert api.post_report_resolve({"id": "gone", "file": "a.mp4", "reason": "nsfw",
                                    "action": "nsfw"})[1]["problems"][0]["field"] == "reason"
    status, got = api.post_report_resolve({"id": "gone", "file": "a.mp4", "reason": "broken", "action": "remove",
                                           "why": "never loads"})
    assert status == 200 and got["outcome"] == "removed: never loads"
    assert archive.file("gone", "a.mp4")["broken"] == "viewers: never loads"
