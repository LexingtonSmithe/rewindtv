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


def test_shows_round_trip(database):
    show, seasons, episodes = red_dwarf()
    db.save_show(show, seasons, episodes, [{"item": "rd-s01e01", "season": 1, "number": 1, "how": "numbers"}])
    [loaded] = db.load_shows()
    assert {k: loaded[k] for k in show} == show   # columns and JSON data both come back
    assert [s["number"] for s in loaded["seasons"]] == [0, 1]
    assert loaded["seasons"][1]["decade"] == "80s"
    assert [(e["season"], e["number"]) for e in loaded["episodes"]] == [(0, 1), (1, 1), (1, 2)]
    assert loaded["episodes"][0]["special"] is True
    assert db.load_matches() == {"rd-s01e01": {"show": "tvmaze:152", "season": 1, "number": 1, "how": "numbers"}}


def test_saving_a_show_again_replaces_it(database):
    show, seasons, episodes = red_dwarf()
    db.save_show(show, seasons, episodes, [{"item": "a", "season": 1, "number": 1, "how": "numbers"}])
    db.save_show({**show, "genres": ["Sitcom"]}, seasons[1:], episodes[:1])   # matches not given: kept as they were
    [loaded] = db.load_shows()
    assert loaded["genres"] == ["Sitcom"]
    assert len(loaded["seasons"]) == 1 and len(loaded["episodes"]) == 1
    assert list(db.load_matches()) == ["a"]
    db.save_matches(show["key"], [{"item": "b", "season": None, "number": None, "how": "none"}])
    assert db.load_matches() == {"b": {"show": "tvmaze:152", "season": None, "number": None, "how": "none"}}
    db.delete_show(show["key"])
    assert db.load_shows() == [] and db.load_matches() == {}


def test_a_crawl_leaves_shows_alone(database):
    show, seasons, episodes = red_dwarf()
    db.save_show(show, seasons, episodes, [{"item": "a", "season": 1, "number": 1, "how": "numbers"}])
    db.save_items([{"id": "a", "kind": "episode", "status": "ok"}])   # the crawl replaces every item
    assert len(db.load_shows()) == 1 and len(db.load_matches()) == 1
