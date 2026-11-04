"""The enrich step (enrichment-display R4.2, R4.6) on saved TVmaze, TMDB and Wikipedia answers: each fallback order, and a
source that is missing or down is "not found", never a crash. No network."""
import pytest

from rewind.library.sources import fetch, wikipedia
from rewind.library.steps import enrich
from rewind.store import caches

HOOK = {"kind": "film", "name": "Hook", "year": 1991, "tmdb_id": 879}
RED_DWARF = {"kind": "show", "name": "Red Dwarf", "year": 1988, "tvmaze_id": 7}
WIKI_LEAD = "Hook is a 1991 fantasy film directed by Steven Spielberg."
WIKI_LINK = "https://en.wikipedia.org/wiki/Hook_(film)"


@pytest.fixture
def web(fake_web, monkeypatch):
    """fake_web for TVmaze and TMDB, plus a fake Wikipedia: `wiki` maps a page title to its summary (None: no page)."""
    asked, answers = fake_web
    wiki, wiki_asked = {}, []
    monkeypatch.setattr(fetch.time, "sleep", lambda s: None)   # (cached() is polite with a pause)

    def wiki_answer(url, timeout=60):
        wiki_asked.append(url)
        if "list=search" in url:
            return {"query": {"search": [{"title": t, "snippet": "1991"} for t in wiki]}}
        for page, extract in wiki.items():
            if page.replace(" ", "_").replace("(", "%28").replace(")", "%29") in url or page.replace(" ", "_") in url:
                return {"extract": extract, "type": "standard", "content_urls": {"desktop": {"page": WIKI_LINK}}}
        raise AssertionError(f"unexpected Wikipedia request {url}")

    monkeypatch.setattr(wikipedia, "fetch_json", wiki_answer)
    return answers, wiki, wiki_asked, asked


def test_a_films_summary_is_tmdbs_overview_and_wikipedia_is_not_asked(web):
    answers, wiki, wiki_asked, _ = web
    answers["/movie/879"] = {"id": 879, "title": "Hook", "overview": "<b>Peter Pan</b> grew up."}
    got = enrich.title_summary(HOOK)
    assert (got.value, got.source) == ("Peter Pan grew up.", "TMDB")
    assert wiki_asked == []


@pytest.mark.parametrize("tmdb_answer", [{"id": 879, "title": "Hook", "overview": ""}, 404])
def test_a_film_with_no_overview_falls_back_to_wikipedias_lead(web, tmdb_answer):
    answers, wiki, _, _ = web
    answers["/movie/879"] = tmdb_answer
    wiki["Hook (film)"] = WIKI_LEAD
    got = enrich.title_summary(HOOK)
    assert (got.value, got.source) == (WIKI_LEAD, "Wikipedia")


def test_a_missing_tmdb_key_falls_back_to_wikipedia_and_never_raises(web, monkeypatch):
    _, wiki, _, _ = web
    monkeypatch.setattr(fetch, "tmdb_key", lambda: None)
    wiki["Hook (film)"] = WIKI_LEAD
    assert enrich.title_summary(HOOK).value == WIKI_LEAD
    wiki.clear()
    got = enrich.title_summary({**HOOK, "name": "Nothing Like It"})
    assert not got.value and "no TMDB key" in got.why and "no Wikipedia page" in got.why


def test_a_film_nobody_knows_is_not_found_with_the_reasons(web):
    answers, _, _, _ = web
    answers["/movie/879"] = {"id": 879, "title": "Hook", "overview": None}
    got = enrich.title_summary(HOOK)
    assert not got.value and got.source is None
    assert got.why == "TMDB has no overview; no Wikipedia page found"


def test_a_shows_summary_is_tvmazes_with_the_html_gone(web):
    answers, _, wiki_asked, _ = web
    answers["/shows/7/episodes"] = []   # (first: the fake matches on the first part of the URL that fits)
    answers["/shows/7"] = {"id": 7, "name": "Red Dwarf", "summary": "<p>Four <b>idiots</b> in space.</p>"}
    got = enrich.title_summary(RED_DWARF)
    assert (got.value, got.source) == ("Four idiots in space.", "TVmaze")
    assert wiki_asked == []


