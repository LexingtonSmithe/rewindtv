import json
from pathlib import Path

import pytest

from rewind import match

DATA = Path(__file__).parent / "data"
SEARCHES = json.loads((DATA / "tvmaze_searches.json").read_text(encoding="utf-8"))
SHOWS = json.loads((DATA / "tvmaze_shows.json").read_text(encoding="utf-8"))


def search(name):
    """TVmaze's recorded answers instead of the network."""
    return SEARCHES.get(name, [])


def episode(programme, title, year=None, key=None, file=None, label=None, desc=""):
    """An episode item as the crawl makes them."""
    chapter = {"at": 0, "title": programme, **({"episode": label} if label else {})}
    return {"kind": "episode", "status": "ok", "programme": programme, "title": title, "year": year,
            "id": key or title, "key": key or title, "file": file or f"{title}.mp4", "chapters": [chapter],
            "description": desc, "duration": 1500}


def test_programmes_gathers_each_name_once_with_its_years():
    items = [episode("DuckTales", "DuckTales 1987 Woopsie", 1987), episode("Ducktales", "DuckTales S02E01 (1988)"),
             episode("Red Dwarf", "Red Dwarf"), {"kind": "tape", "status": "ok", "title": "ITV 1990"},
             {**episode("Red Dwarf", "Red Dwarf 2020"), "status": "rejected"}]
    progs = match.programmes(items)
    assert set(progs) == {"ducktales", "red dwarf"}
    assert progs["ducktales"]["years"] == {1987, 1988} and len(progs["ducktales"]["items"]) == 2
    assert progs["red dwarf"]["years"] == set()


def test_choosing_the_version_by_the_uploads_years():
    show, how = match.choose_tvmaze("DuckTales", {1987, 1990}, search=search)
    assert (show["id"], how) == (4295, "exact")                  # 1987, not the 2017 reboot
    show, _ = match.choose_tvmaze("DuckTales", {2018}, search=search)
    assert show["id"] == 19621                                    # uploads of the reboot: the reboot
    show, _ = match.choose_tvmaze("DuckTales", set(), search=search)
    assert show["id"] == 4295                                     # no years: the one that began by 2008


def test_exact_names_win_over_longer_ones():
    show, how = match.choose_tvmaze("Red Dwarf", {1993}, search=search)
    assert (show["id"], how) == (368, "exact")                    # not "Red Dwarf: The First Three Million Years"


def test_a_longer_name_will_do_when_there_is_no_exact_one():
    found = [{"id": 1, "name": "Captain Planet and the Planeteers", "premiered": "1990-09-15"},
             {"id": 2, "name": "Planet Earth", "premiered": "2006-03-05"}]
    show, how = match.choose_tvmaze("Captain Planet", {1991}, search=lambda name: found)
    assert (show["id"], how) == (1, "loose")


def test_nothing_suitable_is_no_match():
    found = [{"id": 9, "name": "Gargoyles", "premiered": "2030-01-01"}]
    assert match.choose_tvmaze("Gargoyles", {1994}, search=lambda name: found) == (None, "none")
    assert match.choose_tvmaze("Nothing Like It", {1994}, search=search) == (None, "none")


@pytest.mark.parametrize("hand, expected", [({"tvmaze": 19621}, (19621, "hand")), ({"tvmaze": None}, (None, "hand"))])
def test_a_hand_correction_wins(hand, expected):
    show, how = match.choose_tvmaze("DuckTales", {1987}, hand, search=search)
    assert ((show or {}).get("id"), how) == expected


def test_tmdb_through_the_tvmaze_ids(monkeypatch):
    red_dwarf = json.loads((DATA / "tmdb_red_dwarf.json").read_text(encoding="utf-8"))
    asked = []
    monkeypatch.setattr(match, "tmdb_find", lambda i, source: asked.append((i, source)) or red_dwarf["find"])
    monkeypatch.setattr(match, "tmdb_search_tv", lambda *a: pytest.fail("shouldn't need to search"))
    assert match.choose_tmdb(SHOWS["368"], "Red Dwarf", {1993}) == 326
    assert asked[0][1] == "tvdb_id"
    assert match.choose_tmdb(SHOWS["368"], "Red Dwarf", {1993}, {"tmdb": 5}) == 5


