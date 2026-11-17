import json

import pytest

from rewind.library import copies as library_copies
from rewind.services import schedule
from rewind.services import viewer_reports as reports
from rewind.services.schedule import DAY, daypart
from rewind.store import archive, availability, connect, loudness
from rewind.store import copies as store_copies
from rewind.store import viewer_reports as kept


def upload(f2, identifier, file="a.mp4", **extra):
    """A file in the new-schema database, as retrieval leaves it."""
    return f2.file(identifier, file, duration=1800.0, **extra)


def report(n, identifier, kind, file="a.mp4", reporter="r1", at=60.0, when="2026-11-02T12:00:00.000Z"):
    return {"n": n, "id": identifier, "file": file, "profile": "classic", "channel": 3, "report": kind,
            "video_timestamp": at, "report_timestamp": when, "reporter": reporter}


def crowd(start, identifier, kind, count=20, first=0):
    """`count` different viewers' reports of the same video."""
    return [report(start + i, identifier, kind, reporter=f"v{first + i}") for i in range(count)]


def test_parse_d1_reads_wrangler_json():
    out = 'some banner\n[{"results": [{"n": 1, "id": "x", "file": "a.mp4", "report": "nsfw:gore", "extra": 9}], "success": true}]'
    rows = reports.parse_d1(out)
    assert rows[0]["id"] == "x" and rows[0]["report"] == "nsfw:gore" and "extra" not in rows[0]


def test_the_reasons_and_their_labels():
    assert len(reports.KINDS) == 20 and reports.KINDS["site:player"] == "Site: Player"
    assert reports.reason_of("incorrect_data:rating") == "incorrect_data"
    assert reports.reason_label("incorrect_data") == "Incorrect data" and reports.reason_label("old") == "old"


HAND = {"_help": ["..."], "other": {"exclude": "why"}}


@pytest.fixture
def overrides(tmp_path, monkeypatch):
    """The hand corrections file, which viewers' reports never write (R5.1, R5.4): marks go to the database."""
    from rewind.library.steps import upload_excludes_import
    path = tmp_path / "uploads.json"
    path.write_text(json.dumps(HAND))
    monkeypatch.setattr(upload_excludes_import, "UPLOADS_JSON", path)
    return path


def test_pulling_changes_nothing_however_many_viewers_agree(f2, overrides, monkeypatch):
    """No report acts on its own (owner, 12 Nov 2026): a crowd's reports are kept, open, for the owner to resolve."""
    upload(f2, "gone")
    upload(f2, "rude")
    loudness.save_level(("gone", "a.mp4"), -30.0, False, "1")
    monkeypatch.setattr(reports, "pull", lambda: kept.save_reports([*crowd(1, "gone", "broken:never_loads"),
                                                                    *crowd(100, "rude", "nsfw:nudity")]))
    reports.pull_reports()
    assert archive.file("gone", "a.mp4")["broken"] is None and archive.file("rude", "a.mp4")["nsfw"] is False
    assert loudness.levels()[("gone", "a.mp4")][0] == -30.0
    assert len(kept.pending_reports()) == 40
    assert json.loads(overrides.read_text()) == HAND


def test_review_groups_by_upload_and_reason_open_first(f2):
    f2.show("tvmaze:1", "Red Dwarf", episodes=[(1, 1)])
    f2.place("tvmaze:1", upload(f2, "rd"), 1, 1)
    upload(f2, "old")
    kept.save_reports([report(1, "old", "nsfw:gore", when="2026-11-03T00:00:00Z"),
                       report(2, "rd", "broken:freezes", reporter="a", at=75),
                       report(3, "rd", "broken:errors", reporter="b", when="2026-11-01T00:00:00Z"),
                       report(4, "rd", "incorrect_data:title", reporter="a"),
                       report(5, "gone", "site:player"),
                       {"n": 6, "report": "site:player"}])   # (nothing named: not an upload's)
    reports.resolve("old", "a.mp4", "nsfw", "dismiss", why="a film's poster")
    got = reports.review()
    assert [(u["id"], u["open"]) for u in got] == [("rd", 3), ("gone", 1), ("old", 0)]
    rd = got[0]
    assert rd["marks"] == {"held": True, "broken": None, "nsfw": False, "lufs": None}
    assert [(c["title_name"], c["season"], c["episode"]) for c in rd["copies"]] == [("Red Dwarf", 1, 1)]
    broken = rd["reasons"][0]
    assert (broken["reason"], broken["label"], broken["open"], broken["viewers"]) == ("broken", "Broken", 2, 2)
    first = broken["reports"][0]
    assert (first["said"], first["where"], first["at_text"]) == ("Broken: Freezes", "ITV", "1:15")
    assert first["video"].endswith("/rd/a.mp4#t=75") and "reporter" not in first
    assert got[1]["marks"]["held"] is False and got[1]["title"] == "a.mp4"
    old = got[2]["reasons"][0]
    assert old["outcome"] == "dismissed: a film's poster" and old["handled"]


