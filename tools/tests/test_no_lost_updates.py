"""No lost updates (write-lock R3): with the run-long lock gone, a writer that reads a title, waits on the network and
saves it must not write back the title as it was before the wait. `tag` and the back office's `save_one` on a held
show read it again inside their save."""
# ruff: noqa: F811 (`web` is test_link_request_service's fixture, imported to be used as one)
from test_link_request_service import HAND, req, web  # noqa: F401

from rewind.library.link_requests import Spot
from rewind.library.steps import tag
from rewind.services import link_request
from rewind.store import titles


def add_episode(key, season, number):
    """Another writer adds an episode (no copy yet) to a stored show."""
    t = titles.title(key)
    titles.save({**t, "episodes": [*t["episodes"], {"season_number": season, "episode_number": number,
                                                   "title": "Added meanwhile", "aired": None, "tvmaze_id": None,
                                                   "special": False, "special_listed": False}]})


def episodes(key):
    return [(e["season_number"], e["episode_number"]) for e in titles.title(key)["episodes"]]


def test_an_episode_added_while_tag_waits_on_the_network_is_kept(f2, monkeypatch):
    f2.show(episodes=((1, 1), (1, 2)))

    def gather(title):   # (the network wait: another writer adds an episode meanwhile)
        add_episode("tvmaze:1", 1, 3)
        return {"details": {}, "tvmaze": {}, "programme": {}}

    monkeypatch.setattr(tag, "gather", gather)
    tag.tag_stored("tvmaze:1", hand_map={})
    assert episodes("tvmaze:1") == [(1, 1), (1, 2), (1, 3)]
    assert titles.title("tvmaze:1")["labels"] is not None   # (and it was tagged)


def test_tag_still_tags_as_before_when_nothing_changes(f2):
    f2.show(episodes=((1, 1),))
    got = tag.tag_stored("tvmaze:1", gathered={"details": {}, "tvmaze": {}, "programme": {}}, hand_map={})
    assert got["stamps"]["tag"] == tag.TAG_VERSION and episodes("tvmaze:1") == [(1, 1)]


def test_an_episode_added_while_save_one_waits_on_the_network_is_kept(web, monkeypatch):
    first = link_request.save_one(req("red-dwarf-s01e02", kind="show", title="Crystal Tipps and Alistair",
                                      spot=Spot(season=1, episode=3), labels=HAND), {})
    key = first.title_key
    real_build = link_request.build

    def build(request, hand):   # (the network wait, then another writer adds an episode)
        built = real_build(request, hand)
        add_episode(key, 2, 1)
        return built

    monkeypatch.setattr(link_request, "build", build)
    again = link_request.save_one(req("hook-1991", kind="show", title="Crystal Tipps and Alistair",
                                      spot=Spot(season=1, episode=4), labels=HAND), {})
    assert again.spot == (1, 4)
    assert episodes(key) == [(1, 3), (1, 4), (2, 1)]
