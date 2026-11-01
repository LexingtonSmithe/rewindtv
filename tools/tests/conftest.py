import pytest

from rewind.text import norm


def make_prog(name, start, end, kids=False, channel="ITV"):
    """A programme as load_programmes gives it: `norm` padded with spaces for whole-word matching."""
    return {"name": name, "norm": f" {norm(name)} ", "start": start, "end": end, "kids": kids, "channel": channel}


@pytest.fixture
def prog():
    return make_prog
