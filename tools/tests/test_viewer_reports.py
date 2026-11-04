import json

import pytest

from rewind.library.steps.classify import apply_override
from rewind.services import schedule
from rewind.services import viewer_reports as reports
from rewind.services.schedule import DAY, daypart
from rewind.store.f2 import archive, loudness
from rewind.store.f2 import viewer_reports as kept


def upload(f2, identifier, file="a.mp4", **extra):
    """A file in the new-schema database, as retrieval leaves it."""
    return f2.file(identifier, file, duration=1800.0, **extra)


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


HAND = {"_help": ["..."], "other": {"exclude": "why"}}


@pytest.fixture
def overrides(tmp_path, monkeypatch):
    """The hand corrections file, which viewers' reports never write (R5.1, R5.4): marks go to the database."""
    from rewind.library import corrections
    path = tmp_path / "uploads.json"
    path.write_text(json.dumps(HAND))
    monkeypatch.setattr(corrections, "UPLOADS", path)
    return path


def test_act_on_each_kind(f2, overrides, monkeypatch):
    for name in ("gone", "plays", "rude", "loud", "quiet", "wrong"):
        upload(f2, name)
    loudness.save_level(("loud", "a.mp4"), -30.0, False, "1")
    loudness.save_level(("quiet", "a.mp4"), -20.0, False, "1")
    monkeypatch.setattr(reports, "verify_broken", lambda t: ("broken", "archive.org answers 404") if t["id"] == "gone"
                        else ("plays", "it loads"))
    monkeypatch.setattr(reports, "louder_reading", lambda t, moments: -18.0 if t["id"] == "loud" else -19.5)
    # Enough viewers for the automatic ones to go ahead
    pending = [*crowd(100, "gone", "broken:never_loads"), *crowd(200, "plays", "broken:no_video"),
               *crowd(300, "rude", "nsfw:nudity"), *crowd(400, "loud", "quality:sound"),
               *crowd(500, "quiet", "quality:sound"), report(7, "wrong", "incorrect_data:title"),
               report(8, "missing", "broken:freezes")]
    kept.save_reports(pending)
    entries = reports.act(kept.pending_reports())
    got = {(e["id"], e["kind"]): (e["section"], e["outcome"]) for e in entries}

    assert got[("gone", "broken")][0] == "done"
    assert got[("plays", "broken")][0] == "check"
    assert got[("rude", "nsfw")][0] == "done"
    assert got[("loud", "loudness")][0] == "done"
    assert got[("quiet", "loudness")][0] == "check"   # no louder than on file: nothing to turn down
    assert got[("wrong", "check")][0] == "check"
    assert got[("missing", "broken")][0] == "check"   # not in the catalogue

    # The marks are on the files in the database; the hand corrections file is left as it was
    assert json.loads(overrides.read_text()) == HAND
    assert archive.file("gone", "a.mp4")["broken"] == "archive.org answers 404"
    assert archive.file("plays", "a.mp4")["broken"] is None
    assert archive.file("rude", "a.mp4")["nsfw"] is True and archive.file("wrong", "a.mp4")["nsfw"] is False
    levels = loudness.levels()
    assert levels[("loud", "a.mp4")][0] == -18.0 and levels[("quiet", "a.mp4")][0] == -20.0
    assert kept.pending_reports() == []   # all dealt with

    rows = reports.report_rows(kept.all_reports(), lambda identifier: identifier.upper())
    assert len(rows) == 5 * (reports.AUTO_AFTER + 1) + 2
    gone = [r for r in rows if r["id"] == "gone"]
    assert len(gone) == reports.AUTO_AFTER + 1 and gone[0]["outcome"] == "removed: archive.org answers 404"
    assert gone[0]["at_text"] == "1:00" and gone[0]["video"].endswith("/gone/a.mp4#t=60")
    assert gone[0]["where"] == "ITV" and gone[0]["title"] == "GONE"


