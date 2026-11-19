"""The requestor on a temp new-schema database, with every outside service stubbed (no network): one title at a time,
resolved, found, screened, classified, placed, link-checked, flagged for loudness, tagged, scored and saved as one
unit."""
import json
from datetime import date
from pathlib import Path

import pytest

from rewind.library.request_list import BadLine, parse_line, tag_of
from rewind.library.steps import place
from rewind.library.steps import resolve as resolver
from rewind.services import data_reports, request
from rewind.store import archive, availability, connect, copies, lock, title_values, titles, upload_excludes

DATA = Path(__file__).parent.parent / "data"
REAL_CHOOSE_TMDB_FILM = resolver.choose_tmdb_film   # (the world stands in for it; the Dark Star tests need the real one)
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
        self.film_searched = []   # the names searched for as films (find_film)
        monkeypatch.setattr(request, "find", self.find)
        monkeypatch.setattr(request, "find_film", self.find_film)
        self.classified = []  # (identifier, the name it was classified under)
        self.kinds = []       # (identifier, the requested title's kind it was classified as)
        self.reference = None     # what film_reference says of a film (TMDB's details: never asked in a test)
        self.referenced = []      # the titles film_reference was asked about
        self.references = []      # (identifier, the reference it was classified against)
        self.rejects = {}         # identifier -> why classify turns it away (it gives no entries)
        monkeypatch.setattr(request, "classify_found", self.classify)
        monkeypatch.setattr(request, "film_reference", self.film_reference)
        monkeypatch.setattr(request.link_check, "check", self.check)

    def uploads(self, name, *entries):
        by_id = {}
        for e in entries:
            by_id.setdefault(e["id"], []).append(e)
            archive.save_raw_metadata(e["id"], {"metadata": {"title": e["id"], "addeddate": "2020-01-01 00:00:00"},
                                                "files": []})
        self.found[name] = by_id

    def find(self, name, also=()):
        """As find: {identifier: upload title} for the name and each of `also`. An upload's title is its first
        entry's `upload` (what the search shows), else its title."""
        hits = {}
        for term in dict.fromkeys([name, *also]):
            self.searched.append(term)
            for identifier, entries in self.found.get(term, {}).items():
                hits.setdefault(identifier, entries[0].get("upload") or entries[0]["title"])
        return dict(sorted(hits.items()))

    def find_film(self, name, also=()):
        """As find_film: the same answers as find, noted as a film search."""
        self.film_searched.append(name)
        return self.find(name, also)

    def film_reference(self, title):
        self.referenced.append(title["key"])
        return self.reference

    def classify(self, identifier, prog, override=None, kind="show", reference=None, rejected=None):
        self.classified.append((identifier, prog["name"]))
        self.kinds.append((identifier, kind))
        self.references.append((identifier, reference))
        if identifier in self.rejects:
            if rejected is not None:
                rejected[identifier] = self.rejects[identifier]
            return []
        return next(by_id[identifier] for by_id in self.found.values() if identifier in by_id)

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
    monkeypatch.setattr(request.tag, "gather", lambda title: {
        "details": DETAILS, "tvmaze": {"genres": ["Comedy", "Science-Fiction"], "country": "GB"}, "programme": {}})
    return World(monkeypatch)


def fill(f2, key):
    """A copy on every listed regular episode of the title that has none, never checked (as the import's are, so
    counted settled): the title is then whole and held."""
    have = {(c["season_number"], c["episode_number"]) for c in copies.of_title(key)}
    for e in titles.title(key)["episodes"]:
        spot = (e["season_number"], e["episode_number"])
        if e["season_number"] and spot not in have:
            f2.place(key, f2.file(f"fill{spot[0]}x{spot[1]}", "a.mp4"), *spot)


def only_title():
    [key] = titles.title_keys()
    return titles.title(key)


# ---------- the list ----------

def test_reads_a_flat_list_with_aliases_comments_and_blanks(tmp_path):
    path = write_list(tmp_path, "# a comment\n\nRed Dwarf\nThe Simpsons | Simpsons\nRed Dwarf\n")
    assert [e["name"] for e in request.read_list(path)] == ["Red Dwarf", "The Simpsons"]


# ---------- a line's kind tag (request-kind-tag R1) ----------

def test_an_untagged_line_reads_as_before_with_no_kind():
    assert parse_line("The Simpsons | Simpsons (1989-1995)") == {
        "name": "The Simpsons", "aliases": ["The Simpsons", "Simpsons"], "years": (1989, 1995), "kind": None,
        "line": "The Simpsons | Simpsons (1989-1995)"}


@pytest.mark.parametrize("line, kind", [
    ("Zulu [FILM]", "film"), ("The Bill [TV]", "show"), ("Zulu [film]", "film"), ("The Bill [Tv]", "show"),
    ("Zulu [ FILM ]", "film"), ("[TV] The Bill", "show"),
])
def test_a_tag_gives_the_kind_and_is_no_part_of_the_name(line, kind):
    entry = parse_line(line)
    assert entry["kind"] == kind
    assert entry["name"] in ("Zulu", "The Bill")
    assert not any("[" in a for a in entry["aliases"])


def test_a_tag_sits_before_or_after_the_years_and_covers_every_name():
    after = parse_line("Yu-Gi-Oh! Duel Monsters | Yu-Gi-Oh! (2000-2006) [TV]")
    before = parse_line("Yu-Gi-Oh! Duel Monsters | Yu-Gi-Oh! [TV] (2000-2006)")
    assert {**after, "line": None} == {**before, "line": None}
    assert after["kind"] == "show" and after["years"] == (2000, 2006)
    assert after["aliases"][:2] == ["Yu-Gi-Oh! Duel Monsters", "Yu-Gi-Oh!"]


def test_other_bracketed_text_is_no_tag():
    entry = parse_line("Red Dwarf [HD]")
    assert entry["kind"] is None and entry["name"] == "Red Dwarf [HD]"


@pytest.mark.parametrize("line", ["Fargo [TV] [FILM]", "Fargo [TV] [tv]"])
def test_two_tags_on_a_line_are_refused(line):
    with pytest.raises(BadLine, match="Fargo"):
        parse_line(line)


def test_a_list_skips_and_names_a_twice_tagged_line(tmp_path, capsys):
    path = write_list(tmp_path, "Fargo [TV] [FILM]\nZulu [FILM]\n")
    assert [(e["name"], e["kind"]) for e in request.read_list(path)] == [("Zulu", "film")]
    assert "Fargo" in capsys.readouterr().err   # (progress lines go to stderr)


def test_a_list_keeps_one_name_once_per_kind(tmp_path):
    path = write_list(tmp_path, "Fargo [TV]\nFargo [FILM]\nFargo\nfargo [tv]\nFargo\n")
    assert [(e["name"], e["kind"]) for e in request.read_list(path)] == [
        ("Fargo", "show"), ("Fargo", "film"), ("Fargo", None)]


@pytest.mark.parametrize("line, years", [
    ("Fluke (1995) [FILM]", (1995, 1995)),       # a film's lone year is its release year (R2.7)
    ("Fluke [FILM] (1995)", (1995, 1995)),
    ("Fluke (1995-) [FILM]", (1995, 2005)),      # an open range stays open
    ("Fluke (1995-1997) [FILM]", (1995, 1997)),
    ("Fluke (1995)", (1995, 2005)),              # untagged and [TV]: a run from that year, as before
    ("Fluke (1995) [TV]", (1995, 2005)),
])
def test_a_lone_year_on_a_film_line_is_its_release_year(line, years):
    assert parse_line(line)["years"] == years


def test_tag_of_gives_the_tag_for_a_kind():
    assert (tag_of("show"), tag_of("film"), tag_of(None)) == ("[TV]", "[FILM]", "")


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
    assert c["stamps"]["place"] == place.PLACE_VERSION == "3" and c["file"]["playable"] is True and c["file"]["checked_at"]
    assert availability.of_titles(["tvmaze:368"])["tvmaze:368"]["available"] is True


def test_new_copies_are_flagged_for_loudness_and_never_measured(world, tmp_path):
    world.uploads("Red Dwarf", entry("rd1"))
    request.run(write_list(tmp_path, "Red Dwarf\n"), "human")
    assert archive.file("rd1", "rd1.mp4")["loudness_check"] is False


