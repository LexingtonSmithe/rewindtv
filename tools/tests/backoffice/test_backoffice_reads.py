"""The back office's read endpoints (back-office design 3, task 5), with saved answers: the lookups nested as the
genre table nests them; an item's videos with lengths and the file a download link selects; the plays and language
results; show and film candidates with `held` marked; held event titles; the backup notice."""
import json
from pathlib import Path

import pytest

from rewind.backoffice import api
from rewind.library.steps import find_links, link_check
from rewind.services import backup
from rewind.store import owner_requests, titles

DATA = Path(__file__).parent.parent / "data"
ITEMS = json.loads((DATA / "archive_link_events.json").read_text(encoding="utf-8"))
TV_SEARCHES = json.loads((DATA / "tvmaze_searches.json").read_text(encoding="utf-8"))
FILM_SEARCHES = json.loads((DATA / "tmdb_film_searches.json").read_text(encoding="utf-8"))
F1 = "f1-1994-full-race-replys-grand-prix-highlights-and-reviews"
EXTRA = {"das-boot": {"metadata": {"title": "Das Boot", "language": "ger", "mediatype": "movies"},
                      "files": [{"name": "boot.mp4", "source": "original", "length": "5000"}]}}


@pytest.fixture
def web(f2, monkeypatch):
    items = {**ITEMS, **EXTRA}
    monkeypatch.setattr(api, "item", lambda i: find_links.item(i, fetch=lambda x: items.get(
        x, {"metadata": {}, "files": []})))
    monkeypatch.setattr(api.link_request, "item", api.item)
    probes = {}
    real = link_check.check
    monkeypatch.setattr(link_check, "check", lambda f, at: real(f, at, probe=lambda i, n: probes.get(n, "ok")))
    monkeypatch.setattr(api, "tvmaze_search", lambda name, refresh=False: TV_SEARCHES.get(name, []))
    monkeypatch.setattr(api, "tmdb_search_movie", lambda q, year=None: FILM_SEARCHES.get(q, []))
    return probes


def test_lookups_are_the_databases_with_genres_nested(f2):
    status, got = api.get_lookups({})
    assert status == 200
    assert got["kinds"] == ["show", "film", "event"]   # (a segment isn't offered yet)
    comedy = next(g for g in got["genres"] if g["name"] == "Comedy")
    assert "Stand-up" in comedy["subs"] and "Sitcom" in comedy["subs"]
    assert "Football" in next(g for g in got["genres"] if g["name"] == "Sport")["subs"]
    assert "Other" in got["first_shown_on_channels"] and "GB" in got["countries"]
    assert got["ratings"] == ["U", "PG", "12", "15", "18"] and "Christmas" in got["seasonal_kinds"]


def test_an_items_videos_with_their_lengths_and_one_video_selected(web):
    status, got = api.get_item({"link": "https://archive.org/details/holyfield-lewis-i"})
    assert status == 200 and got["identifier"] == "holyfield-lewis-i"
    assert got["videos"] == [{"file": "HolyfieldLewisI.ia.mp4", "original": "HolyfieldLewisI.mp4",
                              "length": pytest.approx(13440.84),
                              "link": "https://archive.org/download/holyfield-lewis-i/HolyfieldLewisI.ia.mp4"}]
    assert got["selected"] == "HolyfieldLewisI.ia.mp4" and got["date"] == "1999-03-13"


def test_a_download_link_selects_its_file_and_several_videos_wait_for_a_pick(web):
    _, got = api.get_item({"link": f"https://archive.org/download/{F1}/S1994E03%20-%201994%20British%20Grand%20Prix.mp4"})
    assert got["selected"] == "S1994E03 - 1994 British Grand Prix.ia.mp4" and len(got["videos"]) == 22
    _, got = api.get_item({"link": F1})
    assert got["selected"] is None and "link the file" in got["why_not_selected"]


@pytest.mark.parametrize("link, field", [("https://youtube.com/x", "link"), ("no-such-item", "link"),
                                         (f"https://archive.org/download/{F1}/nothing.mp4", "file")])
def test_a_bad_link_unknown_item_or_file_is_a_422_on_its_field(web, link, field):
    status, got = api.get_item({"link": link})
    assert status == 422 and got["problems"][0]["field"] == field


def test_the_file_checks_say_plays_and_language(web):
    status, got = api.get_file_checks({"identifier": "holyfield-lewis-i", "file": "HolyfieldLewisI.ia.mp4"})
    assert status == 200 and (got["plays"], got["language"], got["ok"]) == (True, "English", True)


