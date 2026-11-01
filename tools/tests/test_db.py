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