def test_a_copy_carries_all_its_checks(world, tmp_path):
    world.uploads("Red Dwarf", entry("rd1"))
    request.run(write_list(tmp_path, "Red Dwarf\n"), "human")
    [c] = copies.of_title("tvmaze:368")
    [score] = copies.scores([c["id"]]).values()
    assert c["stamps"]["confidence"] == copies.CONFIDENCE_VERSION == "2"
    # placing, number, runtime (25 min in a 32-minute slot), date (1988 in the run) and link agree; the upload says
    # little of its own: marker (Red Dwarf has a family), episode title, language and broadcaster are unknown
    assert (score["agrees"], score["disagrees"], score["unknown"], score["total"]) == (5, 0, 4, 9)
    assert copies.is_settled(score)


def test_a_resolved_name_with_no_copy_is_still_saved_requested_and_tagged(world, tmp_path):
    counts = request.run(write_list(tmp_path, "Red Dwarf\n"), "human")
    t = only_title()
    assert counts == {"resolved": 1} and t["origin"] == "requested" and t["stamps"]["tag"] == "1"
    assert copies.of_title("tvmaze:368") == []                                    # nothing found, but the title stands


def test_a_held_title_is_skipped(world, f2, tmp_path):
    world.uploads("Red Dwarf", entry("rd1"))
    request.run(write_list(tmp_path, "Red Dwarf\n"), "human")
    fill(f2, "tvmaze:368")
    world.searched.clear()
    assert request.run(write_list(tmp_path, "Red Dwarf\n"), "human") == {"held": 1}
    assert world.searched == []                                                   # nothing searched for what is held


def test_re_running_after_a_dropped_copy_adds_the_new_one_and_keeps_the_old(world, tmp_path):
    world.uploads("Red Dwarf", entry("rd1"))
    request.run(write_list(tmp_path, "Red Dwarf\n"), "human")
    archive.set_link_state(("rd1", "rd1.mp4"), False, "2026-01-01T00:00:00+00:00", 3)    # it stopped loading
    world.playable[("rd1", "rd1.mp4")] = "gone"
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
    request.run(write_list(tmp_path, "Red Dwarf\n"), "human")                     # (rd1 is not due, so not checked)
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
    lock.acquire("request")
    with pytest.raises(SystemExit) as stop:
        request.run(write_list(tmp_path, "Red Dwarf\n"), "human")
    lock.release("request")
    assert "request" in str(stop.value) and titles.title_keys() == []


def test_the_lock_is_given_back_when_the_run_ends(world, tmp_path):
    request.run(write_list(tmp_path, "Red Dwarf\n"), "human")
    assert lock.holder() is None


# ---------- what is taken, and what is left ----------

def test_an_upload_excluded_by_hand_is_not_taken(world, monkeypatch, tmp_path):
    world.uploads("Red Dwarf", entry("rd-up"))
    with connect.transaction() as conn:
        upload_excludes.put(conn, "rd-up", "fan-made")
    request.run(write_list(tmp_path, "Red Dwarf\n"), "human")
    assert copies.of_title("tvmaze:368") == [] and archive.file("rd-up", "rd-up.mp4") is None


def test_an_nsfw_mark_from_the_hand_corrections_is_kept_on_the_file(world, tmp_path):
    world.uploads("Red Dwarf", entry("rd1", nsfw=True))
    request.run(write_list(tmp_path, "Red Dwarf\n"), "human")
    assert archive.file("rd1", "rd1.mp4")["nsfw"] is True
    ep = next(e for e in only_title()["episodes"] if (e["season_number"], e["episode_number"]) == (1, 1))
    assert (ep["rating"], ep["rating_source"]) == ("18", "reports")               # rated 18 by the viewers' mark


def test_a_re_found_upload_keeps_its_marks_and_link_checks(world, tmp_path):
    checked = date.today().isoformat()       # checked today, so never due (a fixed date fell due 14 days on)
    archive.save_classified({"identifier": "rd1", "title": "Red Dwarf", "description": "d", "date": None, "year": 1988,
                             "region": None, "added_at": None, "status": "ok", "reason": None, "recorded_from": None},
                            [{"identifier": "rd1", "file_name": "rd1.mp4", "kind": "episode", "title": None,
                              "year": 1988, "duration": 1500.0, "chapters": [], "timing": "exact", "nudity": None,
                              "nsfw": True, "playable": True, "checked_at": checked, "fail_count": 2}])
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
    f2.show("tvmaze:368", "Red Dwarf", episodes=((1, 1), (1, 2)))
    fill(f2, "tvmaze:368")
    assert request.run(write_list(tmp_path, "Red Dwarf\n"), "recheck") == {"held": 1}
    assert world.searched == []


def test_a_tagged_recheck_takes_the_title_of_its_kind(world, f2, tmp_path):
    """request-kind-tag R6.1: a show and a film share a name; the tag says which is searched again."""
    f2.show("tvmaze:368", "Red Dwarf", episodes=((1, 1), (1, 2)))
    f2.film("tmdb-film:61225", "Red Dwarf")
    assert request.run(write_list(tmp_path, "Red Dwarf [FILM]\n"), "recheck") == {"checked": 1}
    assert world.film_searched == ["Red Dwarf"]
    assert titles.title("tmdb-film:61225")["links_checked_at"] and not titles.title("tvmaze:368")["links_checked_at"]
    world.film_searched.clear()
    request.run(write_list(tmp_path, "Red Dwarf [TV]\n"), "recheck")
    assert world.film_searched == [] and titles.title("tvmaze:368")["links_checked_at"]


def test_a_tagged_recheck_with_no_title_of_its_kind_is_unknown(world, f2, tmp_path):
    f2.show("tvmaze:368", "Red Dwarf", episodes=((1, 1), (1, 2)))
    assert request.run(write_list(tmp_path, "Red Dwarf [FILM]\n"), "recheck") == {"unknown": 1}
    assert world.searched == []


def test_keys_for_takes_a_tagged_lines_kind_only(f2, tmp_path):
    """request-kind-tag R6.2: what tag, enrich, link-check and loudness read a list with."""
    from rewind.library.request_list import keys_for, read_list
    f2.show("tvmaze:368", "Red Dwarf", episodes=((1, 1),))
    f2.film("tmdb-film:61225", "Red Dwarf")
    f2.film("tmdb-film:2", "Hook")
    path = write_list(tmp_path, "Red Dwarf [FILM]\nHook [TV]\n")
    assert keys_for(read_list(path), titles.names()) == (["tmdb-film:61225"], ["Hook"])
    path = write_list(tmp_path, "Red Dwarf\n")
    assert keys_for(read_list(path), titles.names()) == (["tmdb-film:61225", "tvmaze:368"], [])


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
    monkeypatch.setattr(request, "find", lambda name, also=(): pytest.fail("diverted name searched archive"))
    monkeypatch.setattr(request, "find_film", lambda name, also=(): pytest.fail("diverted name searched archive"))


def test_a_year_tagged_film_with_one_survivor_resolves_and_is_saved(world, monkeypatch, tmp_path):
    films = json.loads((DATA / "tmdb_film_searches.json").read_text(encoding="utf-8"))
    monkeypatch.setattr(resolver, "tmdb_search_movie", lambda title, year=None: films.get(title, []))
    request.run(write_list(tmp_path, "The Italian Job (1969-1970)\n"), "human")
    t = only_title()
    assert t["kind"] == "film" and t["tmdb_id"] == 10536 and t["origin"] == "requested"   # 1969's, not 2003's
    assert not request.DIVERT_FILE.exists()
    # a film is searched for as a film, in every collection, and its uploads classified as a film's
    # (film-collection-coverage R1.1, R2.1)
    assert world.film_searched == ["The Italian Job"]


def test_a_hand_tmdb_id_names_the_film_over_namesakes_or_a_different_tmdb_name(world, monkeypatch, tmp_path):
    """A hand `tmdb` correction is a deliberate answer, as a hand `tvmaze` one is: two 1976 Taxi Drivers don't make
    it ambiguous, and a film TMDB lists under another name still resolves (found with Horror of Dracula)."""
    namesakes = [{"id": 103, "title": "Taxi Driver", "original_title": "Taxi Driver", "release_date": "1976-02-09"},
                 {"id": 612176, "title": "Taxi Driver", "original_title": "Taxi Driver", "release_date": "1976-01-01"}]
    monkeypatch.setattr(resolver, "tmdb_search_movie",
                        lambda title, year=None: namesakes if title == "Taxi Driver" else [])
    title_values.set_pin("taxi driver", "tmdb", 103)
    title_values.set_pin("horror of dracula", "tmdb", 11868)
    request.run(write_list(tmp_path, "Taxi Driver (1976-1976)\nHorror of Dracula (1958-1958)\n"), "human")
    got = {t["tmdb_id"]: t for t in map(titles.title, titles.title_keys())}
    assert set(got) == {103, 11868} and not request.DIVERT_FILE.exists()
    assert got[103]["kind"] == "film" and got[11868]["name"] == "Horror of Dracula"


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