def test_a_show_tvmaze_has_nothing_for_falls_back_to_wikipedias_lead(web):
    answers, wiki, _, _ = web
    answers["/shows/7/episodes"] = []
    answers["/shows/7"] = {"id": 7, "name": "Red Dwarf", "summary": None}
    wiki["Red Dwarf"] = "Red Dwarf is a British sci-fi sitcom."
    got = enrich.title_summary(RED_DWARF)
    assert (got.value, got.source) == ("Red Dwarf is a British sci-fi sitcom.", "Wikipedia")


def test_a_show_not_on_tvmaze_goes_straight_to_wikipedia(web):
    _, wiki, _, asked = web
    wiki["Red Dwarf"] = "A sitcom."
    assert enrich.title_summary({**RED_DWARF, "tvmaze_id": None}).source == "Wikipedia"
    assert asked == []


def test_wikipedia_being_down_is_not_found_not_a_crash(web, monkeypatch):
    answers, _, _, _ = web
    answers["/shows/7/episodes"] = []
    answers["/shows/7"] = {"id": 7, "name": "Red Dwarf", "summary": None}

    def down(url, timeout=60):
        raise OSError("down")
    monkeypatch.setattr(wikipedia, "fetch_json", down)
    got = enrich.title_summary(RED_DWARF)
    assert not got.value and "no Wikipedia page" in got.why
    assert not enrich.wikipedia_link(RED_DWARF).value


def test_a_wikipedia_link_comes_from_the_page_found_by_name_and_year(web):
    _, wiki, wiki_asked, _ = web
    wiki["Hook (film)"] = WIKI_LEAD
    got = enrich.wikipedia_link(HOOK)
    assert (got.value, got.source) == (WIKI_LINK, "Wikipedia")
    assert any("Hook%201991%20film" in u for u in wiki_asked)   # a film is searched for with its year


def test_no_wikipedia_page_means_no_link(web):
    got = enrich.wikipedia_link(HOOK)
    assert not got.value and got.why == "no Wikipedia page found"


EPISODES = [{"id": 1001, "season": 1, "number": 1, "name": "The End", "airdate": "1988-02-15", "type": "regular",
             "runtime": 30, "summary": "<p>Lister wakes up.</p>"},
            {"id": 1002, "season": 1, "number": 2, "name": "Future Echoes", "airdate": "1988-02-22",
             "type": "regular", "runtime": 30, "summary": None}]


def test_episode_summaries_map_tvmaze_ids_to_plain_text(web):
    answers, _, _, asked = web
    answers["/shows/7/episodes"] = EPISODES
    got = enrich.episode_summaries(RED_DWARF)
    assert (got.value, got.source) == ({1001: "Lister wakes up."}, "TVmaze")
    assert len(asked) == 1
    enrich.episode_summaries(RED_DWARF)
    assert len(asked) == 1   # the list is cached: a re-run costs no call


def test_a_list_cached_before_summaries_were_kept_is_asked_for_again_once(web):
    answers, _, _, asked = web
    old = [{k: v for k, v in e.items() if k not in ("summary", "url")} for e in EPISODES]
    caches.web_cache_put("tvmaze:/shows/7/episodes?specials=1", old)   # (an answer cached before summaries were kept)
    answers["/shows/7/episodes"] = EPISODES
    got = enrich.episode_summaries(RED_DWARF)
    assert got.value == {1001: "Lister wakes up."}
    assert len(asked) == 1   # (the old answer cost nothing; the one fresh ask is the only call)
    enrich.episode_summaries(RED_DWARF)
    assert len(asked) == 1   # and the fresh answer is now what is cached


def test_a_show_without_summaries_or_tvmaze_or_with_tvmaze_down_gives_nothing(web):
    answers, _, _, _ = web
    answers["/shows/7/episodes"] = [{**EPISODES[1]}]
    assert not enrich.episode_summaries(RED_DWARF).value
    assert enrich.episode_summaries({"tvmaze_id": None}).why == "not on TVmaze"
    answers["/shows/8/episodes"] = 503
    got = enrich.episode_summaries({"tvmaze_id": 8})
    assert not got.value and "TVmaze could not be asked" in got.why
