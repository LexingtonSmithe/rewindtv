from rewind import missing_report


def ep(season, number, copies=0, available=False, special=False):
    return {"season": season, "number": number, "copies": copies, "available": available, "special": special}


RED_DWARF = {"kind": "show", "name": "Red Dwarf", "copies": 5, "episodes_listed": 8, "episodes_available": 4,
             "wanted_by": ["classic", "alex"], "renown": {"wikipedia_views": 9000, "tmdb_votes": 468},
             "episodes": [ep(1, 1, 1, True), ep(1, 2), ep(1, 3), ep(1, 4), ep(1, 6, 2, True), ep(1, 7),
                          ep(2, 1, 1, True), ep(2, 2, 1, False), ep(0, 1, special=True)]}
WANTED = {"kind": "show", "name": "Bodger & Badger", "copies": 0, "episodes_listed": None, "year": 1989,
          "years": [1989, 1999], "first_shown_on": "BBC One", "wanted_by": ["classic"], "episodes": []}


def test_ranges():
    assert missing_report.ranges([2, 3, 4, 6]) == "2–4, 6"
    assert missing_report.ranges([1]) == "1" and missing_report.ranges([]) == ""


def test_missing_by_season():
    assert missing_report.missing_by_season(RED_DWARF) == {1: [2, 3, 4, 7]}   # not the special, not the broken one
    assert missing_report.missing_by_season(RED_DWARF, broken=True) == {2: [2]}


def test_the_report(tmp_path):
    text = missing_report.write_report([RED_DWARF, WANTED], tmp_path / "missing.md").read_text(encoding="utf-8")
    assert "| Bodger & Badger | 1989–1999 | BBC One | not on TVmaze | Classic |" in text
    assert "- **Red Dwarf** (4 of 8): Series 1: 2–4, 7" in text
    assert "- **Red Dwarf**: Series 2: 2" in text
