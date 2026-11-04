"""The requestor on a temp new-schema database, with every outside service stubbed (no network): one title at a time,
resolved, found, screened, classified, placed, link-checked, flagged for loudness, tagged, scored and saved as one
unit."""
import json
from pathlib import Path

import pytest

from rewind.library.steps import resolve as resolver
from rewind.services import request
from rewind.store import archive, availability, copies, lock, titles

DATA = Path(__file__).parent / "data"
SEARCHES = json.loads((DATA / "tvmaze_searches.json").read_text(encoding="utf-8"))
SHOWS = json.loads((DATA / "tvmaze_shows.json").read_text(encoding="utf-8"))
DETAILS = {"genres": ["Comedy", "Sci-Fi & Fantasy"], "keywords": ["sitcom"], "ratings": {"GB": "12"},
           "vote_count": 400, "overview": "A sitcom in space.", "origin_country": ["GB"], "networks": ["BBC Two"]}


def write_list(tmp_path, text):
    path = tmp_path / "requests.txt"
    path.write_text(text, encoding="utf-8")
    return path


def entry(identifier, title="Red Dwarf S01E01", file=None, **fields):
    """An upload's classified entry, as classify_found gives it."""
    return {"id": identifier, "key": identifier, "kind": "episode", "status": "ok", "title": title,
            "file": file or f"{identifier}.mp4", "duration": 1500.0, "description": "A recording.", "year": 1988,
            "date": None, "timing": "exact", "chapters": [{"at": 0, "title": "Red Dwarf"}], **fields}


class World:
    """What the outside services say in a test: which uploads a search finds, and how a link check goes."""

    def __init__(self, monkeypatch):
        self.found = {}       # name -> {identifier: [entries]}
        self.playable = {}    # (identifier, file) -> link check result ("ok", "gone", "failed"); default ok
        self.searched = []
        monkeypatch.setattr(request, "find", self.find)
        monkeypatch.setattr(request, "classify_found", lambda identifier, prog, override=None:
                            self.found[prog["name"]][identifier])
        monkeypatch.setattr(request.link_check, "check", self.check)

    def uploads(self, name, *entries):
        by_id = {}
        for e in entries:
            by_id.setdefault(e["id"], []).append(e)
            archive.save_raw_metadata(e["id"], {"metadata": {"title": e["id"], "addeddate": "2020-01-01 00:00:00"},
                                                "files": []})
        self.found[name] = by_id

    def find(self, name):
        self.searched.append(name)
        return sorted(self.found.get(name, {}))

    def check(self, f, checked_at, probe=None):
        result = self.playable.get((f["identifier"], f["file_name"]), "ok")
        ok = result == "ok"
        return {"playable": True if ok else False if result == "gone" else f["playable"], "checked_at": checked_at,
                "fail_count": 0 if ok else (f.get("fail_count") or 0) + 1, "dropped": result == "gone"}


@pytest.fixture
def world(f2, monkeypatch):
    """TVmaze's recorded answers, and no TMDB; nothing else touches the network."""
    monkeypatch.setattr(resolver, "tvmaze_search", lambda name, refresh=False: SEARCHES.get(name, []))
    monkeypatch.setattr(resolver, "tvmaze_show", lambda i, refresh=False: SHOWS.get(str(i)))
    monkeypatch.setattr(resolver, "choose_tmdb", lambda *a, **k: None)
    monkeypatch.setattr(resolver, "choose_tmdb_film", lambda *a, **k: (None, "none"))
    monkeypatch.setattr(resolver, "tmdb_search_movie", lambda title, year=None: [])
    monkeypatch.setattr(request, "hand_corrections", lambda: {})
    monkeypatch.setattr(request, "load_programmes", lambda: [])
    monkeypatch.setattr(request.tag, "gather", lambda title, programmes=None: {
        "details": DETAILS, "tvmaze": {"genres": ["Comedy", "Science-Fiction"], "country": "GB"}, "programme": {}})
    return World(monkeypatch)


def only_title():
    [key] = titles.title_keys()
    return titles.title(key)


# ---------- the list ----------

def test_reads_a_flat_list_with_aliases_comments_and_blanks(tmp_path):
    path = write_list(tmp_path, "# a comment\n\nRed Dwarf\nThe Simpsons | Simpsons\nRed Dwarf\n")
    assert [e["name"] for e in request.read_list(path)] == ["Red Dwarf", "The Simpsons"]


