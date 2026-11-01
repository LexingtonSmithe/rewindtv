import pytest

from rewind.text import norm


def make_prog(name, start, end, kids=False, channel="ITV"):
    """A programme as load_programmes gives it: `norm` padded with spaces for whole-word matching."""
    return {"name": name, "norm": f" {norm(name)} ", "start": start, "end": end, "kids": kids, "channel": channel}


@pytest.fixture
def prog():
    return make_prog


@pytest.fixture
def database(tmp_path, monkeypatch):
    """A fresh, empty database for the test, instead of the real one."""
    from rewind.config import DATABASE

    monkeypatch.setattr(DATABASE, "path", tmp_path / "test.db")
    return DATABASE.path
