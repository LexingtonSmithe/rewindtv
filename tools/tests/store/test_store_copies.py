"""The copies and availability owners (plan A5): placing, displacing, checks and scores, and the views through the
owners that read them."""
import sqlite3

import pytest

from rewind.store import archive, availability, copies


def keys(found):
    return [c["file_key"] for c in found]


def test_a_placed_copy_reads_back_with_its_file(f2):
    f2.show(episodes=[(1, 1), (1, 2)])
    key = f2.file("up1", "a.mp4", title="Ep 1")
    copy_id = f2.place("tvmaze:1", key, 1, 2, how="title")
    [got] = copies.of_title("tvmaze:1")
    assert (got["id"], got["title_key"], got["file_key"], got["season_number"], got["episode_number"], got["how"]) == (
        copy_id, "tvmaze:1", key, 1, 2, "title")
    assert got["stamps"] == {"place": "1", "confidence": None} and got["replaced_by"] is None
    assert got["file"]["title"] == "Ep 1" and got["file"]["kind"] == "episode"


def test_of_titles_gives_a_list_for_each_key_asked(f2):
    f2.film("tmdb-film:1")
    f2.film("tmdb-film:2")
    f2.place("tmdb-film:1", f2.file("up1", "a.mp4", kind="film"), how="film")
    got = copies.of_titles(["tmdb-film:1", "tmdb-film:2"])
    assert keys(got["tmdb-film:1"]) == [("up1", "a.mp4")] and got["tmdb-film:2"] == []
    assert copies.of_title("tmdb-film:2") == []


def test_season_only_specials_keep_their_season_number(f2):
    f2.show(episodes=[(1, 1)])
    key = f2.file()
    f2.place("tvmaze:1", key, season=0, number=None, how="special")
    [got] = copies.of_title("tvmaze:1")
    assert (got["season_number"], got["episode_number"], got["how"]) == (0, None, "special")
    assert availability.of_titles(["tvmaze:1"])["tvmaze:1"]["episodes_available"] == 0   # (it is no listed episode)


def test_a_copy_on_an_episode_the_show_does_not_list_is_refused(f2):
    f2.show(episodes=[(1, 1)])
    with pytest.raises(copies.UnknownEpisode, match="1x9"):
        f2.place("tvmaze:1", f2.file(), 1, 9)


def test_a_copy_needs_a_title_a_file_a_method_and_a_place_stamp(f2):
    f2.show(episodes=[(1, 1)])
    key = f2.file()
    with pytest.raises(KeyError, match="no title"):
        copies.add(f2.copy("tvmaze:9", key, 1, 1))
    with pytest.raises(archive.UnknownFile):
        copies.add(f2.copy("tvmaze:1", ("x", "y"), 1, 1))
    with pytest.raises(KeyError, match="'guess'"):
        copies.add(f2.copy("tvmaze:1", key, 1, 1, how="guess"))
    with pytest.raises(ValueError, match="stamps.place"):
        copies.add(f2.copy("tvmaze:1", key, 1, 1, stamps={"place": None, "confidence": None}))
    assert copies.of_title("tvmaze:1") == []


def test_the_same_file_cannot_be_placed_twice_in_the_same_place(f2):
    f2.show(episodes=[(1, 1)])
    key = f2.file()
    f2.place("tvmaze:1", key, 1, 1)
    with pytest.raises(sqlite3.IntegrityError):
        f2.place("tvmaze:1", key, 1, 1)


def test_place_replaces_a_titles_placements_wholly(f2):
    f2.show(episodes=[(1, 1), (1, 2)])
    a, b = f2.file("up1", "a.mp4"), f2.file("up2", "b.mp4")
    first = f2.place("tvmaze:1", a, 1, 1)
    copies.replace(first, f2.copy("tvmaze:1", b, 1, 1))   # a history row now exists
    copies.place("tvmaze:1", [f2.copy("tvmaze:1", a, 1, 2, how="order")])
    assert [(c["file_key"], c["episode_number"], c["how"]) for c in copies.of_title("tvmaze:1")] == [(a, 2, "order")]
    assert sqlite3.connect(f2.path).execute("SELECT COUNT(*) FROM copies").fetchone()[0] == 1
    copies.place("tvmaze:1", [])
    assert copies.of_title("tvmaze:1") == []


def test_place_refuses_a_copy_of_another_title_and_changes_nothing(f2):
    f2.show(episodes=[(1, 1)])
    f2.film("tmdb-film:1")
    key = f2.file()
    f2.place("tvmaze:1", key, 1, 1)
    with pytest.raises(ValueError, match="tmdb-film:1"):
        copies.place("tvmaze:1", [f2.copy("tmdb-film:1", key)])
    assert len(copies.of_title("tvmaze:1")) == 1


