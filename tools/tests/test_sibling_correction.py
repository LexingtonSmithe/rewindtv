"""Migration 13 (legacy-sibling-check): the sibling check run over the imported copies, which came across with no
family. On temp databases only, from cached searches; no network, nothing touches the live database or reports/."""
import io
import sqlite3

from f2_fixtures import PLACE

from rewind.library.steps import sibling_correction
from rewind.services.migrate_schema import HOOKS
from rewind.store import caches, connect, copies, migrations, titles

LEGACY = {**PLACE, "place": "legacy"}


def _bill(f2):
    """The Bill, its searches cached (The Bill Dana Show a TVmaze series, "The Bill: Target" a TMDB film), and its
    imported copies: a Dana Show upload on S1E2 displacing a real one, a real "Moving Target" on S1E1, the Target
    film unplaced, and a Dana Show copy placed by the new pipeline (not imported)."""
    title = f2.show("tvmaze:1", "The Bill")
    title["episodes"][0]["title"] = "Moving Target (1)"
    titles.save(title)
    caches.web_cache_put("tvmaze:/search/shows?q=The+Bill", [
        {"id": 1, "name": "The Bill", "premiered": "1984-10-16"},
        {"id": 2, "name": "The Bill Dana Show", "premiered": "1963-09-22", "ended": "1965-01-17"}])
    caches.web_cache_put("tmdb:/search/movie?query=The+Bill", [
        {"id": 9, "title": "The Bill: Target", "original_title": "", "release_date": "2008-01-01"}])
    ids = {
        "dana": f2.place("tvmaze:1", f2.file("dana", "The Bill Dana Show S01E02 The Hypnotist.mp4"), 1, 2,
                         stamps=LEGACY),
        "real": f2.place("tvmaze:1", f2.file("real", "The Bill S01E02.mp4"), 1, 2, stamps=LEGACY),
        "target": f2.place("tvmaze:1", f2.file("tgt", "Copy of 23x82 - Moving Target - Part 1.mp4"), 1, 1,
                           stamps=LEGACY),
        "film": f2.place("tvmaze:1", f2.file("film", "The Bill: Target (2008).mp4"), how="none", stamps=LEGACY),
        "new": f2.place("tvmaze:1", f2.file("new", "The Bill Dana Show S01E03.mp4"), 1, 3),
    }
    with connect.transaction() as conn:
        copies.displace_extras(conn, ids["dana"], [ids["real"]])   # the import's consolidation kept the Dana copy
    return ids


def _state(path):
    with sqlite3.connect(path) as raw:
        return {cid: (wrong, replaced) for cid, wrong, replaced in
                raw.execute("SELECT id, wrong_reason, replaced_by FROM copies")}


def test_only_an_imported_copy_naming_a_tvmaze_sibling_is_found(f2):
    ids = _bill(f2)
    marked, uncached = sibling_correction.found(connect.connection())
    assert [(m["id"], m["sibling"], m["live"]) for m in marked] == [(ids["dana"], "The Bill Dana Show", True)]
    assert uncached == 0


def test_migration_13_plans_then_marks_wrong_and_revives_the_real_copy(f2):
    from rewind.config import DATABASE
    ids = _bill(f2)
    path = DATABASE.path
    connect.close()
    with sqlite3.connect(path) as raw:
        raw.execute("DELETE FROM schema_migrations WHERE number = 13")
    connect._checked.clear()

    out = io.StringIO()
    assert migrations.migrate_schema(path, show_plan=True, out=out, hooks=HOOKS) == []   # --plan writes nothing
    plan = out.getvalue()
    assert "1 imported copies" in plan and "The Bill <- The Bill Dana Show: 1 (1)" in plan
    connect._checked.clear()
    assert _state(path)[ids["dana"]] == (None, None)

    assert migrations.migrate_schema(path, yes=True, out=out, hooks=HOOKS) == [13]
    connect.close()
    connect._checked.clear()
    state = _state(path)
    assert state[ids["dana"]] == ("another series: The Bill Dana Show", None)
    assert state[ids["real"]] == (None, None)                    # revived: the pick has a real copy again
    for kept in ("target", "film", "new"):                       # its own episode, a film sibling, not imported
        assert state[ids[kept]][0] is None
    log = sibling_correction.MARKED_LOG.read_text(encoding="utf-8").splitlines()
    assert log[1].split("\t")[0] == str(ids["dana"]) and log[1].split("\t")[-1] == str(ids["real"])


def test_the_apply_is_idempotent_and_held_siblings_are_left(f2, monkeypatch):
    _bill(f2)
    conn = connect.connection()
    monkeypatch.setattr(sibling_correction, "HELD", {("tvmaze:1", "The Bill Dana Show")})
    assert sibling_correction.found(conn)[0] == []
    monkeypatch.setattr(sibling_correction, "HELD", set())
    conn.execute("BEGIN")
    assert sibling_correction.apply_sibling_check(conn) == (1, 1)
    assert sibling_correction.apply_sibling_check(conn) == (0, 0)    # a marked copy isn't found again
    conn.execute("COMMIT")


def test_a_spot_that_still_has_a_live_copy_revives_nothing(f2):
    ids = _bill(f2)
    other = f2.place("tvmaze:1", f2.file("other", "The Bill 1x2.mp4"), 1, 2, stamps=LEGACY)   # a second live copy
    conn = connect.connection()
    conn.execute("BEGIN")
    assert sibling_correction.apply_sibling_check(conn) == (1, 0)
    conn.execute("COMMIT")
    assert conn.execute("SELECT replaced_by FROM copies WHERE id = ?", (ids["real"],)).fetchone() == (ids["dana"],)
    assert conn.execute("SELECT wrong_reason FROM copies WHERE id = ?", (other,)).fetchone() == (None,)
