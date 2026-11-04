import json

from rewind.services import loudness
from rewind.store.f2 import loudness as levels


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
    from rewind.store.f2 import archive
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
    from rewind.store.f2 import archive
    assert archive.file("other", "b.mp4")["loudness_check"] is False   # not on the list: left alone


def test_a_measurement_that_cannot_be_read_is_kept_as_none(f2, monkeypatch):
    f2.file("up", "a.mp4", duration=1800.0)
    monkeypatch.setattr(loudness, "SCHEDULES", type("P", (), {"glob": lambda self, pattern: []})())
    measured, unreadable = loudness.run(measure=lambda t: None)
    assert measured == 1 and unreadable == 1
    assert levels.levels()[("up", "a.mp4")] == (None, False)