def test_place_records_the_checks_a_copy_carries(f2):
    f2.film("tmdb-film:1")
    key = f2.file("up1", "a.mp4", kind="film")
    copy = f2.copy("tmdb-film:1", key, how="film")
    copy["checks"] = [{"check": "placing", "result": "agrees", "detail": None}]
    copies.place("tmdb-film:1", [copy])
    [got] = copies.of_title("tmdb-film:1")
    assert got["stamps"]["confidence"] == copies.CONFIDENCE_VERSION
    assert copies.scores([got["id"]])[got["id"]]["agrees"] == 1


def test_a_displaced_copy_leaves_usable_copies_and_every_read(f2):
    f2.show(episodes=[(1, 1)])
    old = f2.place("tvmaze:1", f2.file("up1", "a.mp4"), 1, 1)
    new = copies.replace(old, f2.copy("tvmaze:1", f2.file("up2", "b.mp4"), 1, 1))
    assert [c["id"] for c in copies.of_title("tvmaze:1")] == [new]
    conn = sqlite3.connect(f2.path)
    assert [r[0] for r in conn.execute("SELECT id FROM usable_copies")] == [new]
    assert conn.execute("SELECT replaced_by FROM copies WHERE id = ?", (old,)).fetchone()[0] == new
    assert availability.of_titles(["tvmaze:1"])["tvmaze:1"]["copies"] == 1
    with pytest.raises(KeyError, match="already displaced"):
        copies.replace(old, f2.copy("tvmaze:1", f2.file("up3", "c.mp4"), 1, 1))


def test_a_file_placed_back_where_it_was_displaced_brings_its_old_row_back(f2):
    f2.show(episodes=[(1, 1)])
    a, b = f2.file("up1", "a.mp4"), f2.file("up2", "b.mp4")
    first = f2.place("tvmaze:1", a, 1, 1)
    second = copies.replace(first, f2.copy("tvmaze:1", b, 1, 1))
    checks = [{"check": "placing", "result": "agrees", "detail": None}]
    back = copies.replace(second, f2.copy("tvmaze:1", a, 1, 1, how="title"), checks)
    assert back == first
    [got] = copies.of_title("tvmaze:1")
    assert (got["id"], got["file_key"], got["how"], got["replaced_by"]) == (first, a, "title", None)
    assert got["stamps"]["confidence"] == copies.CONFIDENCE_VERSION and copies.checks_of([first])[first] == [
        {"check": "placing", "result": "agrees", "detail": None}]
    conn = sqlite3.connect(f2.path)
    assert conn.execute("SELECT replaced_by FROM copies WHERE id = ?", (second,)).fetchone()[0] == first
    assert conn.execute("SELECT COUNT(*) FROM copies").fetchone()[0] == 2


def test_adding_a_file_back_where_it_was_displaced_keeps_a_wrong_mark(f2):
    f2.show(episodes=[(1, 1), (1, 2)])
    a, b = f2.file("up1", "a.mp4"), f2.file("up2", "b.mp4")
    first = f2.place("tvmaze:1", a, 1, 1)
    copies.mark_wrong(first, "not this programme")
    copies.replace(first, f2.copy("tvmaze:1", b, 1, 1))
    assert copies.add(f2.copy("tvmaze:1", a, 1, 1)) == first
    assert {c["id"]: c["wrong_reason"] for c in copies.of_title("tvmaze:1")}[first] == "not this programme"


def test_a_failed_replace_leaves_the_old_copy_in_place(f2):
    f2.show(episodes=[(1, 1)])
    old = f2.place("tvmaze:1", f2.file("up1", "a.mp4"), 1, 1)
    with pytest.raises(archive.UnknownFile):
        copies.replace(old, f2.copy("tvmaze:1", ("x", "y"), 1, 1))
    assert [c["id"] for c in copies.of_title("tvmaze:1")] == [old]


def test_a_broken_file_removes_a_copys_usability_but_not_the_copy(f2):
    f2.show(episodes=[(1, 1), (1, 2)])
    good, bad = f2.file("up1", "a.mp4"), f2.file("up2", "b.mp4")
    f2.place("tvmaze:1", good, 1, 1)
    f2.place("tvmaze:1", bad, 1, 2)
    before = availability.of_titles(["tvmaze:1"])["tvmaze:1"]
    assert (before["copies"], before["episodes_available"], before["only_broken"], before["available"]) == (2, 2, 0, True)
    archive.mark_broken(bad, "no picture")
    after = availability.of_titles(["tvmaze:1"])["tvmaze:1"]
    assert after == {"copies": 2, "episodes_listed": 2, "episodes_available": 1, "only_broken": 1,
                     "completeness": 0.5, "available": True}
    assert len(copies.of_title("tvmaze:1")) == 2   # (still placed: "broken" is a mark on the file, not a displacement)
    archive.mark_broken(bad, None)
    archive.set_link_state(good, False, "2026-01-01T00:00:00+00:00", 1)
    archive.set_link_state(bad, False, "2026-01-01T00:00:00+00:00", 1)
    assert availability.of_titles(["tvmaze:1"])["tvmaze:1"]["available"] is False


