"""Placing an upload only when the evidence fits (title-matching R3): a sibling's uploads rejected under every rule, an
upload naming no marker placed only when nothing contradicts, every check recorded where the copy is placed, and a
settled copy kept while a weak one is replaced by a higher-ranked."""
import pytest

from rewind.library.steps import place
from rewind.store import copies

NAMES = [" yu gi oh duel monsters ", " yu gi oh "]
FAMILY = {"shared": "Yu-Gi-Oh!", "marker": "duel monsters", "siblings": [
    {"name": "Yu-Gi-Oh! GX", "marker": "gx", "source": "tvmaze", "id": 4100, "year": 2004, "end": 2008},
    {"name": "Yu-Gi-Oh! Zexal", "marker": "zexal", "source": "tvmaze", "id": 19500, "year": 2011, "end": 2014}]}
DUEL_MONSTERS = {"key": "tvmaze:4099", "kind": "show", "name": "Yu-Gi-Oh! Duel Monsters", "year": 2000, "runtime": 30,
                 "first_year": 2000, "last_year": 2006, "episodes": [
                     {"season_number": 1, "episode_number": n, "title": t, "aired": a} for n, t, a in
                     [(1, "The Heart of the Cards", "2000-04-18"), (2, "The Gauntlet is Thrown", "2000-04-25"),
                      (3, "Attack from the Deep", "2000-05-02")]]}
FILM = {"key": "tmdb-film:1", "kind": "film", "name": "Zulu", "runtime": 138, "release_year": 1964}


def upload(identifier, title, **extra):
    return {"id": identifier, "key": identifier, "kind": "episode", "status": "ok", "title": title,
            "file": f"{identifier}.mp4", "duration": 1380.0, "description": "", "year": 2001, "date": None,
            "chapters": [], **extra}


def placed(entries, family=FAMILY, title=DUEL_MONSTERS):
    return [(s, n, how) for _, s, n, how in place.placements(title, entries, NAMES, family)]


def results(checks):
    return {c["check"]: c["result"] for c in checks}


# ---------- R3.1 a sibling's upload is the sibling's, under every rule ----------

def test_a_siblings_marker_rejects_the_upload_even_with_a_series_and_episode_number():
    got = placed([upload("a", "Yu-Gi-Oh! GX S01E02"), upload("b", "Yu-Gi-Oh! Duel Monsters S01E02")])
    assert got == [(None, None, "sibling"), (1, 2, "numbers")]


def test_a_siblings_marker_in_the_file_name_counts_too():
    got = placed([upload("a", "Yu-Gi-Oh! Episode 2", file="Yu-Gi-Oh! GX 02.mp4")])
    assert got == [(None, None, "sibling")]


def test_without_a_family_nothing_is_rejected():
    assert placed([upload("a", "Yu-Gi-Oh! GX S01E02")], family=None) == [(1, 2, "numbers")]


# ---------- R3.2, R3.3 an upload naming no marker ----------

def test_an_unspecified_upload_inside_the_run_is_placed():
    assert placed([upload("a", "Yu-Gi-Oh! Episode 2")]) == [(1, 2, "order")]


def test_an_unspecified_upload_past_the_run_is_a_siblings_and_says_which():
    [(entry, season, number, how)] = place.placements(DUEL_MONSTERS, [upload("a", "Yu-Gi-Oh! Episode 147", year=2005)],
                                                      NAMES, FAMILY)
    assert (season, number, how) == (None, None, "sibling")
    checks = {c["check"]: c for c in place.checks_for(DUEL_MONSTERS, entry, season, number, how, FAMILY, None, NAMES)}
    assert checks["placing"]["result"] == "unknown" and checks["number"]["result"] == "disagrees"
    assert checks["number"]["detail"] == "past the run; fits Yu-Gi-Oh! GX"           # 2005 is inside GX's years only


def test_a_series_and_episode_past_the_run_is_a_siblings_too():
    assert placed([upload("a", "Yu-Gi-Oh! S04E20")]) == [(None, None, "sibling")]


def test_an_unspecified_upload_whose_runtime_does_not_fit_is_left_unplaced():
    assert placed([upload("a", "Yu-Gi-Oh! Episode 2", duration=3600.0)]) == [(None, None, "none")]
    assert placed([upload("b", "Yu-Gi-Oh! Duel Monsters Episode 2", duration=3600.0)]) == [(1, 2, "order")]   # (it says so)


def test_an_unspecified_upload_dated_outside_the_run_is_left_unplaced():
    assert placed([upload("a", "Yu-Gi-Oh! Episode 2", year=1990)]) == [(None, None, "none")]
    assert placed([upload("b", "Yu-Gi-Oh! Episode 2", year=2007)]) == [(1, 2, "order")]    # a year of slack


