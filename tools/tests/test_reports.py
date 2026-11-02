import json

import pytest

from rewind import db, reports, schedule
from rewind.classify import apply_override
from rewind.schedule import DAY, daypart


def item(identifier, file="a.mp4", kind="episode", **extra):
    return {"id": identifier, "key": f"{identifier}/{file}", "file": file, "kind": kind, "status": "ok", "title": identifier,
            "channel": "ITV", "duration": 1800, "chapters": [{"at": 0, "title": identifier}], "programme": identifier, **extra}


def report(n, identifier, kind, file="a.mp4", reporter="r1", at=60.0):
    return {"n": n, "id": identifier, "file": file, "profile": "classic", "channel": 3, "report": kind,
            "video_timestamp": at, "report_timestamp": "2026-11-02T12:00:00.000Z", "reporter": reporter}


def crowd(start, identifier, kind, count=None, first=0):
    """`count` different viewers' reports of the same video (by default, just enough for it to be acted on)."""
    count = reports.AUTO_AFTER + 1 if count is None else count
    return [report(start + i, identifier, kind, reporter=f"v{first + i}") for i in range(count)]


def test_parse_d1_reads_wrangler_json():
    out = 'some banner\n[{"results": [{"n": 1, "id": "x", "file": "a.mp4", "report": "nsfw:gore", "extra": 9}], "success": true}]'
    rows = reports.parse_d1(out)
    assert rows[0]["id"] == "x" and rows[0]["report"] == "nsfw:gore" and "extra" not in rows[0]


def test_overrides_tag_nsfw_and_drop_broken_files():
    ep1, ep2 = item("s", "1.mp4"), item("s", "2.mp4")
    override = {"nsfw": True, "broken": {"2.mp4": "the file is 0:29 long, listed as 29:00"}}
    apply_override(ep1, override)
    apply_override(ep2, override)
    assert ep1["nsfw"] and ep1["status"] == "ok"
    assert ep2["status"] == "rejected" and ep2["reason"].startswith("reported broken")


@pytest.fixture
def overrides(tmp_path, monkeypatch):
    path = tmp_path / "overrides.json"
    path.write_text(json.dumps({"_help": ["..."], "other": {"exclude": "why"}}))
    monkeypatch.setattr(reports, "OVERRIDES", path)
    return path


def test_act_on_each_kind(database, overrides, monkeypatch):
    items = [item("gone"), item("plays"), item("rude"), item("loud"), item("quiet"), item("wrong")]
    db.save_items(items)
    db.save_loudness("loud/a.mp4", -30.0)
    db.save_loudness("quiet/a.mp4", -20.0)
    monkeypatch.setattr(reports, "verify_broken", lambda t: ("broken", "archive.org answers 404") if t["id"] == "gone"
                        else ("plays", "it loads"))
    monkeypatch.setattr(reports, "louder_reading", lambda t, moments: -18.0 if t["id"] == "loud" else -19.5)
    # Enough viewers for the automatic ones to go ahead
    pending = [*crowd(100, "gone", "broken:never_loads"), *crowd(200, "plays", "broken:no_video"),
               *crowd(300, "rude", "nsfw:nudity"), *crowd(400, "loud", "quality:sound"),
               *crowd(500, "quiet", "quality:sound"), report(7, "wrong", "incorrect_data:title"),
               report(8, "missing", "broken:freezes")]
    db.save_reports(pending)
    entries = reports.act(db.pending_reports(), db.load_items())
    got = {(e["id"], e["kind"]): (e["section"], e["outcome"]) for e in entries}

    assert got[("gone", "broken")][0] == "done"
    assert got[("plays", "broken")][0] == "check"
    assert got[("rude", "nsfw")][0] == "done"
    assert got[("loud", "loudness")][0] == "done"
    assert got[("quiet", "loudness")][0] == "check"   # no louder than on file: nothing to turn down
    assert got[("wrong", "check")][0] == "check"
    assert got[("missing", "broken")][0] == "check"   # not in the catalogue

    # Overrides keep the changes for the next crawl; the database has them already for the next schedule
    o = json.loads(overrides.read_text())
    assert o["gone"] == {"broken": {"a.mp4": "archive.org answers 404"}}
    assert o["rude"] == {"nsfw": True}
    assert o["other"] == {"exclude": "why"} and "_help" in o
    by_id = {t["id"]: t for t in db.load_items()}
    assert by_id["gone"]["status"] == "rejected"
    assert by_id["rude"]["nsfw"] is True
    assert db.loudness()["loud/a.mp4"] == -18.0 and db.loudness()["quiet/a.mp4"] == -20.0
    assert db.pending_reports() == []   # all dealt with

    rows = reports.report_rows(db.all_reports(), db.load_items())
    assert len(rows) == 5 * (reports.AUTO_AFTER + 1) + 2
    gone = [r for r in rows if r["id"] == "gone"]
    assert len(gone) == reports.AUTO_AFTER + 1 and gone[0]["outcome"] == "removed: archive.org answers 404"
    assert gone[0]["at_text"] == "1:00" and gone[0]["video"].endswith("/gone/a.mp4#t=60")
    assert gone[0]["where"] == "ITV"


