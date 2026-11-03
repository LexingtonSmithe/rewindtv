import threading

from rewind import db


def test_items_round_trip(database):
    entries = [
        {"id": "a", "kind": "tape", "status": "ok", "channel": "ITV", "title": "A"},
        {"id": "b", "key": "b/1.mp4", "kind": "episode", "status": "ok", "channel": "CBBC", "file": "1.mp4"},
        {"id": "c", "kind": "film", "status": "rejected", "reason": "film: no year"},
    ]
    db.save_items(entries)
    assert db.load_items() == entries   # sorted by key: a, b/1.mp4, c

    entries[0]["playable"] = False
    db.update_item(entries[0])
    assert db.load_items()[0]["playable"] is False

    db.save_items(entries[1:])   # a crawl replaces the whole catalogue
    assert [e["id"] for e in db.load_items()] == ["b", "c"]


def test_state_and_loudness(database):
    assert db.get_state("searched") is None
    db.set_state("searched", "2026-11-01")
    db.set_state("programmes_searched", ["Gladiators", "Knightmare"])
    assert db.get_state("searched") == "2026-11-01"
    assert db.get_state("programmes_searched") == ["Gladiators", "Knightmare"]

    db.save_loudness("a/1.mp4", -23.5)
    db.save_loudness("a/2.mp4", None)   # couldn't be measured: remembered so it isn't tried again
    assert db.loudness() == {"a/1.mp4": -23.5, "a/2.mp4": None}


def test_caches(database):
    meta = {"metadata": {"identifier": "x", "title": "X"}, "files": [{"name": "x.mp4"}]}
    db.save_archive_meta("x", meta)
    assert db.archive_meta("x") == meta
    assert db.archive_meta("y") is None
    assert db.archive_identifiers() == {"x"}

    assert db.web_cache_get("wiki_search_x") is db._MISSING
    db.web_cache_put("wiki_search_x", None)   # "nothing found" is an answer too
    assert db.web_cache_get("wiki_search_x") is None


