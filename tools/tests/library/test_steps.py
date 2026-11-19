"""The retrieval steps on their own (foundations R1.6): each takes explicit input and returns what it did; none asks the
network or writes the database (the stubs below make that a test, not a hope)."""
import io
import urllib.error

from rewind.library.sources import archive as source
from rewind.library.steps import classify, place, screen
from rewind.library.steps.resolve import to_title
from rewind.store import archive

SHOW = {"key": "tvmaze:1", "kind": "show", "name": "Red Dwarf", "episodes": [
    {"season_number": 1, "episode_number": n, "title": t, "aired": a} for n, t, a in
    [(1, "The End", "1988-02-15"), (2, "Future Echoes", "1988-02-22")]]}


def upload(identifier, title="Red Dwarf S01E01", **extra):
    return {"id": identifier, "key": identifier, "kind": "episode", "status": "ok", "title": title,
            "file": f"{identifier}.mp4", "duration": 1500.0, "description": "", "chapters": [], **extra}


def test_screen_turns_away_what_a_human_excluded_and_says_why():
    kept, away = screen.screen(["a", "b", "c"], {"b": {"exclude": "fan-made"}, "c": {"nsfw": True}})
    assert kept == ["a", "c"] and away == {"b": "excluded by hand: fan-made"}


def test_place_matches_a_shows_uploads_to_its_episodes_and_a_films_to_the_film():
    got = place.placements(SHOW, [upload("a"), upload("b", "Red Dwarf - Future Echoes"), upload("c", "Red Dwarf")],
                           [" red dwarf "])
    assert [(s, n, how) for _, s, n, how in got] == [(1, 1, "numbers"), (1, 2, "title"), (None, None, "none")]
    film = place.placements({"key": "tmdb-film:1", "kind": "film", "name": "Zulu"}, [upload("z", "Zulu")], [])
    assert [(s, n, how) for _, s, n, how in film] == [(None, None, "film")]


def test_plan_copies_skips_what_is_there_replaces_a_moved_file_and_adds_the_rest():
    placed = place.placements(SHOW, [upload("a"), upload("b", "Red Dwarf S01E02"), upload("c", "Red Dwarf S01E02")],
                              [" red dwarf "])
    held = [place.new_copy("tvmaze:1", upload("a"), 1, 1, "numbers", "t") | {"id": 7},
            place.new_copy("tvmaze:1", upload("b"), 1, 1, "numbers", "t") | {"id": 8}]   # b was placed on 1x1 before
    adds, replaces = place.plan_copies(SHOW, placed, held, {("b", "b.mp4"): True}, "now", names=[" red dwarf "])
    assert [c["file_key"] for c, _ in adds] == [("c", "c.mp4")]                           # a is already there
    assert [(old, c["file_key"], c["episode_number"]) for old, c, _ in replaces] == [(8, ("b", "b.mp4"), 2)]
    checks = {c["file_key"]: {k["check"]: k["result"] for k in ch}
              for c, ch in adds + [(c, ch) for _, c, ch in replaces]}
    assert checks[("b", "b.mp4")]["placing"] == "agrees" and checks[("b", "b.mp4")]["link"] == "agrees"
    assert checks[("c", "c.mp4")]["placing"] == "agrees" and checks[("c", "c.mp4")]["link"] == "unknown"   # never checked


def test_the_link_probe_tells_a_missing_file_from_a_bad_day(monkeypatch):
    def answer(code):
        def urlopen(request, timeout=0):
            if code == 200:
                return io.BytesIO(b"x" * 1024)
            raise urllib.error.HTTPError(request.full_url, code, "e", {}, io.BytesIO(b""))
        return urlopen
    for code, result in ((200, "ok"), (404, "gone"), (403, "gone"), (503, "failed")):
        monkeypatch.setattr(source.urllib.request, "urlopen", answer(code))
        assert source.probe_link("x", "a b.mp4") == result
    monkeypatch.setattr(source.urllib.request, "urlopen", lambda *a, **k: (_ for _ in ()).throw(OSError("timeout")))
    assert source.probe_link("x", "a.mp4") == "failed"


def test_a_resolved_show_becomes_a_title_with_its_episodes_and_the_requests_name():
    row = {"key": "tvmaze:1", "kind": "show", "name": "Red Dwarf", "year": 1988, "tvmaze": 1, "tmdb": 5,
           "matched": "exact", "tvmaze_name": "Red Dwarf", "years": [1988, 1999], "tvmaze_type": "Scripted",
           "network": "BBC Two", "runtime": 30, "summary": "s", "link": "l", "language": "English"}
    episodes = [{"season": 1, "number": 1, "title": "The End", "aired": "1988-02-15", "tvmaze": 9},
                {"season": 0, "number": 1, "title": "Smeg Ups", "aired": "1994-12-23", "tvmaze": 10, "special": True,
                 "aired_in_season": 6, "special_kind": "significant_special"}]
    t = to_title(row, episodes, "The Red Dwarf", "1")
    assert (t["tvmaze_id"], t["tmdb_id"], t["first_year"], t["last_year"]) == (1, 5, 1988, 1999)
    assert t["requested_as"] == "the red dwarf" and t["stamps"] == {"resolve": "1", "tag": None, "renown": None}
    assert [(e["season_number"], e["special"], e["special_listed"]) for e in t["episodes"]] == [(1, False, False),
                                                                                                (0, True, True)]
    assert t["episodes"][1]["special_kind"] == "significant_special" and t["episodes"][1]["aired_in_season"] == 6


def test_classified_uploads_become_the_stores_item_and_files(f2):
    archive.save_raw_metadata("up", {"metadata": {"title": ["Red Dwarf Series 1"], "addeddate": "2020-05-01 10:00:00"},
                                     "files": []})
    item, files = classify.stored("up", [upload("up", "Red Dwarf: S01E01", file="1.mp4", nudity="light"),
                                         upload("up", "Red Dwarf Series 1", file="2.mp4")])
    assert item["title"] == "Red Dwarf Series 1" and item["added_at"] == "2020-05-01" and item["status"] == "ok"
    assert [(f["file_name"], f["title"], f["nudity"]) for f in files] == [("1.mp4", "Red Dwarf: S01E01", "light"),
                                                                           ("2.mp4", None, None)]
    archive.save_classified(item, files)                      # and the store takes them as they are
    assert archive.file("up", "1.mp4")["kind"] == "episode" and archive.file("up", "1.mp4")["nudity"] == "light"