# ---------- a title is finished when it is saved ----------

def test_a_requested_title_is_whole_when_it_is_saved(world, tmp_path):
    world.uploads("Red Dwarf", entry("rd1"))
    counts = request.run(write_list(tmp_path, "Red Dwarf\n"), "human")
    t = only_title()
    assert counts == {"found": 1} and t["key"] == "tvmaze:368" and t["origin"] == "requested"
    assert t["requested_at"] and t["requested_as"] == "red dwarf" and t["links_checked_at"]
    assert t["stamps"] == {"resolve": "1", "tag": "1", "renown": "1"}            # tagged and scored with the rules' stamps
    labels = t["labels"]
    assert {g["name"] for g in labels["genres"]} >= {"Sitcom"} and labels["rating"] == "12"
    assert labels["rating_source"] == "tmdb:GB" and labels["countries"][0]["name"] == "GB"
    assert t["renown"]["tmdb_votes"] == 400 and t["renown"]["score"] == 100      # ranked among the titles it has
    [c] = copies.of_title("tvmaze:368")
    assert (c["season_number"], c["episode_number"], c["how"]) == (1, 1, "numbers")
    assert c["stamps"]["place"] == "1" and c["file"]["playable"] is True and c["file"]["checked_at"]
    assert availability.of_titles(["tvmaze:368"])["tvmaze:368"]["available"] is True


def test_new_copies_are_flagged_for_loudness_and_never_measured(world, tmp_path):
    world.uploads("Red Dwarf", entry("rd1"))
    request.run(write_list(tmp_path, "Red Dwarf\n"), "human")
    assert archive.file("rd1", "rd1.mp4")["loudness_check"] is False


def test_a_copy_carries_its_placing_and_link_checks(world, tmp_path):
    world.uploads("Red Dwarf", entry("rd1"))
    request.run(write_list(tmp_path, "Red Dwarf\n"), "human")
    [c] = copies.of_title("tvmaze:368")
    [score] = copies.scores([c["id"]]).values()
    assert score["agrees"] == 2 and score["total"] == 2 and score["score"] == 1.0


def test_a_resolved_name_with_no_copy_is_still_saved_requested_and_tagged(world, tmp_path):
    counts = request.run(write_list(tmp_path, "Red Dwarf\n"), "human")
    t = only_title()
    assert counts == {"resolved": 1} and t["origin"] == "requested" and t["stamps"]["tag"] == "1"
    assert copies.of_title("tvmaze:368") == []                                    # nothing found, but the title stands


def test_a_held_title_is_skipped(world, tmp_path):
    world.uploads("Red Dwarf", entry("rd1"))
    request.run(write_list(tmp_path, "Red Dwarf\n"), "human")
    world.searched.clear()
    assert request.run(write_list(tmp_path, "Red Dwarf\n"), "human") == {"held": 1}
    assert world.searched == []                                                   # nothing searched for what is held


def test_re_running_after_a_dropped_copy_adds_the_new_one_and_keeps_the_old(world, tmp_path):
    world.uploads("Red Dwarf", entry("rd1"))
    request.run(write_list(tmp_path, "Red Dwarf\n"), "human")
    archive.set_link_state(("rd1", "rd1.mp4"), False, "2026-01-01T00:00:00+00:00", 3)    # it stopped loading
    world.uploads("Red Dwarf", entry("rd1"), entry("rd2", "Red Dwarf S01E01"))
    assert request.run(write_list(tmp_path, "Red Dwarf\n"), "human") == {"found": 1}
    files = sorted(c["file_key"] for c in copies.of_title("tvmaze:368"))
    assert files == [("rd1", "rd1.mp4"), ("rd2", "rd2.mp4")]                       # rd1 is not placed twice


def test_a_file_the_store_already_knows_keeps_its_link_state_unless_it_is_due(world, tmp_path):
    world.uploads("Red Dwarf", entry("rd1"))
    request.run(write_list(tmp_path, "Red Dwarf\n"), "human")
    f = archive.file("rd1", "rd1.mp4")
    world.playable[("rd1", "rd1.mp4")] = "gone"                                   # would drop it, if it were checked
    world.uploads("Red Dwarf", entry("rd1"), entry("rd2", "Red Dwarf S01E02"))
    request.run(write_list(tmp_path, "Red Dwarf\n"), "human")                     # held: nothing is looked at
    assert archive.file("rd1", "rd1.mp4")["checked_at"] == f["checked_at"]


