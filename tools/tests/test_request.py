import json
from pathlib import Path

import pytest

from rewind import db, match, request

DATA = Path(__file__).parent / "data"
SEARCHES = json.loads((DATA / "tvmaze_searches.json").read_text(encoding="utf-8"))
SHOWS = json.loads((DATA / "tvmaze_shows.json").read_text(encoding="utf-8"))


def write_list(tmp_path, text):
    path = tmp_path / "requests.txt"
    path.write_text(text, encoding="utf-8")
    return path


@pytest.fixture
def resolves(monkeypatch):
    """TVmaze's recorded answers, and no TMDB, so names resolve from fixtures with no network. By default a name
    resolves to a show only if TVmaze has it; nothing resolves as a film."""
    monkeypatch.setattr(match, "tvmaze_search", lambda name, refresh=False: SEARCHES.get(name, []))
    monkeypatch.setattr(match, "tvmaze_show", lambda i, refresh=False: SHOWS.get(str(i)))
    monkeypatch.setattr(match, "choose_tmdb", lambda *a, **k: None)
    monkeypatch.setattr(match, "hand_corrections", lambda: {})
    monkeypatch.setattr(request, "hand_corrections", lambda: {})
    monkeypatch.setattr(request, "choose_tmdb_film", lambda *a, **k: (None, "none"))
    # resolve's divert decision searches both services from fixtures too (request's own copies of the search
    # functions): TVmaze's recorded answers for the show candidates, and no film by default.
    monkeypatch.setattr(request, "tvmaze_search", lambda name, refresh=False: SEARCHES.get(name, []))
    monkeypatch.setattr(request, "tmdb_search_movie", lambda title, year=None: [])


def copy_item(identifier, programme, playable=True):
    """A classified episode copy, as classify would return it (file picked, playable)."""
    return {"id": identifier, "key": identifier, "kind": "episode", "status": "ok", "programme": programme,
            "title": f"{programme} S01E01", "file": f"{identifier}.mp4", "duration": 1500,
            "chapters": [{"at": 0, "title": programme}], "playable": playable}


def archive_returns(monkeypatch, copies_by_name, checked=True):
    """Make the archive step return recorded copies for a title's name, with no network. `copies_by_name` maps the
    requested name to the items its search finds; check_link leaves `playable` as the fixture set it."""
    def search(title, kind, names):
        found = copies_by_name.get(title["name"], [])
        items = [dict(c) for c in found]
        for t in items:
            t["source"] = "archive.org"
            t["channel"] = request.REQUEST_CHANNEL
        if kind == "show":
            placed = match.match_uploads(items, title.get("episodes") or [], names)
            matches = [{**m, "title_key": title["key"]} for m in placed]
        else:
            matches = [{"item": t["key"], "season": None, "number": None, "how": "film",
                        "title_key": title["key"]} for t in items]
        return items, matches

    monkeypatch.setattr(request, "search_copies", search)


# ---------- the list reader ----------

def test_reads_a_flat_list_with_aliases_comments_and_blanks(tmp_path):
    path = write_list(tmp_path, "# a comment\n\nRed Dwarf\nPoirot | Agatha Christie's Poirot\nRed Dwarf\n")
    entries = request.read_list(path)
    assert [e["name"] for e in entries] == ["Red Dwarf", "Poirot"]   # comment, blank and the repeat dropped
    assert "Agatha Christie's Poirot" in entries[1]["aliases"]


# ---------- human: resolve, tag, mark requested ----------

def test_human_adds_a_new_name_tags_it_and_marks_it_requested(database, resolves, monkeypatch, tmp_path):
    archive_returns(monkeypatch, {"Red Dwarf": [copy_item("rd1", "Red Dwarf")]})
    tagged = []
    import rewind.tag as tagmod
    monkeypatch.setattr(tagmod, "run", lambda *a, **k: tagged.append(True))

    request.run(write_list(tmp_path, "Red Dwarf\n"), "human")

    [title] = db.load_titles()
    assert title["name"] == "Red Dwarf" and title["key"] == "tvmaze:368"
    assert title["origin"] == "requested"
    assert title["requested_at"] and title["links_checked_at"]        # both timestamps stamped
    assert tagged == [True]                                           # it was tagged (R1.3)
    # the copy it found is saved and matched to the title
    assert db.load_items()[0]["id"] == "rd1"
    assert db.load_matches()["rd1"]["title"] == "tvmaze:368"