def test_a_run_rewrites_its_report_files_so_they_dont_accumulate_across_runs(world, monkeypatch, tmp_path):
    """Each run's divert/confirm reports are its own: a name that diverted last run but isn't on this list leaves no
    fossil, and a name on both runs isn't duplicated (the Captain Planet / 5x-duplication fix)."""
    monkeypatch.setattr(resolver, "tvmaze_search", lambda name, refresh=False: STAR_TREK)
    nothing_saved(world, monkeypatch)
    request.run(write_list(tmp_path, "Star Trek\n"), "human")                     # diverts Star Trek
    assert "Star Trek" in request.DIVERT_FILE.read_text(encoding="utf-8")
    request.run(write_list(tmp_path, "Deep Space\n"), "human")                    # a different list
    text = request.DIVERT_FILE.read_text(encoding="utf-8")
    assert "Star Trek" not in text                                                # last run's divert is gone, not stacked


def test_the_confirm_line_is_written_only_once_per_run_not_stacked(world, monkeypatch, tmp_path):
    monkeypatch.setattr(resolver, "tmdb_search_movie", lambda title, year=None: RED_DWARF_FILM)
    request.run(write_list(tmp_path, "Red Dwarf\n"), "human")
    request.run(write_list(tmp_path, "Red Dwarf\n"), "human")                     # same name, a second run
    text = request.CONFIRM_FILE.read_text(encoding="utf-8")
    assert text.count("\nThe Red Dwarf\n") == 1                                   # one block, not two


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


# ---------- find and screen by the family (title-matching R2) ----------

def yugioh(identifier, upload, **fields):
    return entry(identifier, upload, chapters=[{"at": 0, "title": "Yu-Gi-Oh! Duel Monsters"}], **{"year": 2001, **fields})


def test_a_title_settled_from_a_shared_name_carries_its_family(world, monkeypatch):
    """R2.1: resolve hands on the shared name and the siblings, with their markers, from the searches it made."""
    franchise(monkeypatch)
    row = resolver.resolve(parse_line("Yu-Gi-Oh! (2000-2006)"))[0]
    fam = row["family"]
    assert fam["shared"] == "Yu-Gi-Oh!" and fam["marker"] == "duel monsters"
    markers = {s["marker"]: s["name"] for s in fam["siblings"]}
    assert markers == {"gx": "Yu-Gi-Oh! GX", "zexal": "Yu-Gi-Oh! Zexal", "capsule monsters": "Yu-Gi-Oh! Capsule Monsters"}


def test_naming_the_sibling_with_the_shared_name_as_an_alias_gives_the_same_family(world, monkeypatch):
    franchise(monkeypatch)
    row = resolver.resolve(parse_line("Yu-Gi-Oh! Duel Monsters | Yu-Gi-Oh!"))[0]
    assert row["family"]["shared"] == "Yu-Gi-Oh!" and row["family"]["marker"] == "duel monsters"


def test_a_later_title_starting_with_the_name_is_family_too(world):
    """Red Dwarf resolves (its 2020 documentary is out of the era, so it's no contender), but it still names the
    documentary's uploads apart."""
    fam = resolver.resolve(parse_line("Red Dwarf"))[0]["family"]
    assert fam["shared"] == "Red Dwarf" and fam["marker"] == ""
    assert [s["marker"] for s in fam["siblings"]] == ["the first three million years"]


def test_a_name_nothing_else_shares_has_no_family(world, monkeypatch):
    monkeypatch.setattr(resolver, "tvmaze_search", lambda name, refresh=False: [
        s for s in SEARCHES["Red Dwarf"] if s["name"] == "Red Dwarf"])
    row = resolver.resolve(parse_line("Red Dwarf"))[0]
    assert row["family"] is None


def test_a_franchise_title_is_found_under_the_shared_name_and_another_series_is_screened_out(world, monkeypatch,
                                                                                                tmp_path):
    """R2.2, R2.4: Duel Monsters is searched by its own name and by "Yu-Gi-Oh!"; a bare "Episode 2" found only under
    the shared name is kept and placed; GX's upload is turned away from its title alone, never fetched."""
    franchise(monkeypatch)
    world.uploads("Yu-Gi-Oh! Duel Monsters", yugioh("dm1", "Yu-Gi-Oh! Duel Monsters S01E01"))
    world.uploads("Yu-Gi-Oh!", yugioh("bare2", "Yu-Gi-Oh! S01E02"), yugioh("gx1", "Yu-Gi-Oh! GX S01E01"))
    assert request.run(write_list(tmp_path, "Yu-Gi-Oh! (2000-2006)\n"), "human") == {"found": 1}
    assert {"Yu-Gi-Oh! Duel Monsters", "Yu-Gi-Oh!"} <= set(world.searched)
    assert sorted(i for i, _ in world.classified) == ["bare2", "dm1"]             # GX's never looked at
    assert {name for _, name in world.classified} == {"Yu-Gi-Oh!"}                 # classified under the shared name
    placed = {(c["file_key"][0], c["episode_number"]) for c in copies.of_title("tvmaze:4099")}
    assert placed == {("dm1", 1), ("bare2", 2)}
    log = request.SCREENED_FILE.read_text(encoding="utf-8")
    assert "gx1\tYu-Gi-Oh! GX S01E01\tanother series: Yu-Gi-Oh! GX" in log


def test_screen_judges_an_upload_by_the_markers_in_its_title():
    fam = {"shared": "Yu-Gi-Oh!", "marker": "duel monsters",
           "siblings": [{"name": "Yu-Gi-Oh! GX", "marker": "gx"}, {"name": "Yu-Gi-Oh! The Movie", "marker": "the movie"}]}
    from rewind.library.steps import screen
    hits = {"a": "Yu-Gi-Oh! GX - Episode 3", "b": "Yu-Gi-Oh! Duel Monsters Ep 3", "c": "Yu-Gi-Oh! Episode 12",
            "d": "Yu-Gi-Oh! The Movie (2004)", "e": "yugioh duel monsters vs gx crossover", "f": "Yu-Gi-Oh! GX 4"}
    kept, away = screen.screen(hits, {"c": {"exclude": "a fan edit"}}, fam)
    assert kept == ["b", "e"]                                    # its own, and both named
    assert away == {"a": "another series: Yu-Gi-Oh! GX", "c": "excluded by hand: a fan edit",
                    "d": "another series: Yu-Gi-Oh! The Movie", "f": "another series: Yu-Gi-Oh! GX"}


def test_a_marker_only_inside_a_longer_one_is_the_longer_ones():
    """"Duel Monsters GX" (GX's Japanese name) names GX, not Duel Monsters."""
    from rewind.library.steps import screen
    fam = {"shared": "Yu-Gi-Oh!", "marker": "duel monsters",
           "siblings": [{"name": "Yu-Gi-Oh! Duel Monsters GX", "marker": "duel monsters gx"}]}
    assert screen.judge("Yu-Gi-Oh! Duel Monsters GX 12", fam)[0] == "another"
    assert screen.judge("Yu-Gi-Oh! Duel Monsters 12", fam)[0] == "it"


def _shows(*names):
    return [{"id": i, "name": n, "premiered": "1990-01-01"} for i, n in enumerate(names, 1)]


def test_a_sibling_named_only_the_shared_name_again_is_no_sibling():
    """"Click Click" under "Click" gives the marker "click", which every Click upload carries."""
    row = {"name": "Click", "tvmaze_name": "Click", "kind": "show", "tvmaze": 1}
    assert resolver.family({"name": "Click"}, row, {"shows": _shows("Click", "Click Click"), "films": []}) is None
    fam = resolver.family({"name": "Click"}, row, {"shows": _shows("Click", "Click Click", "Click Online"), "films": []})
    assert [s["name"] for s in fam["siblings"]] == ["Click Online"]