# ---------- stopping, failing, locking ----------

def test_one_names_failure_does_not_lose_the_earlier_titles(world, monkeypatch, tmp_path):
    world.uploads("Red Dwarf", entry("rd1"))
    from rewind.library.steps import tag as tag_module
    real = tag_module.tag_stored

    def tag_or_fail(key, *a, **k):
        if key != "tvmaze:368":
            raise RuntimeError("boom")
        return real(key, *a, **k)

    monkeypatch.setattr(request.tag, "tag_stored", tag_or_fail)
    with pytest.raises(RuntimeError):
        request.run(write_list(tmp_path, "Red Dwarf\nThe Simpsons\n"), "human")
    assert titles.title_keys() == ["tvmaze:368"]                  # the first is whole; the second left nothing behind
    assert titles.title("tvmaze:368")["stamps"]["tag"] == "1"


def test_a_second_writer_is_refused_naming_the_holder(world, tmp_path, capsys):
    lock.acquire("loudness")
    with pytest.raises(SystemExit) as stop:
        request.run(write_list(tmp_path, "Red Dwarf\n"), "human")
    lock.release()
    assert "loudness" in str(stop.value) and titles.title_keys() == []


def test_the_lock_is_given_back_when_the_run_ends(world, tmp_path):
    request.run(write_list(tmp_path, "Red Dwarf\n"), "human")
    assert lock.holder() is None


# ---------- what is taken, and what is left ----------

def test_an_upload_excluded_by_hand_is_not_taken(world, monkeypatch, tmp_path):
    world.uploads("Red Dwarf", entry("rd-up"))
    monkeypatch.setattr(request.corrections, "uploads", lambda: {"rd-up": {"exclude": "fan-made"}})
    request.run(write_list(tmp_path, "Red Dwarf\n"), "human")
    assert copies.of_title("tvmaze:368") == [] and archive.file("rd-up", "rd-up.mp4") is None


def test_an_nsfw_mark_from_the_hand_corrections_is_kept_on_the_file(world, tmp_path):
    world.uploads("Red Dwarf", entry("rd1", nsfw=True))
    request.run(write_list(tmp_path, "Red Dwarf\n"), "human")
    assert archive.file("rd1", "rd1.mp4")["nsfw"] is True
    ep = next(e for e in only_title()["episodes"] if (e["season_number"], e["episode_number"]) == (1, 1))
    assert (ep["rating"], ep["rating_source"]) == ("18", "reports")               # rated 18 by the viewers' mark


def test_a_re_found_upload_keeps_its_marks_and_link_checks(world, tmp_path):
    archive.save_classified({"identifier": "rd1", "title": "Red Dwarf", "description": "d", "date": None, "year": 1988,
                             "region": None, "added_at": None, "status": "ok", "reason": None, "recorded_from": None},
                            [{"identifier": "rd1", "file_name": "rd1.mp4", "kind": "episode", "title": None,
                              "year": 1988, "duration": 1500.0, "chapters": [], "timing": "exact", "nudity": None,
                              "nsfw": True, "playable": True, "checked_at": "2026-11-01", "fail_count": 2}])
    archive.save_raw_metadata("rd1", {"metadata": {"title": "Red Dwarf"}, "files": []})
    world.uploads("Red Dwarf", entry("rd1"))
    request.run(write_list(tmp_path, "Red Dwarf\n"), "human")
    f = archive.file("rd1", "rd1.mp4")
    assert f["nsfw"] is True and f["fail_count"] == 2 and f["playable"] is True    # not due: left as it was


# ---------- recheck ----------

def test_recheck_searches_only_and_stamps_without_changing_origin_or_tags(world, f2, tmp_path):
    f2.show("tvmaze:368", "Red Dwarf", episodes=((1, 1), (1, 2)))
    world.uploads("Red Dwarf", entry("rd1"))
    assert request.run(write_list(tmp_path, "Red Dwarf\n"), "recheck") == {"found": 1}
    t = titles.title("tvmaze:368")
    assert t["origin"] == "discovered" and t["links_checked_at"] and t["stamps"]["tag"] is None   # not re-tagged
    assert [c["file_key"] for c in copies.of_title("tvmaze:368")] == [("rd1", "rd1.mp4")]