def test_a_resolved_name_with_no_copy_is_still_created_and_requested(database, resolves, monkeypatch, tmp_path):
    archive_returns(monkeypatch, {})                                 # the search finds nothing
    import rewind.tag as tagmod
    monkeypatch.setattr(tagmod, "run", lambda *a, **k: None)

    request.run(write_list(tmp_path, "Red Dwarf\n"), "human")

    [title] = db.load_titles()
    assert title["origin"] == "requested"                            # a protected wishlist entry, not discovered (R1.5)
    assert title["requested_at"] and title["links_checked_at"]
    assert db.load_items() == []                                     # nothing found, but the title stands


def test_an_unresolved_name_is_left_alone(database, resolves, monkeypatch, tmp_path):
    archive_returns(monkeypatch, {})
    import rewind.tag as tagmod
    monkeypatch.setattr(tagmod, "run", lambda *a, **k: None)

    counts = request.run(write_list(tmp_path, "Nothing Like It Exists\n"), "human")

    assert db.load_titles() == [] and counts.get("unresolved") == 1


def test_a_held_title_is_skipped(database, resolves, monkeypatch, tmp_path):
    # A title already present with a playable copy
    show, seasons, episodes, _ = match.match_one({"name": "Red Dwarf", "items": [], "years": set(), "british": False})
    db.save_title(show, seasons, episodes, [{"item": "held", "season": 1, "number": 1, "how": "numbers"}])
    db.add_items([copy_item("held", "Red Dwarf", playable=True)])

    searched = []
    monkeypatch.setattr(request, "search_copies", lambda *a, **k: searched.append(True) or ([], []))
    import rewind.tag as tagmod
    monkeypatch.setattr(tagmod, "run", lambda *a, **k: None)

    counts = request.run(write_list(tmp_path, "Red Dwarf\n"), "human")

    assert counts.get("held") == 1 and searched == []               # held: not searched again (R1.2)


def test_re_running_human_updates_requested_at(database, resolves, monkeypatch, tmp_path):
    archive_returns(monkeypatch, {})                                 # resolves, finds no copy: a wishlist entry
    import rewind.tag as tagmod
    monkeypatch.setattr(tagmod, "run", lambda *a, **k: None)

    stamps = iter(["2026-01-01T00:00:00+00:00", "2026-02-02T00:00:00+00:00"])
    monkeypatch.setattr(request, "now_iso", lambda: next(stamps))

    path = write_list(tmp_path, "Red Dwarf\n")
    request.run(path, "human")
    first = db.load_titles()[0]["requested_at"]
    request.run(path, "human")
    second = db.load_titles()[0]["requested_at"]
    assert first == "2026-01-01T00:00:00+00:00" and second == "2026-02-02T00:00:00+00:00"   # re-requested (R2.4)


# ---------- recheck: archive search only ----------

def test_recheck_searches_only_and_stamps_without_changing_origin(database, monkeypatch, tmp_path):
    # A known, already-resolved, discovered title with no copy yet
    show = {"key": "tvmaze:368", "kind": "show", "name": "Red Dwarf", "year": 1988, "tvmaze": 368, "tmdb": None,
            "genres": ["Sitcom"]}
    db.save_title(show, [{"number": 1, "first_aired": "1988-02-15", "year": 1988}],
                  [{"season": 1, "number": 1, "title": "The End", "aired": "1988-02-15"}])

    # recheck must not re-resolve or re-tag
    monkeypatch.setattr(request, "match_one", lambda *a, **k: pytest.fail("recheck re-resolved"))
    monkeypatch.setattr(request, "choose_tmdb_film", lambda *a, **k: pytest.fail("recheck re-resolved"))
    import rewind.tag as tagmod
    monkeypatch.setattr(tagmod, "run", lambda *a, **k: pytest.fail("recheck re-tagged"))
    archive_returns(monkeypatch, {"Red Dwarf": [copy_item("rd1", "Red Dwarf")]})

    counts = request.run(write_list(tmp_path, "Red Dwarf\n"), "recheck")

    [title] = db.load_titles()
    assert title["origin"] == "discovered"                           # left alone (R1.4)
    assert title["links_checked_at"]                                 # stamped: it was actually checked
    assert title["requested_at"] is None                             # a recheck is not a request
    assert title["genres"] == ["Sitcom"]                             # labels kept, not re-tagged
    assert db.load_matches()["rd1"]["title"] == "tvmaze:368"
    assert counts.get("found") == 1


