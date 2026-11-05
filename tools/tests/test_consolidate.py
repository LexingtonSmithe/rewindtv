"""Copy consolidation (title-matching R3.5, R4): the one-copy-per-spot rule applied to the imported backlog, the
evidence half of data-changing migration 8. The keeper is the schedule/site pick; the extras are displaced, never
dropped, and the displaced ids are logged so the correction is reversible. On temp databases only; no network,
nothing touches the live database or the real reports/."""
import io
import sqlite3

from rewind.library import copies as pick_copies
from rewind.library.steps import consolidate
from rewind.services.migrate_schema import HOOKS
from rewind.store import archive, connect, copies, migrations, schema

AGREE = [{"check": "placing", "result": "agrees", "detail": "numbers"},
         {"check": "runtime", "result": "agrees", "detail": None},
         {"check": "date", "result": "agrees", "detail": None},
         {"check": "number", "result": "agrees", "detail": None}]
WEAK = [{"check": "placing", "result": "agrees", "detail": "numbers"}]


def _file(f2, n, **fields):
    """A playable file `<n>.mp4` under its own item (so each copy of a spot is a distinct file)."""
    return f2.file(f"up{n}", f"{n}.mp4", playable=True, **fields)


def test_keeper_is_the_pick_for_a_multi_copy_episode(f2):
    f2.show("tvmaze:1", "Red Dwarf", episodes=[(1, 1)])
    strong = f2.place("tvmaze:1", _file(f2, "a"), 1, 1, checks=AGREE)
    weak = f2.place("tvmaze:1", _file(f2, "b"), 1, 1, checks=WEAK)
    conn = connect.connection()
    [(spot, spot_copies)] = copies.multi_copy_spots(conn)
    assert spot[0] == "episode"
    # The keeper matches library.copies.pick over the same copies (the schedule/site choice, R4).
    assert consolidate.keeper(spot_copies)["id"] == pick_copies.pick(spot_copies)["id"] == strong
    plan = consolidate.plan_rows(conn)
    assert plan == {strong: [weak]}


def test_keeper_is_the_pick_for_a_multi_copy_film(f2):
    f2.film("tmdb:1", "Hook")
    strong = f2.place("tmdb:1", _file(f2, "a"), how="film", checks=AGREE)
    weak = f2.place("tmdb:1", _file(f2, "b"), how="film", checks=WEAK)
    conn = connect.connection()
    [(spot, spot_copies)] = copies.multi_copy_spots(conn)
    assert spot[0] == "film"
    assert consolidate.keeper(spot_copies)["id"] == pick_copies.pick(spot_copies)["id"] == strong
    assert consolidate.plan_rows(conn) == {strong: [weak]}


def test_a_tie_yields_one_deterministic_keeper(f2):
    """Two copies with the same rank: the crc32 coin flip on the file key settles it, and the same copy wins every
    run. The keeper is still library.copies.pick's choice."""
    f2.show("tvmaze:1", "Red Dwarf", episodes=[(1, 1)])
    a = f2.place("tvmaze:1", _file(f2, "a"), 1, 1, checks=AGREE)
    b = f2.place("tvmaze:1", _file(f2, "b"), 1, 1, checks=AGREE)
    conn = connect.connection()
    [(_spot, spot_copies)] = copies.multi_copy_spots(conn)
    kept = consolidate.keeper(spot_copies)
    assert kept["id"] in (a, b)
    assert kept["id"] == pick_copies.pick(spot_copies)["id"]                 # same as the pick
    assert consolidate.keeper(list(reversed(spot_copies)))["id"] == kept["id"]   # order-independent


def test_a_broken_file_is_not_kept_when_a_usable_copy_exists(f2):
    """Consolidation treats a broken file as unusable (as the usable_copies view does), so the keeper is the usable
    copy even if the broken one would otherwise win on rank."""
    f2.show("tvmaze:1", "Red Dwarf", episodes=[(1, 1)])
    broken = f2.place("tvmaze:1", _file(f2, "a"), 1, 1, checks=AGREE)   # strongest, but its file is broken
    archive.mark_broken(("upa", "a.mp4"), "404")
    usable = f2.place("tvmaze:1", _file(f2, "b"), 1, 1, checks=WEAK)
    conn = connect.connection()
    [(_spot, spot_copies)] = copies.multi_copy_spots(conn)
    assert consolidate.keeper(spot_copies)["id"] == usable                 # the broken one is skipped
    # A broken-only spot keeps its broken copy (nothing else exists) — the degraded state the schedule shows.
    only = [c for c in spot_copies if c["id"] == broken]
    assert consolidate.keeper(only)["id"] == broken