def test_recheck_of_an_unknown_name_is_a_no_op(world, tmp_path):
    assert request.run(write_list(tmp_path, "Nothing Known\n"), "recheck") == {"unknown": 1}
    assert titles.title_keys() == []


def test_recheck_of_a_held_title_looks_for_nothing(world, f2, tmp_path):
    f2.show("tvmaze:368", "Red Dwarf")
    f2.place("tvmaze:368", f2.file("up", "a.mp4"), 1, 1)
    assert request.run(write_list(tmp_path, "Red Dwarf\n"), "recheck") == {"held": 1}
    assert world.searched == []


# ---------- resolve cleanly or divert (R2b) ----------

STAR_TREK = [
    {"id": 491, "name": "Star Trek: The Next Generation", "premiered": "1987-09-28", "ended": "1994-05-23",
     "country": "US"},
    {"id": 580, "name": "Star Trek: Deep Space Nine", "premiered": "1993-01-03", "ended": "1999-06-02",
     "country": "US"},
    {"id": 556, "name": "Star Trek: Voyager", "premiered": "1995-01-16", "ended": "2001-05-23", "country": "US"},
]
THE_OFFICE = [
    {"id": 528, "name": "The Office", "premiered": "2001-07-09", "ended": "2003-12-27", "country": "GB"},
    {"id": 526, "name": "The Office", "premiered": "2005-03-24", "ended": "2013-05-16", "country": "US"},
]
RED_DWARF_FILM = [{"id": 61225, "title": "The Red Dwarf", "original_title": "Le Nain rouge",
                   "release_date": "1998-09-09"}]
FARGO_SHOW = [{"id": 10090, "name": "Fargo", "premiered": "2014-04-15", "ended": "2024-01-16", "country": "US"}]
FARGO_FILM = [{"id": 275, "title": "Fargo", "original_title": "Fargo", "release_date": "1996-03-08"}]
NO_COUNTRY_PAIR = [
    {"id": 701, "name": "Survivors", "premiered": "1975-04-16", "ended": "1977-06-08", "country": None},
    {"id": 702, "name": "Survivors", "premiered": "1977-01-01", "ended": "1979-01-01", "country": None},
]


# TVmaze's answer for "Yu-Gi-Oh!" (franchise-matching's worked case): the 1998 series is the only exact name; Duel
# Monsters (the one shown here) and the others are siblings; Zexal and later began after the era.
YU_GI_OH = [
    {"id": 19502, "name": "Yu-Gi-Oh!", "premiered": "1998-04-04", "ended": "1998-10-10", "country": "JP"},
    {"id": 19500, "name": "Yu-Gi-Oh! Zexal", "premiered": "2011-04-11", "ended": "2014-03-23", "country": "JP"},
    {"id": 4100, "name": "Yu-Gi-Oh! GX", "premiered": "2004-10-06", "ended": "2008-03-26", "country": "JP"},
    {"id": 4099, "name": "Yu-Gi-Oh! Duel Monsters", "premiered": "2000-04-18", "ended": "2006-09-29", "country": "JP"},
    {"id": 15302, "name": "Yu-Gi-Oh! Capsule Monsters", "premiered": "2006-09-09", "ended": "2006-11-25",
     "country": "US"},
]
DUEL_MONSTERS = {**YU_GI_OH[3], "type": "Animation", "episodes": [
    {"id": 1, "season": 1, "number": 1, "name": "The Heart of the Cards", "airdate": "2000-04-18"},
    {"id": 2, "season": 1, "number": 2, "name": "The Gauntlet is Thrown", "airdate": "2000-04-25"}]}
YU_GI_OH_FILM = [{"id": 10045, "title": "Yu-Gi-Oh! The Movie", "original_title": "Yu-Gi-Oh! The Movie",
                  "release_date": "2004-08-13"}]


def franchise(monkeypatch, search=YU_GI_OH):
    monkeypatch.setattr(resolver, "tvmaze_search", lambda name, refresh=False: [
        s for s in search if s["name"].lower().startswith(name.lower().split(" (")[0][:8])])
    monkeypatch.setattr(resolver, "tvmaze_show", lambda i, refresh=False: DUEL_MONSTERS if i == 4099 else None)