def test_a_films_unspecified_upload_is_judged_the_same_way():
    family = {"shared": "Zulu", "marker": "", "siblings": [{"name": "Zulu Dawn", "marker": "dawn", "year": 1979,
                                                              "end": 1979}]}
    got = place.placements(FILM, [upload("a", "Zulu", kind="film", duration=8280.0, year=1964),
                                  upload("b", "Zulu Dawn", kind="film", duration=8280.0),
                                  upload("c", "Zulu", kind="film", duration=1200.0, year=1964)], [" zulu "], family)
    assert [how for *_, how in got] == ["film", "sibling", "none"]


# ---------- R3.6 the runtime fit ----------

def test_the_runtime_fits_within_three_minutes_allowing_for_the_adverts():
    assert place.AD_ALLOWANCE == (8, 30) and place.RUNTIME_SLACK_MIN == 3
    low, high = place.runtime_range(30)
    assert (low, high) == (19, 33)
    assert place.runtime_range(60) == (41, 63)                                         # the allowance scales with the slot
    assert [place.runtime_result(upload("a", "x", duration=m * 60), 30) for m in (18.9, 19, 22, 33, 33.1)] == [
        "disagrees", "agrees", "agrees", "agrees", "disagrees"]
    assert place.runtime_result(upload("a", "x", duration=None), 30) == "unknown"
    assert place.runtime_result(upload("a", "x"), None) == "unknown"
    assert place.runtime_result(upload("a", "x", kind="tape"), 30) == "unknown"        # a tape of several programmes


# ---------- R3.7 every check ----------

def test_a_placed_copy_records_every_check_in_order():
    entry = upload("a", "Yu-Gi-Oh! Duel Monsters - The Heart of the Cards", description="Recorded from BBC One.",
                   language="English")
    [(e, season, number, how)] = place.placements(DUEL_MONSTERS, [entry], NAMES, FAMILY)
    assert (season, number, how) == (1, 1, "title")
    checks = place.checks_for(DUEL_MONSTERS, e, season, number, how, FAMILY, True, NAMES)
    assert [c["check"] for c in checks] == ["placing", "marker", "episode_title", "number", "runtime", "date",
                                            "language", "broadcaster", "link"]
    assert results(checks) == {"placing": "agrees", "marker": "agrees", "episode_title": "agrees", "number": "unknown",
                               "runtime": "agrees", "date": "agrees", "language": "agrees", "broadcaster": "agrees",
                               "link": "agrees"}
    assert {c["check"]: c["detail"] for c in checks}["placing"] == "title"


def test_checks_that_disagree_say_so():
    entry = upload("a", "Yu-Gi-Oh! Duel Monsters Episode 2 Wrong Words", description="Aired on KMOV.", year=1980,
                   duration=3600.0, language="German")
    checks = results(place.checks_for(DUEL_MONSTERS, entry, 1, 2, "order", FAMILY, False, NAMES))
    assert checks["runtime"] == checks["date"] == checks["language"] == checks["broadcaster"] == "disagrees"
    assert checks["episode_title"] == "disagrees" and checks["link"] == "disagrees" and checks["number"] == "agrees"


def test_a_check_that_cannot_apply_to_the_kind_is_left_out():
    film = place.checks_for(FILM, upload("a", "Zulu", kind="film", duration=8280.0, year=1964), None, None, "film", None,
                            True, [" zulu "])
    assert [c["check"] for c in film] == ["placing", "runtime", "date", "language", "broadcaster", "link"]
    assert results(film)["runtime"] == results(film)["date"] == "agrees"
    show = place.checks_for(DUEL_MONSTERS, upload("a", "Yu-Gi-Oh! Episode 2"), 1, 2, "order", None, None, NAMES)
    assert "marker" not in [c["check"] for c in show]


def test_a_sibling_marker_disagrees_naming_the_sibling():
    entry = upload("a", "Yu-Gi-Oh! GX Episode 2")
    checks = {c["check"]: c for c in place.checks_for(DUEL_MONSTERS, entry, None, None, "sibling", FAMILY, None, NAMES)}
    assert checks["marker"]["result"] == "disagrees" and checks["marker"]["detail"] == "Yu-Gi-Oh! GX"
    assert checks["placing"]["result"] == "unknown"


def test_one_stray_word_is_not_enough_to_disagree_with_an_episode_title():
    assert results(place.checks_for(DUEL_MONSTERS, upload("a", "Yu-Gi-Oh! Duel Monsters S01E01 video"), 1, 1, "numbers",
                                    FAMILY, True, NAMES))["episode_title"] == "unknown"