def _consolidate_db(path):
    """Build a catalogue through the owners (fresh f2 at LATEST), then rewind the record so migration 8 is pending
    again with the data in place — the state after the import, before consolidation."""
    connect.close()
    with sqlite3.connect(path) as raw:
        raw.execute("DELETE FROM schema_migrations WHERE number = 8")
        raw.commit()
    connect._checked.clear()


def test_apply_displaces_extras_and_the_undo_restores_them(f2, tmp_path):
    from rewind.config import DATABASE
    f2.show("tvmaze:1", "Red Dwarf", episodes=[(1, 1)])
    keep = f2.place("tvmaze:1", _file(f2, "a"), 1, 1, checks=AGREE)
    drop1 = f2.place("tvmaze:1", _file(f2, "b"), 1, 1, checks=WEAK)
    drop2 = f2.place("tvmaze:1", _file(f2, "c"), 1, 1, checks=WEAK)
    path = DATABASE.path
    _consolidate_db(path)

    out = io.StringIO()
    assert migrations.migrate_schema(path, show_plan=True, out=out, hooks=HOOKS) == []   # --plan shows, writes nothing
    assert "episode spots" in out.getvalue()
    connect._checked.clear()
    with sqlite3.connect(path) as raw:
        assert raw.execute("SELECT COUNT(*) FROM copies WHERE replaced_by IS NOT NULL").fetchone() == (0,)

    assert migrations.migrate_schema(path, yes=True, out=out, hooks=HOOKS) == [8]        # --yes runs it
    connect.close()
    connect._checked.clear()
    kept = copies.of_title("tvmaze:1")                       # the live reads now show one copy
    assert [c["id"] for c in kept] == [keep]
    with sqlite3.connect(path) as raw:
        assert dict(raw.execute("SELECT id, replaced_by FROM copies ORDER BY id")) == {
            keep: None, drop1: keep, drop2: keep}

    # The log names every displaced id against its keeper, so the undo is scoped to this correction.
    log = consolidate.DISPLACED_LOG.read_text(encoding="utf-8").splitlines()
    logged = {int(line.split("\t")[1]) for line in log[1:]}
    assert logged == {drop1, drop2}
    with sqlite3.connect(path) as raw:
        raw.execute(f"UPDATE copies SET replaced_by = NULL WHERE id IN ({','.join('?' * len(logged))})", list(logged))
        raw.commit()
    connect.close()
    connect._checked.clear()
    assert {c["id"] for c in copies.of_title("tvmaze:1")} == {keep, drop1, drop2}   # all three live again


def test_unplaced_show_copies_and_segments_are_left_untouched(f2):
    """Two copies of a show placed on no episode (episode_id IS NULL) and two segment copies are not consolidated —
    they are for request --source recheck, not a backlog collapse."""
    f2.show("tvmaze:1", "Crossroads", episodes=[(1, 1)])
    f2.place("tvmaze:1", _file(f2, "a"), how="none")    # no episode: an unplaced show copy
    f2.place("tvmaze:1", _file(f2, "b"), how="none")
    f2.segment("name:seg", "ITV night")
    f2.place("name:seg", _file(f2, "c"), how="segment")
    f2.place("name:seg", _file(f2, "d"), how="segment")
    conn = connect.connection()
    assert copies.multi_copy_spots(conn) == []            # nothing in scope
    assert consolidate.plan_rows(conn) == {}
    assert consolidate.apply_consolidate(conn) == 0
    assert conn.execute("SELECT COUNT(*) FROM copies WHERE replaced_by IS NOT NULL").fetchone() == (0,)


def test_a_fresh_database_records_migration_8_without_displacing(tmp_path):
    path = tmp_path / "fresh.db"
    schema.open_new(path).close()
    with sqlite3.connect(path) as raw:
        assert 8 in migrations.applied(raw)                 # recorded, not run
        assert raw.execute("SELECT COUNT(*) FROM copies WHERE replaced_by IS NOT NULL").fetchone() == (0,)


def test_the_apply_is_idempotent(f2):
    f2.show("tvmaze:1", "Red Dwarf", episodes=[(1, 1)])
    f2.place("tvmaze:1", _file(f2, "a"), 1, 1, checks=AGREE)
    f2.place("tvmaze:1", _file(f2, "b"), 1, 1, checks=WEAK)
    conn = connect.connection()
    conn.execute("BEGIN")
    assert consolidate.apply_consolidate(conn) == 1
    assert consolidate.apply_consolidate(conn) == 0        # a re-run displaces nothing
    conn.execute("COMMIT")
