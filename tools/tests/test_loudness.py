import json

from rewind import db, loudness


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


def test_estimates_are_flagged(database):
    db.save_loudness("s/1.mp4", -21.0)
    db.save_loudness("s/2.mp4", -21.0, estimated=True)
    assert db.loudness(with_estimates=True) == {"s/1.mp4": (-21.0, False), "s/2.mp4": (-21.0, True)}
    assert db.loudness() == {"s/1.mp4": -21.0, "s/2.mp4": -21.0}