def test_a_marker_inside_one_of_its_own_episode_titles_is_the_episodes():
    """TMDB's film "Goosebumps: Click" and The Bill's spin-off "The Bill: Target" don't take the title's own episodes
    "Click" and "Moving Target" away; an upload naming the sibling and no such episode still goes."""
    row = {"name": "The Bill", "tvmaze_name": "The Bill", "kind": "show", "tvmaze": 1}
    seen = {"shows": _shows("The Bill", "The Bill Dana Show"),
            "films": [{"id": 9, "title": "The Bill: Target", "original_title": "", "release_date": "2008-01-01"}]}
    fam = resolver.family({"name": "The Bill"}, row, seen, ["Moving Target (1)", "A Friend in Need", None])
    assert fam["episode_titles"] == ["Moving Target (1)"]   # only the ones taking in a marker
    from rewind.library.steps import screen
    assert screen.judge("Copy of 23x82 - Moving Target - Part 1", fam)[0] == "unspecified"
    assert screen.judge("The Bill: Target (2008)", fam) == ("another", fam["siblings"][1])
    assert screen.judge("The Bill Dana Show S01E02 The Hypnotist", fam)[0] == "another"


def test_an_episodes_part_need_not_be_in_the_upload():
    """Voyager's own "Dark Frontier, Part I" keeps TMDB's "Star Trek: Voyager - Dark Frontier" from taking it."""
    from rewind.library.steps import screen
    fam = {"shared": "Star Trek: Voyager", "marker": "", "episode_titles": ["Dark Frontier, Part I"],
           "siblings": [{"name": "Star Trek: Voyager - Dark Frontier", "marker": "dark frontier"}]}
    assert screen.judge("Star.Trek.Voyager.S05E15.Dark.Frontier", fam)[0] == "unspecified"


def test_a_sequels_number_is_no_marker():
    """"Inspector Gadget 2" would take every "part 2" upload; "BEYBLADE X" is a series, not a number."""
    row = {"name": "Inspector Gadget", "tvmaze_name": "Inspector Gadget", "kind": "show", "tvmaze": 1}
    films = [{"id": 9, "title": "Inspector Gadget 2", "original_title": "", "release_date": "2003-01-01"}]
    assert resolver.family({"name": "Inspector Gadget"}, row,
                           {"shows": _shows("Inspector Gadget"), "films": films}) is None
    row = {"name": "Beyblade", "tvmaze_name": "Beyblade", "kind": "show", "tvmaze": 1}
    fam = resolver.family({"name": "Beyblade"}, row, {"shows": _shows("Beyblade", "BEYBLADE X"), "films": []})
    assert [s["marker"] for s in fam["siblings"]] == ["x"]


def test_a_favourites_special_is_not_screened_by_the_family(monkeypatch):
    """TMDB lists "Red Dwarf: Smeg Ups" as a film; for a favourite it's a special, kept (programme_match.is_special)."""
    from rewind.library import programme_match
    from rewind.library.steps import screen
    monkeypatch.setattr(programme_match.lists, "favourites", lambda: {"Red Dwarf"})
    fam = {"shared": "Red Dwarf", "marker": "", "siblings": [{"name": "Red Dwarf: Smeg Ups", "marker": "smeg ups"}]}
    hits = {"a": "Red Dwarf Smeg Ups (1994 UK VHS)"}
    assert screen.screen(hits, {}, fam, {"name": "Red Dwarf"}) == (["a"], {})
    assert screen.screen(hits, {}, fam) == ([], {"a": "another series: Red Dwarf: Smeg Ups"})   # (no programme given)


def test_find_searches_each_name_once_and_merges(monkeypatch):
    from rewind.library.steps import find
    asked = []

    def hits(progs, films=False):
        asked.append(progs[0]["name"])
        return {"Yu": {"a": "Yu-Gi-Oh! 1", "b": "Yu-Gi-Oh! 2"}, "Yu DM": {"b": "Yu-Gi-Oh! 2", "c": "DM 3"}}[progs[0]["name"]]

    monkeypatch.setattr(find, "programme_hits", hits)
    assert find.find("Yu DM", ["Yu", "yu dm"]) == {"a": "Yu-Gi-Oh! 1", "b": "Yu-Gi-Oh! 2", "c": "DM 3"}
    assert asked == ["Yu DM", "Yu"]


def test_a_thin_title_is_searched_again_by_its_other_names_and_says_what_each_added(world, tmp_path):
    """R2.3: one upload of Red Dwarf's many episodes is thin, so the line's other name is searched too; the terms and
    what each added are logged."""
    world.uploads("Red Dwarf", entry("rd1"))
    world.uploads("Dwarf Rouge", entry("rd2", "Dwarf Rouge S01E02"))
    request.run(write_list(tmp_path, "Red Dwarf | Dwarf Rouge\n"), "human")
    assert world.searched[:2] == ["Red Dwarf", "Dwarf Rouge"]
    assert ("rd2", "Dwarf Rouge") in world.classified                              # under the name it was found by
    assert {c["episode_number"] for c in copies.of_title("tvmaze:368")} == {1, 2}
    rows = [r.split("\t") for r in request.SEARCHES_FILE.read_text(encoding="utf-8").splitlines()]
    head = rows[0]
    by_term = {r[head.index("term")]: r for r in rows[1:]}
    assert by_term["Red Dwarf"][head.index("covered")] == "1"
    assert by_term["Dwarf Rouge"][head.index("added")] == "1" and by_term["Dwarf Rouge"][head.index("uploads")] == "1"


# ---------- placing by the evidence (title-matching R3) ----------

def test_uploads_past_the_run_are_stored_as_a_siblings_and_the_pick_is_questioned(world, monkeypatch, tmp_path):
    """R3.3, R3.4: bare "Episode 147" and "148" fit no episode of Duel Monsters' two; they're kept as `sibling`
    (placing unknown), and the confirm file says most look like GX, with the line that would request it."""
    franchise(monkeypatch)
    world.uploads("Yu-Gi-Oh! Duel Monsters", yugioh("dm1", "Yu-Gi-Oh! Duel Monsters S01E01"))
    world.uploads("Yu-Gi-Oh!", yugioh("far1", "Yu-Gi-Oh! Episode 147", year=2005),
                  yugioh("far2", "Yu-Gi-Oh! Episode 148", year=2005))
    assert request.run(write_list(tmp_path, "Yu-Gi-Oh! (2000-2006)\n"), "human") == {"found": 1}
    by_file = {c["file_key"][0]: c for c in copies.of_title("tvmaze:4099")}
    assert (by_file["dm1"]["episode_number"], by_file["dm1"]["how"]) == (1, "numbers")
    assert [(by_file[i]["how"], by_file[i]["episode_number"]) for i in ("far1", "far2")] == [("sibling", None)] * 2
    checks = copies.scores([by_file["far1"]["id"]])[by_file["far1"]["id"]]
    assert checks["disagrees"] >= 1                                      # its number is past the run
    note = request.CONFIRM_FILE.read_text(encoding="utf-8")
    assert "# most unspecified uploads (2 of 2) look like Yu-Gi-Oh! GX, not Yu-Gi-Oh! Duel Monsters (2000)" in note
    assert "\nYu-Gi-Oh! GX (2004-2008) | Yu-Gi-Oh!\n" in note              # re-feedable, with the shared name as alias
    last = request.read_list(request.CONFIRM_FILE)[-1]
    assert (last["name"], last["aliases"][-1]) == ("Yu-Gi-Oh! GX (2004-2008)", "Yu-Gi-Oh!")


def test_a_run_whose_uploads_fit_makes_no_note(world, monkeypatch, tmp_path):
    franchise(monkeypatch)
    world.uploads("Yu-Gi-Oh! Duel Monsters", yugioh("dm1", "Yu-Gi-Oh! Duel Monsters S01E01"))
    world.uploads("Yu-Gi-Oh!", yugioh("bare2", "Yu-Gi-Oh! Episode 2"))
    request.run(write_list(tmp_path, "Yu-Gi-Oh! (2000-2006)\n"), "human")
    assert not request.CONFIRM_FILE.exists()


# ---------- retire a mistaken pick when the line now resolves elsewhere (title-matching R5) ----------