def test_an_unchecked_copy_counts_as_available(f2):
    f2.film("tmdb-film:1")
    f2.place("tmdb-film:1", f2.file(kind="film"), how="film")
    got = availability.of_titles(["tmdb-film:1", "nothing"])
    assert list(got) == ["tmdb-film:1"]
    assert got["tmdb-film:1"] == {"copies": 1, "episodes_listed": 0, "episodes_available": 0, "only_broken": 0,
                                  "completeness": None, "available": True}


def test_seasons_come_from_the_episodes_and_fall_back_to_the_uploads(f2):
    f2.show(episodes=[(1, 1), (1, 2), (2, 1)])
    f2.place("tvmaze:1", f2.file("up1", "a.mp4"), 1, 1)
    f2.show("tvmaze:2", "No list", episodes=[])
    f2.place("tvmaze:2", f2.file("up2", "b.mp4", year=1993), season=3, number=None, how="numbers")
    f2.place("tvmaze:2", f2.file("up3", "c.mp4", year=1990, item={"year": 1999}), season=3, number=None, how="numbers")
    assert availability.seasons("tvmaze:1") == [
        {"season_number": 1, "year": 1991, "first_aired": "1991-01-01", "episodes_listed": 2, "episodes_available": 1,
         "completeness": 0.5},
        {"season_number": 2, "year": 1992, "first_aired": "1992-01-01", "episodes_listed": 1, "episodes_available": 0,
         "completeness": 0.0}]
    assert availability.seasons("tvmaze:2") == [
        {"season_number": 3, "year": 1990, "first_aired": None, "episodes_listed": 0, "episodes_available": 0,
         "completeness": None}]
    assert availability.seasons("nothing") == []


def test_checks_are_recorded_redone_and_stamped(f2):
    f2.film("tmdb-film:1")
    cid = f2.place("tmdb-film:1", f2.file(kind="film"), how="film")
    copies.set_checks(cid, [{"check": "placing", "result": "agrees", "detail": "title"},
                            {"check": "runtime", "result": "unknown", "detail": None}], version="5")
    assert copies.of_title("tmdb-film:1")[0]["stamps"]["confidence"] == "5"
    copies.set_checks(cid, [{"check": "date", "result": "agrees", "detail": None}])
    assert copies.scores([cid])[cid]["total"] == 1
    assert copies.of_title("tmdb-film:1")[0]["stamps"]["confidence"] == copies.CONFIDENCE_VERSION
    copies.set_checks(cid, [])
    assert copies.of_title("tmdb-film:1")[0]["stamps"]["confidence"] is None
    with pytest.raises(KeyError, match="no copy 999"):
        copies.set_checks(999, [])


def test_a_bad_check_changes_nothing(f2):
    f2.film("tmdb-film:1")
    cid = f2.place("tmdb-film:1", f2.file(kind="film"), how="film", checks=[{"check": "date", "result": "agrees"}])
    with pytest.raises(sqlite3.IntegrityError):
        copies.set_checks(cid, [{"check": "runtime", "result": "maybe"}])
    assert copies.scores([cid])[cid]["agrees"] == 1


def test_scores_weigh_the_placing_by_its_methods_strength(f2):
    f2.film("tmdb-film:1")
    f2.film("tmdb-film:2")
    checks = [{"check": "placing", "result": "agrees"}, {"check": "runtime", "result": "agrees"},
              {"check": "date", "result": "unknown"}, {"check": "language", "result": "disagrees"}]
    by_order = f2.place("tmdb-film:1", f2.file("up1", "a.mp4", kind="film"), how="order", checks=checks)
    by_title = f2.place("tmdb-film:2", f2.file("up2", "b.mp4", kind="film"), how="title", checks=checks)
    bare = f2.place("tmdb-film:2", f2.file("up3", "c.mp4", kind="film"), how="hand")
    got = copies.scores([by_order, by_title, bare, by_order])
    assert got[by_order] == {"agrees": 1.5, "disagrees": 1, "unknown": 1, "basis": 3, "score": 0.5, "total": 4}
    assert got[by_title]["agrees"] == 2 and got[by_title]["score"] == pytest.approx(2 / 3)
    assert got[bare] == {"agrees": 0, "disagrees": 0, "unknown": 0, "basis": 0, "score": 0.0, "total": 0}
    assert copies.scores([]) == {}