def test_a_dead_file_and_a_german_one_fail_their_check(web):
    web["HolyfieldLewisI.ia.mp4"] = "gone"
    _, dead = api.get_file_checks({"identifier": "holyfield-lewis-i", "file": "HolyfieldLewisI.ia.mp4"})
    assert (dead["plays"], dead["ok"]) == (False, False) and "doesn't play" in dead["why"]
    _, german = api.get_file_checks({"identifier": "das-boot", "file": "boot.mp4"})
    assert (german["plays"], german["language"], german["ok"]) == (True, "German", False)


def test_the_file_checks_save_nothing(web):
    api.get_file_checks({"identifier": "holyfield-lewis-i", "file": "HolyfieldLewisI.ia.mp4"})
    from rewind.store import archive
    assert archive.files([("holyfield-lewis-i", "HolyfieldLewisI.ia.mp4")]) == {}


def test_show_candidates_with_the_held_one_marked(web, f2):
    f2.show(key="tvmaze:368", name="Red Dwarf")
    f2.place("tvmaze:368", f2.file("rd1", "a.mp4"), 1, 1)
    status, got = api.get_listings({"kind": "show", "name": "Red Dwarf"})
    assert status == 200
    first = got["candidates"][0]
    assert (first["source"], first["id"], first["name"], first["exact"]) == ("tvmaze", 368, "Red Dwarf", True)
    assert (first["held"], first["copies"]) == ("tvmaze:368", 1)
    assert first["url"] == "https://www.tvmaze.com/shows/368" and first["years"][0] == 1988


def test_film_candidates_by_name_and_year(web):
    _, got = api.get_listings({"kind": "film", "name": "Zulu", "year": "1964"})
    assert [(c["id"], c["years"][0]) for c in got["candidates"]] == [(14433, 1964)]
    assert got["candidates"][0]["held"] is None and got["candidates"][0]["url"].endswith("/movie/14433")


def test_an_events_candidates_come_from_both_services(web):
    _, got = api.get_listings({"kind": "event", "name": "Zulu"})
    assert {c["source"] for c in got["candidates"]} == {"tmdb-movie"}   # (TVmaze has no Zulu in the saved answers)
    _, got = api.get_listings({"kind": "event", "name": "Red Dwarf"})
    assert {c["source"] for c in got["candidates"]} == {"tvmaze"}


def test_a_short_name_asks_nothing_and_a_bad_kind_is_refused(web):
    assert api.get_listings({"kind": "show", "name": "R"}) == (200, {"candidates": []})
    assert api.get_listings({"kind": "tape", "name": "Red Dwarf"})[0] == 422


def test_held_event_titles_by_name(f2):
    titles.save({"key": "event:1998-fifa-world-cup", "kind": "event", "name": "1998 FIFA World Cup", "year": 1998,
                 "stamps": {"resolve": "1"}, "episodes": [{"title": "Argentina v England", "aired": "1998-06-30"}]})
    assert api.get_events({"q": "world cup"}) == (200, {"events": [
        {"key": "event:1998-fifa-world-cup", "name": "1998 FIFA World Cup", "year": 1998, "episodes": 1}]})
    assert api.get_events({"q": "boxing"}) == (200, {"events": []})


def test_the_backup_notice(f2, tmp_path, monkeypatch):
    monkeypatch.setenv("REWIND_BACKUP_DIR", str(tmp_path))
    assert api.get_backup({}) == (200, {"latest": None, "saves_since": 0, "folder_set": True})
    (tmp_path / "rewind-20261108T120000Z.db").write_bytes(b"")
    (tmp_path / "rewind-20261101T120000Z.db").write_bytes(b"")
    (tmp_path / "notes.txt").write_bytes(b"")
    f2.show()
    owner_requests.record("2026-11-08T13:00:00+00:00", "link", {"labels": {}}, "tvmaze:1", None, "added")
    owner_requests.record("2026-11-08T11:00:00+00:00", "link", {"labels": {}}, "tvmaze:1", None, "added")
    assert api.get_backup({}) == (200, {"latest": "2026-11-08T12:00:00+00:00", "saves_since": 1, "folder_set": True})


def test_no_backup_folder_set_up(f2, monkeypatch):
    monkeypatch.delenv("REWIND_BACKUP_DIR", raising=False)
    monkeypatch.delenv("OneDrive", raising=False)
    assert backup.folder() is None and api.get_backup({})[1]["folder_set"] is False


def test_every_read_is_routed():
    assert {path for method, path in api.ROUTES if method == "GET"} == {
        "/api/lookups", "/api/item", "/api/file-checks", "/api/listings", "/api/events", "/api/backup", "/api/jobs", "/api/find",
        "/api/title", "/api/titles", "/api/item-preview", "/api/excludes", "/api/exclude-copies",
        "/api/reports", "/api/quiz"}
