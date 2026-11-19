"""`link-check` on a temp new-schema database with a stub probe (no network): only due files are checked, a 4xx drops
at once, three failures over separate runs drop, and nothing but the files' link state changes."""
from datetime import datetime, timedelta, timezone

import pytest

from rewind.library.steps import link_check as step
from rewind.services import link_check as service
from rewind.store import archive, availability, copies, lock, titles

NOW = datetime(2026, 11, 4, 12, 0, tzinfo=timezone.utc)
RECENT = (NOW - timedelta(days=1)).isoformat()
OLD = (NOW - timedelta(days=step.RECHECK_DAYS + 1)).isoformat()


class Probe:
    def __init__(self, **answers):
        self.answers, self.asked = answers, []

    def __call__(self, identifier, file_name):
        self.asked.append((identifier, file_name))
        return self.answers.get(identifier, "ok")


def state(key):
    f = archive.file(*key)
    return f["playable"], f["fail_count"]


@pytest.fixture
def held(f2):
    f2.show("tvmaze:1", "Red Dwarf", episodes=((1, 1), (1, 2)))
    for ident, number in (("fresh", 1), ("never", 2)):
        f2.place("tvmaze:1", f2.file(ident, "a.mp4"), 1, number)
    archive.set_link_state(("fresh", "a.mp4"), True, RECENT, 0)
    f2.file("old", "a.mp4")
    archive.set_link_state(("old", "a.mp4"), True, OLD, 0)
    f2.file("advert", "a.mp4", kind="advert", item={"identifier": "advert"})   # (no title: adverts have none)
    return f2


def test_only_due_files_are_checked(held):
    probe = Probe()
    counts = service.run(probe=probe, now=NOW)
    assert sorted(probe.asked) == [("advert", "a.mp4"), ("never", "a.mp4"), ("old", "a.mp4")]   # not the fresh one
    assert counts == {"checked": 3, "playable": 3, "dropped": 0, "failing": 0}
    assert archive.file("never", "a.mp4")["playable"] is True and archive.file("never", "a.mp4")["checked_at"]


def test_a_4xx_drops_at_once(held):
    service.run(probe=Probe(never="gone"), now=NOW)
    assert state(("never", "a.mp4")) == (False, 1)
    assert availability.of_titles(["tvmaze:1"])["tvmaze:1"]["episodes_available"] == 1   # the view moved with it


def test_three_failures_over_separate_runs_drop_it_and_a_success_clears_the_count(held):
    for run, (answer, expect) in enumerate([("failed", (None, 1)), ("failed", (None, 2)), ("ok", (True, 0)),
                                            ("failed", (True, 1)), ("failed", (True, 2)), ("failed", (False, 3))]):
        service.run(probe=Probe(never=answer), now=NOW + timedelta(days=step.RECHECK_DAYS * 2 * (run + 1)))
        assert state(("never", "a.mp4")) == expect, run


def test_a_list_narrows_it_to_those_titles_due_files(held, tmp_path):
    path = tmp_path / "list.txt"
    path.write_text("Red Dwarf\nNobody\n", encoding="utf-8")
    probe = Probe()
    service.run(path, probe=probe, now=NOW)
    assert probe.asked == [("never", "a.mp4")]            # the title's due file only: not old, not the advert


def test_it_changes_only_the_files_link_state(held):
    before = ([(c["id"], c["file_key"], c["how"]) for c in copies.of_title("tvmaze:1")], titles.title("tvmaze:1"))
    service.run(probe=Probe(never="gone", old="gone"), now=NOW)
    assert ([(c["id"], c["file_key"], c["how"]) for c in copies.of_title("tvmaze:1")], titles.title("tvmaze:1")) == before
    assert archive.file("never", "a.mp4")["broken"] is None and archive.file("never", "a.mp4")["nsfw"] is False


def test_titles_left_with_nothing_to_play_are_listed(held):
    service.run(probe=Probe(fresh="gone", never="gone"), now=NOW + timedelta(days=step.RECHECK_DAYS + 1))
    assert "Red Dwarf" in service.LOST_FILE.read_text(encoding="utf-8")


def test_a_second_writer_is_refused(held):
    lock.acquire("link-check")
    with pytest.raises(SystemExit, match="link-check"):
        service.run(probe=Probe(), now=NOW)
    lock.release("link-check")


def test_the_step_decides_each_outcome():
    f = {"identifier": "x", "file_name": "a", "playable": None, "fail_count": 0}
    assert step.check(f, "t", lambda i, n: "ok") == {"playable": True, "checked_at": "t", "fail_count": 0,
                                                     "dropped": False}
    assert step.check(f, "t", lambda i, n: "gone")["dropped"] is True
    assert step.check({**f, "fail_count": 2}, "t", lambda i, n: "failed")["dropped"] is True
    assert step.check(f, "t", lambda i, n: "failed")["dropped"] is False
    assert step.is_due({**f, "playable": True, "checked_at": RECENT}, step.stale_before(NOW)) is False
    assert step.is_due({**f, "playable": False, "checked_at": RECENT}, step.stale_before(NOW)) is True


def test_a_copys_link_check_follows_its_file(held):
    link = {"check": "link", "result": "unknown", "detail": None}
    copy_id = copies.of_title("tvmaze:1")[1]["id"]                       # the "never" file's copy, never checked
    copies.set_checks(copy_id, [{"check": "placing", "result": "agrees", "detail": "numbers"}, link])
    before = copies.scores([copy_id])[copy_id]
    service.run(probe=Probe(never="gone"), now=NOW)
    after = copies.scores([copy_id])[copy_id]
    assert (before["agrees"], before["disagrees"]) == (1, 0) and (after["agrees"], after["disagrees"]) == (1, 1)
    service.run(probe=Probe(never="ok"), now=NOW + timedelta(days=step.RECHECK_DAYS * 2))
    assert copies.scores([copy_id])[copy_id]["agrees"] == 2             # it loads again: the check is redone
    fresh = copies.of_title("tvmaze:1")[0]["id"]
    assert copies.scores([fresh])[fresh]["total"] == 0                   # a copy with no checks is left as it is