def _save_1998(origin="requested", requested_as="yu gi oh"):
    """The earlier 1998 Yu-Gi-Oh! title (tvmaze:19502) an older request committed, with one copy."""
    titles.save({"key": "tvmaze:19502", "kind": "show", "name": "Yu-Gi-Oh!", "year": 1998, "summary": None,
                 "language": "Japanese", "origin": origin, "requested_at": "2024-01-01T00:00:00+00:00",
                 "requested_as": requested_as, "links_checked_at": None, "tvmaze_id": 19502, "tmdb_id": None,
                 "tvmaze_name": "Yu-Gi-Oh!", "tvmaze_type": "Animation", "network": None, "runtime": 25, "link": None,
                 "matched": "exact", "first_year": 1998, "last_year": 1998,
                 "episodes": [{"season_number": 1, "episode_number": 1, "title": "Ep 1", "aired": "1998-04-04",
                               "tvmaze_id": None, "special": False, "special_listed": False}],
                 "labels": None, "renown": None, "stamps": {"resolve": "1", "tag": None, "renown": None}})
    archive.save_classified(
        {"identifier": "old98", "title": "Yu-Gi-Oh! 1998", "description": "d", "date": None, "year": 1998,
         "region": None, "added_at": "2020-01-01", "status": "ok", "reason": None, "recorded_from": None},
        [{"identifier": "old98", "file_name": "a.mp4", "kind": "episode", "title": None, "year": None,
          "duration": 1500.0, "chapters": [], "timing": None, "nudity": None}])
    copies.add({"id": None, "title_key": "tvmaze:19502", "file_key": ("old98", "a.mp4"), "season_number": 1,
                "episode_number": 1, "start_s": None, "end_s": None, "how": "numbers",
                "placed_at": "2024-01-01T00:00:00+00:00", "stamps": {"place": "1", "confidence": None},
                "replaced_by": None}, [])


def test_the_1998_title_is_retired_when_the_line_resolves_duel_monsters(world, monkeypatch, tmp_path):
    """R7.2, R5: "Yu-Gi-Oh! Duel Monsters | Yu-Gi-Oh!" resolves to Duel Monsters (4099); the 1998 series the bare
    name once committed (19502, requested as "yu gi oh") is retired with its copies, the file stays, and it is
    logged. The replacement is an ordinary fresh request."""
    franchise(monkeypatch)
    monkeypatch.setattr(request.profiles, "included_lines", lambda: [])
    _save_1998()
    world.uploads("Yu-Gi-Oh! Duel Monsters", yugioh("dm1", "Yu-Gi-Oh! Duel Monsters S01E01"))
    assert request.run(write_list(tmp_path, "Yu-Gi-Oh! Duel Monsters | Yu-Gi-Oh!\n"), "human") == {"found": 1}
    assert "tvmaze:19502" not in titles.title_keys() and "tvmaze:4099" in titles.title_keys()
    assert copies.of_title("tvmaze:19502") == [] and archive.file("old98", "a.mp4") is not None
    log = request.RETIRED_FILE.read_text(encoding="utf-8")
    assert "Yu-Gi-Oh! (tvmaze:19502), 1 copies" in log and "resolves to Yu-Gi-Oh! Duel Monsters" in log


def test_the_1998_title_is_kept_when_the_bare_name_still_diverts(world, monkeypatch, tmp_path):
    """R7.2, owner decision 1: a divert retires nothing. Bare "Yu-Gi-Oh!" diverts, so the 1998 title stays."""
    franchise(monkeypatch)
    monkeypatch.setattr(request.profiles, "included_lines", lambda: [])
    _save_1998()
    nothing_saved(world, monkeypatch)
    assert request.run(write_list(tmp_path, "Yu-Gi-Oh!\n"), "human") == {"ambiguous": 1}
    assert "tvmaze:19502" in titles.title_keys() and not request.RETIRED_FILE.exists()


def test_a_legacy_title_with_no_requested_as_is_retired_by_name(world, monkeypatch, tmp_path):
    """R5.2: a requested title the import brought across (requested_as NULL) is found by name and retired."""
    franchise(monkeypatch)
    monkeypatch.setattr(request.profiles, "included_lines", lambda: [])
    _save_1998(requested_as=None)
    world.uploads("Yu-Gi-Oh! Duel Monsters", yugioh("dm1", "Yu-Gi-Oh! Duel Monsters S01E01"))
    request.run(write_list(tmp_path, "Yu-Gi-Oh! Duel Monsters | Yu-Gi-Oh!\n"), "human")
    assert "tvmaze:19502" not in titles.title_keys()


def test_a_discovered_title_of_the_same_name_is_never_retired(world, monkeypatch, tmp_path):
    """R5.4: only the requestor's own titles go; a discovered one of the same name is left alone."""
    franchise(monkeypatch)
    monkeypatch.setattr(request.profiles, "included_lines", lambda: [])
    _save_1998(origin="discovered", requested_as=None)
    world.uploads("Yu-Gi-Oh! Duel Monsters", yugioh("dm1", "Yu-Gi-Oh! Duel Monsters S01E01"))
    request.run(write_list(tmp_path, "Yu-Gi-Oh! Duel Monsters | Yu-Gi-Oh!\n"), "human")
    assert "tvmaze:19502" in titles.title_keys() and not request.RETIRED_FILE.exists()


def test_a_title_a_profile_include_names_is_untouched(world, monkeypatch, tmp_path):
    """R5.4: a title a profile's `include` list names is kept, even when the line resolves elsewhere."""
    franchise(monkeypatch)
    monkeypatch.setattr(request.profiles, "included_lines", lambda: ["Yu-Gi-Oh!"])
    _save_1998()
    world.uploads("Yu-Gi-Oh! Duel Monsters", yugioh("dm1", "Yu-Gi-Oh! Duel Monsters S01E01"))
    request.run(write_list(tmp_path, "Yu-Gi-Oh! Duel Monsters | Yu-Gi-Oh!\n"), "human")
    assert "tvmaze:19502" in titles.title_keys()


def test_re_running_the_same_line_retires_nothing_the_second_time(world, monkeypatch, tmp_path):
    """Once retired, the 1998 title is gone, so a second run of the same line finds nothing to retire."""
    franchise(monkeypatch)
    monkeypatch.setattr(request.profiles, "included_lines", lambda: [])
    _save_1998()
    world.uploads("Yu-Gi-Oh! Duel Monsters", yugioh("dm1", "Yu-Gi-Oh! Duel Monsters S01E01"))
    line = "Yu-Gi-Oh! Duel Monsters | Yu-Gi-Oh!\n"
    request.run(write_list(tmp_path, line), "human")
    request.RETIRED_FILE.unlink()
    request.run(write_list(tmp_path, line), "human")
    assert not request.RETIRED_FILE.exists()


def test_mistaken_in_isolation_spares_the_chosen_and_another_lines_title(world, monkeypatch):
    """The retire step itself: it finds the earlier title by requested_as, never the chosen one, and leaves a legacy
    name another request line owns to that line (R5.2, R5.4)."""
    from rewind.library.steps import retire
    franchise(monkeypatch)
    _save_1998()
    by_request = titles.by_request({"yu gi oh"})
    out = retire.mistaken({"yu gi oh"}, "tvmaze:4099", by_request, [], [])
    assert [r["key"] for r in out] == ["tvmaze:19502"] and out[0]["copies"] == 1
    assert retire.mistaken({"yu gi oh"}, "tvmaze:19502", by_request, [], []) == []   # the chosen is never retired
    legacy = [("tvmaze:19502", "Yu-Gi-Oh!")]
    assert retire.mistaken({"yu gi oh"}, "tvmaze:4099", [], legacy, [], other_line_keys={"yu gi oh"}) == []