def test_tmdb_by_name_once_more_without_the_year(monkeypatch):
    show = {"name": "Bodger & Badger", "premiered": "1989-09-12", "externals": {}}
    monkeypatch.setattr(match, "tmdb_search_tv", lambda name, year=None: [] if year else [
        {"id": 7, "name": "Bodger & Badger", "first_air_date": "1990-01-01"},
        {"id": 8, "name": "Bodger & Badger", "first_air_date": "2010-01-01"}])
    assert match.choose_tmdb(show, "Bodger & Badger", {1990}) == 7          # TMDB has it a year later
    monkeypatch.setattr(match, "tmdb_search_tv", lambda name, year=None: [] if year else [
        {"id": 8, "name": "Bodger & Badger", "first_air_date": "2010-01-01"}])
    assert match.choose_tmdb(show, "Bodger & Badger", {1990}) is None        # a remake, not this


def test_details_for_shows_and_films(monkeypatch):
    monkeypatch.setattr(match, "tmdb_tv", lambda i: {"tv": i})
    monkeypatch.setattr(match, "tmdb_movie", lambda i: {"movie": i})
    assert match.details({"kind": "show", "tmdb": 326}) == {"tv": 326}
    assert match.details({"kind": "film", "tmdb": 14433}) == {"movie": 14433}
    assert match.details({"kind": "show", "tmdb": None}) is None


def test_seasons_years_and_decades_of_tng():
    show, seasons, episodes = match.matched_show("Star Trek: The Next Generation", SHOWS["491"], None, "exact")
    regular = {s["number"]: s["year"] for s in seasons if s["number"]}
    assert regular == {1: 1987, 2: 1988, 3: 1989, 4: 1990, 5: 1991, 6: 1992, 7: 1993}
    assert show["decades"] == ["80s", "90s"] and show["years"] == [1987, 1993]
    assert show["key"] == "tvmaze:491" and show["name"] == "Star Trek: The Next Generation"
    assert sum(1 for e in episodes if e["season"] and not e.get("special")) == 178


def test_specials_go_in_season_0_in_the_order_they_aired():
    _, seasons, episodes = match.matched_show("Red Dwarf", SHOWS["368"], 326, "exact")
    specials = [e for e in episodes if e["season"] == 0]
    assert len(specials) == 4 and all(e["special"] for e in specials)
    assert [e["number"] for e in specials] == [1, 2, 3, 4]
    assert [e["aired"] for e in specials if e["aired"]] == sorted(e["aired"] for e in specials if e["aired"])
    assert {e["aired_in_season"] for e in specials} <= {7, 8, 9, 12}
    assert seasons[0]["number"] == 0 and seasons[0]["specials"]
    assert not any(e.get("special") for e in episodes if e["season"])


def test_treehouse_of_horror_is_a_regular_episode():
    _, _, episodes = match.matched_show("The Simpsons", SHOWS["83"], None, "exact")
    treehouse = [e for e in episodes if "Treehouse" in (e["title"] or "")]
    assert treehouse and all(e["season"] and not e.get("special") for e in treehouse)


def test_a_show_not_on_tvmaze_takes_its_seasons_from_the_uploads():
    items = [episode("Bodger & Badger", "Bodger & Badger S01E01 1989", 1989, "a"),
             episode("Bodger & Badger", "Bodger & Badger S02E03", None, "b"),
             episode("Bodger & Badger", "Bodger & Badger S02E04 1991", 1991, "c"),
             episode("Bodger & Badger", "Bodger & Badger Christmas special", None, "d")]
    prog = match.programmes(items)["bodger and badger"]
    show, seasons, episodes = match.unmatched_show("Bodger & Badger", prog)
    assert {s["number"]: s["year"] for s in seasons} == {1: 1989, 2: 1991}   # (the unnumbered one counts as series 1)
    assert show["key"] == "name:bodger and badger" and show["matched"] == "none" and episodes == []
    assert show["decades"] == ["80s", "90s"]


def test_decades():
    assert [match.decade(y) for y in (1959, 1987, 1990, 2004, 2012, None)] == ["50s", "80s", "90s", "00s", "10s", None]