def test_recheck_keeps_a_requested_titles_origin(database, monkeypatch, tmp_path):
    show = {"key": "tvmaze:368", "kind": "show", "name": "Red Dwarf", "year": 1988, "tvmaze": 368, "tmdb": None,
            "origin": "requested", "requested_at": "2026-01-01T00:00:00+00:00"}
    db.save_title(show, [], [])
    archive_returns(monkeypatch, {})
    import rewind.tag as tagmod
    monkeypatch.setattr(tagmod, "run", lambda *a, **k: pytest.fail("recheck re-tagged"))

    request.run(write_list(tmp_path, "Red Dwarf\n"), "recheck")

    [title] = db.load_titles()
    assert title["origin"] == "requested"                            # one-directional guard, untouched by recheck
    assert title["requested_at"] == "2026-01-01T00:00:00+00:00"      # not re-stamped
    assert title["links_checked_at"]                                 # but checked now


def test_recheck_of_an_unknown_name_is_a_no_op(database, monkeypatch, tmp_path):
    archive_returns(monkeypatch, {})
    counts = request.run(write_list(tmp_path, "Never Heard Of It\n"), "recheck")
    assert db.load_titles() == [] and counts.get("unknown") == 1


def test_search_copies_wires_the_real_primitives(database, resolves, monkeypatch, tmp_path):
    """Exercise the real search_copies -> programme_search -> classify -> match_uploads -> check_link wiring
    (not the test double), with only the lowest network primitives stubbed from fixtures."""
    import rewind.tag as tagmod
    monkeypatch.setattr(tagmod, "run", lambda *a, **k: None)
    monkeypatch.setattr(request, "programme_search", lambda progs: {"rd-up"})
    meta = {"metadata": {"identifier": "rd-up", "title": "Red Dwarf S01E01 1988"},
            "files": [{"name": "episode.mp4", "source": "original", "length": "1500"}]}
    monkeypatch.setattr("rewind.classify.item_metadata", lambda i: meta)
    checked = []
    monkeypatch.setattr(request, "check_link", lambda t: checked.append(t["id"]) or t.update(playable=True))

    request.run(write_list(tmp_path, "Red Dwarf\n"), "human")

    [title] = db.load_titles()
    assert title["origin"] == "requested" and title["links_checked_at"]
    assert checked == ["rd-up"]                                      # the copy was link-checked
    assert db.load_items()[0]["id"] == "rd-up"                       # classified and saved
    m = db.load_matches()["rd-up"]
    assert m["title"] == "tvmaze:368" and (m["season"], m["number"]) == (1, 1)   # matched to the episode


def test_a_hand_matched_show_not_on_tvmaze_is_kept_as_a_show(database, resolves, monkeypatch, tmp_path):
    """A show named by hand with no TVmaze listing ({"tvmaze": null}) must resolve as a show, not fall through to
    the TMDB film branch and be mis-resolved."""
    archive_returns(monkeypatch, {})
    import rewind.tag as tagmod
    monkeypatch.setattr(tagmod, "run", lambda *a, **k: None)
    monkeypatch.setattr(request, "hand_corrections", lambda: {"some hand show": {"tvmaze": None}})
    # Even when TMDB would also resolve it as a film, the hand-matched show must win (it is a show, not a film).
    monkeypatch.setattr(request, "choose_tmdb_film", lambda *a, **k: (9999, "exact"))

    request.run(write_list(tmp_path, "Some Hand Show\n"), "human")

    [title] = db.load_titles()
    assert title["kind"] == "show" and title["tvmaze"] is None       # kept as a show, no TVmaze id
    assert title["key"].startswith("name:")                          # a hand-only show, not a tmdb-film: key
    assert title["origin"] == "requested"


