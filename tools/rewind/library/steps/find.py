"""Finding candidate uploads for a named title: one polite search of archive.org by its name. The way in for a
requested title; the later kinds (recurring events, segments, adverts, discovery) supply their own and reuse the
steps after it (screen, classify, place)."""
from ..programme_match import programme_search
from ..text import norm


def request_prog(name):
    """A search / classify seed for a requested name. `profile` marks it as asked for by name, so the search and the
    classifier use the looser rules for it (any decent copy, short cartoons and DVD rips included); it carries no
    channel: a requested title's home is decided by its tags."""
    return {"name": name, "show": name, "norm": f" {norm(name)} ", "profile": "request",
            "number": 0, "channel": None, "start": 1900, "end": 2005, "years": (1900, 2005), "kids": False}


def find(name):
    """The archive.org identifiers of uploads that may be copies of `name`, in order (programme_search pauses between
    requests and retries a 429)."""
    return sorted(programme_search([request_prog(name)]))