def nothing_saved(world, monkeypatch):
    """A diverted name must neither search archive.org nor write anything (R2b.4)."""
    monkeypatch.setattr(request, "find", lambda name: pytest.fail("diverted name searched archive"))


def test_a_year_tagged_film_with_one_survivor_resolves_and_is_saved(world, monkeypatch, tmp_path):
    films = json.loads((DATA / "tmdb_film_searches.json").read_text(encoding="utf-8"))
    monkeypatch.setattr(resolver, "tmdb_search_movie", lambda title, year=None: films.get(title, []))
    request.run(write_list(tmp_path, "The Italian Job (1969-1970)\n"), "human")
    t = only_title()
    assert t["kind"] == "film" and t["tmdb_id"] == 10536 and t["origin"] == "requested"   # 1969's, not 2003's
    assert not request.DIVERT_FILE.exists()


def test_a_bare_name_with_several_in_era_candidates_diverts_ambiguous(world, monkeypatch, tmp_path):
    monkeypatch.setattr(resolver, "tvmaze_search", lambda name, refresh=False: STAR_TREK)
    nothing_saved(world, monkeypatch)
    counts = request.run(write_list(tmp_path, "Star Trek\n"), "human")
    assert counts == {"ambiguous": 1} and titles.title_keys() == []
    text = request.DIVERT_FILE.read_text(encoding="utf-8")
    assert "\nStar Trek\n" in text and text.count("# ambiguous:") == 1
    for show in STAR_TREK:
        assert f"{show['name']} ({resolver.began(show)}, tvmaze {show['id']})" in text


def test_a_uk_us_pair_diverts_versions(world, monkeypatch, tmp_path):
    monkeypatch.setattr(resolver, "tvmaze_search", lambda name, refresh=False: THE_OFFICE)
    nothing_saved(world, monkeypatch)
    assert request.run(write_list(tmp_path, "The Office\n"), "human") == {"versions": 1}
    text = request.DIVERT_FILE.read_text(encoding="utf-8")
    assert "# versions:" in text and "(2001, tvmaze 528)" in text and "(2005, tvmaze 526)" in text


def test_an_unmatchable_name_diverts_unresolved(world, monkeypatch, tmp_path):
    nothing_saved(world, monkeypatch)
    assert request.run(write_list(tmp_path, "Nothing Like It Exists\n"), "human") == {"unresolved": 1}
    assert "# unresolved: nothing found" in request.DIVERT_FILE.read_text(encoding="utf-8")
    assert titles.title_keys() == []


def test_the_divert_header_is_written_once_and_names_accumulate(world):
    request.write_divert("First", "unresolved", [])
    request.write_divert("Second", "unresolved", [])
    text = request.DIVERT_FILE.read_text(encoding="utf-8")
    assert text.count("# Names the requestor could not resolve") == 1 and text.index("First") < text.index("Second")


def test_a_show_and_a_loose_film_of_one_name_resolves_to_the_show_and_logs_a_confirm_line(world, monkeypatch, tmp_path):
    monkeypatch.setattr(resolver, "tmdb_search_movie", lambda title, year=None: RED_DWARF_FILM)
    counts = request.run(write_list(tmp_path, "Red Dwarf\n"), "human")
    t = only_title()
    assert t["kind"] == "show" and t["key"] == "tvmaze:368" and counts == {"resolved": 1}
    assert not request.DIVERT_FILE.exists()
    assert "\nThe Red Dwarf\n" in request.CONFIRM_FILE.read_text(encoding="utf-8")


def test_an_exact_exact_show_and_film_tie_diverts_ambiguous(world, monkeypatch, tmp_path):
    monkeypatch.setattr(resolver, "tvmaze_search", lambda name, refresh=False: FARGO_SHOW)
    monkeypatch.setattr(resolver, "tmdb_search_movie", lambda title, year=None: FARGO_FILM)
    nothing_saved(world, monkeypatch)
    assert request.run(write_list(tmp_path, "Fargo (1996-2014)\n"), "human") == {"ambiguous": 1}
    text = request.DIVERT_FILE.read_text(encoding="utf-8")
    assert "(2014, tvmaze 10090)" in text and "(1996, tmdb 275)" in text and not request.CONFIRM_FILE.exists()


