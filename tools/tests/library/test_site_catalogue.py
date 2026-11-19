import json

from rewind.library import site_catalogue


def ep(season, number, aired, available=False, special=False):
    return {"season": season, "number": number, "title": f"Episode {number}", "aired": aired,
            "available": available, "special": special}


RED_DWARF = {"key": "tvmaze:368", "kind": "show", "name": "Red Dwarf", "year": 1988, "years": [1988, 2020],
             "tvmaze": 368, "tmdb": 326, "link": "https://www.tvmaze.com/shows/368/red-dwarf",
             "genres": ["Sitcom", "Science Fiction"], "rating": "12", "rating_source": "tmdb:GB",
             "episodes_listed": 3, "episodes_available": 2, "copies": 3,
             "summary": "<p>The last human alive.</p>",
             "episodes": [ep(1, 1, "1988-02-15", True), ep(1, 2, "1988-02-22"), ep(2, 1, "1988-09-06", True),
                          ep(0, 1, "1994-12-23", special=True)]}
CORRIE = {"key": "tvmaze:1", "kind": "show", "name": "Coronation Street", "genres": ["Soap"], "rating": "PG",
          "rating_source": "guess", "episodes": [ep(1, n, f"{1960 + n // 3}-01-0{n % 3 + 1}", n % 2 == 0)
                                                for n in range(1, 7)]}
FOUND = {(1, 1): [{"item": "a", "link": "https://archive.org/details/a", "playable": True, "checked": None},
                  {"item": "b", "link": "https://archive.org/details/b", "playable": False, "checked": None}],
         (2, 1): [{"item": "c", "link": "https://archive.org/details/c", "playable": None, "checked": None}],
         (None, None): [{"item": "d", "link": "https://archive.org/details/d", "playable": True, "checked": None}]}


def test_episodes_by_series_with_specials_last():
    groups = site_catalogue.episode_groups(RED_DWARF, FOUND)
    assert [(g["label"], g["available"], g["total"]) for g in groups] == [
        ("Series 1", 1, 2), ("Series 2", 1, 1), ("Specials", 0, 1)]
    assert groups[0]["episodes"][0]["watch"] == "https://archive.org/details/a"   # the copy that plays
    assert groups[0]["episodes"][1]["watch"] is None


def test_a_soap_by_year():
    groups = site_catalogue.episode_groups(CORRIE, {})
    assert [(g["label"], g["total"]) for g in groups] == [("1960", 2), ("1961", 3), ("1962", 1)]


def test_a_long_daily_by_year_too():
    daily = {"genres": ["Game Show"], "episodes": [ep(1, n, f"{1990 + n // 60}-05-01") for n in range(1, 130)]}
    assert site_catalogue.by_year(daily) and not site_catalogue.by_year(RED_DWARF)