# ---------- ranking, levels and redoing a check (title-matching R3.5, R6.3) ----------

def chk(check, result, detail=None):
    return {"check": check, "result": result, "detail": detail}


def test_a_disagreement_ranks_below_none_then_basis_beats_score_then_the_share():
    def s(agrees, disagrees, basis):
        return {"agrees": agrees, "disagrees": disagrees, "basis": basis}
    assert copies.outranks(s(1, 0, 1), s(5, 1, 6))        # any disagreement ranks below none
    assert copies.outranks(s(2, 1, 4), s(2, 1, 3))        # more checks made beats the same share
    assert copies.outranks(s(3, 0, 4), s(2, 0, 4))        # the same basis: the larger share
    assert copies.outranks(s(2, 0, 3), s(1, 0, 3)) and not copies.outranks(s(2, 0, 3), s(2, 0, 3))
    assert copies.outranks(s(0, 0, 3), s(0, 0, 0))        # a perfect score on nothing reads as weak


def test_meets_a_floor_and_settled_is_neutral_for_a_copy_never_checked():
    assert copies.meets({"agrees": 3, "disagrees": 0, "basis": 3, "total": 5}, (3, 3))
    assert copies.meets({"agrees": 3, "disagrees": 0, "basis": 5, "total": 6}, (3, 3))
    assert not copies.meets({"agrees": 2, "disagrees": 0, "basis": 2, "total": 9}, (3, 3))
    assert not copies.meets({"agrees": 4, "disagrees": 1, "basis": 5, "total": 9}, (3, 3))
    assert copies.meets({"agrees": 0, "disagrees": 0, "basis": 0, "total": 0}, (3, 3))   # the import's copies
    assert copies.meets(None, (3, 3)) and copies.meets({"agrees": 0, "disagrees": 4, "basis": 4, "total": 4}, None)
    assert copies.is_settled({"agrees": 0, "disagrees": 0, "basis": 0, "total": 0})
    assert not copies.is_settled({"agrees": 1, "disagrees": 0, "basis": 1, "total": 2})


def test_score_from_checks_is_the_view_in_python(f2):
    f2.show(episodes=[(1, 1)])
    checks = [chk("placing", "agrees"), chk("marker", "unknown"), chk("number", "agrees"), chk("runtime", "disagrees"),
              chk("link", "agrees")]
    cid = f2.place("tvmaze:1", f2.file("up1", "a.mp4"), 1, 1, how="order", checks=checks)
    stored = copies.scores([cid])[cid]
    assert copies.score_from_checks(checks, copies.strengths()["order"]) == stored
    assert stored["agrees"] == 2.5 and stored["basis"] == 4 and stored["total"] == 5


def test_a_link_check_is_redone_on_the_copies_that_record_one(f2):
    f2.show(episodes=[(1, 1), (1, 2)])
    key = f2.file("up1", "a.mp4")
    first = f2.place("tvmaze:1", key, 1, 1, checks=[chk("placing", "agrees"), chk("link", "unknown")])
    never_checked = f2.place("tvmaze:1", key, 1, 2)          # no checks at all, as the import's copies
    assert copies.record_link(key, False) == 1
    result = sqlite3.connect(f2.path).execute(
        "SELECT result FROM copy_checks k JOIN copy_check_kinds n ON n.id = k.check_id "
        "WHERE k.copy_id = ? AND n.name = 'link'", (first,)).fetchone()[0]
    assert result == "disagrees"
    assert copies.scores([first])[first]["agrees"] == 1 and copies.scores([first])[first]["disagrees"] == 1
    assert copies.scores([never_checked])[never_checked]["total"] == 0


def test_set_check_replaces_one_check_and_keeps_the_rest(f2):
    f2.show(episodes=[(1, 1)])
    cid = f2.place("tvmaze:1", f2.file("up1", "a.mp4"), 1, 1, checks=[chk("placing", "agrees"), chk("date", "unknown")])
    copies.set_check(cid, chk("date", "agrees"))
    assert copies.scores([cid])[cid]["agrees"] == 2 and copies.scores([cid])[cid]["total"] == 2
    with pytest.raises(KeyError):
        copies.set_check(999, chk("date", "agrees"))


# ---------- display, ranking of a spot's copies, and the per-title spread (title-matching R6.2-R6.4) ----------


def test_a_score_is_shown_as_score_over_basis_of_total():
    assert copies.label({"agrees": 2, "basis": 2, "total": 9}) == "2/2 of 9"
    assert copies.label({"agrees": 1.5, "basis": 2, "total": 9}) == "1.5/2 of 9"        # `order` counts half
    assert copies.label({"agrees": 0, "basis": 0, "total": 0}) == "0/0 of 0"