def matched(name, show_id, uploads):
    """Which (season, number) and rule each upload matches, against a recorded TVmaze listing."""
    _, _, episodes = match.matched_show(name, SHOWS[show_id], None, "exact")
    names = [f" {match.name_key(name)} "]
    return [(m["season"], m["number"], m["how"]) for m in match.match_uploads(uploads, episodes, names)]


def test_matching_by_numbers_in_their_different_spellings():
    uploads = [episode("Red Dwarf", "Red Dwarf S01E02"), episode("Red Dwarf", "Red Dwarf 01X03"),
               episode("Red Dwarf", "Red Dwarf S1 EP04"), episode("Red Dwarf", "Red Dwarf Season 1 - Episode 5")]
    assert matched("Red Dwarf", "368", uploads) == [(1, 2, "numbers"), (1, 3, "numbers"), (1, 4, "numbers"),
                                                    (1, 5, "numbers")]


def test_matching_by_air_date_and_by_title():
    uploads = [{**episode("Red Dwarf", "Red Dwarf (BBC2)"), "date": "1988-02-29"},
               episode("Red Dwarf", "Red Dwarf - Waiting for God"),
               episode("Red Dwarf", "Red Dwarf Confidence & Paranoia 1988 VHS")]
    assert matched("Red Dwarf", "368", uploads) == [(1, 3, "date"), (1, 4, "title"), (1, 5, "title")]


def test_a_wrong_number_loses_to_a_title_that_names_another_episode():
    uploads = [episode("Red Dwarf", "Red Dwarf S01E02 - Waiting for God")]
    assert matched("Red Dwarf", "368", uploads) == [(1, 4, "title")]


def test_matching_by_order_production_codes_and_absolute_numbers():
    gargoyles = [episode("Gargoyles", "Gargoyles", file="Gargoyles - 101 - Awakening.mp4"),
                 episode("Gargoyles", "Gargoyles", file="Gargoyles - 102 - Awakening.mp4"),
                 episode("Gargoyles", "Gargoyles", file="Gargoyles - S01 E01 - Awakening, Part 1 (480p - DVDRip).mp4")]
    assert matched("Gargoyles", "1898", gargoyles) == [(1, 1, "order"), (1, 2, "order"), (1, 1, "numbers")]
    # The 7th episode overall is series 2's first: Red Dwarf series 1 had six
    assert matched("Red Dwarf", "368", [episode("Red Dwarf", "Red Dwarf Episode 7")]) == [(2, 1, "order")]


def test_parts_of_a_story_by_their_part_numbers():
    uploads = [episode("Gargoyles", "Gargoyles Awakening Part 2"), episode("Gargoyles", "Gargoyles Awakening (4)")]
    assert matched("Gargoyles", "1898", uploads) == [(1, 2, "title"), (1, 4, "title")]


def test_no_match_when_the_order_and_the_title_disagree():
    uploads = [episode("Red Dwarf", "Red Dwarf: The End", file="05.mp4"),   # file 5 isn't The End: not trusted
               episode("Red Dwarf", "Red Dwarf Christmas")]
    assert matched("Red Dwarf", "368", uploads) == [(None, None, "none"), (None, None, "none")]


def test_copies_of_an_episode_match_the_same_one():
    uploads = [episode("Red Dwarf", "Red Dwarf S01E01", key="a"), episode("Red Dwarf", "Red Dwarf - The End 1x01", key="b")]
    assert matched("Red Dwarf", "368", uploads) == [(1, 1, "numbers"), (1, 1, "numbers")]