def test_resolving_marks_the_file_and_closes_the_reports_together(f2, overrides):
    for name in ("gone", "rude", "loud"):
        upload(f2, name)
    loudness.save_level(("loud", "a.mp4"), -30.0, False, "1")
    kept.save_reports([report(1, "gone", "broken:never_loads"), report(2, "gone", "broken:errors", reporter="b"),
                       report(3, "gone", "nsfw:gore"), report(4, "rude", "nsfw:nudity"),
                       report(5, "loud", "quality:sound")])
    done = reports.resolve("gone", "a.mp4", "broken", "remove", why="archive.org answers 404")
    assert done["resolved"] == [1, 2] and done["outcome"] == "removed: archive.org answers 404"
    assert archive.file("gone", "a.mp4")["broken"] == "viewers: archive.org answers 404"
    assert [r["n"] for r in kept.pending_reports()] == [3, 4, 5]   # the NSFW report of it is still open
    reports.resolve("rude", "a.mp4", "nsfw", "nsfw")
    assert archive.file("rude", "a.mp4")["nsfw"] is True
    out = reports.resolve("loud", "a.mp4", "quality", "level", lufs=-18.0)
    assert loudness.levels()[("loud", "a.mp4")][0] == -18.0 and "was -30.0 LUFS" in out["outcome"]
    assert [r["n"] for r in kept.pending_reports()] == [3]
    assert json.loads(overrides.read_text()) == HAND


def test_a_resolution_that_cant_be_made_changes_nothing(f2):
    upload(f2, "x")
    kept.save_reports([report(1, "x", "quality:sound"), report(2, "gone", "broken:errors")])
    for args, field in [(("x", "a.mp4", "quality", "level"), "lufs"),
                        (("x", "a.mp4", "quality", "level", None, None, 5.0), "lufs"),
                        (("x", "a.mp4", "quality", "explode"), "action"),
                        (("x", "a.mp4", "broken", "remove"), "reason"),        # no open Broken reports of it
                        (("x", "a.mp4", "quality", "wrong", None, 99), "copy_id"),
                        (("gone", "a.mp4", "broken", "remove"), "file")]:     # not held
        with pytest.raises(reports.Unresolvable) as e:
            reports.resolve(*args)
        assert e.value.field == field
    assert len(kept.pending_reports()) == 2
    assert reports.resolve("gone", "a.mp4", "broken", "dismiss")["outcome"] == "dismissed"   # (dismissed all the same)


def test_checking_and_measuring_write_nothing(f2, monkeypatch):
    upload(f2, "x")
    loudness.save_level(("x", "a.mp4"), -30.0, False, "1")
    kept.save_reports([report(1, "x", "quality:sound", at=600), report(2, "x", "broken:freezes", at=90)])
    monkeypatch.setattr(reports, "verify_broken", lambda t: (None, "archive.org didn't answer"))
    asked = []
    monkeypatch.setattr(reports, "louder_reading", lambda t, moments: asked.append(sorted(moments)) or -17.5)
    assert reports.check_file("x", "a.mp4") == {"verdict": "unknown", "why": "archive.org didn't answer"}
    assert reports.measure("x", "a.mp4") == {"lufs": -17.5, "on_file": -30.0}
    assert asked == [[90, 600]]
    assert loudness.levels()[("x", "a.mp4")][0] == -30.0 and len(kept.pending_reports()) == 2
    with pytest.raises(reports.Unresolvable):
        reports.check_file("gone", "a.mp4")


