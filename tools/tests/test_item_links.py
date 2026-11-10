"""A whole archive.org item on a held title (item-links R2, R3): the preview placing each video as the copy search
would, writing nothing; the save adding the chosen rows as copies, leaving out what doesn't play or isn't in English,
recording the request, and refusing what can't be saved."""
# ruff: noqa: F811 (`world` is test_request's fixture, imported to be used as one)
import pytest
from test_request import entry, world  # noqa: F401
from test_request_one import FORM, red_dwarf

from rewind.services import request
from rewind.store import copies, owner_requests

ITEM = "red-dwarf-series-1-complete"


def video(n, title=None, **fields):
    return entry(ITEM, title or f"Red Dwarf S01E0{n}", file=f"Red Dwarf S01E0{n}.mp4", **fields)


@pytest.fixture
def held(world, f2):
    """Red Dwarf held from its listing (no copies), and an item of series 1: five episodes, one video naming no
    episode, one in French."""
    request.request_one(red_dwarf(), FORM)
    world.uploads("Red Dwarf", video(1), video(2), video(3), video(4), video(5),
                  entry(ITEM, "Red Dwarf: a fan's tribute", file="tribute.mp4"),
                  video(6, language="French"))
    return world


def rows_of(preview):
    return {r["file"]: r for r in preview["rows"]}


def spots(key="tvmaze:368"):
    return sorted((c["file_key"][1], c["season_number"], c["episode_number"], c["how"], c["wrong_reason"])
                  for c in copies.of_title(key))


# ---------- the preview ----------

def test_the_preview_places_each_video_and_writes_nothing(held, f2):
    f2.place("tvmaze:368", f2.file("old-copy", "a.mp4"), 1, 2)   # 1x2 already has a copy (settled)
    before = spots()
    got = request.item_preview("tvmaze:368", ITEM)
    rows = rows_of(got)
    assert (rows["Red Dwarf S01E01.mp4"]["season"], rows["Red Dwarf S01E01.mp4"]["episode"],
            rows["Red Dwarf S01E01.mp4"]["action"]) == (1, 1, "add")
    assert rows["Red Dwarf S01E01.mp4"]["episode_title"] == "The End"
    assert rows["Red Dwarf S01E02.mp4"]["action"] == "kept" and rows["Red Dwarf S01E02.mp4"]["holder"]
    assert rows["tribute.mp4"]["action"] == "unplaced"
    assert {e["season"] for e in got["episodes"]} >= {1, 2}
    assert spots() == before   # nothing written
    assert not owner_requests.of_title("tvmaze:368")[1:]   # (only the request that made the title)


def test_an_item_with_nothing_of_the_title_is_refused(held):
    held.rejects["nothing-here"] = "not Red Dwarf"
    held.uploads("Other", entry("nothing-here", "Something Else"))
    with pytest.raises(request.ItemRefused, match="nothing in nothing-here"):
        request.item_preview("tvmaze:368", "nothing-here")


def test_an_item_the_owner_excluded_is_refused_with_why(held):
    """upload-excludes R4.5: named directly, an excluded item says so, and nothing in it is offered or saved."""
    from rewind.store import connect, upload_excludes
    with connect.transaction() as conn:
        upload_excludes.put(conn, ITEM, "a fan edit")
    with pytest.raises(request.ItemRefused, match="Excluded by you: a fan edit"):
        request.item_preview("tvmaze:368", ITEM)
    with pytest.raises(request.ItemRefused, match="Excluded by you: a fan edit"):
        request.item_save("tvmaze:368", ITEM, [{"file": "x.mp4", "season": 1, "episode": 1}])


def test_an_event_is_refused_and_an_unknown_title_is_a_keyerror(held, f2):
    with pytest.raises(KeyError):
        request.item_preview("tvmaze:999", ITEM)
    from rewind.store import titles
    titles.save({"key": "event:holyfield-v-lewis", "kind": "event", "name": "Holyfield v Lewis", "year": 1999,
                 "stamps": {"resolve": "1"}, "episodes": [{"title": "Holyfield v Lewis I", "aired": "1999-03-13"}]})
    with pytest.raises(request.ItemRefused, match="event"):
        request.item_preview("event:holyfield-v-lewis", ITEM)


# ---------- the save ----------

def chosen(*rows):
    return [{"file": f, "season": s, "episode": n, "how": how, "replaces": None} for f, s, n, how in rows]


def test_the_save_adds_the_chosen_rows_and_records_the_request(held):
    got = request.item_save("tvmaze:368", ITEM, chosen(
        ("Red Dwarf S01E01.mp4", 1, 1, "numbers"),
        ("tribute.mp4", 1, 3, "hand-link"),          # moved by the owner
        ("Red Dwarf S01E04.mp4", 1, 4, "numbers")))
    assert [(s["file"], s["season"], s["episode"]) for s in got["saved"]] == [
        ("Red Dwarf S01E01.mp4", 1, 1), ("tribute.mp4", 1, 3), ("Red Dwarf S01E04.mp4", 1, 4)]
    assert got["left_out"] == []
    assert spots() == [("Red Dwarf S01E01.mp4", 1, 1, "numbers", None), ("Red Dwarf S01E04.mp4", 1, 4, "numbers", None),
                       ("tribute.mp4", 1, 3, "hand-link", None)]
    kept = owner_requests.of_title("tvmaze:368")[-1]
    assert kept["via"] == "item" and kept["request"]["identifier"] == ITEM and len(kept["request"]["rows"]) == 3