def test_the_levels_a_score_falls_in():
    def s(agrees, disagrees, basis, total):
        return {"agrees": agrees, "disagrees": disagrees, "basis": basis, "total": total}
    assert copies.level_of(None) == copies.level_of(s(0, 0, 0, 0)) == "unscored"
    assert copies.level_of(s(4, 0, 4, 9)) == "strong"              # settled is (4, 4): four checks, all agreeing
    assert copies.level_of(s(3, 0, 3, 9)) == "weak"                # perfect on too little (below settled)
    assert copies.level_of(s(2, 0, 2, 9)) == "weak"
    assert copies.level_of(s(5, 1, 6, 9)) == "disagreeing"


def test_a_checked_playable_copy_ranks_over_a_never_checked_one_and_a_dead_one_last():
    strong = {"agrees": 5, "disagrees": 0, "basis": 5}
    weak = {"agrees": 1, "disagrees": 0, "basis": 1}
    assert copies.rank_copy(True, weak) > copies.rank_copy(None, strong)       # checked and playable first
    assert copies.rank_copy(None, weak) > copies.rank_copy(False, strong)      # dead is last whatever its score
    assert copies.rank_copy(True, strong) > copies.rank_copy(True, weak)       # then higher confidence
    assert copies.rank_copy(True, {"agrees": 4, "disagrees": 1, "basis": 5}) < copies.rank_copy(True, weak)
    assert copies.rank_copy(True, None) == copies.rank_copy(True, {"agrees": 0, "disagrees": 0, "basis": 0})


def test_checks_of_lists_each_copys_checks_with_their_detail(f2):
    f2.show(episodes=[(1, 1), (1, 2)])
    one = f2.place("tvmaze:1", f2.file("up1", "a.mp4"), 1, 1,
                   checks=[chk("placing", "agrees", "title"), chk("runtime", "disagrees", "9 min")])
    two = f2.place("tvmaze:1", f2.file("up2", "a.mp4"), 1, 2)
    got = copies.checks_of([one, two, 999])
    assert got[one] == [chk("placing", "agrees", "title"), chk("runtime", "disagrees", "9 min")]
    assert got[two] == [] and got[999] == []


STRONG = [chk(c, "agrees") for c in ("placing", "number", "runtime", "link")]
WEAK = [chk("placing", "agrees")]
BAD = [chk("placing", "agrees"), chk("number", "agrees"), chk("runtime", "disagrees", "60 min")]


def test_the_spread_counts_each_titles_copies_by_level(f2):
    f2.show(episodes=[(1, 1), (1, 2), (1, 3), (1, 4)])
    f2.film("tmdb-film:1")
    f2.place("tvmaze:1", f2.file("a", "a.mp4"), 1, 1, checks=STRONG)
    f2.place("tvmaze:1", f2.file("b", "a.mp4"), 1, 2, checks=WEAK)
    f2.place("tvmaze:1", f2.file("c", "a.mp4"), 1, 3, checks=BAD)
    f2.place("tvmaze:1", f2.file("d", "a.mp4"), 1, 4)                      # the import's: no checks
    f2.place("tmdb-film:1", f2.file("e", "a.mp4", kind="film"), how="film", checks=STRONG)
    assert copies.spread() == {"tmdb-film:1": {"strong": 1, "weak": 0, "disagreeing": 0, "unscored": 0},
                               "tvmaze:1": {"strong": 1, "weak": 1, "disagreeing": 1, "unscored": 1}}
    assert copies.spread(["tmdb-film:1", "tvmaze:1"]) == copies.spread()
    assert list(copies.spread(["tmdb-film:1"])) == ["tmdb-film:1"]


def test_a_title_with_one_strong_and_one_weak_copy_of_an_episode_is_not_open(f2):
    f2.show(episodes=[(1, 1)])
    f2.place("tvmaze:1", f2.file("a", "a.mp4"), 1, 1, checks=STRONG)
    f2.place("tvmaze:1", f2.file("b", "a.mp4"), 1, 1, checks=WEAK)
    got = copies.review()
    assert got["spread"]["tvmaze:1"] == {"strong": 1, "weak": 1, "disagreeing": 0, "unscored": 0}
    assert [r["file_key"] for r in got["rows"]] == [("b", "a.mp4")] and got["open"] == {}