def test_the_match_command_end_to_end(database, monkeypatch, tmp_path):
    from rewind import db
    monkeypatch.setattr(match, "tvmaze_search", lambda name, refresh=False: search(name))
    monkeypatch.setattr(match, "tvmaze_show", lambda i, refresh=False: SHOWS.get(str(i)))
    monkeypatch.setattr(match, "choose_tmdb", lambda *a: None)
    monkeypatch.setattr(match, "hand_corrections", lambda: {})
    monkeypatch.setattr(match, "wanted_programmes", lambda hand=None: {})   # just what has uploads
    monkeypatch.setattr(match, "tmdb_details", lambda titles: 0)
    from rewind import tag
    monkeypatch.setattr(tag, "run", lambda *a, **k: None)
    db.save_items([episode("Red Dwarf", "Red Dwarf S01E01 1988", 1988, "rd1"),
                   episode("Red Dwarf", "Red Dwarf - Future Echoes", 1988, "rd2"),
                   episode("Bodger & Badger", "Bodger & Badger 1990", 1990, "bb1")])
    match.run(out=tmp_path / "matches.md")
    shows = {s["name"]: s for s in db.load_titles()}
    assert shows["Red Dwarf"]["key"] == "tvmaze:368" and shows["Bodger & Badger"]["key"] == "name:bodger and badger"
    assert db.load_matches()["rd2"] == {"title": "tvmaze:368", "season": 1, "number": 2, "how": "title"}
    report = (tmp_path / "matches.md").read_text(encoding="utf-8")
    # (its last regular series began in 2017; 2020's was a special)
    assert "| Red Dwarf | Red Dwarf | 1988–2017 |" in report and "- Bodger & Badger (1 uploads" in report

    # Run again: nothing has changed, so nothing is asked again
    monkeypatch.setattr(match, "tvmaze_search", lambda *a, **k: pytest.fail("matched again for nothing"))
    match.run(out=tmp_path / "matches.md")


def test_a_soap_matches_by_its_air_date_and_not_by_a_date_in_a_title():
    episodes = [{"season": 22, "number": 19, "title": "9th March 1981", "aired": "1981-03-09"},
                {"season": 43, "number": 7, "title": "21 October 2002", "aired": "2002-10-21"},
                {"season": 44, "number": 2, "title": "Mon 17 Feb, 2003 [Episode 1]", "aired": "2003-02-17"},
                {"season": 44, "number": 3, "title": "Mon 17 Feb, 2003 [Episode 2]", "aired": "2003-02-17"}]
    uploads = [{**episode("Coronation Street", "Coronation Street 9th March 1992"), "date": "1992-03-09"},
               {**episode("Coronation Street", "Coronation Street 21st October 2002 (Episode 1)"), "date": "2002-10-21"},
               {**episode("Coronation Street", "Coronation Street 21st October 2002 (Episode 2)"), "date": "2002-10-21"},
               {**episode("Coronation Street", "Coronation Street 17th February 2003 (Episode 2)"), "date": "2003-02-17"},
               {**episode("Coronation Street", "Coronation Street 17th February 2003"), "date": "2003-02-17"}]
    got = [(m["season"], m["number"], m["how"])
           for m in match.match_uploads(uploads, episodes, [" coronation street "])]
    # 1992 isn't 1981's "9th March"; the day's second episode isn't a copy of its first; with two listed that day,
    # "(Episode 2)" is the second, and an upload that doesn't say which is neither
    assert got == [(None, None, "none"), (43, 7, "date"), (None, None, "none"), (44, 3, "date"), (None, None, "none")]


def test_an_episode_listed_twice_under_one_number_counts_once():
    tv = {"id": 1, "name": "X", "seasons": [], "episodes": [
        {"id": 10, "season": 1, "number": 1, "name": "Pilot", "airdate": "1990-01-01", "type": "regular"},
        {"id": 11, "season": 1, "number": 1, "name": "Pilot (again)", "airdate": "1990-01-01", "type": "regular"},
        {"id": 12, "season": 1, "number": None, "name": "Special", "airdate": "1990-12-25", "type": "significant_special"}]}
    _, _, episodes = match.matched_show("X", tv, None, "exact")
    assert [(e["season"], e["number"], e["title"]) for e in episodes] == [(1, 1, "Pilot"), (0, 1, "Special")]


def test_a_longer_name_only_with_a_subtitle():
    found = [{"id": 1, "name": "Bargain Hunt Famous Finds", "premiered": "2010-01-01"},
             {"id": 2, "name": "Digimon: Digital Monsters", "premiered": "1999-03-07"},
             {"id": 3, "name": "A History of Britain by Simon Schama", "premiered": "2000-09-30"}]
    assert match.choose_tvmaze("Bargain Hunt", {2010}, search=lambda n: found) == (None, "none")
    assert match.choose_tvmaze("Digimon", {2000}, search=lambda n: found)[0]["id"] == 2
    assert match.choose_tvmaze("A History of Britain", {2001}, search=lambda n: found)[0]["id"] == 3