def test_a_clean_in_period_copy_is_matched_not_filed_as_a_tape(database, resolves, monkeypatch, tmp_path):
    """A copy that passes Classic's own quality gate (a UK channel in the title, an in-period date, a clean mp4)
    must still be matched to the requested title as an episode, not filed as an off-air tape. This is the
    clean-copy path through the real classifier: content_problem returns None here, so only the unconditional
    prog match catches it."""
    import rewind.classify as classifymod
    import rewind.tag as tagmod
    monkeypatch.setattr(tagmod, "run", lambda *a, **k: None)
    monkeypatch.setattr(request, "programme_search", lambda progs: {"rd-clean"})
    # A genuine, well-named off-air recording: BBC Two in the title, an in-period year, a clean episode-length mp4.
    meta = {"metadata": {"identifier": "rd-clean", "title": "Red Dwarf BBC Two 1993 off-air recording",
                         "description": "An off-air recording of Red Dwarf from BBC Two, taped from broadcast in 1993."},
            "files": [{"name": "episode.mp4", "source": "original", "length": "1500"}]}
    # Sanity: this upload clears Classic's gate, so without the fix it would be classified as a tape, not an episode.
    assert classifymod.content_problem(meta["metadata"]["title"], meta["metadata"]["description"], False, []) is None
    monkeypatch.setattr("rewind.classify.item_metadata", lambda i: meta)
    monkeypatch.setattr(request, "check_link", lambda t: t.update(playable=True))

    request.run(write_list(tmp_path, "Red Dwarf\n"), "human")

    [item] = db.load_items()
    assert item["id"] == "rd-clean" and item["kind"] == "episode"   # an episode of the title, not a tape
    assert db.load_matches()["rd-clean"]["title"] == "tvmaze:368"   # matched to the requested title


def test_held_counts_a_copy_never_checked(database):
    db.save_title({"key": "tvmaze:368", "kind": "show", "name": "Red Dwarf", "year": 1988, "tvmaze": 368,
                   "tmdb": None}, [], [], [{"item": "u", "season": 1, "number": 1, "how": "numbers"}])
    db.add_items([{"id": "u", "key": "u", "kind": "episode", "status": "ok"}])   # no `playable` yet
    assert request.held("tvmaze:368") is True
    db.add_items([{"id": "u", "key": "u", "kind": "episode", "status": "ok", "playable": False}])
    assert request.held("tvmaze:368") is False                       # the only copy failed its check


# ---------- resolve cleanly or divert (R2b) ----------

# Several in-era shows of the one name: Star Trek -> TNG/DS9/Voyager, all US, all pre-2008.
STAR_TREK = [
    {"id": 491, "name": "Star Trek: The Next Generation", "premiered": "1987-09-28", "ended": "1994-05-23",
     "country": "US"},
    {"id": 580, "name": "Star Trek: Deep Space Nine", "premiered": "1993-01-03", "ended": "1999-06-02",
     "country": "US"},
    {"id": 556, "name": "Star Trek: Voyager", "premiered": "1995-01-16", "ended": "2001-05-23", "country": "US"},
]
# The one name with two regional versions premiering close together: The Office UK and US.
THE_OFFICE = [
    {"id": 528, "name": "The Office", "premiered": "2001-07-09", "ended": "2003-12-27", "country": "GB"},
    {"id": 526, "name": "The Office", "premiered": "2005-03-24", "ended": "2013-05-16", "country": "US"},
]


def no_commit(monkeypatch):
    """Make any DB write or archive search during the test fail loudly: a diverted name must do neither (R2b.4)."""
    monkeypatch.setattr(request, "search_copies", lambda *a, **k: pytest.fail("diverted name searched archive"))
    monkeypatch.setattr(request.db, "save_title", lambda *a, **k: pytest.fail("diverted name saved to the DB"))
    import rewind.tag as tagmod
    monkeypatch.setattr(tagmod, "run", lambda *a, **k: None)


def test_a_year_tagged_name_with_one_survivor_resolves_and_commits(database, resolves, monkeypatch, tmp_path):
    """A film name with a year hint that leaves exactly one candidate after the year filter resolves and commits
    (R2b.1): The Italian Job's 1969 original, not the 2003 remake."""
    films = json.loads((DATA / "tmdb_film_searches.json").read_text(encoding="utf-8"))
    monkeypatch.setattr(request, "tmdb_search_movie",
                        lambda title, year=None: films.get(title, []))   # both Italian Jobs come back
    archive_returns(monkeypatch, {})                                     # resolves, finds no copy: a wishlist entry
    import rewind.tag as tagmod
    monkeypatch.setattr(tagmod, "run", lambda *a, **k: None)

    request.run(write_list(tmp_path, "The Italian Job (1969-1970)\n"), "human")

    [title] = db.load_titles()                                           # one survivor committed
    assert title["kind"] == "film" and title["tmdb"] == 10536            # the 1969 film, not 2003's
    assert title["origin"] == "requested"
    assert not request.DIVERT_FILE.exists()                              # nothing diverted