def test_episodes_held_only_by_a_weak_or_disagreeing_copy_are_open(f2):
    f2.show(episodes=[(1, 1), (1, 2), (1, 3)])
    f2.place("tvmaze:1", f2.file("a", "a.mp4"), 1, 1, checks=WEAK)
    f2.place("tvmaze:1", f2.file("b", "a.mp4"), 1, 2, checks=BAD)
    f2.place("tvmaze:1", f2.file("c", "a.mp4"), 1, 3, checks=STRONG)
    f2.place("tvmaze:1", f2.file("d", "a.mp4"), 1, 3, checks=WEAK)     # episode 3: one strong, one weak
    assert copies.weak_only_episodes() == {"tvmaze:1": [(1, 1), (1, 2)]}
    assert copies.weak_only_episodes(["nothing"]) == {}
    rows = {r["file_key"][0]: r for r in copies.weak_rows()}
    assert set(rows) == {"a", "b", "d"} and rows["b"]["level"] == "disagreeing" and rows["a"]["level"] == "weak"
    assert [c["check"] for c in rows["b"]["checks"]] == ["placing", "number", "runtime"]
    assert rows["b"]["score"]["disagrees"] == 1 and rows["b"]["usable"] is True


def test_a_weak_copy_that_does_not_play_is_a_row_but_does_not_hold_its_episode_open(f2):
    f2.show(episodes=[(1, 1)])
    key = f2.file("a", "a.mp4")
    f2.place("tvmaze:1", key, 1, 1, checks=WEAK)
    archive.set_link_state(key, False, "2026-01-01T00:00:00+00:00", 3)
    [row] = copies.weak_rows()
    assert row["usable"] is False and copies.weak_only_episodes() == {}


def test_a_displaced_copy_is_not_in_the_review(f2):
    f2.show(episodes=[(1, 1)])
    old = f2.place("tvmaze:1", f2.file("a", "a.mp4"), 1, 1, checks=WEAK)
    copies.replace(old, f2.copy("tvmaze:1", f2.file("b", "a.mp4"), 1, 1), STRONG)
    assert copies.spread() == {"tvmaze:1": {"strong": 1, "weak": 0, "disagreeing": 0, "unscored": 0}}
    assert copies.weak_rows() == [] and copies.weak_only_episodes() == {}


def test_load_items_leaves_out_a_file_whose_only_copy_is_displaced(f2):
    """load_items returns the current catalogue: a media file keeps appearing only while it still has a live copy.
    After consolidation displaces its one copy (replaced_by set), the file is history, not a current item."""
    from rewind.store import connect
    from rewind.store.archive import catalogue_files
    f2.show(episodes=[(1, 1)])
    keep = f2.place("tvmaze:1", f2.file("a", "a.mp4"), 1, 1, checks=STRONG)
    spare = f2.place("tvmaze:1", f2.file("b", "a.mp4"), 1, 1, checks=WEAK)
    with connect.transaction() as conn:
        copies.displace_extras(conn, keep, [spare])   # b's only copy is now displaced
    items = {e.get("key", e["id"]): e for e in catalogue_files()}
    assert "a/a.mp4" in items and "b/a.mp4" not in items
    # Every accepted episode item that comes through carries its programme (it's in `names`).
    for e in items.values():
        if e.get("status") == "ok" and e["kind"] == "episode":
            assert e.get("programme")


def test_load_items_keeps_adverts_without_a_copy_row(f2):
    """An advert isn't a copy of a title (no copy row), so the live-copy filter must not drop it: the ad-break
    channels need their advert pieces."""
    from rewind.store.archive import catalogue_files
    f2.file("ads1", "break.mp4", kind="advert", advert={"category": "toys", "country": "GB"}, year=1995)
    adverts = [e for e in catalogue_files() if e["kind"] == "advert"]
    assert [e["id"] for e in adverts] == ["ads1"]


def test_the_placements_carry_each_copys_score_to_their_readers(f2):
    from rewind.library import copies as library_copies
    f2.show(episodes=[(1, 1), (1, 2)])
    f2.place("tvmaze:1", f2.file("a", "a.mp4"), 1, 1, checks=STRONG)
    f2.place("tvmaze:1", f2.file("b", "a.mp4"), 1, 2)                      # no checks: total 0
    from rewind.store.archive import catalogue_files
    from rewind.store.copies import placements
    matches = placements()
    assert matches["a/a.mp4"]["score"] == {"agrees": 4, "disagrees": 0, "basis": 4, "total": 4}
    assert matches["b/a.mp4"]["score"]["total"] == 0
    items = {e.get("key", e["id"]): e for e in catalogue_files()}
    found = library_copies.copies(matches, items)["tvmaze:1"]
    assert found[(1, 1)][0]["score"]["basis"] == 4 and found[(1, 2)][0]["score"]["total"] == 0


# ---------- revive_spot and the copy-level wrong mark (wrong-copy-fallback R1, R2, R3) ----------


def _displace(f2, keeper_id, extra_ids):
    """Displace the extras in favour of the keeper, on a transaction (as migration 8 does)."""
    from rewind.store import connect
    with connect.transaction() as conn:
        copies.displace_extras(conn, keeper_id, extra_ids)