def test_everything_wanted_gets_a_programme_to_match_uploads_or_not():
    classic = [{"name": "Red Dwarf", "start": 1988, "end": 1999}, {"name": "Food and Drink", "start": 1982, "end": 2002}]
    profile = [{"name": "Rugrats", "show": "Rugrats", "profile": "alex", "years": (1991, 2004)},
               {"name": "The Rugrats", "show": "Rugrats", "profile": "alex", "years": (1991, 2004)},
               {"name": "Red Dwarf", "show": "Red Dwarf", "profile": "alex", "years": (1990, 2008)}]
    hand = {match.name_key("Food and Drink"): {"wanted": False}}
    wanted = match.wanted_programmes(classic, profile, hand)
    assert set(wanted) == {"red dwarf", "rugrats"}                          # Food and Drink turned away
    assert wanted["red dwarf"]["wanted_by"] == {"classic", "alex"} and wanted["red dwarf"]["years"] == {1988, 1999}
    assert wanted["rugrats"]["years"] == {1991, 2004} and not wanted["rugrats"]["british"]
    uploads = {"red dwarf": {"name": "Red Dwarf", "items": [{"id": "a"}], "years": {1993}, "british": True},
               "food and drink": {"name": "Food and Drink", "items": [{"id": "b"}], "years": {1990}, "british": True},
               "bodger and badger": {"name": "Bodger & Badger", "items": [{"id": "c"}], "years": {1990}, "british": True}}
    progs = match.with_wanted(uploads, wanted, hand)
    assert set(progs) == {"red dwarf", "rugrats", "bodger and badger"}   # uploads on no list still count
    assert progs["red dwarf"]["years"] == {1993} and progs["red dwarf"]["wanted_by"] == ["alex", "classic"]
    assert progs["rugrats"]["items"] == [] and progs["rugrats"]["years"] == {1991, 2004}   # wanted, nothing found


def test_a_wanted_programme_with_no_uploads_is_matched_to_its_listing(monkeypatch):
    monkeypatch.setattr(match, "tvmaze_search", lambda n, refresh=False: [SHOWS["368"]])
    monkeypatch.setattr(match, "tvmaze_show", lambda i, refresh=False: SHOWS["368"])
    monkeypatch.setattr(match, "choose_tmdb", lambda *a, **k: 326)
    prog = {"name": "Red Dwarf", "items": [], "years": {1988, 1999}, "british": True, "wanted_by": ["classic"]}
    show, seasons, episodes, matches = match.match_one(prog)
    assert show["key"] == "tvmaze:368" and show["wanted_by"] == ["classic"] and matches == []
    assert seasons and len(episodes) > 50   # every listed episode, though nothing has been found


