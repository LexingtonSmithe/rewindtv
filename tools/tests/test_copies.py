from rewind.library import copies

ITEMS = {
    "a": {"id": "a", "status": "ok", "file": "a.mp4", "playable": True, "checked": "2026-10-01"},
    "b": {"id": "b", "status": "ok", "file": "b.mp4", "playable": False, "fails": 3},
    "c": {"id": "c", "status": "ok", "file": "c.mp4", "playable": False},
    "d": {"id": "d", "status": "ok", "file": "d.mp4"},                       # never checked
    "e": {"id": "e", "status": "rejected", "file": "e.mp4"},                 # not a copy any more
    "f": {"id": "f", "status": "ok", "file": "f.mp4", "nsfw": True},
}
MATCHES = {
    "a": {"title": "tvmaze:1", "season": 1, "number": 1, "how": "numbers"},
    "b": {"title": "tvmaze:1", "season": 1, "number": 1, "how": "numbers"},
    "c": {"title": "tvmaze:1", "season": 1, "number": 2, "how": "date"},
    "d": {"title": "tvmaze:1", "season": 1, "number": 3, "how": "title"},
    "e": {"title": "tvmaze:1", "season": 1, "number": 4, "how": "title"},
    "f": {"title": "tvmaze:1", "season": None, "number": None, "how": "none"},
}


def test_copies_by_title_and_episode():
    got = copies.copies(MATCHES, ITEMS)["tvmaze:1"]
    assert set(got) == {(1, 1), (1, 2), (1, 3), (None, None)}   # "e" is rejected: no copy
    a, b = got[(1, 1)]
    assert a == {"item": "a", "source": "archive.org", "link": "https://archive.org/details/a", "file": "a.mp4",
                 "playable": True, "checked": "2026-10-01", "fails": 0, "nsfw": False,
                 "broken": None, "wrong_reason": None}
    assert b["playable"] is False and b["fails"] == 3
    assert got[(None, None)][0]["nsfw"]


def test_an_episode_is_available_with_a_copy_not_known_to_be_broken():
    got = copies.copies(MATCHES, ITEMS)["tvmaze:1"]
    assert copies.available(got) == {(1, 1), (1, 3)}       # one good copy of two; one never checked
    assert copies.only_broken(got) == {(1, 2)}             # its only copy doesn't play
