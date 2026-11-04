"""catalogue/ holds only hand-owned inputs; tools never write there (foundations R5.1, R5.2, R17.2). Every test runs
under the guard in conftest; these run the tools' write paths on purpose, and check the guard itself catches a write."""
import json

import pytest
from catalogue_guard import CatalogueWritten

from rewind.config import ROOT
from rewind.services import viewer_reports as reports
from rewind.store import archive
from rewind.store import viewer_reports as kept

CATALOGUE = ROOT / "catalogue"


def test_the_guard_catches_a_write_under_catalogue():
    with pytest.raises(CatalogueWritten):
        (CATALOGUE / "lists" / "favourites.json").write_text("[]", encoding="utf-8")
    with pytest.raises(CatalogueWritten):
        open(CATALOGUE / "new.txt", "a", encoding="utf-8")
    with pytest.raises(CatalogueWritten):
        (CATALOGUE / "corrections" / "uploads.json").unlink()
    assert json.loads((CATALOGUE / "lists" / "favourites.json").read_text(encoding="utf-8")) == ["Red Dwarf"]


def test_the_services_write_to_reports_never_to_catalogue():
    """Where the services put what they write, as they stand (not as conftest moves them for a test): in
    reports/function_reports/ (R5.2, R5.3), and what the owner asked for in reports/user_reports/."""
    import subprocess
    import sys
    from pathlib import Path
    code = ("import sys; sys.path.insert(0, sys.argv[1]);"
            "from rewind.services import data_reports, link_check, loudness, request, viewer_reports as reports;"
            "print(request.DIVERT_FILE, request.CONFIRM_FILE, request.TIMINGS_FILE, request.SCREENED_FILE,"
            " request.SEARCHES_FILE, link_check.LOST_FILE, link_check.TIMINGS_FILE, loudness.REPORT,"
            " reports.REPORTS_DIR / 'function_reports' / 'reports.html', data_reports.USER_REPORTS, sep='\\n')")
    out = subprocess.run([sys.executable, "-c", code, str(Path(__file__).resolve().parent.parent)],
                         capture_output=True, text=True, check=True).stdout.split("\n")
    paths = [Path(line) for line in out if line.strip()]
    assert len(paths) == 10
    assert {p.parent for p in paths[:9]} == {ROOT / "reports" / "function_reports"}
    assert paths[9] == ROOT / "reports" / "user_reports"


def test_viewer_reports_mark_the_database_and_leave_the_corrections_alone(f2, monkeypatch):
    """`viewer-reports` acts on a broken and an NSFW report: the marks go to the files in the database, and nothing
    is written under catalogue/ (R5.4: the guard fails the test if it is)."""
    for name in ("gone", "rude"):
        f2.file(name, "a.mp4", duration=1800.0)
    monkeypatch.setattr(reports, "verify_broken", lambda t: ("broken", "archive.org answers 404"))
    crowd = [{"n": n, "id": who, "file": "a.mp4", "profile": "preset_0", "channel": 3, "report": why,
              "video_timestamp": 60, "report_timestamp": "2026-11-02T12:00:00Z", "reporter": f"v{n}"}
             for who, why, first in (("gone", "broken:never_loads", 1), ("rude", "nsfw:nudity", 100))
             for n in range(first, first + reports.AUTO_AFTER + 1)]
    kept.save_reports(crowd)
    reports.process_reports(do_pull=False)
    assert archive.file("gone", "a.mp4")["broken"] and archive.file("rude", "a.mp4")["nsfw"] is True
    assert (reports.REPORTS_DIR / "function_reports" / "reports.html").exists()
