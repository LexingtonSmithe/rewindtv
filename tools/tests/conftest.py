import pytest

from rewind.text import norm


def make_prog(name, start, end, kids=False, channel="ITV"):
    """A programme as load_programmes gives it: `norm` padded with spaces for whole-word matching."""
    return {"name": name, "norm": f" {norm(name)} ", "start": start, "end": end, "kids": kids, "channel": channel}


@pytest.fixture
def prog():
    return make_prog


@pytest.fixture(autouse=True)
def nothing_written_outside(tmp_path, monkeypatch):
    """Every test's reports and catalogue page data go to its own folder, never reports/ or web/public/."""
    from rewind import match_report, missing_report, request, site_catalogue, tag_report

    for module in (match_report, missing_report, tag_report):
        monkeypatch.setattr(module, "REPORTS", tmp_path / "reports")
    monkeypatch.setattr(site_catalogue, "OUT", tmp_path / "public")
    monkeypatch.setattr(request, "DIVERT_FILE", tmp_path / "requests_unresolved.txt")
    monkeypatch.setattr(request, "CONFIRM_FILE", tmp_path / "requests_resolved_check.txt")


@pytest.fixture
def database(tmp_path, monkeypatch):
    """A fresh, empty database for the test, instead of the real one."""
    from rewind.config import DATABASE

    monkeypatch.setattr(DATABASE, "path", tmp_path / "test.db")
    return DATABASE.path
