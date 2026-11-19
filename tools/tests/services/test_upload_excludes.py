"""Upload excludes (upload-excludes spec): the owner's "never use this upload" in `upload_excludes` (design 1), read by
every copy search (design 2), and the back office's exclude and lift (R4)."""
import socket
import time

import pytest

from rewind.backoffice import api
from rewind.services import upload_excludes as excludes
from rewind.store import copies, upload_excludes
from rewind.store.connect import transaction


def put(identifier, reason, **kw):
    with transaction() as conn:
        upload_excludes.put(conn, identifier, reason, **kw)


# ---------- the table and its owner (R1) ----------

def test_an_exclude_is_set_read_changed_and_lifted(f2):
    put("fan-edit", "a fan edit", note="seen on Red Dwarf")
    row = upload_excludes.of("fan-edit")
    assert (row["reason"], row["source"], row["note"]) == ("a fan edit", "hand", "seen on Red Dwarf")
    first = row["set_at"]
    time.sleep(1.1)
    put("fan-edit", "a fan edit of series 3")
    again = upload_excludes.of("fan-edit")
    assert (again["reason"], again["set_at"]) == ("a fan edit of series 3", first)   # (when it was first set kept)
    assert upload_excludes.reasons() == {"fan-edit": "a fan edit of series 3"}
    assert [r["identifier"] for r in upload_excludes.rows()] == ["fan-edit"]
    with transaction() as conn:
        assert upload_excludes.lift(conn, "fan-edit") is True
        assert upload_excludes.lift(conn, "fan-edit") is False
    assert upload_excludes.of("fan-edit") is None and upload_excludes.reasons() == {}


@pytest.mark.parametrize("identifier, reason, source, problem", [
    (" ", "why", "hand", "identifier"), ("abc", "  ", "hand", "reason"), ("abc", "why", "crawl", "source")])
def test_a_blank_identifier_or_reason_or_an_unknown_source_is_refused(f2, identifier, reason, source, problem):
    with pytest.raises(ValueError, match=problem), transaction() as conn:
        upload_excludes.put(conn, identifier, reason, source)
    assert upload_excludes.reasons() == {}


# ---------- the move (R3) ----------

# ---------- excluding from the back office (R4) ----------

@pytest.fixture
def held(f2):
    """Red Dwarf 1x1 played by `fan-edit` (a.mp4), which displaced `good` and its own b.mp4; fan-edit's a.mp4 also
    plays as an off-air tape of its own."""
    f2.show()
    f2.segment("name:fan-tape", "Fan tape")
    bad = f2.place("tvmaze:1", f2.file("fan-edit", "a.mp4"), 1, 1)
    good = f2.place("tvmaze:1", f2.file("good", "g.mp4"), 1, 1)
    own = f2.place("tvmaze:1", f2.file("fan-edit", "b.mp4"), 1, 1)
    tape = f2.place("name:fan-tape", ("fan-edit", "a.mp4"))
    with transaction() as conn:
        copies.displace_extras(conn, bad, [good, own])
    return {"bad": bad, "good": good, "own": own, "tape": tape}


def live(key):
    return sorted(c["id"] for c in copies.of_title(key) if c["replaced_by"] is None and not c["wrong_reason"])


def test_the_prompt_lists_every_live_copy_of_the_upload(held):
    got = excludes.copies_of("fan-edit")
    assert sorted((c["title_name"], c["season"], c["episode"], c["file_name"]) for c in got) == [
        ("Fan tape", None, None, "a.mp4"), ("Red Dwarf", 1, 1, "a.mp4")]


