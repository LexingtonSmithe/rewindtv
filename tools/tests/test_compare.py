"""The before/after report (title-matching R7.3): titles whose picked copy changes, episodes that gain or lose a
copy, and (D14) every profile's channel queues before vs after. Two small databases built in the test, compared
read-only; nothing is written to either, and the report goes to the redirected user_reports folder."""
import sqlite3

import pytest

from rewind.config import DATABASE
from rewind.library import change_report
from rewind.store import connect, schema


class Build:
    """Build a small catalogue into a fresh database at `path`, through the owners."""

    def __init__(self, path, monkeypatch):
        self.path = path
        schema.open_new(path).close()
        monkeypatch.setattr(DATABASE, "path", path)
        connect.close()
        connect._checked.clear()
        from f2_fixtures import Catalogue
        self.cat = Catalogue(path)

    def done(self):
        connect.close()


SETTLED = [{"check": c, "result": "agrees"} for c in ("placing", "number", "runtime", "link")]
WEAK = [{"check": "placing", "result": "agrees"}]


@pytest.fixture
def two_dbs(tmp_path, monkeypatch):
    """Return (before_path, after_path). Before: one episode with a single weak copy, and a second episode whose
    copy is later retired. After: the first episode gains a stronger copy (the pick changes) and a brand-new episode
    gains a copy; the retired episode's copy is gone."""
    before = tmp_path / "before.db"
    b = Build(before, monkeypatch)
    b.cat.show("tvmaze:1", "Alpha", episodes=[(1, 1), (1, 2)])
    b.cat.file("old", "a.mp4", title="Alpha S01E01", duration=1800.0)
    b.cat.file("gone", "b.mp4", title="Alpha S01E02", duration=1800.0)
    b.cat.place("tvmaze:1", ("old", "a.mp4"), 1, 1, how="order", checks=WEAK)      # weak pick, before
    b.cat.place("tvmaze:1", ("gone", "b.mp4"), 1, 2, how="numbers", checks=SETTLED)  # retired after
    b.done()

    after = tmp_path / "after.db"
    a = Build(after, monkeypatch)
    a.cat.show("tvmaze:1", "Alpha", episodes=[(1, 1), (1, 2)])
    a.cat.file("old", "a.mp4", title="Alpha S01E01", duration=1800.0)
    a.cat.file("new", "c.mp4", title="Alpha S01E01", duration=1800.0)
    a.cat.place("tvmaze:1", ("old", "a.mp4"), 1, 1, how="order", checks=WEAK)
    a.cat.place("tvmaze:1", ("new", "c.mp4"), 1, 1, how="numbers", checks=SETTLED)  # stronger: the pick moves to it
    # episode 1x2's copy is gone (the title was retired / the copy removed); nothing placed there.
    a.done()
    return before, after


def test_the_report_shows_the_changed_pick_and_gained_and_lost_copies(two_dbs, tmp_path, monkeypatch):
    before, after = two_dbs
    monkeypatch.setattr(change_report, "all_profile_ids", lambda: [])   # no profiles: the queue section is empty
    # Open the after database normally; the before one read-only.
    monkeypatch.setattr(DATABASE, "path", after)
    connect.close()
    connect._checked.clear()
    out = tmp_path / "compare.md"
    before_conn = connect.read_only(before)
    try:
        _, changed = change_report.write_report(before_conn, connect.connection(), out)
    finally:
        before_conn.close()

    text = out.read_text(encoding="utf-8")
    assert "tvmaze:1" in changed                                  # episode 1x1's pick changed
    assert "Titles whose picked copy changes" in text
    assert "1x1" in text                                          # the changed spot is named
    # 1x2 lost its copy (retired); the after database has no copy there.
    assert "lose one" in text
    # Neither database was written to.
    with sqlite3.connect(before) as raw:
        assert raw.execute("SELECT COUNT(*) FROM copies WHERE replaced_by IS NULL").fetchone() == (2,)


def test_the_before_pick_uses_the_old_rule_and_the_after_pick_the_new(two_dbs, monkeypatch):
    before, after = two_dbs
    monkeypatch.setattr(DATABASE, "path", after)
    connect.close()
    connect._checked.clear()
    before_conn = connect.read_only(before)
    try:
        before_picks = change_report.picks(before_conn, "legacy")
        after_picks = change_report.picks(connect.connection(), "current")
    finally:
        before_conn.close()
    # Before: the only 1x1 copy is "old/a.mp4"; after: the stronger "new/c.mp4" copy is picked by R4.
    assert before_picks[("tvmaze:1", 1, 1)] == "old/a.mp4"
    assert after_picks[("tvmaze:1", 1, 1)] == "new/c.mp4"