def test_a_file_name_is_not_the_uploads_words_about_the_episode():
    entry = upload("rd1", "Yu-Gi-Oh! Duel Monsters S01E01")
    assert results(place.checks_for(DUEL_MONSTERS, entry, 1, 1, "numbers", FAMILY, True, NAMES))["episode_title"] == "unknown"


# ---------- R3.4 the note ----------

def test_most_unspecified_uploads_outside_the_run_make_a_note_naming_the_sibling():
    entries = [upload(f"a{n}", f"Yu-Gi-Oh! Episode {n}", year=2005) for n in (140, 141, 142)] + [
        upload("b", "Yu-Gi-Oh! Episode 2")]
    got = place.placements(DUEL_MONSTERS, entries, NAMES, FAMILY)
    note = place.run_note(DUEL_MONSTERS, got, FAMILY)
    assert note["sibling"]["name"] == "Yu-Gi-Oh! GX"
    assert note["text"] == ("most unspecified uploads (3 of 4) look like Yu-Gi-Oh! GX, not Yu-Gi-Oh! Duel Monsters (2000)")


def test_no_note_when_most_unspecified_uploads_are_in_the_run_or_there_is_no_family():
    entries = [upload("a", "Yu-Gi-Oh! Episode 147", year=2005), upload("b", "Yu-Gi-Oh! Episode 2"),
               upload("c", "Yu-Gi-Oh! Episode 3"), upload("d", "Yu-Gi-Oh! GX Episode 4")]
    assert place.run_note(DUEL_MONSTERS, place.placements(DUEL_MONSTERS, entries, NAMES, FAMILY), FAMILY) is None
    assert place.run_note(DUEL_MONSTERS, place.placements(DUEL_MONSTERS, entries, NAMES), None) is None


# ---------- R3.5 settled copies stay, weak ones give way to better ----------

SETTLED = {"agrees": 4, "disagrees": 0, "unknown": 0, "basis": 4, "score": 1.0, "total": 6}
WEAK = {"agrees": 1, "disagrees": 0, "unknown": 1, "basis": 1, "score": 1.0, "total": 2}
BETTER_THAN_WEAK = "Yu-Gi-Oh! Duel Monsters S01E02"


def held_copy(identifier, number, copy_id, playable=True):
    return place.new_copy(DUEL_MONSTERS["key"], upload(identifier, "x"), 1, number, "numbers", "then") | {
        "id": copy_id, "file": {"broken": None, "playable": playable}}


def plan(entries, held, scores, playable=None):
    got = place.placements(DUEL_MONSTERS, entries, NAMES, FAMILY)
    return place.plan_copies(DUEL_MONSTERS, got, held, playable or {}, "now", FAMILY, scores,
                             {"order": 0.5}, NAMES)


def test_an_episode_with_a_settled_copy_keeps_it_and_gathers_no_backup():
    adds, replaces = plan([upload("new", BETTER_THAN_WEAK)], [held_copy("old", 2, 7)], {7: SETTLED})
    assert adds == [] and replaces == []


def test_a_copy_never_checked_counts_as_settled():
    adds, replaces = plan([upload("new", BETTER_THAN_WEAK)], [held_copy("old", 2, 7)],
                          {7: {"agrees": 0, "disagrees": 0, "unknown": 0, "basis": 0, "score": 0.0, "total": 0}})
    assert adds == [] and replaces == []


def test_a_weak_copy_is_replaced_by_one_of_higher_confidence():
    adds, replaces = plan([upload("new", BETTER_THAN_WEAK)], [held_copy("old", 2, 7)], {7: WEAK}, {("new", "new.mp4"): True})
    assert adds == [] and [(old, c["file_key"]) for old, c, _ in replaces] == [(7, ("new", "new.mp4"))]


def test_a_weak_copy_is_kept_against_a_lower_ranked_one():
    lower = upload("new", "Yu-Gi-Oh! Duel Monsters S01E02", duration=3600.0)     # it names its marker; its runtime is off
    adds, replaces = plan([lower], [held_copy("old", 2, 7)], {7: {**WEAK, "agrees": 2, "basis": 2, "total": 3}})
    assert adds == [] and replaces == []


def test_a_new_copy_that_is_itself_dead_does_not_displace_a_working_weak_one():
    adds, replaces = plan([upload("new", BETTER_THAN_WEAK)], [held_copy("old", 2, 7)], {7: WEAK}, {("new", "new.mp4"): False})
    assert adds == [] and replaces == []


def test_a_dead_copy_does_not_block_an_add():
    adds, replaces = plan([upload("new", BETTER_THAN_WEAK)], [held_copy("old", 2, 7, playable=False)], {7: SETTLED})
    assert [c["file_key"] for c, _ in adds] == [("new", "new.mp4")] and replaces == []


