import json

from rewind.services import loudness
from rewind.store import loudness as levels


def write_schedule(folder, n, media, slots, pid="preset_0"):
    # A profile's schedules live in web/public/schedules/<id>/<id>_schedule_N.json (loudness globs */*_schedule_*)
    d = folder / pid
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{pid}_schedule_{n}.json").write_text(json.dumps({"channel": f"Channel {n}", "number": n, "version": 2,
                                                            "media": media, "slots": slots}))


def test_airing_order_starts_from_now_and_takes_channels_in_turn(tmp_path, monkeypatch):
    monkeypatch.setattr(loudness, "SCHEDULES", tmp_path)
    m = lambda i, f: {"id": i, "file": f}   # noqa: E731
    # Channel 1: a (100s), b (100s), c (100s); channel 2: x (150s), y (150s); closedowns have no file
    write_schedule(tmp_path, 1, [m("a", "1"), m("b", "1"), m("c", "1")], [[0, 100], [1, 100], [2, 100]])
    write_schedule(tmp_path, 2, [m("x", "1"), m("y", "1"), {"id": "closedown", "file": ""}], [[0, 150], [1, 150], [2, 0.1]])
    now = loudness.EPOCH + 3 * 300 + 120   # three whole loops of channel 1, then b is on; on channel 2, x
    assert loudness.airing_order(now) == ["b/1", "x/1", "c/1", "y/1", "a/1"]


def test_epoch_matches_the_player():
    assert loudness.EPOCH == 1767225600   # Date.UTC(2026, 0, 1) / 1000 in web/src/lib/schedule.ts


def test_measures_what_needs_it_and_sets_loudness_check(f2, monkeypatch):
    f2.file("up", "a.mp4", duration=1800.0)
    f2.file("up", "b.mp4", duration=1800.0)
    levels.save_level(("up", "b.mp4"), -21.0, False, "1")   # already measured: loudness_check is already true
    monkeypatch.setattr(loudness, "SCHEDULES", type("P", (), {"glob": lambda self, pattern: []})())
    measured, unreadable = loudness.run(measure=lambda t: -23.5)
    assert measured == 1 and unreadable == 0
    assert levels.levels()[("up", "a.mp4")] == (-23.5, False)
    from rewind.store import archive
    assert archive.file("up", "a.mp4")["loudness_check"] is True


def test_a_list_narrows_it_to_those_titles(f2, monkeypatch, tmp_path):
    f2.show("tvmaze:1", "Red Dwarf")
    f2.file("rd", "a.mp4", duration=1800.0)
    f2.file("other", "b.mp4", duration=1800.0)
    f2.place("tvmaze:1", ("rd", "a.mp4"), 1, 1)
    monkeypatch.setattr(loudness, "SCHEDULES", type("P", (), {"glob": lambda self, pattern: []})())
    path = tmp_path / "list.txt"
    path.write_text("Red Dwarf\n", encoding="utf-8")
    measured, _ = loudness.run(path, measure=lambda t: -20.0)
    assert measured == 1
    from rewind.store import archive
    assert archive.file("other", "b.mp4")["loudness_check"] is False   # not on the list: left alone


def test_a_measurement_that_cannot_be_read_is_kept_as_none(f2, monkeypatch):
    f2.file("up", "a.mp4", duration=1800.0)
    monkeypatch.setattr(loudness, "SCHEDULES", type("P", (), {"glob": lambda self, pattern: []})())
    measured, unreadable = loudness.run(measure=lambda t: None)
    assert measured == 1 and unreadable == 1
    assert levels.levels()[("up", "a.mp4")] == (None, False)


# ---------- a file far shorter than its listing ----------

NO_SCHEDULES = type("P", (), {"glob": lambda self, pattern: []})()
# ffmpeg's report on a sample, as it prints it (trimmed): the input's length, then the R128 summary
REPORT = """Input #0, mov,mp4,m4a,3gp,3g2,mj2, from 'https://archive.org/download/rw/s01e06.mp4':
  Duration: 00:00:28.80, start: 0.000000, bitrate: 512 kb/s
[Parsed_ebur128_0 @ 0000] Summary:

  Integrated loudness:
    I:         -24.3 LUFS
"""