def test_losing_its_uploads_keeps_a_wanted_title_and_unwanted_goes(database, monkeypatch, tmp_path):
    from rewind import db, tag

    monkeypatch.setattr(match, "tvmaze_search", lambda n, refresh=False: [SHOWS["368"]] if "dwarf" in n.lower() else [])
    monkeypatch.setattr(match, "tvmaze_show", lambda i, refresh=False: SHOWS["368"])
    monkeypatch.setattr(match, "choose_tmdb", lambda *a, **k: None)
    for name in ("match_films", "tmdb_details"):
        monkeypatch.setattr(match, name, lambda *a, **k: 0)
    monkeypatch.setattr(match, "match_segments", lambda *a, **k: None)
    monkeypatch.setattr(tag, "run", lambda *a, **k: None)
    wanted = {"red dwarf": {"name": "Red Dwarf", "years": {1988}, "british": True, "wanted_by": {"classic"}}}
    monkeypatch.setattr(match, "wanted_programmes", lambda hand=None: wanted)
    hand = {}
    monkeypatch.setattr(match, "hand_corrections", lambda: hand)
    upload = {"id": "rd", "kind": "episode", "status": "ok", "programme": "Red Dwarf", "title": "Red Dwarf 1x1",
              "file": "a.mp4", "chapters": [{"at": 0, "title": "Red Dwarf"}]}
    other = {"id": "bb", "kind": "episode", "status": "ok", "programme": "Bodger & Badger", "title": "Bodger 1x1",
             "file": "b.mp4", "chapters": [{"at": 0, "title": "Bodger & Badger"}]}
    db.save_items([upload, other])
    match.run(out=tmp_path / "matches.md")
    assert {t["name"] for t in db.load_titles("show")} == {"Red Dwarf", "Bodger & Badger"}
    db.save_items([])                       # both lose their uploads
    match.run(out=tmp_path / "matches.md")
    assert [t["name"] for t in db.load_titles("show")] == ["Red Dwarf"]   # wanted: kept; Bodger & Badger wasn't
    assert db.load_titles("show")[0]["episodes"] and not db.load_matches()
    hand[match.name_key("Red Dwarf")] = {"wanted": False}
    monkeypatch.setattr(match, "wanted_programmes", lambda hand=None: {})
    match.run(out=tmp_path / "matches.md")
    assert db.load_titles("show") == []


def test_a_name_without_the_animated_series_the_listings_leave_off():
    found = {"Spider-Man: The Animated Series": [{"id": 4458, "name": "Spider-Man", "premiered": "2003-07-11"}],
             "Spider-Man": [{"id": 4458, "name": "Spider-Man", "premiered": "2003-07-11"},
                            {"id": 1932, "name": "Spider-Man", "premiered": "1994-11-19", "ended": "1998-01-31"}]}
    search = lambda n: found.get(n, [])   # noqa: E731
    assert match.choose_tvmaze("Spider-Man: The Animated Series", {1994, 1995}, search=search) == (
        found["Spider-Man"][1], "loose")
    assert match.choose_tvmaze("Spider-Man (TV series)", {1994}, search=search)[0]["id"] == 1932
    assert match.choose_tvmaze("The Series", {1994}, search=search) == (None, "none")   # nothing left to look for
    assert match.GENERIC_SUFFIX.sub("", "Batman: The Animated Series") == "Batman"


def test_the_is_optional():
    found = [{"id": 7324, "name": "Adventures of Sonic the Hedgehog", "premiered": "1993-09-06"}]
    assert match.choose_tvmaze("The Adventures of Sonic the Hedgehog", {1993}, search=lambda n: found) == (
        found[0], "exact")


def test_a_year_in_brackets_is_no_obstacle():
    found = [{"id": 1, "name": "Top Gear", "premiered": "2002-10-20"},
             {"id": 2, "name": "Top Gear (1977)", "premiered": "1977-04-22", "ended": "2001-12-23"}]
    assert match.choose_tvmaze("Top Gear", {1989, 1995}, search=lambda n: found)[0]["id"] == 2


def test_the_version_that_covers_the_uploads_and_the_british_one():
    found = [{"id": 1, "name": "Antiques Roadshow", "premiered": "1997-01-09", "country": "US"},
             {"id": 2, "name": "Antiques Roadshow", "premiered": "1979-02-18", "country": "GB"}]
    # both run through the uploads' years; the British one for a Classic programme, and nearer the start otherwise
    assert match.choose_tvmaze("Antiques Roadshow", {1990, 2005}, search=lambda n: found, country="GB")[0]["id"] == 2
    assert match.choose_tvmaze("Antiques Roadshow", {1999}, search=lambda n: found)[0]["id"] == 1


def test_no_version_covering_the_uploads_is_no_match():
    found = [{"id": 1, "name": "Crossroads", "premiered": "1964-11-02", "ended": "1988-04-04", "country": "GB"}]
    assert match.choose_tvmaze("Crossroads", {2001, 2002}, search=lambda n: found) == (None, "none")