def test_a_bare_name_with_several_in_era_candidates_diverts_ambiguous(database, resolves, monkeypatch, tmp_path):
    monkeypatch.setattr(request, "tvmaze_search", lambda name, refresh=False: STAR_TREK)
    no_commit(monkeypatch)

    counts = request.run(write_list(tmp_path, "Star Trek\n"), "human")

    assert counts.get("ambiguous") == 1 and db.load_titles() == []      # nothing committed (R2b.4)
    text = request.DIVERT_FILE.read_text(encoding="utf-8")
    assert "\nStar Trek\n" in text                                      # a re-feedable plain line
    assert text.count("# ambiguous:") == 1                             # the reason, with the candidates
    for show in STAR_TREK:                                             # every candidate named with year/source/id
        assert f"{show['name']} ({request.began(show)}, tvmaze {show['id']})" in text


def test_a_uk_us_pair_diverts_versions(database, resolves, monkeypatch, tmp_path):
    monkeypatch.setattr(request, "tvmaze_search", lambda name, refresh=False: THE_OFFICE)
    no_commit(monkeypatch)

    counts = request.run(write_list(tmp_path, "The Office\n"), "human")

    assert counts.get("versions") == 1 and db.load_titles() == []
    text = request.DIVERT_FILE.read_text(encoding="utf-8")
    assert "# versions:" in text and "\nThe Office\n" in text
    assert "GB" not in text and "(2001, tvmaze 528)" in text and "(2005, tvmaze 526)" in text


def test_an_unmatchable_name_diverts_unresolved(database, resolves, monkeypatch, tmp_path):
    no_commit(monkeypatch)                                             # resolves fixture: nothing on either service

    counts = request.run(write_list(tmp_path, "Nothing Like It Exists\n"), "human")

    assert counts.get("unresolved") == 1 and db.load_titles() == []
    text = request.DIVERT_FILE.read_text(encoding="utf-8")
    assert "# unresolved: nothing found" in text and "\nNothing Like It Exists\n" in text


def test_the_divert_header_is_written_once_and_names_accumulate(database, resolves, monkeypatch, tmp_path):
    """Appending over a run keeps earlier diverts; the header is written only when the file is first created."""
    no_commit(monkeypatch)
    request.write_divert("First", "unresolved", [])
    request.write_divert("Second", "unresolved", [])
    text = request.DIVERT_FILE.read_text(encoding="utf-8")
    assert text.count("# Names the requestor could not resolve") == 1   # header once
    assert text.index("First") < text.index("Second")                  # both kept, in order


# ---------- independent-kind resolve, strongest wins (R2b.5) ----------

# "The Red Dwarf": a real but obscure film whose name only matches "Red Dwarf" once "The" is dropped — a *loose*
# cross-kind match, not the exact-named show.
RED_DWARF_FILM = [{"id": 61225, "title": "The Red Dwarf", "original_title": "Le Nain rouge",
                   "release_date": "1998-09-09"}]
# A show and a film of the exactly-same name: Fargo (the film 1996, the series 2014) — a genuine exact/exact tie.
FARGO_SHOW = [{"id": 10090, "name": "Fargo", "premiered": "2014-04-15", "ended": "2024-01-16", "country": "US"}]
FARGO_FILM = [{"id": 275, "title": "Fargo", "original_title": "Fargo", "release_date": "1996-03-08"}]
# Two shows of one name, neither with a known country: distinct series, not regional versions.
NO_COUNTRY_PAIR = [
    {"id": 701, "name": "Survivors", "premiered": "1975-04-16", "ended": "1977-06-08", "country": None},
    {"id": 702, "name": "Survivors", "premiered": "1977-01-01", "ended": "1979-01-01", "country": None},
]


def test_a_show_and_a_loose_film_of_one_name_resolves_to_the_show_and_logs_a_confirm_line(
        database, resolves, monkeypatch, tmp_path):
    """"Red Dwarf" the show (exact) beats "The Red Dwarf" the film (loose "The"-away match): the show is committed,
    the film is NOT, and the passed-over film is logged to the confirm file — not the divert file (R2b.5)."""
    monkeypatch.setattr(request, "tmdb_search_movie", lambda title, year=None: RED_DWARF_FILM)
    archive_returns(monkeypatch, {})                                   # resolves, finds no copy: a wishlist entry
    import rewind.tag as tagmod
    monkeypatch.setattr(tagmod, "run", lambda *a, **k: None)

    counts = request.run(write_list(tmp_path, "Red Dwarf\n"), "human")

    [title] = db.load_titles()                                         # the show committed, the film passed over
    assert title["kind"] == "show" and title["key"] == "tvmaze:368"
    assert counts.get("resolved") == 1
    assert not request.DIVERT_FILE.exists()                            # nothing diverted
    text = request.CONFIRM_FILE.read_text(encoding="utf-8")            # the film logged for a second look
    assert "# picked Red Dwarf" in text and "The Red Dwarf" in text
    assert "\nThe Red Dwarf\n" in text                                 # a re-feedable plain line