def test_pulls_carry_on_from_the_last_report(f2):
    assert kept.last_report() == 0
    kept.save_reports([report(3, "x", "nsfw:nudity"), report(7, "y", "nsfw:nudity")])
    kept.save_reports([report(7, "y", "nsfw:nudity")])   # pulled again: kept once
    assert kept.last_report() == 7
    assert len(kept.pending_reports()) == 2


def test_a_failed_pull_stops_the_command_with_why(f2, monkeypatch):
    def fail():
        raise reports.PullFailed("Couldn't pull reports from D1")
    monkeypatch.setattr(reports, "pull", fail)
    with pytest.raises(SystemExit, match="Couldn't pull"):
        reports.pull_reports()


# ---------- the wrong-copy trigger (wrong-copy-fallback R4.2) and the hand path (R4.3) ----------


def _pick(key):
    """library.copies.pick over the live copies of `key` (the schedule/site choice)."""
    from rewind.store.archive import catalogue_files
    from rewind.store.copies import placements
    items = {e.get("key", e["id"]): e for e in catalogue_files()}
    found = library_copies.copies(placements(), items).get(key, {})
    return {spot: library_copies.pick(cs) for spot, cs in found.items()}


def _displace(keeper_id, extra_ids):
    with connect.transaction() as conn:
        store_copies.displace_extras(conn, keeper_id, extra_ids)


STRONG = [{"check": c, "result": "agrees", "detail": None} for c in ("placing", "number", "runtime", "link")]
WEAK = [{"check": "placing", "result": "agrees", "detail": None}]


def test_incorrect_data_changes_nothing_until_resolved(f2, overrides):
    """Incorrect data reports, however many, set nothing going: no wrong mark, no revive, until the owner says."""
    f2.show("tvmaze:1", "Red Dwarf", episodes=[(1, 1)])
    key = f2.file("rd", "a.mp4")
    f2.place("tvmaze:1", key, 1, 1, checks=STRONG)
    kept.save_reports(crowd(1, "rd", "incorrect_data:title"))
    assert store_copies.of_title("tvmaze:1")[0]["wrong_reason"] is None   # nothing marked
    assert not reports.revived_file().exists()


def test_resolving_as_wrong_marks_the_copy_and_revives_the_spot(f2, overrides):
    """The owner marks the reported copy wrong: its spot's displaced siblings are revived (R4.1) and the revive logged;
    the pick moves to the revived sibling, so the episode is not dark."""
    f2.show("tvmaze:1", "Red Dwarf", episodes=[(1, 1)])
    key = f2.file("rd", "a.mp4", playable=True)
    keeper = f2.place("tvmaze:1", key, 1, 1, checks=STRONG)
    sibling = f2.place("tvmaze:1", f2.file("rd2", "a.mp4", playable=True), 1, 1, checks=WEAK)
    _displace(keeper, [sibling])                                     # the sibling is displaced (post-consolidation)
    assert _pick("tvmaze:1")[(1, 1)]["item"] == "rd/a.mp4"           # the keeper is the pick today
    kept.save_reports([report(1, "rd", "incorrect_data:title")])
    done = reports.resolve("rd", "a.mp4", "incorrect_data", "wrong", why="it's series 2", copy_id=keeper)
    assert done["revived"] == [sibling] and "1 displaced copy revived" in done["outcome"]
    wrong = next(c for c in _all_copies("tvmaze:1") if c["id"] == keeper)
    assert wrong["wrong_reason"] == "viewers: it's series 2"
    assert sibling in [c["id"] for c in store_copies.of_title("tvmaze:1")]   # revived
    assert _pick("tvmaze:1")[(1, 1)]["item"] == "rd2/a.mp4"          # the pick moved to the sibling: not dark
    assert availability.of_titles(["tvmaze:1"])["tvmaze:1"]["available"] is True
    log = reports.revived_file().read_text(encoding="utf-8").splitlines()
    assert log[0].startswith("when\t") and str(sibling) in log[1]
    assert kept.pending_reports() == []