def test_the_index_and_a_page(tmp_path):
    film = {"key": "tmdb-film:14433", "kind": "film", "name": "Zulu", "year": 1964, "tmdb": 14433,
            "genres": ["War", "Period"], "names": ["Zulu", "ZULU"], "copies": 1, "available": True,
            "rating": "PG", "rating_source": "tmdb:GB"}
    wanted = {"key": "name:bodger and badger", "kind": "show", "name": "Bodger & Badger", "genres": ["Sitcom"],
              "copies": 0, "episodes_listed": None, "rating": "U", "rating_source": "guess", "episodes": []}
    stored = {"tvmaze:368": {"summary": "Red Dwarf is a British sitcom.", "link": "https://en.wikipedia.org/wiki/RD"}}
    stale = tmp_path / "titles" / "gone.json"
    stale.parent.mkdir(parents=True)
    stale.write_text("{}")
    n = site_catalogue.write([RED_DWARF, film, wanted], {"tvmaze:368": FOUND}, tmp_path, stored, {})
    assert n == 3 and not stale.exists()
    index = {e["name"]: e for e in json.loads((tmp_path / "catalogue.json").read_text(encoding="utf-8"))["titles"]}
    assert index["Red Dwarf"]["tags"] == ["Comedy › Sitcom", "Sci-Fi & Fantasy › Science Fiction"]
    assert index["Red Dwarf"]["completeness"] == 67 and index["Red Dwarf"]["type"] == "show"   # 2 of 3
    assert index["Red Dwarf"]["playable"] and index["Red Dwarf"]["unplaced"] == 1
    assert index["Zulu"]["join"] == {"names": ["zulu"], "ids": []} and index["Zulu"]["type"] == "film"
    assert index["Zulu"]["completeness"] == 0 and not index["Zulu"]["playable"]   # (no copies given it here)
    assert index["Bodger & Badger"]["completeness"] == 0 and not index["Bodger & Badger"]["playable"]
    page = json.loads((tmp_path / "titles" / "tvmaze-368.json").read_text(encoding="utf-8"))
    assert page["summary"] == "Red Dwarf is a British sitcom." and page["summary_source"] == "Wikipedia"
    assert [x["name"] for x in page["links"]] == ["TVmaze", "TMDB", "Wikipedia"]
    assert page["unplaced"] == 1 and page["groups"][0]["label"] == "Series 1"
    bodger = json.loads((tmp_path / "titles" / "name-bodger-and-badger.json").read_text(encoding="utf-8"))
    assert bodger["rating"] == "U*" and bodger["rating_estimated"] and bodger["estimate_note"]


def test_completeness_agrees_with_what_there_is_to_watch():
    show = {"kind": "show", "episodes_listed": 260, "episodes_available": 0}
    good = {"item": "a", "link": "x", "playable": True, "checked": None}
    broken = {**good, "playable": False}
    pct = site_catalogue.completeness_pct
    assert pct(show, {}) == (0, False)                                          # nothing found
    assert pct(show, {(None, None): [broken]}) == (0, False)                    # only a broken copy
    assert pct({**show, "episodes_available": 26}, {(1, 1): [good]}) == (10, False)
    assert pct({"kind": "film"}, {(None, None): [good]}) == (100, False)
    soap = {"kind": "show", "episodes_listed": 1042, "episodes_available": 1}
    assert pct(soap, {(1, 1): [good]}) == (0, False)                            # under half a per cent
    assert pct({**soap, "episodes_available": 6}, {(1, 1): [good]}) == (1, False)   # 0.58%: rounds up
    # Nothing to measure against: a point per copy to watch, all of it from 100 up, and a guess
    assert pct(show, {(None, None): [good] * 25 + [broken]}) == (25, True)      # Live & Kicking
    assert pct({"kind": "show", "episodes_listed": None}, {(None, None): [good] * 140}) == (100, True)


def test_totals_count_what_there_is_to_watch():
    film = {"key": "film:a", "kind": "film", "name": "A"}
    tape = {"key": "seg:t", "kind": "segment", "name": "T"}
    match = {"key": "event:m", "kind": "event", "name": "M"}
    nothing = {"key": "film:z", "kind": "film", "name": "Z"}
    reel = {"key": "seg:r", "kind": "segment", "name": "R", "role": "breaks"}
    found = {
        RED_DWARF["key"]: FOUND,   # two episodes that may play, and an unplaced copy left out
        film["key"]: {(None, None): [{"item": "f", "playable": True}]},
        tape["key"]: {(None, None): [{"item": "t", "playable": None}]},
        match["key"]: {(1, 1): [{"item": "m1", "playable": True}], (1, 2): [{"item": "m2", "playable": False}]},
        nothing["key"]: {(None, None): [{"item": "z", "playable": False}]},
        reel["key"]: {(None, None): [{"item": "r", "playable": True}]},   # an ad-break reel: not a special
    }
    durations = {"a": 1800, "c": 1800, "d": 99999, "f": 5400, "t": 1800, "m1": 3600, "r": 36000}
    got = site_catalogue.totals([RED_DWARF, film, tape, match, nothing, reel], found, durations)
    assert got == {"films": 1, "programmes": 1, "episodes": 2, "specials": 2, "hours": 4}
