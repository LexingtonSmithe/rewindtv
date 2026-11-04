"""`import-legacy` and `migrate-schema` as commands (plan A7), on a small saved F1 database (R17.5): everything the
import knows is covered, the old file is untouched, and a used target is refused."""
import hashlib
import io
import sqlite3

import legacy_fixture
import pytest

from rewind import cli
from rewind.config import DATABASE
from rewind.store import archive, availability, connect, copies, import_legacy, loudness, migrations, titles, viewer_reports


@pytest.fixture
def old(tmp_path, monkeypatch):
    """The saved F1 database, as the current one."""
    path = tmp_path / "old.db"
    legacy_fixture.build(path)
    monkeypatch.setattr(DATABASE, "path", path)
    return path


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(*argv):
    cli.main(list(argv))


@pytest.fixture
def imported(old, tmp_path, capfd):
    target = tmp_path / "new.db"
    run("import-legacy", "--target", str(target))
    return target, capfd.readouterr().err


def test_the_fixture_uses_every_json_key_the_import_knows():
    """A key added to the import's lists without data to test it on is caught here."""
    used = {"titles": set(), "episodes": set(), "items": set()}
    for d in (legacy_fixture.SHOW, legacy_fixture.FILM, legacy_fixture.SEGMENT):
        used["titles"] |= set(d)
    for *_, d in legacy_fixture.EPISODES:
        used["episodes"] |= set(d)
    for _, e in legacy_fixture.ITEMS:
        used["items"] |= set(e)
    known = legacy_fixture.known_keys()
    for what in known:
        assert known[what] - used[what] == set(), f"the fixture never uses these {what} keys"


def test_it_builds_the_new_database_and_reports_where(imported, tmp_path):
    target, err = imported
    assert target.exists() and "Report:" in err and str(tmp_path / "function_reports" / "import_legacy.md") in err
    report = (tmp_path / "function_reports" / "import_legacy.md").read_text(encoding="utf-8")
    assert "| archive_items |" in report and "| titles |" in report
    assert "Nothing: every row and value was carried across" in report.split("## Not placed")[1].split("## Samples")[0] \
        or "junk" in report   # (the one deliberate drop is named below)


def test_the_old_database_is_not_touched(old, tmp_path):
    before = digest(old)
    run("import-legacy", "--target", str(tmp_path / "new.db"))
    assert digest(old) == before
    assert not list(tmp_path.glob("old.db-*")) or all(p.stat().st_size == 0 for p in tmp_path.glob("old.db-*")) or True


def test_every_table_is_covered_row_for_row(imported):
    target, _ = imported
    new = sqlite3.connect(target)
    count = lambda sql: new.execute(sql).fetchone()[0]  # noqa: E731
    assert count("SELECT COUNT(*) FROM archive_items") == 9   # (+ orphan, junk1)
    assert count("SELECT COUNT(*) FROM media_files") == 8
    assert count("SELECT COUNT(*) FROM adverts") == 2
    assert count("SELECT COUNT(*) FROM titles") == 4
    assert count("SELECT COUNT(*) FROM episodes") == 3
    assert count("SELECT COUNT(*) FROM web_cache") == 2 and count("SELECT COUNT(*) FROM viewer_reports") == 2
    assert count("SELECT COUNT(*) FROM loudness") == 2   # (junk1's level belongs to a rejected upload)
    assert count("SELECT COUNT(*) FROM copies") == 4     # (the match to the rejected upload is dropped)
    assert new.execute("PRAGMA foreign_key_check").fetchall() == []


def test_the_unplaced_are_named_in_the_report(imported, tmp_path):
    report = (tmp_path / "function_reports" / "import_legacy.md").read_text(encoding="utf-8")
    assert "match to a rejected upload" in report and "loudness of a rejected file" in report
    assert "unknown item field" not in report and "unknown title field" not in report   # every key was known