def test_a_file_on_several_titles_offers_each_copy_and_marks_only_the_one_chosen(f2, overrides):
    f2.show("tvmaze:1", "Show One", episodes=[(1, 1)])
    f2.show("tvmaze:2", "Show Two", episodes=[(1, 1)])
    key = f2.file("shared", "a.mp4")
    one = f2.place("tvmaze:1", key, 1, 1, checks=STRONG)
    two = f2.place("tvmaze:2", key, 1, 1, checks=STRONG)
    kept.save_reports([report(1, "shared", "incorrect_data:title")])
    [shared] = reports.review()
    assert sorted(c["id"] for c in shared["copies"]) == sorted([one, two])
    reports.resolve("shared", "a.mp4", "incorrect_data", "wrong", copy_id=two)
    assert all(c["wrong_reason"] is None for c in store_copies.of_title("tvmaze:1"))
    assert store_copies.of_title("tvmaze:2")[0]["wrong_reason"] == "viewers: incorrect data"
    assert [c["id"] for c in reports.review()[0]["copies"]] == [one]


def test_the_hand_mark_wrong_command_marks_and_revives(f2, capsys):
    """mark-wrong COPY_ID --reason: a DB mark through the service (R4.3), never a catalogue/ file."""
    f2.show("tvmaze:1", "Red Dwarf", episodes=[(1, 1)])
    keeper = f2.place("tvmaze:1", f2.file("a", "a.mp4", playable=True), 1, 1, checks=STRONG)
    sibling = f2.place("tvmaze:1", f2.file("b", "b.mp4", playable=True), 1, 1, checks=WEAK)
    _displace(keeper, [sibling])
    spot, revived = reports.mark_wrong(keeper, "the wrong episode")
    assert spot == ("episode", store_copies.spot_of(connect.connection(), sibling)[0])
    assert revived == [sibling]
    marked = next(c for c in _all_copies("tvmaze:1") if c["id"] == keeper)
    assert marked["wrong_reason"] == "hand: the wrong episode"
    assert _pick("tvmaze:1")[(1, 1)]["item"] == "b/b.mp4"
    assert str(sibling) in reports.revived_file().read_text(encoding="utf-8")


def test_the_case_3_end_to_end_a_wrong_keeper_falls_back_to_the_sibling(f2):
    """Case 3 acceptance (R5.2): a settled keeper is marked wrong -> its displaced sibling is revived ->
    library.copies.pick returns the sibling -> the episode is NOT dark; with no usable sibling, the spot is open so
    recheck would re-fetch."""
    f2.show("tvmaze:1", "Red Dwarf", episodes=[(1, 1)])
    keeper = f2.place("tvmaze:1", f2.file("good", "a.mp4", playable=True), 1, 1, checks=STRONG)
    sibling = f2.place("tvmaze:1", f2.file("sib", "a.mp4", playable=True), 1, 1, checks=WEAK)
    _displace(keeper, [sibling])
    assert [c["id"] for c in store_copies.of_title("tvmaze:1")] == [keeper]   # consolidated to one
    reports.mark_copy_wrong(keeper, "wrong episode")
    # The sibling is back and is now the pick; the episode is available (not dark).
    assert sibling in [c["id"] for c in store_copies.of_title("tvmaze:1")]
    assert _pick("tvmaze:1")[(1, 1)]["item"] == "sib/a.mp4"
    assert availability.of_titles(["tvmaze:1"])["tvmaze:1"]["available"] is True

    # No usable sibling: the spot is open (request.held is False), so recheck re-fetches.
    f2.show("tvmaze:2", "No Fallback", episodes=[(1, 1)])
    only = f2.place("tvmaze:2", f2.file("only", "a.mp4", playable=True), 1, 1, checks=STRONG)
    reports.mark_copy_wrong(only, "wrong episode")
    assert availability.of_titles(["tvmaze:2"])["tvmaze:2"]["available"] is False
    from rewind.services import request
    from rewind.store import titles as store_titles
    title = store_titles.title("tvmaze:2")
    assert request.held(title) is False   # the spot is open, so recheck would re-fetch (R4.1)