def test_a_recheck_replaces_a_weak_copy_with_a_stronger_one_and_keeps_a_settled_one(world, f2, tmp_path):
    """R3.5, R2.5: the title isn't whole (episode 1 has only a weak copy) so it's searched; the better upload takes
    episode 1; episode 2's settled copy is left alone and gathers no backup."""
    f2.show("tvmaze:368", "Red Dwarf", episodes=((1, 1), (1, 2)))
    f2.place("tvmaze:368", f2.file("weak1", "a.mp4"), 1, 1, checks=[{"check": "placing", "result": "agrees"}])
    settled = [{"check": c, "result": "agrees"} for c in ("placing", "number", "runtime", "link")]
    f2.place("tvmaze:368", f2.file("keep2", "a.mp4"), 1, 2, checks=settled)
    world.uploads("Red Dwarf", entry("rd1", "Red Dwarf S01E01"), entry("rd2", "Red Dwarf S01E02"))
    assert request.run(write_list(tmp_path, "Red Dwarf\n"), "recheck") == {"found": 1}
    assert {(c["episode_number"], c["file_key"][0]) for c in copies.of_title("tvmaze:368")} == {(1, "rd1"), (2, "keep2")}
    replaced = connect.connection().execute(
        "SELECT COUNT(*) FROM copies WHERE replaced_by IS NOT NULL").fetchone()[0]
    assert replaced == 1                                                 # the old row stays, as history


def test_a_weak_copy_is_kept_when_what_is_found_is_no_better(world, f2, tmp_path):
    f2.show("tvmaze:368", "Red Dwarf", episodes=((1, 1),))
    agree = [{"check": c, "result": "agrees"} for c in ("placing", "number", "date", "broadcaster", "link")]
    f2.place("tvmaze:368", f2.file("old1", "a.mp4"), 1, 1, checks=[*agree, {"check": "runtime", "result": "disagrees"}])
    world.uploads("Red Dwarf", entry("rd1", "Red Dwarf S01E01", duration=300.0))     # its runtime is off too, and fewer
    request.run(write_list(tmp_path, "Red Dwarf\n"), "recheck")                      # checks could be made on it
    assert [c["file_key"][0] for c in copies.of_title("tvmaze:368")] == ["old1"]


def test_the_low_confidence_list_is_what_a_recheck_fills(world, f2, tmp_path):
    """R6.6: the list `data-reports low-confidence` writes, fed to `request --source recheck`, replaces the weak copy."""
    f2.show("tvmaze:368", "Red Dwarf", episodes=((1, 1), (1, 2)))
    f2.place("tvmaze:368", f2.file("weak1", "a.mp4"), 1, 1, checks=[{"check": "placing", "result": "agrees"}])
    settled = [{"check": c, "result": "agrees"} for c in ("placing", "number", "runtime", "link")]
    f2.place("tvmaze:368", f2.file("keep2", "a.mp4"), 1, 2, checks=settled)
    _, listed = data_reports.run("low-confidence")
    world.uploads("Red Dwarf", entry("rd1", "Red Dwarf S01E01"), entry("rd2", "Red Dwarf S01E02"))
    assert request.run(listed, "recheck") == {"found": 1}
    assert {(c["episode_number"], c["file_key"][0]) for c in copies.of_title("tvmaze:368")} == {(1, "rd1"), (2, "keep2")}


# ---------- franchise auto-pick: an exact show over its same-name siblings (franchise-matching R1.6) ----------

def _show(identifier, name, premiered, ended=None, country="GB"):
    """A bare TVmaze search row (what tvmaze_search returns)."""
    return {"id": identifier, "name": name, "premiered": premiered, "ended": ended, "country": country}


def _built(identifier, name, premiered, ended="2000-01-01", country="GB"):
    """A full TVmaze show (what tvmaze_show returns), with one episode so build_show makes a title."""
    return {"id": identifier, "name": name, "premiered": premiered, "ended": ended, "country": country,
            "type": "Scripted", "episodes": [{"id": identifier * 10 + 1, "season": 1, "number": 1,
                                              "name": "Episode 1", "airdate": premiered}]}


def autopick_world(monkeypatch, search, built):
    """TVmaze returns `search` (the candidate rows) and, for build_show, `built` keyed by id. No TMDB films."""
    monkeypatch.setattr(resolver, "tvmaze_search", lambda name, refresh=False: search)
    monkeypatch.setattr(resolver, "tvmaze_show", lambda i, refresh=False: built.get(i))


BLACKADDER = [_show(900, "Blackadder", "1983-06-15", "1989-11-02"),
              _show(901, "Blackadder: The Cavalier Years", "1988-02-05", "1988-02-05")]
KNIGHT_RIDER = [_show(910, "Knight Rider", "1982-09-26", "1986-04-04"),
                _show(911, "Knight Rider 2000", "1991-05-19", "1991-05-19")]


def test_a_single_exact_show_with_subtitled_siblings_auto_picks_the_show(world, monkeypatch, tmp_path):
    """R1.6: "Blackadder" over "Blackadder: The Cavalier Years" — the exact show is the one meant."""
    autopick_world(monkeypatch, BLACKADDER, {900: _built(900, "Blackadder", "1983-06-15", "1989-11-02")})
    world.uploads("Blackadder", entry("ba1", "Blackadder S01E01"))
    counts = request.run(write_list(tmp_path, "Blackadder\n"), "human")
    t = only_title()
    assert t["kind"] == "show" and t["key"] == "tvmaze:900" and counts == {"found": 1}
    assert not request.DIVERT_FILE.exists()


def test_a_single_exact_show_with_space_or_number_siblings_auto_picks(world, monkeypatch, tmp_path):
    """R1.6: a bare-stem (non-subtitled) sibling counts too — "Knight Rider" over "Knight Rider 2000"."""
    autopick_world(monkeypatch, KNIGHT_RIDER, {910: _built(910, "Knight Rider", "1982-09-26", "1986-04-04")})
    world.uploads("Knight Rider", entry("kr1", "Knight Rider S01E01"))
    assert request.run(write_list(tmp_path, "Knight Rider\n"), "human") == {"found": 1}
    assert only_title()["key"] == "tvmaze:910" and not request.DIVERT_FILE.exists()


def test_the_auto_pick_logs_the_passed_over_siblings_by_name_and_count(world, monkeypatch, tmp_path):
    """R1.6: the confirm file names the picked show and lists the siblings passed over, with a re-feedable line."""
    autopick_world(monkeypatch, BLACKADDER, {900: _built(900, "Blackadder", "1983-06-15", "1989-11-02")})
    world.uploads("Blackadder", entry("ba1", "Blackadder S01E01"))
    request.run(write_list(tmp_path, "Blackadder\n"), "human")
    note = request.CONFIRM_FILE.read_text(encoding="utf-8")
    assert ("# auto-picked Blackadder (tvmaze 900); passed over 1 same-name sibling: "
            "Blackadder: The Cavalier Years") in note
    assert note.endswith("\nBlackadder\n")                              # the requested name, re-feedable


def test_an_exact_show_and_an_exact_same_name_film_still_diverts(world, monkeypatch, tmp_path):
    """R1.6 carve-out / R2b.5: a cross-kind tie (Doctor Who show + Doctor Who film) must keep diverting, not
    auto-pick the show — the len(exact) == 1 guard holds, because the exact film is a second exact."""
    who_show = [_show(920, "Doctor Who", "2005-03-26", None, "GB"),
                _show(921, "Doctor Who Confidential", "2005-03-26", None, "GB")]
    who_film = [{"id": 620, "title": "Doctor Who", "original_title": "Doctor Who", "release_date": "1996-05-12"}]
    autopick_world(monkeypatch, who_show, {920: _built(920, "Doctor Who", "2005-03-26")})
    monkeypatch.setattr(resolver, "tmdb_search_movie", lambda title, year=None: who_film)
    nothing_saved(world, monkeypatch)
    assert request.run(write_list(tmp_path, "Doctor Who\n"), "human") == {"ambiguous": 1}
    assert not request.CONFIRM_FILE.exists()


def test_a_single_exact_film_with_sibling_films_still_diverts(world, monkeypatch, tmp_path):
    """R1.6 carve-out: a single exact *film* with sibling films (Shrek) must keep diverting, not auto-pick — the
    auto-pick only fires for an exact show."""
    shrek = [{"id": 808, "title": "Shrek", "original_title": "Shrek", "release_date": "2001-04-22"},
             {"id": 809, "title": "Shrek 2", "original_title": "Shrek 2", "release_date": "2004-05-19"}]
    monkeypatch.setattr(resolver, "tvmaze_search", lambda name, refresh=False: [])
    monkeypatch.setattr(resolver, "tmdb_search_movie", lambda title, year=None: shrek)
    nothing_saved(world, monkeypatch)
    assert request.run(write_list(tmp_path, "Shrek\n"), "human") == {"ambiguous": 1}
    assert not request.CONFIRM_FILE.exists()