def test_the_level_and_the_files_length_are_read_from_ffmpegs_report():
    from rewind.library.steps import loudness as step
    assert step.length_in(REPORT) == 28.8 and step.level_in(REPORT) == -24.3
    assert step.length_in("  Duration: 01:02:03.50, start: 0") == 3723.5
    assert step.length_in("no input") is None and step.level_in(None) is None


def test_a_file_is_short_only_under_half_its_listing():
    from rewind.library.steps.loudness import short_by
    assert short_by(28.8, 1740) == "short: measured 29s of 1740s listed"
    assert short_by(1500, 1740) is None and short_by(None, 1740) is None and short_by(28.8, 0) is None


def mark(key):
    from rewind.store import archive
    return archive.file(*key)["broken"]


def test_a_file_far_shorter_than_listed_is_marked_broken_and_reported(f2, monkeypatch, tmp_path):
    """Robot Wars S01E06: 28.8 seconds, listed as 29 minutes. Marked as it's saved, so nothing schedules it."""
    f2.file("rw", "s01e06.mp4", duration=1740.0)
    f2.file("rw", "s01e07.mp4", duration=1740.0)
    monkeypatch.setattr(loudness, "SCHEDULES", NO_SCHEDULES)
    monkeypatch.setattr(loudness, "REPORT", tmp_path / "loudness.md")
    lengths = {"s01e06.mp4": 28.8, "s01e07.mp4": 1738.0}
    loudness.run(measure=lambda t: (-24.0, lengths[t["file"]]))
    assert mark(("rw", "s01e06.mp4")) == "short: measured 29s of 1740s listed"
    assert mark(("rw", "s01e07.mp4")) is None
    report = (tmp_path / "loudness.md").read_text(encoding="utf-8")
    assert "1 far shorter than listed" in report and "rw/s01e06.mp4: short:" in report


def test_the_length_is_kept_with_the_level(f2):
    f2.file("rw", "a.mp4", duration=1740.0)
    levels.save_level(("rw", "a.mp4"), -23.0, False, "1", 1738.0)
    from rewind.store.connect import connection
    assert connection().execute("SELECT file_seconds FROM loudness").fetchone() == (1738.0,)


def test_a_viewers_mark_is_never_overwritten_or_cleared_by_a_length(f2):
    from rewind.store import archive
    f2.file("rw", "a.mp4", duration=1740.0)
    archive.mark_broken(("rw", "a.mp4"), "reports: no video")
    levels.save_level(("rw", "a.mp4"), -23.0, False, "1", 28.8, "short: measured 29s of 1740s listed")
    assert mark(("rw", "a.mp4")) == "reports: no video"
    levels.save_level(("rw", "a.mp4"), -23.0, False, "1", 1738.0, None)
    assert mark(("rw", "a.mp4")) == "reports: no video"


def test_a_short_mark_clears_when_the_file_measures_whole_but_not_on_a_level_alone(f2):
    """A replaced upload measured again at its full length is no longer short; a viewer's report measuring the level
    again (no length) leaves the mark as it was."""
    key = ("rw", "a.mp4")
    f2.file(*key, duration=1740.0)
    levels.save_level(key, -23.0, False, "1", 28.8, "short: measured 29s of 1740s listed")
    levels.save_level(key, -22.0, False, "1")             # (a level alone, as Set the level does)
    assert mark(key) == "short: measured 29s of 1740s listed"
    levels.save_level(key, -22.0, False, "1", 1738.0, None)
    assert mark(key) is None