def test_a_few_reports_are_only_flagged(database, overrides, monkeypatch):
    db.save_items([item("gone"), item("rude"), item("loud")])
    db.save_loudness("loud/a.mp4", -30.0)
    checked = []
    monkeypatch.setattr(reports, "verify_broken", lambda t: checked.append(t) or ("broken", "404"))
    monkeypatch.setattr(reports, "louder_reading", lambda t, moments: checked.append(t) or -10.0)
    # Ten viewers, and one of them reporting it again the same day: still ten
    few = [*crowd(100, "gone", "broken:errors", reports.AUTO_AFTER), report(200, "gone", "broken:freezes", reporter="v0"),
           report(1, "rude", "nsfw:nudity"), report(2, "loud", "quality:sound")]
    db.save_reports(few)
    entries = reports.act(db.pending_reports(), db.load_items())

    assert {e["section"] for e in entries} == {"check"}
    gone = next(e for e in entries if e["id"] == "gone")
    assert gone["viewers"] == reports.AUTO_AFTER and gone["outcome"].startswith("for your judgement: 10 viewers")
    assert checked == []   # not even checked: nothing is done about it yet
    assert json.loads(overrides.read_text()) == {"_help": ["..."], "other": {"exclude": "why"}}
    by_id = {t["id"]: t for t in db.load_items()}
    assert by_id["gone"]["status"] == "ok" and not by_id["rude"].get("nsfw:nudity")
    assert db.loudness()["loud/a.mp4"] == -30.0
    assert db.pending_reports() == []   # flagged on the page; looked at again when more come in


def test_reports_add_up_across_runs(database, overrides, monkeypatch):
    db.save_items([item("rude")])
    db.save_reports(crowd(100, "rude", "nsfw:nudity", 6))
    assert reports.act(db.pending_reports(), db.load_items())[0]["section"] == "check"
    # Later, five more viewers: eleven in all
    db.save_reports(crowd(200, "rude", "nsfw:swearing", 5, first=6))
    entry = reports.act(db.pending_reports(), db.load_items())[0]
    assert entry["section"] == "done" and entry["viewers"] == 11
    assert json.loads(overrides.read_text())["rude"] == {"nsfw": True}


def test_what_each_reason_sets_going():
    assert {k: reports.action(k) for k in ("broken:freezes", "broken:no_sound", "nsfw:horror", "quality:sound",
                                           "quality:image", "incorrect_data:rating", "site:profiles")} == {
        "broken:freezes": "broken", "broken:no_sound": "broken", "nsfw:horror": "nsfw", "quality:sound": "loudness",
        "quality:image": "check", "incorrect_data:rating": "check", "site:profiles": "check"}
    assert len(reports.KINDS) == 20 and reports.KINDS["site:player"] == "Site: Player"