def test_excluding_marks_every_live_copy_wrong_and_revives_the_spot_but_not_its_own(held):
    done = excludes.exclude("fan-edit", "a fan edit", "seen twice")
    assert sorted(done["marked"]) == sorted([held["bad"], held["tape"]]) and done["revived"] == [held["good"]]
    assert live("tvmaze:1") == [held["good"]] and live("name:fan-tape") == []
    wrong = {c["id"]: c["wrong_reason"] for c in copies.of_title("tvmaze:1")}
    assert wrong[held["bad"]] == "hand: excluded upload: a fan edit" and held["own"] not in wrong   # (still displaced)
    assert upload_excludes.of("fan-edit")["note"] == "seen twice"


def test_a_failure_part_way_writes_nothing(held, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("disk full")
    monkeypatch.setattr(copies, "revive_spot", boom)
    with pytest.raises(RuntimeError):
        excludes.exclude("fan-edit", "a fan edit")
    assert upload_excludes.reasons() == {} and live("tvmaze:1") == [held["bad"]]


def test_lifting_changes_no_copy(held):
    excludes.exclude("fan-edit", "a fan edit")
    assert excludes.lift("fan-edit") is True and excludes.lift("fan-edit") is False
    assert upload_excludes.reasons() == {} and live("tvmaze:1") == [held["good"]] and live("name:fan-tape") == []


def test_an_upload_never_fetched_can_be_excluded(f2):
    assert excludes.exclude("never-seen", "the American version") == {"marked": [], "revived": []}
    assert upload_excludes.reasons() == {"never-seen": "the American version"}


# ---------- the API (design 4) ----------

def test_the_routes_answer_and_refuse(held):
    assert api.get_exclude_copies({"link": "https://archive.org/details/fan-edit"})[1]["excluded"] is None
    assert api.post_exclude({"identifier": "fan-edit", "reason": " "}) == (
        422, {"problems": [{"field": "reason", "message": "say why it's never to be used"}]})
    assert api.post_exclude({"link": "https://example.com/x", "reason": "why"})[0] == 422
    status, got = api.post_exclude({"link": "https://archive.org/details/fan-edit/a.mp4", "reason": "a fan edit"})
    assert status == 200 and got["identifier"] == "fan-edit" and got["revived"] == [held["good"]]
    assert [r["identifier"] for r in api.get_excludes({})[1]["rows"]] == ["fan-edit"]
    assert api.get_exclude_copies({"identifier": "fan-edit"})[1]["copies"] == []   # (all marked wrong now)
    assert api.post_exclude_lift({"identifier": "fan-edit"}) == (200, {"identifier": "fan-edit", "lifted": True})
    assert api.post_exclude_lift({"identifier": "fan-edit"})[0] == 404
    for route in ("/api/exclude", "/api/exclude-lift"):
        assert ("POST", route) in api.ROUTES


def test_a_schema_command_running_refuses_an_exclude(f2):
    with transaction() as conn:
        conn.execute("INSERT INTO run_locks (command, pid, host, since) VALUES ('migrate-schema', 1, ?, 'then')",
                     (socket.gethostname() + "-elsewhere",))
    assert api.post_exclude({"identifier": "x", "reason": "why"})[0] == 409
    assert api.post_exclude_lift({"identifier": "x"})[0] == 409
    assert upload_excludes.reasons() == {}


def test_a_link_to_an_excluded_upload_is_refused_where_it_is_named(f2):
    put("fan-edit", "a fan edit")
    status, got = api.get_item({"link": "https://archive.org/details/fan-edit"})
    assert status == 422 and got["problems"][0]["field"] == "link"
    assert "excluded by you: a fan edit (lift it on the Excluded page first)" in got["problems"][0]["message"]
    from rewind.library.link_requests import LinkRequest, Listing
    from rewind.library.steps.find_links import Divert
    from rewind.services import link_request
    request = LinkRequest(link="https://archive.org/details/fan-edit", identifier="fan-edit", file=None, kind="film",
                          listing=Listing("tmdb-movie", 1))
    saved = link_request.save_one(request, lookup_values={})
    assert isinstance(saved, Divert) and saved.reason.startswith("excluded by you: a fan edit")