def test_bbc_video_tapes_by_their_series_and_short_titles():
    uploads = [episode("Red Dwarf", "Red Dwarf I: Byte One - The End (1993 UK VHS)"),
               episode("Red Dwarf", "Red Dwarf V: Byte Two - Quarantine (1994 UK VHS)"),
               episode("Red Dwarf", "Red Dwarf IV: Byte One - Camille (1992 UK VHS)"),
               episode("Red Dwarf", "Red Dwarf II: Byte One - Kryten (1992 UK VHS)")]
    got = matched("Red Dwarf", "368", uploads)
    assert [(s, n) for s, n, _ in got] == [(1, 1), (5, 4), (4, 1), (2, 1)]   # Quarantine is series V's fourth
    assert {how for _, _, how in got} == {"title"}


FILM_SEARCHES = json.loads((DATA / "tmdb_film_searches.json").read_text(encoding="utf-8"))


def film_search(title, year=None):
    found = FILM_SEARCHES.get(title, [])
    return [r for r in found if not year or (r["release_date"] or "").startswith(str(year))]


def test_a_film_by_its_original_title_or_with_junk_after_it():
    found = [{"id": 1, "title": "Spy Story", "original_title": "Agenten kennen keine Tränen", "release_date": "1978-03-01"},
             {"id": 2, "title": "A Boy and His Dog", "original_title": "A Boy and His Dog", "release_date": "1975-03-21"}]
    search = lambda t, y=None: found   # noqa: E731
    assert match.choose_tmdb_film("Agenten kennen keine Tränen", 1978, search=search) == (1, "exact")
    assert match.choose_tmdb_film("A Boy And His Dog Full", 1975, search=search) == (2, "loose")
    assert match.choose_tmdb_film("A Boy And His Dog Full", 1990, search=search) == (None, "none")   # the year has to fit


def test_a_film_by_its_title_and_the_nearest_year():
    assert match.choose_tmdb_film("Zulu", 1964, search=film_search) == (14433, "exact")          # not 2013's
    assert match.choose_tmdb_film("The Italian Job", 1969, search=film_search) == (10536, "exact")
    assert match.choose_tmdb_film("The Italian Job", 2003, search=film_search) == (9654, "exact")   # the remake
    assert match.choose_tmdb_film("The Italian Job", 1985, search=film_search) == (None, "none")    # no such year
    assert match.choose_tmdb_film("Zulu", None, search=film_search) == (14433, "exact")            # the earliest
    assert match.choose_tmdb_film("Zulu", 1964, {"tmdb": 5}, search=film_search) == (5, "hand")


def test_what_to_search_for_a_film_with_junk_or_alternatives_in_its_title():
    assert match.film_queries("Touch Of Satan WIDESCREEN") == ["Touch Of Satan WIDESCREEN", "Touch Of Satan"]
    assert match.film_queries("The Manster : ★★ CC: Sci-Fi/Horror")[1] == "The Manster"
    assert match.film_queries("Hang Up, The, Sweet Trash")[1:] == ["Hang Up", "The Hang Up", "Sweet Trash"]
    assert "Horror Hotel" in match.film_queries("City of the Dead/Horror Hotel")
    assert "The Spanish Prisoner" in match.film_queries("The. Spanish. Prisoner. . DVD. Rip")


def test_a_film_with_a_cast_list_a_missing_the_or_a_year_out():
    films_ = {"Portrait in Black": [{"id": 1, "title": "Portrait in Black", "release_date": "1960-07-27"}],
              "Pit and the Pendulum": [{"id": 2, "title": "The Pit and the Pendulum", "release_date": "1961-08-12"}],
              "Creepshow 2": [{"id": 3, "title": "Creepshow 2", "release_date": "1987-05-01"}],
              "The Italian Job": FILM_SEARCHES["The Italian Job"]}

    def search(title, year=None):   # TMDB's search ignores case
        found = next((v for k, v in films_.items() if k.lower() == title.lower()), [])
        return [r for r in found if not year or (r["release_date"] or "").startswith(str(year))]

    assert match.choose_tmdb_film("Portrait In Black Lana Turner, Anthony Quinn", 1960, search=search) == (1, "loose")
    assert match.choose_tmdb_film("Pit and the Pendulum", 1961, search=search) == (2, "exact")
    assert match.choose_tmdb_film("Creepshow 2", 1983, search=search) == (3, "far")
    assert match.choose_tmdb_film("Creepshow 2", 1970, search=search) == (None, "none")      # too far
    assert match.choose_tmdb_film("The Italian Job", 1985, search=search) == (None, "none")  # two of that title


