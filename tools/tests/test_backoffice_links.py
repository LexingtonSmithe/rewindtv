"""The Titles page's links (title-values, the Titles page): the Wikipedia link set, emptied or cleared, kept from
`enrich`; a copy marked wrong (reviving what it displaced); a copy replaced by another archive.org link, checked as the
add page's are, the old copy marked wrong; a refused replace writing nothing."""
# ruff: noqa: F811 (`web` is test_backoffice_save's fixture, imported to be used as one)
from types import SimpleNamespace

import pytest
from test_backoffice_save import HOOK, SHOW, web  # noqa: F401

from rewind.backoffice import api
from rewind.library.steps import link_check
from rewind.services import enrich
from rewind.store import copies, gaps, title_values, titles

ARTICLE = "https://en.wikipedia.org/wiki/Red_Dwarf"


@pytest.fixture
def red_dwarf(web):
    status, got = api.post_save(SHOW)   # Red Dwarf, with a copy of 1x2
    assert status == 200, got
    return got


def copy_ids(key):
    return {c["id"]: c for c in copies.of_title(key)}


# ---------- the Wikipedia link ----------

def test_the_title_answers_its_wikipedia_link_and_copies(red_dwarf):
    titles.set_wikipedia_link("tvmaze:368", ARTICLE)
    status, got = api.get_title({"key": "tvmaze:368"})
    assert status == 200 and got["title"]["wikipedia_link"] == ARTICLE
    [c] = got["copies"]
    assert (c["season"], c["episode"], c["identifier"], c["wrong"]) == (1, 2, "red-dwarf-s01e02", None)
    assert c["item_url"] == "https://archive.org/details/red-dwarf-s01e02" and c["file_url"].endswith(".mp4")


def test_a_wikipedia_link_set_empty_stays_empty_and_enrich_leaves_it(red_dwarf):
    titles.set_wikipedia_link("tvmaze:368", ARTICLE)
    status, got = api.post_title_values({"key": "tvmaze:368", "set": {"wikipedia_link": ""}})
    assert status == 200 and got["wikipedia_link"] is None
    assert titles.title("tvmaze:368")["wikipedia_link"] is None
    assert title_values.of_title("tvmaze:368")["wikipedia_link"] == ""
    found = SimpleNamespace(value="https://en.wikipedia.org/wiki/Something_Else")
    outcome, *_ = enrich.save_field(gaps.WIKIPEDIA_LINK, "tvmaze:368", titles.title("tvmaze:368"), found, False)
    assert outcome == "held" and titles.title("tvmaze:368")["wikipedia_link"] is None
    assert title_values.labels_of("tvmaze:368") == {}   # (not a label: tag never sees it)


def test_a_wikipedia_link_set_replaces_the_stored_one(red_dwarf):
    titles.set_wikipedia_link("tvmaze:368", "https://en.wikipedia.org/wiki/Red_Dwarf_(disambiguation)")
    api.post_title_values({"key": "tvmaze:368", "set": {"wikipedia_link": ARTICLE}})
    assert titles.title("tvmaze:368")["wikipedia_link"] == ARTICLE


def test_clearing_the_owners_link_gives_it_back_to_enrich(red_dwarf):
    api.post_title_values({"key": "tvmaze:368", "set": {"wikipedia_link": ARTICLE}})
    api.post_title_values({"key": "tvmaze:368", "clear": ["wikipedia_link"]})
    assert "wikipedia_link" not in title_values.of_title("tvmaze:368")
    assert titles.title("tvmaze:368")["wikipedia_link"] == ARTICLE   # (kept until enrich finds better, with --replace)


def test_a_link_that_isnt_an_english_wikipedia_article_is_refused(red_dwarf):
    status, got = api.post_title_values({"key": "tvmaze:368", "set": {"wikipedia_link": "https://example.com/x"}})
    assert status == 422 and got["problems"][0]["field"] == "wikipedia_link"


# ---------- copies ----------