def test_writes_from_several_threads(database):
    """The crawl reads and caches metadata from a dozen threads at once."""
    def write(n):
        for i in range(20):
            db.save_archive_meta(f"{n}-{i}", {"n": n, "i": i})

    threads = [threading.Thread(target=write, args=(n,)) for n in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(db.archive_identifiers()) == 160


def red_dwarf():
    show = {"key": "tvmaze:152", "kind": "show", "name": "Red Dwarf", "year": 1988, "tvmaze": 152, "tmdb": 326,
            "genres": ["Sitcom", "Sci-Fi & Fantasy"], "first_shown_on": "BBC Two"}
    seasons = [{"number": 0, "first_aired": None, "year": None},
               {"number": 1, "first_aired": "1988-02-15", "year": 1988, "decade": "80s"}]
    episodes = [{"season": 1, "number": 1, "title": "The End", "aired": "1988-02-15"},
                {"season": 1, "number": 2, "title": "Future Echoes", "aired": "1988-02-22"},
                {"season": 0, "number": 1, "title": "Smeg Ups", "aired": "1994-01-01", "special": True}]
    return show, seasons, episodes


def test_titles_round_trip(database):
    show, seasons, episodes = red_dwarf()
    db.save_title(show, seasons, episodes, [{"item": "rd-s01e01", "season": 1, "number": 1, "how": "numbers"}])
    [loaded] = db.load_titles()
    assert {k: loaded[k] for k in show} == show   # columns and JSON data both come back
    assert [s["number"] for s in loaded["seasons"]] == [0, 1]
    assert loaded["seasons"][1]["decade"] == "80s"
    assert [(e["season"], e["number"]) for e in loaded["episodes"]] == [(0, 1), (1, 1), (1, 2)]
    assert loaded["episodes"][0]["special"] is True
    assert db.load_matches() == {"rd-s01e01": {"title": "tvmaze:152", "season": 1, "number": 1, "how": "numbers"}}


def test_saving_a_title_again_replaces_it(database):
    show, seasons, episodes = red_dwarf()
    db.save_title(show, seasons, episodes, [{"item": "a", "season": 1, "number": 1, "how": "numbers"}])
    db.save_title({**show, "genres": ["Sitcom"]}, seasons[1:], episodes[:1])   # matches not given: kept as they were
    [loaded] = db.load_titles()
    assert loaded["genres"] == ["Sitcom"]
    assert len(loaded["seasons"]) == 1 and len(loaded["episodes"]) == 1
    assert list(db.load_matches()) == ["a"]
    db.save_matches(show["key"], [{"item": "b", "season": None, "number": None, "how": "none"}])
    assert db.load_matches() == {"b": {"title": "tvmaze:152", "season": None, "number": None, "how": "none"}}
    db.delete_title(show["key"])
    assert db.load_titles() == [] and db.load_matches() == {}


def test_a_crawl_leaves_titles_alone(database):
    show, seasons, episodes = red_dwarf()
    db.save_title(show, seasons, episodes, [{"item": "a", "season": 1, "number": 1, "how": "numbers"}])
    db.save_items([{"id": "a", "kind": "episode", "status": "ok"}])   # the crawl replaces every item
    assert len(db.load_titles()) == 1 and len(db.load_matches()) == 1


def test_load_titles_by_kind(database):
    show, seasons, episodes = red_dwarf()
    db.save_title(show, seasons, episodes)
    db.save_title({"key": "tmdb-film:14433", "kind": "film", "name": "Zulu", "year": 1964, "tvmaze": None, "tmdb": 14433})
    assert [t["name"] for t in db.load_titles("film")] == ["Zulu"]
    assert [t["name"] for t in db.load_titles("show")] == ["Red Dwarf"]
    assert len(db.load_titles()) == 2


def test_title_origin_defaults_to_discovered(database):
    show, seasons, episodes = red_dwarf()
    db.save_title(show, seasons, episodes)   # saved without an origin
    [loaded] = db.load_titles()
    assert loaded["origin"] == "discovered"
    assert loaded["links_checked_at"] is None and loaded["requested_at"] is None


def test_title_provenance_round_trips(database):
    show, seasons, episodes = red_dwarf()
    requested = {**show, "origin": "requested", "requested_at": "2026-11-02T10:00:00Z",
                 "links_checked_at": "2026-11-02T10:05:00Z"}
    db.save_title(requested, seasons, episodes)
    [loaded] = db.load_titles()
    assert loaded["origin"] == "requested"
    assert loaded["requested_at"] == "2026-11-02T10:00:00Z"
    assert loaded["links_checked_at"] == "2026-11-02T10:05:00Z"


def test_save_title_keeps_provenance_when_rewritten_without_it(database):
    """match rebuilds a title row knowing nothing of the provenance columns; the rewrite must not lose them."""
    show, seasons, episodes = red_dwarf()
    db.save_title({**show, "origin": "requested", "requested_at": "2026-11-02T10:00:00Z",
                   "links_checked_at": "2026-11-02T10:05:00Z"}, seasons, episodes)
    # a provenance-blind rewrite (as match does): fresh row, no origin/timestamps, changed label
    db.save_title({**show, "genres": ["Sitcom"]}, seasons, episodes)
    [loaded] = db.load_titles()
    assert loaded["genres"] == ["Sitcom"]                       # the rebuild's change took
    assert loaded["origin"] == "requested"                      # ...but provenance was carried forward
    assert loaded["requested_at"] == "2026-11-02T10:00:00Z"
    assert loaded["links_checked_at"] == "2026-11-02T10:05:00Z"


def test_origin_is_one_directional(database):
    show, seasons, episodes = red_dwarf()
    db.save_title({**show, "origin": "requested"}, seasons, episodes)
    db.save_title({**show, "origin": "discovered"}, seasons, episodes)   # a rebuild can't revert it
    assert db.load_titles()[0]["origin"] == "requested"


def test_a_requested_title_is_not_auto_deleted(database):
    show, seasons, episodes = red_dwarf()
    db.save_title({**show, "origin": "requested"}, seasons, episodes)
    assert db.delete_title(show["key"]) is False          # kept: it records a human's request
    assert len(db.load_titles()) == 1
    assert db.delete_title(show["key"], force=True) is True   # an explicit removal still works
    assert db.load_titles() == []


def test_a_discovered_title_is_deleted_normally(database):
    show, seasons, episodes = red_dwarf()
    db.save_title(show, seasons, episodes)                # origin defaults to discovered
    assert db.delete_title(show["key"]) is True
    assert db.load_titles() == []


def test_a_database_without_the_provenance_columns_is_upgraded(tmp_path, monkeypatch):
    """A titles table made before the provenance columns gains them, existing rows defaulting to 'discovered'."""
    import json
    import sqlite3

    from rewind.config import DATABASE
    path = tmp_path / "pre_provenance.db"
    with sqlite3.connect(path) as old:
        old.execute("CREATE TABLE titles (key TEXT PRIMARY KEY, kind TEXT NOT NULL, name TEXT NOT NULL, "
                    "year INTEGER, tvmaze INTEGER, tmdb INTEGER, data TEXT NOT NULL)")
        old.execute("INSERT INTO titles (key, kind, name, year, tvmaze, tmdb, data) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    ("tvmaze:152", "show", "Red Dwarf", 1988, 152, 326, json.dumps({"genres": ["Sitcom"]})))
    old.close()
    monkeypatch.setattr(DATABASE, "path", path)
    [loaded] = db.load_titles()
    assert loaded["name"] == "Red Dwarf" and loaded["genres"] == ["Sitcom"]   # existing data intact
    assert loaded["origin"] == "discovered"                                   # back-filled by the default
    assert loaded["links_checked_at"] is None and loaded["requested_at"] is None


def test_a_database_from_before_titles_is_upgraded(tmp_path, monkeypatch):
    """A database made with the old shows table gets the titles tables (what was in them is rebuilt by `match`)."""
    import sqlite3

    from rewind.config import DATABASE
    path = tmp_path / "old.db"
    with sqlite3.connect(path) as old:
        old.executescript("CREATE TABLE shows (key TEXT PRIMARY KEY, data TEXT); INSERT INTO shows VALUES ('x', '{}');"
                          "CREATE TABLE matches (item TEXT PRIMARY KEY, show TEXT NOT NULL, how TEXT NOT NULL);")
    old.close()
    monkeypatch.setattr(DATABASE, "path", path)
    assert db.load_titles() == [] and db.load_matches() == {}
    names = {n for (n,) in db.connection().execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert "titles" in names and "shows" not in names