def test_a_none_country_multi_candidate_diverts_ambiguous_not_versions(world, monkeypatch, tmp_path):
    monkeypatch.setattr(resolver, "tvmaze_search", lambda name, refresh=False: NO_COUNTRY_PAIR)
    nothing_saved(world, monkeypatch)
    counts = request.run(write_list(tmp_path, "Survivors\n"), "human")
    assert counts == {"ambiguous": 1}


# ---------- a franchise name diverts unless it's settled (franchise-matching R1) ----------

def test_a_bare_franchise_name_diverts_with_its_siblings_and_the_fixes(world, monkeypatch, tmp_path):
    """Yu-Gi-Oh! no longer resolves quietly to the 1998 series (R1.2): it diverts, listing the in-era siblings and
    the lines that would settle it (R1.5)."""
    franchise(monkeypatch)
    nothing_saved(world, monkeypatch)
    assert request.run(write_list(tmp_path, "Yu-Gi-Oh!\n"), "human") == {"ambiguous": 1}
    assert titles.title_keys() == []
    text = request.DIVERT_FILE.read_text(encoding="utf-8")
    for show in ("Yu-Gi-Oh! (1998, tvmaze 19502)", "Yu-Gi-Oh! Duel Monsters (2000, tvmaze 4099)",
                 "Yu-Gi-Oh! GX (2004, tvmaze 4100)"):
        assert show in text
    assert "Zexal" not in text                                       # began after the era: not a contender
    assert "#   try: Yu-Gi-Oh! Duel Monsters (2000-2006) | Yu-Gi-Oh!\n" in text
    assert "#   try: Yu-Gi-Oh! (1998-1998)\n" in text
    assert text.endswith("\nYu-Gi-Oh!\n")                            # the line itself, re-feedable


def test_a_year_hint_one_sibling_covers_settles_it_on_that_series(world, monkeypatch, tmp_path):
    """"Yu-Gi-Oh! (2000-2006)": only Duel Monsters ran through all of it (GX began in 2004), so it resolves to
    Duel Monsters, under its own name, requested as the line's name (R1.3)."""
    franchise(monkeypatch)
    assert request.run(write_list(tmp_path, "Yu-Gi-Oh! (2000-2006)\n"), "human") == {"resolved": 1}
    t = only_title()
    assert (t["key"], t["name"], t["requested_as"]) == ("tvmaze:4099", "Yu-Gi-Oh! Duel Monsters", "yu gi oh")
    assert [e["episode_number"] for e in t["episodes"]] == [1, 2]


def test_naming_the_sibling_outright_resolves_it(world, monkeypatch, tmp_path):
    franchise(monkeypatch)
    assert request.run(write_list(tmp_path, "Yu-Gi-Oh! Duel Monsters\n"), "human") == {"resolved": 1}
    assert only_title()["key"] == "tvmaze:4099"


def test_a_franchise_film_diverts_an_exact_show(world, monkeypatch, tmp_path):
    """A film whose title starts with the name counts as a sibling too (R1.4)."""
    franchise(monkeypatch, YU_GI_OH[:1])   # the 1998 series alone, and the film
    monkeypatch.setattr(resolver, "tmdb_search_movie", lambda title, year=None: YU_GI_OH_FILM)
    nothing_saved(world, monkeypatch)
    assert request.run(write_list(tmp_path, "Yu-Gi-Oh!\n"), "human") == {"ambiguous": 1}
    assert "Yu-Gi-Oh! The Movie (2004, tmdb 10045)" in request.DIVERT_FILE.read_text(encoding="utf-8")


def test_a_show_found_only_by_its_names_start_is_never_resolved_quietly(world, monkeypatch, tmp_path):
    """"Bargain" must not quietly become Bargain Hunt: a sibling that isn't a subtitle of the name diverts."""
    monkeypatch.setattr(resolver, "tvmaze_search", lambda name, refresh=False: [
        {"id": 900, "name": "Bargain Hunt", "premiered": "2000-03-13", "ended": None, "country": "GB"}])
    nothing_saved(world, monkeypatch)
    assert request.run(write_list(tmp_path, "Bargain\n"), "human") == {"ambiguous": 1}


def test_a_wrong_hand_correction_stops_the_run_before_anything_is_saved(world, monkeypatch, tmp_path):
    monkeypatch.setattr(request, "hand_corrections", lambda: {"red dwarf": {"rating": "99"}})
    with pytest.raises(SystemExit):
        request.run(write_list(tmp_path, "Red Dwarf\n"), "human")
    assert titles.title_keys() == []