@pytest.mark.parametrize("score", ["WEAK", "SETTLED"])
def test_a_copy_whose_own_file_moves_away_does_not_hold_its_old_episode(score):
    # "b" was wrongly on 1x2 and now goes to 1x3; "a", planned first, is 1x2's own and takes it
    entries = [upload("a", "Yu-Gi-Oh! Duel Monsters S01E02"), upload("b", "Yu-Gi-Oh! Duel Monsters S01E03")]
    adds, replaces = plan(entries, [held_copy("b", 2, 7)], {7: globals()[score]})
    assert [(c["file_key"][0], c["episode_number"]) for c, _ in adds] == [("a", 2)]
    assert [(old, c["file_key"][0], c["episode_number"]) for old, c, _ in replaces] == [(7, "b", 3)]

def test_an_open_episode_takes_every_copy_found_and_unplaced_uploads_are_always_added():
    entries = [upload("a", "Yu-Gi-Oh! Duel Monsters S01E03"), upload("b", "Yu-Gi-Oh! Duel Monsters S01E03"),
               upload("c", "Yu-Gi-Oh! GX S01E03")]
    adds, replaces = plan(entries, [], {})
    assert [(c["file_key"][0], c["how"]) for c, _ in adds] == [("a", "numbers"), ("b", "numbers"), ("c", "sibling")]


def test_the_checks_a_copy_is_ranked_by_are_the_ones_recorded():
    entry = upload("new", BETTER_THAN_WEAK)
    [(c, checks)] = plan([entry], [], {})[0]
    assert copies.score_from_checks(checks, 1.0)["total"] == len(checks) == 9
    assert c["stamps"] == {"place": place.PLACE_VERSION, "confidence": copies.CONFIDENCE_VERSION}


@pytest.mark.parametrize("how, result", [("numbers", "agrees"), ("sibling", "unknown"), ("none", "unknown")])
def test_the_placing_check_is_unknown_for_an_upload_on_no_episode(how, result):
    assert place.placing_check(how)["result"] == result


# ---------- an item titled as one series numbers its files within it ----------

QUANTUM_LEAP = {"key": "tvmaze:717", "kind": "show", "name": "Quantum Leap", "year": 1989, "runtime": 60,
                "first_year": 1989, "last_year": 1993, "episodes": [
                    {"season_number": s, "episode_number": n, "title": f"Leap {s}x{n}", "aired": None}
                    for s, count in ((1, 8), (2, 22), (3, 22)) for n in range(1, count + 1)]}
QL_NAMES = [" quantum leap "]


def ql(item, n, **extra):
    return upload(f"{item}/Episode {n}.mp4", f"Quantum Leap: Episode {n}", file=f"Episode {n}.ia.mp4",
                  item_title=item, year=None, duration=2700.0, **extra)


def ql_placed(entries):
    return [(s, n, how) for _, s, n, how in place.placements(QUANTUM_LEAP, entries, QL_NAMES)]


def test_episode_n_of_an_item_titled_as_a_series_is_that_series_nth():
    got = ql_placed([ql("Quantum Leap Season 2", 9), ql("Quantum Leap Season 3", 17), ql("Quantum Leap Season 1", 2)])
    assert got == [(2, 9, "order"), (3, 17, "order"), (1, 2, "order")]


def test_an_item_numbering_its_files_through_the_run_still_lands_in_its_series():
    # series 2's first is the run's ninth: an item titled "Season 2" holding "Episode 9" … "Episode 30"
    assert ql_placed([ql("Quantum Leap Season 2", 30)]) == [(2, 22, "order")]


def test_a_number_that_fits_neither_way_is_left_unplaced_not_put_in_another_series():
    got = ql_placed([ql("Quantum Leap Season 3", 25), ql("Quantum Leap Season 2", 40)])
    assert got == [(None, None, "none"), (None, None, "none")]


@pytest.mark.parametrize("item, series", [
    ("Quantum Leap Season 5", 5), ("Brum - Series 1 - 540i - Incomplete", 1), ("The Magic Roundabout (Season 2)", 2),
    ("Mary, Mungo and Midge: The Complete Series (1969)", None), ("Worzel Gummidge (1979-81 Children's TV series)", None),
    ("Yu Gi Oh! 1998 Season 0 Series Upscaled", None), ("Red Dwarf Seasons 1-3", None), ("Red Dwarf Series 1 & 2", None),
    (None, None)])
def test_the_series_an_item_is_titled_as(item, series):
    assert place.item_series({"item_title": item}) == series


def test_without_an_item_title_episode_n_is_still_counted_through_the_run():
    assert ql_placed([upload("a", "Quantum Leap: Episode 9", year=None, duration=2700.0)]) == [(2, 1, "order")]
