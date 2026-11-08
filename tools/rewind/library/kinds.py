"""Which kinds of title have episodes (link-request design 11).

A show and an event both have seasons and episodes: completeness, episode lists, the episode choice, the schedule's
queues and the catalogue's episode groups are theirs. Only a show is a TV series with a TVmaze listing: resolving,
tag's TVmaze gathering, enrich and the Wikipedia seed still ask `kind == "show"`.
(store/titles.py keeps its own copy of EPISODIC: the store reaches nothing above it.)
"""

EPISODIC = ("show", "event")


def episodic(kind):
    """Whether a title of this kind has episodes."""
    return kind in EPISODIC