def test_details_of_one_reason_add_up(database, overrides, monkeypatch):
    db.save_items([item("rude")])
    six = crowd(100, "rude", "nsfw:nudity", 6)
    five = [{**r, "report": "nsfw:swearing"} for r in crowd(200, "rude", "nsfw:nudity", 5, first=6)]
    db.save_reports(six + five)
    [entry] = reports.act(db.pending_reports(), db.load_items())
    assert entry["kind"] == "nsfw" and entry["viewers"] == 11 and entry["section"] == "done"
    assert entry["said"] == ["nsfw:nudity", "nsfw:swearing"]


def test_reports_page_keeps_titles_as_data():
    rows = [{"id": "x", "title": "</script><img src=x onerror=alert(1)>", "file": "a.mp4", "report": "nsfw:gore",
             "channel": 1, "where": "BBC One", "at": 5, "at_text": "0:05", "when": "2026-11-02T12:00:00Z",
             "video": "https://archive.org/download/x/a.mp4#t=5", "outcome": "tagged"}]
    html = reports.page(rows)
    assert "</script><img" not in html
    data = html.split('id="data">', 1)[1].split("</script>", 1)[0]
    assert json.loads(data)[0]["title"] == rows[0]["title"]
    assert '"nsfw:gore": "NSFW: Gore"' in html   # the reasons' labels


def test_a_check_that_could_not_be_made_waits_for_next_time(database, overrides, monkeypatch):
    db.save_items([item("slow")])
    monkeypatch.setattr(reports, "verify_broken", lambda t: (None, "archive.org didn't answer"))
    db.save_reports(crowd(1, "slow", "broken:never_loads"))
    entries = reports.act(db.pending_reports(), db.load_items())
    assert entries[0]["section"] == "later"
    assert len(db.pending_reports()) == reports.AUTO_AFTER + 1
    assert "slow" not in json.loads(overrides.read_text())


def test_pulls_carry_on_from_the_last_report(database):
    assert db.last_report() == 0
    db.save_reports([report(3, "x", "nsfw:nudity"), report(7, "y", "nsfw:nudity")])
    db.save_reports([report(7, "y", "nsfw:nudity")])   # pulled again: kept once
    assert db.last_report() == 7
    assert len(db.pending_reports()) == 2


# ---------- NSFW in the schedules ----------

def run_channel(tmp_path, monkeypatch, channel, items, spec=None):
    monkeypatch.setattr(schedule, "SCHEDULES", tmp_path)
    monkeypatch.setattr(schedule, "ROOT", tmp_path)
    schedule.schedule({"items": items}, channel, spec=spec)
    number = spec["number"] if spec else schedule.ON_AIR[channel]
    s = json.loads((tmp_path / f"schedule-{number}.json").read_text())
    clock, out = 0.0, []
    for m, length, *_ in s["slots"]:
        out.append((clock, s["media"][m]))
        clock += length
    return out


def classic_items(channel):
    eps = [item(f"show{p}", f"{p}-{i}.mp4", channel=channel, programme=f"Show {p}",
                chapters=[{"at": 0, "title": f"Show {p}"}]) for p in range(4) for i in range(6)]
    eps[0]["nsfw"] = True   # Show 0, episode one
    return eps


def test_nsfw_goes_out_only_at_night(tmp_path, monkeypatch):
    slots = run_channel(tmp_path, monkeypatch, "ITV", classic_items("ITV"))
    aired = [clock for clock, m in slots if m.get("file") == "0-0.mp4"]
    assert aired, "the reported episode still goes out"
    assert all(daypart(clock % DAY) == "night" for clock in aired)


def test_nsfw_never_on_the_childrens_channel(tmp_path, monkeypatch):
    slots = run_channel(tmp_path, monkeypatch, "CBBC", classic_items("CBBC"))
    assert any(m.get("file") == "1-0.mp4" for _, m in slots)
    assert not any(m.get("file") == "0-0.mp4" for _, m in slots)