def _pick_of(key):
    """library.copies.pick over the live copies of `key`, as the schedule/site choose."""
    from rewind.library import copies as library_copies
    from rewind.store.archive import catalogue_files
    from rewind.store.copies import placements
    items = {e.get("key", e["id"]): e for e in catalogue_files()}
    found = library_copies.copies(placements(), items).get(key, {})
    return {spot: library_copies.pick(cs) for spot, cs in found.items()}


def test_revive_spot_brings_back_every_displaced_sibling_of_an_episode(f2):
    from rewind.store import connect
    f2.show(episodes=[(1, 1)])
    keep = f2.place("tvmaze:1", f2.file("a", "a.mp4"), 1, 1, checks=STRONG)
    s1 = f2.place("tvmaze:1", f2.file("b", "a.mp4"), 1, 1, checks=WEAK)
    s2 = f2.place("tvmaze:1", f2.file("c", "a.mp4"), 1, 1, checks=WEAK)
    _displace(f2, keep, [s1, s2])
    assert [c["id"] for c in copies.of_title("tvmaze:1")] == [keep]
    conn = connect.connection()
    episode_id, _title_id = copies.spot_of(conn, keep)
    with connect.transaction() as tx:
        revived = copies.revive_spot(tx, episode_id=episode_id, exclude_ids={keep})
    assert revived == sorted([s1, s2])
    assert {c["id"] for c in copies.of_title("tvmaze:1")} == {keep, s1, s2}


def test_revive_spot_brings_back_a_films_displaced_siblings_by_title(f2):
    from rewind.store import connect
    f2.film("tmdb-film:1")
    keep = f2.place("tmdb-film:1", f2.file("a", "a.mp4", kind="film"), how="film", checks=STRONG)
    sib = f2.place("tmdb-film:1", f2.file("b", "a.mp4", kind="film"), how="film", checks=WEAK)
    _displace(f2, keep, [sib])
    conn = connect.connection()
    _episode_id, title_id = copies.spot_of(conn, keep)
    with connect.transaction() as tx:
        assert copies.revive_spot(tx, title_id=title_id, exclude_ids={keep}) == [sib]
    assert {c["id"] for c in copies.of_title("tmdb-film:1")} == {keep, sib}


def test_revive_spot_needs_exactly_one_spot_key(f2):
    from rewind.store import connect
    with connect.transaction() as tx:
        with pytest.raises(ValueError, match="exactly one"):
            copies.revive_spot(tx, episode_id=1, title_id=1)
        with pytest.raises(ValueError, match="exactly one"):
            copies.revive_spot(tx)


def test_revive_spot_is_a_no_op_when_nothing_is_displaced(f2):
    from rewind.store import connect
    f2.show(episodes=[(1, 1)])
    keep = f2.place("tvmaze:1", f2.file("a", "a.mp4"), 1, 1, checks=STRONG)
    conn = connect.connection()
    episode_id, _title_id = copies.spot_of(conn, keep)
    with connect.transaction() as tx:
        assert copies.revive_spot(tx, episode_id=episode_id) == []
    assert [c["id"] for c in copies.of_title("tvmaze:1")] == [keep]


def test_revive_spot_skips_a_sibling_that_would_clash_on_copies_once(f2):
    """A displaced copy whose exact (media_file_id, spot) a live copy already holds is skipped, not errored (R1.3).
    The `copies_once` index includes media_file_id, so two rows of the same file in the same (title, episode,
    season, start) can never both exist and a clash never arises from consolidation (siblings are distinct files) —
    this is a guard. We build the one case the index allows: the SAME file in the same episode at two different
    `start_s` (a whole-file copy and a segment), so two index entries exist. Displace both, then revive: neither
    clashes (their start_s differ), so both come back; and the guard, given a live copy of a (file, spot), would
    skip a displaced duplicate of it rather than clash. Here we assert revive brings back both distinct rows and
    raises nothing."""
    from rewind.store import connect
    f2.show(episodes=[(1, 1)])
    key = f2.file("a", "a.mp4")
    keeper = f2.place("tvmaze:1", f2.file("k", "k.mp4"), 1, 1, checks=STRONG)
    whole = f2.place("tvmaze:1", key, 1, 1, checks=WEAK)                      # same file, start_s NULL
    segment = f2.place("tvmaze:1", key, 1, 1, start_s=10.0, end_s=40.0, checks=WEAK)   # same file, start_s 10
    _displace(f2, keeper, [whole, segment])
    assert [c["id"] for c in copies.of_title("tvmaze:1")] == [keeper]
    episode_id, _title_id = copies.spot_of(connect.connection(), keeper)
    with connect.transaction() as tx:                                        # no clash: start_s differs; no error
        revived = copies.revive_spot(tx, episode_id=episode_id, exclude_ids={keeper})
    assert revived == sorted([whole, segment])
    assert {c["id"] for c in copies.of_title("tvmaze:1")} == {keeper, whole, segment}