def test_a_file_marked_short_is_no_usable_copy(f2):
    """The mark is the one every reader honours: the usable_copies view, so availability and the pick skip it."""
    f2.show("tvmaze:1", "Robot Wars")
    f2.file("rw", "s01e06.mp4", duration=1740.0)
    f2.place("tvmaze:1", ("rw", "s01e06.mp4"), 1, 1)
    from rewind.store.connect import connection
    usable = lambda: connection().execute("SELECT COUNT(*) FROM usable_copies").fetchone()[0]   # noqa: E731
    assert usable() == 1
    levels.save_level(("rw", "s01e06.mp4"), -24.0, False, "1", 28.8, "short: measured 29s of 1740s listed")
    assert usable() == 0


def test_unreadable_on_live_copies_is_the_files_with_no_level_and_no_length_a_live_copy_plays(f2):
    from rewind.store import copies
    f2.show("tvmaze:1", "Red Dwarf", episodes=[(1, n) for n in range(1, 6)])
    for name in ("gone.mp4", "silent.mp4", "fine.mp4", "wrong.mp4", "loose.mp4"):
        f2.file("rd", name, duration=1800.0)
    for n, name in enumerate(("gone.mp4", "silent.mp4", "fine.mp4"), 1):
        f2.place("tvmaze:1", ("rd", name), 1, n)
    copies.mark_wrong(f2.place("tvmaze:1", ("rd", "wrong.mp4"), 1, 4), "not it")
    levels.save_level(("rd", "gone.mp4"), None, False, "1")              # couldn't open it: no level, no length
    levels.save_level(("rd", "silent.mp4"), None, False, "1", 1790.0)    # opened (a length), but silent
    levels.save_level(("rd", "fine.mp4"), -22.0, False, "1", 1790.0)
    levels.save_level(("rd", "wrong.mp4"), None, False, "1")             # its only copy is marked wrong
    levels.save_level(("rd", "loose.mp4"), None, False, "1")             # on no copy
    assert levels.unreadable_on_live_copies() == [("rd", "gone.mp4")]


def test_files_measures_exactly_the_listed_files_again(f2, monkeypatch, tmp_path):
    f2.file("rd", "a.mp4", duration=1800.0)
    f2.file("rd", "sub/b.mp4", duration=1800.0)
    f2.file("other", "c.mp4", duration=1800.0)
    levels.save_level(("rd", "a.mp4"), None, False, "1")   # measured and unreadable: loudness_check already true
    monkeypatch.setattr(loudness, "SCHEDULES", type("P", (), {"glob": lambda self, pattern: []})())
    path = tmp_path / "files.txt"
    path.write_text("# a comment\nrd/a.mp4\n\nrd/sub/b.mp4\nrd/a.mp4\nnowhere/x.mp4\n", encoding="utf-8")
    asked = []
    measured, unreadable = loudness.run(files_path=path, measure=lambda t: asked.append(t["file"]) or (-20.0, 1790.0))
    assert sorted(asked) == ["a.mp4", "sub/b.mp4"] and measured == 2 and unreadable == 0
    assert levels.levels()[("rd", "a.mp4")] == (-20.0, False)
    from rewind.store import archive
    assert archive.file("other", "c.mp4")["loudness_check"] is False   # not on the list: left alone


def test_a_files_line_without_a_file_name_is_refused(tmp_path):
    import pytest
    path = tmp_path / "files.txt"
    path.write_text("just-an-identifier\n", encoding="utf-8")
    with pytest.raises(ValueError):
        loudness.read_files(path)


def test_data_reports_loudness_unreadable_writes_a_file_list(f2):
    from rewind.services import data_reports
    f2.show("tvmaze:1", "Red Dwarf")
    f2.file("rd", "gone.mp4", duration=1800.0)
    f2.place("tvmaze:1", ("rd", "gone.mp4"), 1, 1)
    levels.save_level(("rd", "gone.mp4"), None, False, "1")
    md, txt = data_reports.run("loudness-unreadable")
    lines = [line for line in txt.read_text(encoding="utf-8").splitlines() if not line.startswith("#")]
    assert lines == ["rd/gone.mp4"] and "loudness --files" in txt.read_text(encoding="utf-8")
    assert loudness.read_files(txt) == [("rd", "gone.mp4")]