def test_a_video_that_doesnt_play_or_isnt_in_english_is_left_out_and_the_rest_saved(held):
    held.playable[(ITEM, "Red Dwarf S01E02.mp4")] = "gone"
    got = request.item_save("tvmaze:368", ITEM, chosen(
        ("Red Dwarf S01E01.mp4", 1, 1, "numbers"), ("Red Dwarf S01E02.mp4", 1, 2, "numbers"),
        ("Red Dwarf S01E06.mp4", 1, 6, "numbers")))
    assert [s["file"] for s in got["saved"]] == ["Red Dwarf S01E01.mp4"]
    assert got["left_out"] == [{"file": "Red Dwarf S01E02.mp4", "why": "it doesn't play"},
                               {"file": "Red Dwarf S01E06.mp4", "why": "it's in French"}]


def test_nothing_is_written_when_no_video_can_be_saved(held):
    held.playable[(ITEM, "Red Dwarf S01E01.mp4")] = "gone"
    requests_before = len(owner_requests.of_title("tvmaze:368"))
    got = request.item_save("tvmaze:368", ITEM, chosen(("Red Dwarf S01E01.mp4", 1, 1, "numbers")))
    assert got == {"saved": [], "left_out": [{"file": "Red Dwarf S01E01.mp4", "why": "it doesn't play"}]}
    assert spots() == [] and len(owner_requests.of_title("tvmaze:368")) == requests_before


@pytest.mark.parametrize("rows, why", [
    ([("Red Dwarf S01E01.mp4", 1, 1, "numbers"), ("Red Dwarf S01E02.mp4", 1, 1, "hand-link")], "two videos"),
    ([("Red Dwarf S01E01.mp4", 9, 99, "numbers")], "no episode 9x99"),
    ([("not-in-the-item.mp4", 1, 1, "numbers")], "no video"),
    ([], "at least one"),
])
def test_rows_that_cant_be_saved_are_refused_whole(held, rows, why):
    with pytest.raises(request.ItemRefused, match=why):
        request.item_save("tvmaze:368", ITEM, chosen(*rows))
    assert spots() == []


def test_a_weaker_copy_the_preview_outranks_is_displaced(held, f2):
    old = f2.place("tvmaze:368", f2.file("weak", "a.mp4"), 1, 1)
    got = request.item_save("tvmaze:368", ITEM, [{"file": "Red Dwarf S01E01.mp4", "season": 1, "episode": 1,
                                                  "how": "numbers", "replaces": old}])
    held_now = {c["id"] for c in copies.of_title("tvmaze:368")}   # (a displaced copy is no longer the title's)
    assert old not in held_now and got["saved"][0]["copy_id"] in held_now


# ---------- the back office's endpoints ----------

@pytest.fixture
def jobs_here(monkeypatch):
    from rewind.backoffice import api, jobs
    monkeypatch.setattr(api, "JOBS", jobs.Jobs())
    return api


def finished(api, job_id):
    job = api.JOBS.get(job_id)
    assert api.JOBS.wait(job, 10)
    return api.get_jobs({"id": job_id})[1]["job"]


def test_the_preview_endpoint_takes_an_item_or_file_link(held, jobs_here):
    api = jobs_here
    status, got = api.get_item_preview({"key": "tvmaze:368", "link": f"https://archive.org/details/{ITEM}"})
    assert status == 200 and got["identifier"] == ITEM and len(got["rows"]) == 7
    status, _ = api.get_item_preview({"key": "tvmaze:368",
                                      "link": f"https://archive.org/download/{ITEM}/Red%20Dwarf%20S01E01.mp4"})
    assert status == 200
    assert api.get_item_preview({"key": "tvmaze:368", "link": "https://example.com/x"})[0] == 422
    assert api.get_item_preview({"key": "tvmaze:999", "link": f"https://archive.org/details/{ITEM}"})[0] == 404


def test_the_save_runs_as_a_job_and_marks_the_copy_chosen_instead(held, jobs_here, f2):
    api = jobs_here
    old = f2.place("tvmaze:368", f2.file("old-copy", "a.mp4"), 1, 2)
    status, got = api.post_item_save({"key": "tvmaze:368", "link": f"https://archive.org/details/{ITEM}", "rows": [
        {"file": "Red Dwarf S01E02.mp4", "season": 1, "episode": 2, "how": "numbers", "replaces": None,
         "instead": old}]})
    assert status == 202
    job = finished(api, got["job"])
    assert job["state"] == "done", job
    assert job["result"]["marked_wrong"] == [old] and len(job["result"]["saved"]) == 1
    held_now = {c["id"]: c for c in copies.of_title("tvmaze:368")}
    assert held_now[old]["wrong_reason"].startswith("hand: replaced on the Titles page")


def test_a_refused_save_is_a_failed_job_with_its_reason(held, jobs_here):
    api = jobs_here
    status, got = api.post_item_save({"key": "tvmaze:368", "link": f"https://archive.org/details/{ITEM}",
                                      "rows": [{"file": "nope.mp4", "season": 1, "episode": 1, "how": "numbers"}]})
    job = finished(api, got["job"])
    assert job["state"] == "failed" and "no video" in job["error"]



def test_the_save_is_refused_while_a_schema_command_runs(held, jobs_here):
    import socket

    from rewind.store import connect
    api = jobs_here
    with connect.transaction() as conn:
        conn.execute("INSERT INTO run_locks (command, pid, host, since) VALUES ('migrate-schema', 1, ?, 'then')",
                     (socket.gethostname() + "-elsewhere",))
    status, got = api.post_item_save({"key": "tvmaze:368", "link": f"https://archive.org/details/{ITEM}", "rows": [
        {"file": "Red Dwarf S01E01.mp4", "season": 1, "episode": 1, "how": "numbers"}]})
    assert status == 409 and got["holder"]["command"] == "migrate-schema"
    assert spots() == []