def test_a_few_reports_are_only_flagged(f2, overrides, monkeypatch):
    for name in ("gone", "rude", "loud"):
        upload(f2, name)
    loudness.save_level(("loud", "a.mp4"), -30.0, False, "1")
    checked = []
    monkeypatch.setattr(reports, "verify_broken", lambda t: checked.append(t) or ("broken", "404"))
    monkeypatch.setattr(reports, "louder_reading", lambda t, moments: checked.append(t) or -10.0)
    # Ten viewers, and one of them reporting it again the same day: still ten
    few = [*crowd(100, "gone", "broken:errors", reports.AUTO_AFTER), report(200, "gone", "broken:freezes", reporter="v0"),
           report(1, "rude", "nsfw:nudity"), report(2, "loud", "quality:sound")]
    kept.save_reports(few)
    entries = reports.act(kept.pending_reports())

    assert {e["section"] for e in entries} == {"check"}
    gone = next(e for e in entries if e["id"] == "gone")
    assert gone["viewers"] == reports.AUTO_AFTER and gone["outcome"].startswith("for your judgement: 10 viewers")
    assert checked == []   # not even checked: nothing is done about it yet
    assert json.loads(overrides.read_text()) == HAND
    assert archive.file("gone", "a.mp4")["broken"] is None and archive.file("rude", "a.mp4")["nsfw"] is False
    assert loudness.levels()[("loud", "a.mp4")][0] == -30.0
    assert kept.pending_reports() == []   # flagged on the page; looked at again when more come in


def test_reports_add_up_across_runs(f2, overrides, monkeypatch):
    upload(f2, "rude")
    kept.save_reports(crowd(100, "rude", "nsfw:nudity", 6))
    assert reports.act(kept.pending_reports())[0]["section"] == "check"
    # Later, five more viewers: eleven in all
    kept.save_reports(crowd(200, "rude", "nsfw:swearing", 5, first=6))
    entry = reports.act(kept.pending_reports())[0]
    assert entry["section"] == "done" and entry["viewers"] == 11
    assert archive.file("rude", "a.mp4")["nsfw"] is True
    assert json.loads(overrides.read_text()) == HAND


def test_what_each_reason_sets_going():
    assert {k: reports.action(k) for k in ("broken:freezes", "broken:no_sound", "nsfw:horror", "quality:sound",
                                           "quality:image", "incorrect_data:rating", "site:profiles")} == {
        "broken:freezes": "broken", "broken:no_sound": "broken", "nsfw:horror": "nsfw", "quality:sound": "loudness",
        "quality:image": "check", "incorrect_data:rating": "check", "site:profiles": "check"}
    assert len(reports.KINDS) == 20 and reports.KINDS["site:player"] == "Site: Player"


def test_details_of_one_reason_add_up(f2, overrides, monkeypatch):
    upload(f2, "rude")
    six = crowd(100, "rude", "nsfw:nudity", 6)
    five = [{**r, "report": "nsfw:swearing"} for r in crowd(200, "rude", "nsfw:nudity", 5, first=6)]
    kept.save_reports(six + five)
    [entry] = reports.act(kept.pending_reports())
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


def test_a_check_that_could_not_be_made_waits_for_next_time(f2, overrides, monkeypatch):
    upload(f2, "slow")
    monkeypatch.setattr(reports, "verify_broken", lambda t: (None, "archive.org didn't answer"))
    kept.save_reports(crowd(1, "slow", "broken:never_loads"))
    entries = reports.act(kept.pending_reports())
    assert entries[0]["section"] == "later"
    assert len(kept.pending_reports()) == reports.AUTO_AFTER + 1
    assert json.loads(overrides.read_text()) == HAND


def test_pulls_carry_on_from_the_last_report(f2):
    assert kept.last_report() == 0
    kept.save_reports([report(3, "x", "nsfw:nudity"), report(7, "y", "nsfw:nudity")])
    kept.save_reports([report(7, "y", "nsfw:nudity")])   # pulled again: kept once
    assert kept.last_report() == 7
    assert len(kept.pending_reports()) == 2


def test_the_whole_run_marks_the_database_writes_its_page_and_leaves_the_corrections_alone(f2, overrides, monkeypatch,
                                                                                         tmp_path):
    upload(f2, "gone")
    upload(f2, "rude")
    monkeypatch.setattr(reports, "verify_broken", lambda t: ("broken", "archive.org answers 404"))
    kept.save_reports([*crowd(1, "gone", "broken:never_loads"), *crowd(100, "rude", "nsfw:nudity")])
    reports.process_reports(do_pull=False)
    assert archive.file("gone", "a.mp4")["broken"] and archive.file("rude", "a.mp4")["nsfw"] is True
    assert (reports.REPORTS_DIR / "function_reports" / "reports.html").exists()
    assert json.loads(overrides.read_text()) == HAND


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