def test_an_exact_show_beats_several_loose_films(database, resolves, monkeypatch, tmp_path):
    """The exact-named show wins even when the loose cross-kind side has MORE THAN ONE candidate. Two "The Red
    Dwarf" films (both loose, "The"-away) must not trip an intra-film ambiguity divert while a single exact show
    exists — the decision is on exact matches, not raw candidate counts (the smoke-test regression)."""
    two_loose = [{"id": 61225, "title": "The Red Dwarf", "original_title": "Le Nain rouge", "release_date": "1998-09-09"},
                 {"id": 1481950, "title": "The Red Dwarf", "original_title": "The Red Dwarf", "release_date": "1917-01-01"}]
    monkeypatch.setattr(request, "tmdb_search_movie", lambda title, year=None: two_loose)
    archive_returns(monkeypatch, {})
    import rewind.tag as tagmod
    monkeypatch.setattr(tagmod, "run", lambda *a, **k: None)

    counts = request.run(write_list(tmp_path, "Red Dwarf\n"), "human")

    [title] = db.load_titles()
    assert title["kind"] == "show" and title["key"] == "tvmaze:368"    # the exact show still wins
    assert counts.get("resolved") == 1
    assert not request.DIVERT_FILE.exists()                            # NOT diverted as film-ambiguous


def test_an_exact_exact_show_and_film_tie_diverts_ambiguous(database, resolves, monkeypatch, tmp_path):
    """A show and a film that both match the name *exactly* (Fargo) is a genuine tie: divert `ambiguous`, commit
    nothing, and log nothing to the confirm file (R2b.5)."""
    monkeypatch.setattr(request, "tvmaze_search", lambda name, refresh=False: FARGO_SHOW)
    monkeypatch.setattr(request, "tmdb_search_movie", lambda title, year=None: FARGO_FILM)
    no_commit(monkeypatch)

    # a window covering both the 1996 film and the 2014 series, so each is an in-era, exactly-named candidate
    counts = request.run(write_list(tmp_path, "Fargo (1996-2014)\n"), "human")

    assert counts.get("ambiguous") == 1 and db.load_titles() == []     # the owner decides, nothing committed
    text = request.DIVERT_FILE.read_text(encoding="utf-8")
    assert "# ambiguous:" in text and "\nFargo\n" in text
    assert "(2014, tvmaze 10090)" in text and "(1996, tmdb 275)" in text   # both kinds listed
    assert not request.CONFIRM_FILE.exists()                           # a tie is a divert, not a confirm


def test_a_none_country_multi_candidate_diverts_ambiguous_not_versions(database, resolves, monkeypatch, tmp_path):
    """Two shows of one name with no known country are distinct series, not regional versions: they divert
    `ambiguous`, never `versions` (a None/unknown country is not a distinct version) (R2b.5)."""
    monkeypatch.setattr(request, "tvmaze_search", lambda name, refresh=False: NO_COUNTRY_PAIR)
    no_commit(monkeypatch)

    counts = request.run(write_list(tmp_path, "Survivors\n"), "human")

    assert counts.get("ambiguous") == 1 and counts.get("versions") is None
    text = request.DIVERT_FILE.read_text(encoding="utf-8")
    assert "# ambiguous:" in text and "# versions:" not in text


def test_only_the_changed_titles_are_tagged_not_the_whole_catalogue(database, resolves, monkeypatch, tmp_path):
    """`--source human` tags only the titles it created/updated this run, passing their keys to tag — not the
    whole catalogue (R2b.6)."""
    archive_returns(monkeypatch, {})
    called = {}
    import rewind.tag as tagmod
    monkeypatch.setattr(tagmod, "run", lambda *a, **k: called.update(k))

    request.run(write_list(tmp_path, "Red Dwarf\n"), "human")

    assert called.get("keys") == ["tvmaze:368"]                        # only the touched title, not all