def test_spot_of_and_live_copies_of_file(f2):
    from rewind.store import connect
    f2.show(episodes=[(1, 1)])
    key = f2.file("a", "a.mp4")
    cid = f2.place("tvmaze:1", key, 1, 1)
    episode_id, title_id = copies.spot_of(connect.connection(), cid)
    assert episode_id is not None and title_id is not None
    assert copies.live_copies_of_file(key) == [(cid, episode_id, title_id)]
    with pytest.raises(KeyError, match="no copy 999"):
        copies.spot_of(connect.connection(), 999)


def test_mark_wrong_excludes_a_copy_from_the_pick_and_availability_but_keeps_the_row(f2):
    f2.show(episodes=[(1, 1)])
    key = f2.file("a", "a.mp4")
    cid = f2.place("tvmaze:1", key, 1, 1, checks=STRONG)
    assert _pick_of("tvmaze:1")[(1, 1)]["item"] == "a/a.mp4"
    assert availability.of_titles(["tvmaze:1"])["tvmaze:1"]["available"] is True
    copies.mark_wrong(cid, "wrong episode")
    assert copies.of_title("tvmaze:1")[0]["wrong_reason"] == "wrong episode"   # the row stays
    assert _pick_of("tvmaze:1")[(1, 1)] is None                                # gone from the pick
    assert availability.of_titles(["tvmaze:1"])["tvmaze:1"]["available"] is False
    copies.clear_wrong(cid)
    assert availability.of_titles(["tvmaze:1"])["tvmaze:1"]["available"] is True   # reversible
    with pytest.raises(KeyError, match="no copy 999"):
        copies.mark_wrong(999, "x")


def test_a_wrong_mark_does_not_touch_the_same_files_copies_on_other_titles(f2):
    """The mark is per-copy (R2.1): the same file placed on two titles, one marked wrong, leaves the other title's
    copy usable and available. (The placements are keyed by file, so availability — a per-title view — is the
    read that distinguishes the two copies, as the schedule/site ultimately do per title.)"""
    f2.show("tvmaze:1", "Show One", episodes=[(1, 1)])
    f2.show("tvmaze:2", "Show Two", episodes=[(1, 1)])
    key = f2.file("a", "a.mp4")
    one = f2.place("tvmaze:1", key, 1, 1, checks=STRONG)
    two = f2.place("tvmaze:2", key, 1, 1, checks=STRONG)
    copies.mark_wrong(one, "wrong for show one")
    assert copies.of_title("tvmaze:1")[0]["wrong_reason"] == "wrong for show one"
    assert copies.of_title("tvmaze:2")[0]["wrong_reason"] is None               # the other copy is untouched
    assert copies._usable(copies.of_title("tvmaze:1")[0]) is False
    assert copies._usable(copies.of_title("tvmaze:2")[0]) is True
    assert availability.of_titles(["tvmaze:1"])["tvmaze:1"]["available"] is False   # dropped for show one
    assert availability.of_titles(["tvmaze:2"])["tvmaze:2"]["available"] is True    # still available for show two
    assert two in [c["id"] for c in copies.of_title("tvmaze:2")]


def test_a_broken_but_playable_copy_is_no_longer_picked(f2):
    """R3: a file marked broken but still `playable` must drop out of the pick, not only availability."""
    f2.show(episodes=[(1, 1)])
    good = f2.file("g", "g.mp4", playable=True)
    bad = f2.file("b", "b.mp4", playable=True)
    f2.place("tvmaze:1", good, 1, 1, checks=WEAK)
    f2.place("tvmaze:1", bad, 1, 1, checks=STRONG)        # would outrank the good one on confidence
    assert _pick_of("tvmaze:1")[(1, 1)]["item"] == "b/b.mp4"   # before: the strong (broken-to-be) copy
    archive.mark_broken(bad, "no picture")
    assert _pick_of("tvmaze:1")[(1, 1)]["item"] == "g/g.mp4"   # broken drops out, the good copy is picked
    # A broken-only spot: the pick returns None (consistent with the usable_copies view).
    f2.show("tvmaze:2", "Only Broken", episodes=[(1, 1)])
    only = f2.file("x", "x.mp4", playable=True)
    f2.place("tvmaze:2", only, 1, 1, checks=STRONG)
    archive.mark_broken(only, "dead")
    assert _pick_of("tvmaze:2")[(1, 1)] is None
