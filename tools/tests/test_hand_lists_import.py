"""Migration 24, the move (retire-hand-lists R2, R4.2): the after-watershed, soaps and news lists into `title_values`,
through the library step migrate-schema is given as a hook. Each listed title must tag as it did with the list."""
import json

import pytest

from rewind.library.steps import hand_lists_import as move
from rewind.library.steps import tag
from rewind.store import connect, title_values
from rewind.store.connect import transaction

NOTHING = {"details": {}, "tvmaze": {}, "programme": {}}


@pytest.fixture
def lists_here(f2, tmp_path, monkeypatch):
    """Three titles the lists name (an unlisted news bulletin, a soap, a late drama) and one they don't."""
    monkeypatch.setattr(tag.listed, "entry_of", lambda title, *a, **k: {})
    f2.show("name:six oclock news", "Six O'Clock News", episodes=((1, 1),), tvmaze_id=None)
    f2.show("tvmaze:793", "EastEnders", episodes=((1, 1),))
    f2.show("tvmaze:746", "Shameless", episodes=((1, 1),))
    f2.show("tvmaze:9", "Blackadder", episodes=((1, 1),))
    folder = tmp_path / "lists"
    folder.mkdir()
    for name, data in {"after_watershed.json": ["Shameless", "Queer as Folk"],
                       "soaps.json": {"BBC One": [{"name": "EastEnders", "start": 1985, "end": 9999}]},
                       "news.json": {"BBC One": ["Six O'Clock News"], "ITV": ["News at Ten"]},
                       "hand_programmes.json": {}}.items():
        (folder / name).write_text(json.dumps(data), encoding="utf-8")
    monkeypatch.setattr(move, "LISTS", folder)
    monkeypatch.setattr(tag, "gather", lambda title: NOTHING)
    return folder


def labels(key):
    with connect.migrating():
        return move.comparable(move._tag(key, NOTHING, {}, title_values.labels_of(key))["labels"])


def run():
    with transaction() as conn:
        return move.apply_move(conn)


def test_the_plan_lists_every_value_and_the_names_not_held_without_writing(lists_here):
    text = move.plan_move(connect.connection())
    assert text.startswith("After the watershed: 1 titles get after_watershed = true.\n  Shameless (tvmaze:746)")
    assert "Six O'Clock News (name:six oclock news): genres+ = [\"News\"]  (from news.json)" in text
    assert "Six O'Clock News (name:six oclock news): first_shown_on = \"BBC One\"" in text
    assert "EastEnders (tvmaze:793): genres+ = [\"Soap\"]  (from soaps.json)" in text
    assert "Named on a list but not held, not moved (2):" in text
    assert "after_watershed.json: Queer as Folk" in text and "news.json: News at Ten" in text
    assert "Every listed title tags as it does today once the values are in." in text
    assert title_values.all_values() == {}


def test_the_move_keeps_every_listed_title_as_it_tagged_with_the_lists(lists_here):
    with connect.migrating():
        before = {k: move.comparable(move._tag(k, NOTHING, move._programme(
            {"key": k, "name": n}, move.list_entries().get(move.name_key(n), (None,))[0], {}), {})["labels"])
            for k, n in (("name:six oclock news", "Six O'Clock News"), ("tvmaze:793", "EastEnders"))}
    assert run() > 0
    assert title_values.of_title("tvmaze:746") == {"after_watershed": True}
    assert title_values.details_of("tvmaze:746")["after_watershed"]["note"] == "from after_watershed.json"
    assert title_values.of_title("tvmaze:9") == {}
    for key, was in before.items():
        assert labels(key) == was   # (tagged now with no list, only the owner's values)
    assert "Soap" in [g for g, _ in labels("tvmaze:793")["genres"]]
    assert labels("name:six oclock news")["first_shown_on"] == "BBC One"


def test_a_second_run_writes_nothing_new(lists_here):
    run()
    held = title_values.all_values()
    assert run() == 0 and title_values.all_values() == held


def test_with_the_lists_gone_the_move_does_nothing(f2, tmp_path, monkeypatch):
    monkeypatch.setattr(move, "LISTS", tmp_path / "gone")
    assert move.plan_move(connect.connection()).startswith("No after-watershed, soaps or news list")
    with transaction() as conn:
        assert move.apply_move(conn) == 0


def test_after_the_watershed_is_a_value_the_owner_can_set(f2):
    from rewind.library import title_values as values
    f2.show("tvmaze:746", "Shameless", episodes=((1, 1),))
    assert values.check("after_watershed", True) is None
    assert values.check("after_watershed", "yes") == "after the watershed should be true or false"
    title_values.set("tvmaze:746", "after_watershed", True)
    assert title_values.labels_of("tvmaze:746") == {"after_watershed": True}