def test_differently_named_uploads_of_one_film_make_one_row():
    found = {("touch of satan", 1971): {"name": "Touch Of Satan", "year": 1971, "items": [{"id": "a"}, {"id": "b"}]},
             ("touch of satan widescreen", 1971): {"name": "Touch Of Satan WIDESCREEN", "year": 1971,
                                                   "items": [{"id": "c"}]},
             ("zombie", 1971): {"name": "Zombie", "year": 1971, "items": [{"id": "d"}]}}
    chosen = {("touch of satan", 1971): (7, "exact"), ("touch of satan widescreen", 1971): (7, "loose"),
              ("zombie", 1971): (None, "none")}
    rows = {row["key"]: (row, matches) for row, matches in match.film_rows(found, chosen)}
    assert set(rows) == {"tmdb-film:7", "film:zombie:1971"}
    row, matches = rows["tmdb-film:7"]
    assert row["name"] == "Touch Of Satan" and row["matched"] == "exact"
    assert sorted(m["item"] for m in matches) == ["a", "b", "c"]


def test_off_air_tapes_become_segments():
    tape = {"kind": "tape", "status": "ok", "duration": 3600, "region": "Granada"}
    items = [{**tape, "id": "a", "title": "ITV Granada 14th March 1994 evening", "channel": "ITV", "year": 1994,
              "date": "1994-03-14"},
             {**tape, "id": "b", "title": "Some old tape", "channel": "BBC One", "year": None, "date": None},
             {**tape, "id": "c", "title": "Channel 4 adverts", "channel": "Channel 4", "year": None, "date": "1992-05-01"},
             {**tape, "id": "d", "title": "Rejected", "channel": "ITV", "status": "rejected"},
             {"kind": "film", "status": "ok", "id": "e", "title": "Zulu"}]
    rows = {row["key"]: (row, matches) for row, matches in match.segment_rows(items, {})}
    assert set(rows) == {"segment:a", "segment:b", "segment:c"}
    a, matches = rows["segment:a"]
    assert (a["kind"], a["year"], a["first_shown_on"], a["role"]) == ("segment", 1994, "ITV", "programme")
    assert matches == [{"item": "a", "season": None, "number": None, "how": "segment"}]
    assert rows["segment:b"][0]["year"] is None                      # neither a year nor a date
    assert rows["segment:c"][0]["year"] == 1992                      # from its date
    assert rows["segment:c"][0]["role"] == "breaks"
    fixed = match.segment_rows(items, {match.name_key("Some old tape"): {"year": 1991, "channel": "BBC Two"}})
    b = next(row for row, _ in fixed if row["key"] == "segment:b")
    assert (b["year"], b["first_shown_on"], b["hand"]) == (1991, "BBC Two", ["channel", "year"])


def test_films_group_copies_and_keep_genre_unknown_ones():
    items = [{"id": "z1", "kind": "film", "status": "ok", "title": "Zulu", "year": 1964, "file": "z.mp4"},
             {"id": "z2", "kind": "film", "status": "ok", "title": "ZULU", "year": 1964, "file": "z.mp4"},
             {"id": "q", "kind": "film", "status": "rejected", "reason": "film: genre unknown", "title": "Quatermass",
              "year": 1979, "file": "q.mp4"},
             {"id": "x", "kind": "film", "status": "rejected", "reason": "film: not in English", "title": "X", "year": 1970}]
    found = match.films(items)
    assert set(found) == {("zulu", 1964), ("quatermass", 1979)}
    assert len(found[("zulu", 1964)]["items"]) == 2


def test_a_hand_correction_for_a_film_by_title_and_year():
    hand = {match.name_key("Zulu (1964)"): {"tmdb": 1}, match.name_key("The Italian Job"): {"tmdb": 2}}
    assert match.film_hand(hand, "Zulu", 1964) == {"tmdb": 1}
    assert match.film_hand(hand, "Zulu", 2013) is None
    assert match.film_hand(hand, "The Italian Job", 1969) == {"tmdb": 2}