def _all_copies(key):
    """Every copy of a title, displaced ones too, read raw (so a wrong-marked keeper is seen even if it were
    displaced)."""
    import sqlite3

    from rewind.config import DATABASE
    with sqlite3.connect(DATABASE.path) as conn:
        rows = conn.execute("SELECT c.id, c.wrong_reason FROM copies c JOIN titles t ON t.id = c.title_id "
                            "WHERE t.key = ?", (key,)).fetchall()
    return [{"id": cid, "wrong_reason": why} for cid, why in rows]


# ---------- NSFW in the schedules (now a version 2 select-route channel, task 34) ----------

def _channel(**kw):
    from rewind.library.profile_v2 import read_channel
    base = {"number": 1, "first_shown_on": "BBC One", "hours": [0, 24], "films": "no"}
    return read_channel({**base, **kw}, "test")


def _show(name, episodes, **extra):
    eps = [{"season": 1, "number": n, "available": True, "special": False} for n in range(1, episodes + 1)]
    return {"key": name, "kind": "show", "name": name, "genres": ["Drama"], "subjects": [],
            "first_shown_on": "BBC One", "seasons": [{"number": 1, "year": 1995}], "episodes": eps,
            "episodes_available": episodes, **extra}


def _ep_item(name, number, nsfw=False):
    key = f"{name}-s1e{number}"
    return {"id": key, "key": key, "file": f"{name}-{number}.mp4", "kind": "episode", "status": "ok",
            "title": f"{name} 1x{number}", "channel": "BBC One", "duration": 1800, "nsfw": nsfw,
            "chapters": [{"at": 0, "title": name}], "programme": name}


def _copies(name, episodes, nsfw_first=False):
    return {(1, n): [{"item": f"{name}-s1e{n}", "source": "archive.org", "link": "", "file": "", "playable": True,
                      "checked": None, "fails": 0, "nsfw": nsfw_first and n == 1}] for n in range(1, episodes + 1)}


def run_channel(tmp_path, monkeypatch, ch, titles, copies, items):
    monkeypatch.setattr(schedule, "SCHEDULES", tmp_path)
    monkeypatch.setattr(schedule, "ROOT", tmp_path)
    schedule.schedule({"items": items}, ch, titles=titles, copies=copies)
    pid = ch["profile"]
    s = json.loads((tmp_path / pid / f"{pid}_schedule_{ch['number']}.json").read_text())
    clock, out = 0.0, []
    for m, length, *_ in s["slots"]:
        out.append((clock, s["media"][m]))
        clock += length
    return out


def nsfw_fixture():
    """Two shows, 6 episodes each; Alpha's episode one is reported NSFW (on both its copy and its crawl item)."""
    titles = [_show("Alpha", 6), _show("Beta", 6)]
    copies = {"Alpha": _copies("Alpha", 6, nsfw_first=True), "Beta": _copies("Beta", 6)}
    items = ([_ep_item("Alpha", n, nsfw=(n == 1)) for n in range(1, 7)]
             + [_ep_item("Beta", n) for n in range(1, 7)])
    return titles, copies, items


def test_nsfw_goes_out_only_at_night(tmp_path, monkeypatch):
    # The watershed on (an ordinary channel), the reported episode still airs but only at night.
    ch = _channel(number=3, watershed=True)
    slots = run_channel(tmp_path, monkeypatch, ch, *[nsfw_fixture()[i] for i in (0, 1, 2)])
    aired = [clock for clock, m in slots if m.get("file") == "Alpha-1.mp4"]
    assert aired, "the reported episode still goes out"
    assert all(daypart(clock % DAY) == "night" for clock in aired)


def test_nsfw_never_on_the_childrens_channel(tmp_path, monkeypatch):
    # A children's channel (nsfw false) keeps the reported episode off entirely.
    ch = _channel(number=5, nsfw=False)
    slots = run_channel(tmp_path, monkeypatch, ch, *[nsfw_fixture()[i] for i in (0, 1, 2)])
    assert any(m.get("file") == "Beta-1.mp4" for _, m in slots)
    assert not any(m.get("file") == "Alpha-1.mp4" for _, m in slots)


def test_a_report_from_the_vcr_is_named_vhs():
    """rewind-video R7: the VCR sends profile "vhs" and channel 0, which name no profile's channel."""
    from rewind.services.viewer_reports import channel_name
    assert channel_name("vhs", 0) == "VHS"