def test_a_copy_marked_wrong_stops_playing_and_the_answer_says_so(red_dwarf):
    status, got = api.post_copy_wrong({"key": "tvmaze:368", "copy_id": red_dwarf["copy_id"], "reason": "the wrong episode"})
    assert status == 200 and got["copies"][0]["wrong"] == "hand: the wrong episode"
    assert copy_ids("tvmaze:368")[red_dwarf["copy_id"]]["wrong_reason"] == "hand: the wrong episode"
    assert api.post_copy_wrong({"key": "tvmaze:368", "copy_id": red_dwarf["copy_id"]})[0] == 422   # (already)
    assert api.post_copy_wrong({"key": "tvmaze:368", "copy_id": 99999})[0] == 404


def test_a_copy_replaced_by_another_link_goes_to_the_same_episode_and_the_old_is_marked_wrong(red_dwarf):
    old = red_dwarf["copy_id"]
    status, got = api.post_copy_replace({"key": "tvmaze:368", "copy_id": old,
                                         "link": "https://archive.org/details/hook-1991"})
    assert status == 200, got
    new = got["copy_id"]
    assert new != old
    held = copy_ids("tvmaze:368")
    assert (held[new]["season_number"], held[new]["episode_number"], held[new]["how"]) == (1, 2, "hand-link")
    assert held[old]["wrong_reason"] == f"hand: replaced on the Titles page by copy {new}"


def test_a_refused_replace_writes_nothing_and_leaves_the_old_copy(red_dwarf, monkeypatch):
    monkeypatch.setattr(link_check, "check", lambda f, at: {"playable": False, "checked_at": at, "fail_count": 1,
                                                            "dropped": True})   # (it doesn't play)
    before = copy_ids("tvmaze:368")
    status, got = api.post_copy_replace({"key": "tvmaze:368", "copy_id": red_dwarf["copy_id"],
                                         "link": "https://archive.org/details/hook-1991"})
    assert status == 422 and "doesn't play" in got["problems"][0]["message"]
    assert copy_ids("tvmaze:368") == before


def test_a_film_copy_is_replaced_on_its_listing(web):
    saved = api.post_save(HOOK)[1]
    status, got = api.post_copy_replace({"key": "tmdb-film:879", "copy_id": saved["copy_id"],
                                         "link": "https://archive.org/details/red-dwarf-s01e02"})
    assert status == 200, got
    assert copy_ids("tmdb-film:879")[saved["copy_id"]]["wrong_reason"].startswith("hand: replaced")


# ---------- a link for an episode with no copy (item-links R1) ----------

def test_a_link_added_to_an_episode_with_no_copy_goes_there_and_marks_nothing(red_dwarf):
    status, got = api.post_copy_add({"key": "tvmaze:368", "season": 1, "episode": 3,
                                     "link": "https://archive.org/details/hook-1991"})
    assert status == 200, got
    held = copy_ids("tvmaze:368")
    new = held[got["copy_id"]]
    assert (new["season_number"], new["episode_number"], new["how"]) == (1, 3, "hand-link")
    assert all(c["wrong_reason"] is None for c in held.values())


def test_a_spot_the_title_hasnt_is_refused(red_dwarf):
    status, got = api.post_copy_add({"key": "tvmaze:368", "season": 9, "episode": 99,
                                     "link": "https://archive.org/details/hook-1991"})
    assert status == 422 and got["problems"][0]["field"] == "spot"
    assert api.post_copy_add({"key": "nothing:here", "season": 1, "episode": 1, "link": "x"})[0] == 404


def test_a_refused_link_adds_nothing(red_dwarf, monkeypatch):
    monkeypatch.setattr(link_check, "check", lambda f, at: {"playable": False, "checked_at": at, "fail_count": 1,
                                                            "dropped": True})
    before = copy_ids("tvmaze:368")
    status, got = api.post_copy_add({"key": "tvmaze:368", "season": 1, "episode": 3,
                                     "link": "https://archive.org/details/hook-1991"})
    assert status == 422 and copy_ids("tvmaze:368") == before


def test_a_film_with_no_copy_takes_a_link(web):
    saved = api.post_save(HOOK)[1]
    api.post_copy_wrong({"key": "tmdb-film:879", "copy_id": saved["copy_id"]})
    status, got = api.post_copy_add({"key": "tmdb-film:879", "season": None, "episode": None,
                                     "link": "https://archive.org/details/red-dwarf-s01e02"})
    assert status == 200, got
    assert api.post_copy_add({"key": "tmdb-film:879", "season": 1, "episode": 1, "link": "x"})[0] == 422

