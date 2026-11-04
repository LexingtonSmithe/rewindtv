import io
import json
import urllib.error

import pytest

from rewind.library import corrections, text
from rewind.library.sources import fetch, tmdb, tvmaze
from rewind.store.f2 import connect


@pytest.fixture
def fake_web(f2, monkeypatch):
    """Answers by URL instead of the network; records each URL asked for. No pauses."""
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


def test_answers_are_trimmed_and_cached(fake_web):
    asked, answers = fake_web
    answers["/search/shows"] = [{"score": 1, "show": {"id": 152, "name": "Red Dwarf", "type": "Scripted",
                                                      "premiered": "1988-02-15", "network": {"name": "BBC Two",
                                                      "country": {"code": "GB"}}, "image": {"medium": "x"}}}]
    [show] = tvmaze.tvmaze_search("Red Dwarf")
    assert show["network"] == "BBC Two" and show["country"] == "GB" and "image" not in show
    assert tvmaze.tvmaze_search("Red Dwarf") == [show]
    assert len(asked) == 1   # the second came from the cache


def test_not_found_is_remembered_but_failures_are_not(fake_web):
    asked, answers = fake_web
    answers["/shows/999"] = 404
    assert tvmaze.tvmaze_show(999) is None
    assert tvmaze.tvmaze_show(999) is None
    assert len(asked) == 1
    answers["/shows/5"] = 503
    with pytest.raises(fetch.Unavailable):
        tvmaze.tvmaze_show(5)
    with pytest.raises(fetch.Unavailable):
        tvmaze.tvmaze_show(5)
    assert len(asked) == 3   # asked again: a failure isn't an answer


def test_the_tmdb_key_is_sent_but_never_kept(fake_web):
    asked, answers = fake_web
    answers["/tv/326"] = {"id": 326, "name": "Red Dwarf", "genres": [{"id": 35, "name": "Comedy"}],
                          "content_ratings": {"results": [{"iso_3166_1": "GB", "rating": "12"},
                                                          {"iso_3166_1": "US", "rating": "TV-PG"}]}}
    assert tmdb.tmdb_tv(326)["ratings"] == {"GB": "12", "US": "TV-PG"}
    assert "api_key=SECRET" in asked[0]
    keys = [k for (k,) in connect.connection().execute("SELECT key FROM web_cache")]
    assert keys and not any("SECRET" in k for k in keys)


def test_tmdb_details_keep_keywords_votes_and_networks(fake_web):
    """From TMDB's recorded answers for Red Dwarf and Zulu (tools/tests/data/tmdb_details.json)."""
    from pathlib import Path
    recorded = json.loads((Path(__file__).parent / "data" / "tmdb_details.json").read_text(encoding="utf-8"))
    asked, answers = fake_web
    answers["/tv/326"], answers["/movie/14433"] = recorded["tv_326"], recorded["movie_14433"]
    tv = tmdb.tmdb_tv(326)
    assert tv["name"] == "Red Dwarf" and "BBC Two" in tv["networks"]
    assert tv["vote_count"] > 100 and 0 < len(tv["keywords"]) <= tmdb.KEYWORDS
    assert all(isinstance(k, str) for k in tv["keywords"]) and tv["overview"]
    assert "keywords" in asked[0]
    film = tmdb.tmdb_movie(14433)
    assert film["title"] == "Zulu" and film["release_date"].startswith("1964")
    assert film["vote_count"] > 100 and film["keywords"] and film["runtime"]
    assert "GB" in film["origin_country"] and film["ratings"]


def test_no_tmdb_key_means_unavailable(fake_web, monkeypatch):
    monkeypatch.setattr(fetch, "tmdb_key", lambda: None)
    with pytest.raises(fetch.Unavailable):
        tmdb.tmdb_search_tv("Red Dwarf")


def test_names_without_their_apostrophes_are_the_same():
    assert text.name_key("The Queens Nose") == text.name_key("The Queen's Nose") == "the queens nose"
    assert text.name_key("Gardeners’ World") == text.name_key("Gardeners World")
    assert text.name_key("Pokémon") == "pokemon"


def test_hand_corrections_match_names_loosely(tmp_path, monkeypatch):
    path = tmp_path / "titles.json"
    path.write_text(json.dumps({"_help": [], "Pokémon": {"tvmaze": 558}, "Chip 'n Dale: Rescue Rangers": {"tvmaze": None}}),
                    encoding="utf-8")
    monkeypatch.setattr(corrections, "TITLES", path)
    hand = corrections.hand_corrections()
    assert hand[text.name_key("POKEMON")] == {"tvmaze": 558}
    assert hand[text.name_key("Chip n Dale - Rescue Rangers")] == {"tvmaze": None}