def test_two_exact_shows_from_different_countries_still_divert_versions(world, monkeypatch, tmp_path):
    """Don't regress R2b.5 versions: two exact shows across known countries (The Office GB/US) still divert, never
    auto-pick — they are two exacts, not one exact + siblings."""
    monkeypatch.setattr(resolver, "tvmaze_search", lambda name, refresh=False: THE_OFFICE)
    nothing_saved(world, monkeypatch)
    assert request.run(write_list(tmp_path, "The Office\n"), "human") == {"versions": 1}
    assert not request.CONFIRM_FILE.exists()


def test_a_non_sibling_near_name_stops_the_auto_pick_firing(world, monkeypatch, tmp_path):
    """R1.6: a candidate that is neither the exact nor a sibling (reached as a loose/clean candidate, e.g. a
    foreign-title film) prevents the branch firing, so the name diverts."""
    minder_show = [_show(930, "Minder", "1979-10-29", "1994-03-10", "GB"),
                   _show(931, "Minder on the Orient Express", "1985-01-01", "1985-01-01", "GB")]
    # "The Minder" folds to the name with "The" dropped, so it's a candidate, but keeping "The" it is neither exact
    # nor a sibling (is_sibling is literal) — a loose/clean candidate that must stop the auto-pick firing.
    minder_film = [{"id": 640, "title": "The Minder", "original_title": "The Minder", "release_date": "1988-01-01"}]
    autopick_world(monkeypatch, minder_show, {930: _built(930, "Minder", "1979-10-29")})
    monkeypatch.setattr(resolver, "tmdb_search_movie", lambda title, year=None: minder_film)
    nothing_saved(world, monkeypatch)
    assert request.run(write_list(tmp_path, "Minder\n"), "human") == {"ambiguous": 1}
    assert not request.CONFIRM_FILE.exists()


# ---------- a [TV] or [FILM] tag settles the kind (request-kind-tag R2-R5) ----------

WHO_SHOWS = [_show(920, "Doctor Who", "2005-03-26", None, "GB"),
             _show(921, "Doctor Who Confidential", "2005-03-26", None, "GB")]
WHO_FILM = [{"id": 620, "title": "Doctor Who", "original_title": "Doctor Who", "release_date": "1996-05-12"}]
ZULU_FILM = [{"id": 14433, "title": "Zulu", "original_title": "Zulu", "release_date": "1964-01-22"}]


def doctor_who(monkeypatch):
    """An exact show and an exact film of one name: a tie that diverts untagged."""
    autopick_world(monkeypatch, WHO_SHOWS, {920: _built(920, "Doctor Who", "2005-03-26")})
    monkeypatch.setattr(resolver, "tmdb_search_movie", lambda title, year=None: WHO_FILM)


def test_a_tv_tag_settles_a_show_and_film_tie_on_the_show(world, monkeypatch, tmp_path):
    doctor_who(monkeypatch)
    assert request.run(write_list(tmp_path, "Doctor Who [TV]\n"), "human") == {"resolved": 1}
    assert only_title()["key"] == "tvmaze:920" and not request.DIVERT_FILE.exists()
    note = request.CONFIRM_FILE.read_text(encoding="utf-8")
    # the passed-over film, with the line that would request it too (R4.1)
    assert "by [TV]; passed over film Doctor Who (1996, tmdb 620)\nDoctor Who (1996) [FILM]\n" in note


def test_a_film_tag_settles_a_show_and_film_tie_on_the_film(world, monkeypatch, tmp_path):
    doctor_who(monkeypatch)
    assert request.run(write_list(tmp_path, "Doctor Who [FILM]\n"), "human") == {"resolved": 1}
    t = only_title()
    assert t["key"] == "tmdb-film:620" and t["kind"] == "film" and not request.DIVERT_FILE.exists()
    assert world.film_searched == ["Doctor Who"]
    assert "passed over show Doctor Who (2005, tvmaze 920)\nDoctor Who (2005) [TV]\n" in \
        request.CONFIRM_FILE.read_text(encoding="utf-8")


def test_the_untagged_tie_still_diverts(world, monkeypatch, tmp_path):
    doctor_who(monkeypatch)
    nothing_saved(world, monkeypatch)
    assert request.run(write_list(tmp_path, "Doctor Who\n"), "human") == {"ambiguous": 1}
    assert request.DIVERT_FILE.read_text(encoding="utf-8").endswith("\nDoctor Who\n")


def test_both_kinds_of_one_name_in_one_run_keep_both_titles(world, monkeypatch, tmp_path):
    doctor_who(monkeypatch)
    monkeypatch.setattr(request.profiles, "included_lines", lambda: [])   # (so only the kind rule keeps them)
    counts = request.run(write_list(tmp_path, "Doctor Who [TV]\nDoctor Who [FILM]\n"), "human")
    assert counts == {"resolved": 2}
    assert sorted(titles.title_keys()) == ["tmdb-film:620", "tvmaze:920"]   # neither retired the other (R5.1)
    assert not request.RETIRED_FILE.exists()


def test_a_tagged_kind_with_nothing_diverts_unresolved_naming_the_other_kind(world, monkeypatch, tmp_path):
    monkeypatch.setattr(resolver, "tmdb_search_movie", lambda title, year=None: ZULU_FILM)
    nothing_saved(world, monkeypatch)
    assert request.run(write_list(tmp_path, "Zulu [TV]\n"), "human") == {"unresolved": 1}
    text = request.DIVERT_FILE.read_text(encoding="utf-8")
    assert "# unresolved as TV: nothing found (found as a film: Zulu (1964, tmdb 14433))\nZulu [TV]\n" in text


def test_a_tagged_show_with_uk_and_us_versions_still_diverts_versions(world, monkeypatch, tmp_path):
    monkeypatch.setattr(resolver, "tvmaze_search", lambda name, refresh=False: THE_OFFICE)
    nothing_saved(world, monkeypatch)
    assert request.run(write_list(tmp_path, "The Office [TV]\n"), "human") == {"versions": 1}
    text = request.DIVERT_FILE.read_text(encoding="utf-8")
    assert "# versions as TV:" in text and text.endswith("\nThe Office [TV]\n")


def test_a_tagged_film_with_sibling_films_still_diverts(world, monkeypatch, tmp_path):
    shrek = [{"id": 808, "title": "Shrek", "original_title": "Shrek", "release_date": "2001-04-22"},
             {"id": 809, "title": "Shrek 2", "original_title": "Shrek 2", "release_date": "2004-05-19"}]
    monkeypatch.setattr(resolver, "tvmaze_search", lambda name, refresh=False: [])
    monkeypatch.setattr(resolver, "tmdb_search_movie", lambda title, year=None: shrek)
    nothing_saved(world, monkeypatch)
    assert request.run(write_list(tmp_path, "Shrek [FILM]\n"), "human") == {"ambiguous": 1}
    assert request.DIVERT_FILE.read_text(encoding="utf-8").endswith("\nShrek [FILM]\n")


def test_a_hand_id_of_the_other_kind_is_ignored_for_a_tagged_line(world, monkeypatch, tmp_path, capsys):
    doctor_who(monkeypatch)
    title_values.set_pin("doctor who", "tvmaze", 920)
    request.run(write_list(tmp_path, "Doctor Who [FILM]\n"), "human")
    assert only_title()["key"] == "tmdb-film:620"
    assert "Doctor Who [FILM]: hand tvmaze id ignored" in capsys.readouterr().err


def test_a_tagged_line_leaves_an_earlier_title_of_the_other_kind_and_notes_it(world, monkeypatch, tmp_path):
    """R5.1, R5.2: an untagged line made the show; the line tagged [FILM] makes the film and keeps the show."""
    monkeypatch.setattr(request.profiles, "included_lines", lambda: [])   # (a profile names Red Dwarf: kept anyway)
    monkeypatch.setattr(resolver, "tmdb_search_movie", lambda title, year=None: RED_DWARF_FILM)
    request.run(write_list(tmp_path, "Red Dwarf\n"), "human")
    assert titles.title_keys() == ["tvmaze:368"]
    request.run(write_list(tmp_path, "Red Dwarf [FILM]\n"), "human")
    assert sorted(titles.title_keys()) == ["tmdb-film:61225", "tvmaze:368"]
    assert not request.RETIRED_FILE.exists()
    assert ("# Red Dwarf [FILM] left an earlier show of this name in place: Red Dwarf (tvmaze:368), 0 copies"
            in request.CONFIRM_FILE.read_text(encoding="utf-8"))