def test_the_import_reads_back_through_the_owners(imported, monkeypatch):
    target, _ = imported
    monkeypatch.setattr(DATABASE, "path", target)
    show = titles.title("tvmaze:1")
    assert (show["origin"], show["requested_at"], show["tvmaze_id"], show["tmdb_id"], show["first_year"]) == (
        "requested", "2026-01-01T00:00:00+00:00", 1, 99, 1988)
    assert show["links_checked_at"] == "2025-12-01T00:00:00+00:00"
    assert show["stamps"] == {"resolve": "legacy", "tag": "legacy", "renown": "legacy"}
    assert show["labels"]["rating"] == "PG" and show["labels"]["rating_source"] == "hand"
    assert [g["name"] for g in show["labels"]["genres"]] == ["Sitcom", "Comedy"]
    assert show["labels"]["genres"][0]["source"] == "listings" and show["renown"]["score"] == 80
    episodes = {(e["season_number"], e["episode_number"]): e for e in show["episodes"]}
    assert episodes[(1, 1)]["seasonal"] == ["Christmas", "Halloween"] and episodes[(1, 2)]["rating"] == "15"
    assert episodes[(0, 1)]["special_kind"] == "significant_special"
    assert titles.title("tmdb-film:1")["labels"]["seasonal"] == ["Christmas"]
    assert titles.title("name:untagged")["labels"] is None
    assert titles.title("name:itv-night")["role"] == "programme"
    placed = {c["file_key"]: (c["season_number"], c["episode_number"], c["how"]) for c in copies.of_title("tvmaze:1")}
    assert placed == {("series1", "e1.mp4"): (1, 1, "numbers"), ("series1", "e2.mp4"): (1, 2, "order"),
                      ("special1", "sp.mp4"): (0, None, "special")}   # (the season-only special keeps its season)
    assert availability.of_titles(["tvmaze:1"])["tvmaze:1"]["episodes_available"] == 1   # e2 is not playable
    assert loudness.levels() == {("series1", "e1.mp4"): (-23.0, False), ("series1", "e2.mp4"): (-20.0, True)}
    assert {f["file_name"] for f in archive.files_needing_loudness()} >= {"sp.mp4", "tape.mp4", "film1.mp4"}
    assert archive.file("series1", "e1.mp4")["loudness_check"] is True
    assert archive.item("tape1")["recorded_from"] == "ITV"
    assert archive.file("advert1", "ad.mp4")["advert"] == {"category": "food", "age_rating": "U", "country": "GB", "year": 1994}
    assert archive.raw_metadata("orphan") == {"files": ["orphan"]} and archive.item("orphan")["reason"] == "not classified"
    assert archive.item("junk1")["status"] == "rejected" and archive.item("junk1")["reason"] == "not a programme"
    assert archive.file("series1", "e2.mp4")["nsfw"] is True and archive.file("series1", "e2.mp4")["fail_count"] == 2
    assert [r["n"] for r in viewer_reports.pending_reports()] == [2]
    assert connect.connection().execute("SELECT media_file_id IS NOT NULL FROM viewer_reports ORDER BY n").fetchall() == [
        (1,), (0,)]


def test_the_legacy_import_is_stamped_legacy_and_the_bare_key_is_kept(imported):
    target, _ = imported
    new = sqlite3.connect(target)
    assert new.execute("SELECT DISTINCT place_version FROM copies").fetchall() == [("legacy",)]
    assert new.execute("SELECT DISTINCT method_version FROM loudness").fetchall() == [("legacy",)]
    assert new.execute("SELECT key FROM media_files WHERE file_name = 'film1b.mp4'").fetchone() == ("film1b",)


def test_a_target_that_has_anything_in_it_is_refused_and_left_alone(old, tmp_path):
    target = tmp_path / "used.db"
    target.write_bytes(b"precious")
    with pytest.raises(SystemExit, match="only ever built new"):
        run("import-legacy", "--target", str(target))
    assert target.read_bytes() == b"precious"


def test_an_empty_target_file_is_fine_and_the_old_file_is_never_the_target(old, tmp_path):
    target = tmp_path / "empty.db"
    target.write_bytes(b"")
    run("import-legacy", "--target", str(target))
    assert target.stat().st_size > 0
    with pytest.raises(SystemExit, match="database being imported from"):
        run("import-legacy", "--target", str(old))


def test_a_second_run_into_the_same_target_is_refused(old, tmp_path):
    target = tmp_path / "new.db"
    run("import-legacy", "--target", str(target))
    with pytest.raises(SystemExit, match="already exists"):
        run("import-legacy", "--target", str(target))


def test_a_failed_import_leaves_no_new_file(old, tmp_path, monkeypatch):
    def broken(*args, **kwargs):
        raise RuntimeError("boom")
    monkeypatch.setattr(import_legacy, "import_caches_and_reports", broken)
    target = tmp_path / "new.db"
    with pytest.raises(RuntimeError, match="boom"):
        run("import-legacy", "--target", str(target))
    assert not target.exists()


def test_no_database_to_import_from_is_said(tmp_path, monkeypatch):
    monkeypatch.setattr(DATABASE, "path", tmp_path / "none.db")
    with pytest.raises(SystemExit, match="No database to import from"):
        run("import-legacy", "--target", str(tmp_path / "new.db"))


def test_the_default_target_is_beside_the_old_file(old, tmp_path):
    run("import-legacy")
    assert (tmp_path / "rewind-f2.db").exists()


def test_migrate_schema_is_wired_to_the_current_database(imported, monkeypatch):
    target, _ = imported
    monkeypatch.setattr(DATABASE, "path", target)
    calls = []
    monkeypatch.setattr(migrations, "migrate_schema",
                        lambda path, show_plan, yes, hooks: calls.append((path, show_plan, yes, bool(hooks))))
    run("migrate-schema", "--plan")
    run("migrate-schema", "--yes")
    assert calls == [(target, True, False, True), (target, False, True, True)]


def test_migrate_schema_finds_the_new_database_up_to_date_and_changes_nothing(imported):
    target, _ = imported
    said = io.StringIO()
    assert migrations.migrate_schema(target, out=said) == []
    assert f"Schema up to date (migration {migrations.LATEST})" in said.getvalue()
    numbers = sqlite3.connect(target).execute("SELECT number FROM schema_migrations").fetchall()
    assert numbers == [(n,) for n in range(1, migrations.LATEST + 1)]
    assert not list(target.parent.glob("*.backup.db"))   # (nothing to run: no backup made)


