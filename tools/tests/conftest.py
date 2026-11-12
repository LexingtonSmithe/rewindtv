import pytest

from rewind.library.text import norm


def make_prog(name, start, end, kids=False, channel="ITV"):
    """A programme as the hand lists give it: `norm` padded with spaces for whole-word matching."""
    return {"name": name, "norm": f" {norm(name)} ", "start": start, "end": end, "kids": kids, "channel": channel}


@pytest.fixture
def prog():
    return make_prog


@pytest.fixture(scope="session", autouse=True)
def no_network_inside_a_transaction():
    """write-lock R2.1: a source asked (or ffmpeg run) inside a database transaction fails the test."""
    from rewind.store import connect
    connect.GUARD_NETWORK = True
    yield
    connect.GUARD_NETWORK = False


@pytest.fixture(scope="session", autouse=True)
def catalogue_unchanged():
    """catalogue/ is byte-for-byte the same after the whole run as before it (R5.1)."""
    from catalogue_guard import snapshot

    from rewind.config import ROOT
    before = snapshot(ROOT / "catalogue")
    yield
    assert snapshot(ROOT / "catalogue") == before, "a test run changed catalogue/: tools never write there (R5.1)"


@pytest.fixture(autouse=True)
def nothing_written_in_the_catalogue(monkeypatch):
    """Any write under catalogue/ fails the test that made it (R5.1): it holds only hand-owned inputs."""
    from catalogue_guard import install

    from rewind.config import ROOT
    install(monkeypatch, ROOT / "catalogue")


@pytest.fixture(autouse=True)
def nothing_written_outside(tmp_path, monkeypatch):
    """Every test's reports and catalogue page data go to its own folder, never reports/ or web/public/."""
    from rewind.library import change_report, low_confidence_report, matches_report, missing_report, site_catalogue, tag_report
    from rewind.services import data_reports, enrich, link_check, loudness, request, viewer_reports

    monkeypatch.setattr(viewer_reports, "REPORTS_DIR", tmp_path / "reports")
    for module in (change_report, low_confidence_report, matches_report, missing_report, tag_report):
        monkeypatch.setattr(module, "REPORTS", tmp_path / "reports")
    monkeypatch.setattr(data_reports, "USER_REPORTS", tmp_path / "user_reports")
    monkeypatch.setattr(site_catalogue, "OUT", tmp_path / "public")
    monkeypatch.setattr(request, "DIVERT_FILE", tmp_path / "requests_unresolved.txt")
    monkeypatch.setattr(request, "CONFIRM_FILE", tmp_path / "requests_resolved_check.txt")
    monkeypatch.setattr(request, "TIMINGS_FILE", tmp_path / "reports" / "request_timings.tsv")
    monkeypatch.setattr(request, "SCREENED_FILE", tmp_path / "reports" / "request_screened.tsv")
    monkeypatch.setattr(request, "SEARCHES_FILE", tmp_path / "reports" / "request_searches.tsv")
    monkeypatch.setattr(request, "RETIRED_FILE", tmp_path / "reports" / "requests_retired.txt")
    monkeypatch.setattr(link_check, "LOST_FILE", tmp_path / "reports" / "link_check_lost.txt")
    monkeypatch.setattr(link_check, "TIMINGS_FILE", tmp_path / "reports" / "link_check_timings.tsv")
    monkeypatch.setattr(loudness, "REPORT", tmp_path / "reports" / "loudness.md")
    monkeypatch.setattr(enrich, "NOT_FOUND_FILE", tmp_path / "reports" / "enrich_not_found.txt")
    monkeypatch.setattr(enrich, "HELD_FILE", tmp_path / "reports" / "enrich_held.txt")
    monkeypatch.setattr(enrich, "TIMINGS_FILE", tmp_path / "reports" / "enrich_timings.tsv")
    # the channels' schedules (web/public/schedules/): a test that lays a channel out once overwrote preset_1's
    from rewind.services import schedule
    monkeypatch.setattr(schedule, "SCHEDULES", tmp_path / "public" / "schedules")
    monkeypatch.setattr(schedule, "ROOT", tmp_path)   # (it prints where it wrote, relative to this)
    # the video shop's data (web/public/vhs/) and its report
    from rewind.services import vhs_schedule
    monkeypatch.setattr(vhs_schedule, "OUT", tmp_path / "public" / "vhs")
    monkeypatch.setattr(vhs_schedule, "REPORT", tmp_path / "function_reports" / "vhs_schedule.txt")
    from rewind.services import trailers
    monkeypatch.setattr(trailers, "REPORT", tmp_path / "function_reports" / "trailers.txt")
    monkeypatch.setattr(trailers, "RECHECK_REPORT", tmp_path / "function_reports" / "trailers_recheck.txt")
    # uploads.json, read only by migration 22's move: each test's own (absent unless the test writes it), not the real one
    from rewind.library.steps import upload_excludes_import
    monkeypatch.setattr(upload_excludes_import, "UPLOADS_JSON", tmp_path / "uploads.json")
    # import-legacy's report (reports/function_reports/import_legacy.md) goes to the test's own folder too
    from rewind.store import import_legacy
    monkeypatch.setattr(import_legacy, "REPORT_DIR", tmp_path / "function_reports")
    # migration 8's displaced-copies log (reports/function_reports/consolidate_displaced.tsv) goes to the test's own folder
    from rewind.library.steps import consolidate
    monkeypatch.setattr(consolidate, "DISPLACED_LOG", tmp_path / "function_reports" / "consolidate_displaced.tsv")
    # migration 13's log of copies marked wrong (reports/function_reports/sibling_marked_wrong.tsv) likewise
    from rewind.library.steps import sibling_correction
    monkeypatch.setattr(sibling_correction, "MARKED_LOG", tmp_path / "function_reports" / "sibling_marked_wrong.tsv")


@pytest.fixture
def f2(tmp_path, monkeypatch):
    """A fresh F2 database (the new schema, lookups seeded, no data) in the test's folder, pointed at by
    DATABASE.path; with the helpers that put a small catalogue into it through the owners."""
    from f2_fixtures import Catalogue

    from rewind.config import DATABASE
    from rewind.store import connect, schema
    path = tmp_path / "f2.db"
    schema.open_new(path).close()
    monkeypatch.setattr(DATABASE, "path", path)
    yield Catalogue(path)
    connect.close()


@pytest.fixture
def fake_web(f2, monkeypatch):
    """Answers by URL instead of the network; records each URL asked for. No pauses."""
    import io
    import json
    import urllib.error

    from rewind.library.sources import fetch
    asked, answers = [], {}

    def fetch_answer(url, timeout=60):
        asked.append(url)
        for part, answer in answers.items():
            if part in url:
                if isinstance(answer, int):
                    raise urllib.error.HTTPError(url, answer, "error", {}, io.BytesIO(b""))
                return json.loads(json.dumps(answer))
        raise AssertionError(f"unexpected request {url}")

    monkeypatch.setattr(fetch, "fetch_json", fetch_answer)
    monkeypatch.setattr(fetch, "PAUSE", {"tvmaze": 0, "tmdb": 0})
    monkeypatch.setattr(fetch, "tmdb_key", lambda: "SECRET")
    return asked, answers


@pytest.fixture
def database(tmp_path, monkeypatch):
    """A fresh, empty database for the test, instead of the real one."""
    from rewind.config import DATABASE

    monkeypatch.setattr(DATABASE, "path", tmp_path / "test.db")
    return DATABASE.path