SECRET_GARDEN = [
    {"id": 11236, "title": "The Secret Garden", "original_title": "The Secret Garden", "release_date": "1993-08-13"},
    {"id": 215685, "title": "The Secret Garden", "original_title": "The Secret Garden", "release_date": "1994-11-01"}]
DENNIS = [
    {"id": 12139, "title": "Dennis the Menace", "original_title": "Dennis the Menace", "release_date": "1993-06-25"},
    {"id": 45242, "title": "Dennis the Menace Strikes Again!", "original_title": "Dennis the Menace Strikes Again!",
     "release_date": "1998-07-14"}]


def films_only(monkeypatch, films):
    monkeypatch.setattr(resolver, "tvmaze_search", lambda name, refresh=False: [])
    monkeypatch.setattr(resolver, "tmdb_search_movie", lambda title, year=None: films)


def test_a_film_lines_year_picks_the_film_of_that_year_over_a_namesake_a_year_on(world, monkeypatch, tmp_path):
    films_only(monkeypatch, SECRET_GARDEN)
    assert request.run(write_list(tmp_path, "The Secret Garden (1993) [FILM]\n"), "human") == {"resolved": 1}
    assert only_title()["key"] == "tmdb-film:11236" and not request.DIVERT_FILE.exists()


def test_a_film_lines_year_leaves_out_a_later_sequel(world, monkeypatch, tmp_path):
    films_only(monkeypatch, DENNIS)
    assert request.run(write_list(tmp_path, "Dennis the Menace (1993) [FILM]\n"), "human") == {"resolved": 1}
    assert only_title()["key"] == "tmdb-film:12139"


DARK_STAR = [   # (TMDB's answers, as cached)
    {"id": 1410, "title": "Dark Star", "original_title": "Dark Star", "release_date": "1974-03-30"},
    {"id": 758952, "title": "The Dark Star", "original_title": "The Dark Star", "release_date": "1919-08-03"}]


def test_a_film_resolved_to_one_candidate_keeps_that_film_not_the_earliest_of_its_name(world, monkeypatch, tmp_path):
    """"Dark Star" exactly names only the 1974 film; the second, name-only pick took the earliest film of the name
    (1919's "The Dark Star"), stored with 1974 as its year. The candidate stands, its id and year together."""
    films_only(monkeypatch, DARK_STAR)
    monkeypatch.setattr(resolver, "choose_tmdb_film", REAL_CHOOSE_TMDB_FILM)
    assert request.run(write_list(tmp_path, "Dark Star\n"), "human") == {"resolved": 1}
    t = only_title()
    assert t["key"] == "tmdb-film:1410" and t["year"] == 1974


def test_a_hand_pin_still_names_the_film_over_the_candidate(world, monkeypatch, tmp_path):
    films_only(monkeypatch, DARK_STAR)
    monkeypatch.setattr(resolver, "choose_tmdb_film", REAL_CHOOSE_TMDB_FILM)
    title_values.set_pin("dark star", "tmdb", 758952)
    request.run(write_list(tmp_path, "Dark Star\n"), "human")
    assert only_title()["key"] == "tmdb-film:758952"


def test_an_untagged_lone_year_still_reads_as_a_run_and_diverts(world, monkeypatch, tmp_path):
    films_only(monkeypatch, DENNIS)
    nothing_saved(world, monkeypatch)
    assert request.run(write_list(tmp_path, "Dennis the Menace (1993)\n"), "human") == {"ambiguous": 1}


def test_a_diverted_line_goes_back_as_written(world, monkeypatch, tmp_path):
    """Its years, other names and tag kept, so it can be edited and fed back as it was."""
    films_only(monkeypatch, [{**SECRET_GARDEN[0], "id": 1}, {**SECRET_GARDEN[0], "id": 2}])   # two 1993 films
    nothing_saved(world, monkeypatch)
    request.run(write_list(tmp_path, "The Secret Garden | Secret Garden (1993) [FILM]\n"), "human")
    assert request.DIVERT_FILE.read_text(encoding="utf-8").endswith(
        "\nThe Secret Garden | Secret Garden (1993) [FILM]\n")


def test_an_untagged_line_still_retires_the_other_kind(world, monkeypatch, tmp_path):
    """Untagged lines retire as before: the film a [FILM] line made goes when the bare line now picks the show."""
    monkeypatch.setattr(request.profiles, "included_lines", lambda: [])
    monkeypatch.setattr(resolver, "tmdb_search_movie", lambda title, year=None: RED_DWARF_FILM)
    request.run(write_list(tmp_path, "Red Dwarf [FILM]\n"), "human")
    request.run(write_list(tmp_path, "Red Dwarf\n"), "human")
    assert titles.title_keys() == ["tvmaze:368"] and request.RETIRED_FILE.exists()


# ---------- film-collection-coverage R4: a film's reference, read once before its uploads are judged ----------

def film_world(world, monkeypatch):
    films = json.loads((DATA / "tmdb_film_searches.json").read_text(encoding="utf-8"))
    monkeypatch.setattr(resolver, "tmdb_search_movie", lambda title, year=None: films.get(title, []))
    world.reference = {"overview": "A heist.", "keywords": ["heist"], "genres": ["Crime"], "year": 1969}


def film_entry(identifier):
    return entry(identifier, "The Italian Job", kind="film", duration=5940.0, year=1969, chapters=[])


def test_a_films_reference_is_read_once_and_every_upload_is_judged_against_it(world, monkeypatch, tmp_path):
    film_world(world, monkeypatch)
    world.uploads("The Italian Job", film_entry("ij1"), film_entry("ij2"))
    request.run(write_list(tmp_path, "The Italian Job (1969-1970)\n"), "human")
    assert world.referenced == ["tmdb-film:10536"]
    assert world.references == [("ij1", world.reference), ("ij2", world.reference)]
    assert world.kinds == [("ij1", "film"), ("ij2", "film")]


def test_a_film_with_no_uploads_asks_tmdb_nothing_for_them(world, monkeypatch, tmp_path):
    film_world(world, monkeypatch)
    request.run(write_list(tmp_path, "The Italian Job (1969-1970)\n"), "human")
    assert world.referenced == []


def test_a_show_has_no_reference(world, tmp_path):
    world.uploads("Red Dwarf", entry("rd1"))
    request.run(write_list(tmp_path, "Red Dwarf\n"), "human")
    assert world.referenced == [] and world.references == [("rd1", None)]


def test_a_films_turned_away_uploads_are_logged_with_why(world, monkeypatch, tmp_path):
    """film-collection-coverage R3.5: the corroboration's rejects go in the screened log, the reason naming the
    verdict and the tier; the copy that agreed is kept."""
    film_world(world, monkeypatch)
    world.uploads("The Italian Job", film_entry("ij1"), film_entry("wrong"))
    world.rejects["wrong"] = "corroboration: disagrees (trusted): year 2003, the film is 1969"
    request.run(write_list(tmp_path, "The Italian Job (1969-1970)\n"), "human")
    rows = request.SCREENED_FILE.read_text(encoding="utf-8").splitlines()
    assert rows[0].split("\t") == list(request.SCREENED_COLUMNS)
    assert [r.split("\t")[3:] for r in rows[1:]] == [
        ["wrong", "The Italian Job", "corroboration: disagrees (trusted): year 2003, the film is 1969"]]
    assert {c["file_key"][0] for c in copies.of_title("tmdb-film:10536")} == {"ij1"}


def test_a_feature_film_attached_to_a_show_is_no_copy_and_is_logged(world, tmp_path):
    """film-collection-coverage R6.3: a two-hour upload that fits no episode of Red Dwarf is turned away; the
    episode beside it is kept."""
    world.uploads("Red Dwarf", entry("rd1"), entry("film", "Red Dwarf", duration=7323.58, chapters=[]))
    request.run(write_list(tmp_path, "Red Dwarf" + chr(10)), "human")
    assert {c["file_key"][0] for c in copies.of_title("tvmaze:368")} == {"rd1"}
    rows = [r.split("\t") for r in request.SCREENED_FILE.read_text(encoding="utf-8").splitlines()[1:]]
    assert [r[3:] for r in rows] == [["film", "Red Dwarf", "kind clash: feature-length upload, fits no episode"]]
