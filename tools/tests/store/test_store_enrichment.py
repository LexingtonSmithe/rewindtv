"""What `enrich` finds is kept (enrichment-display R4.4a, R8.1): a re-save never erases a summary or a Wikipedia link,
and the two write functions hold a value that is already there unless asked to replace it."""
import pytest

from rewind.store import titles


def show_with_tvmaze_episodes(f2, **fields):
    """A show whose three episodes carry TVmaze ids 101..103."""
    show = f2.show(**fields)
    for i, e in enumerate(show["episodes"], 101):
        e["tvmaze_id"] = i
    titles.save(show)
    return show


def test_a_new_title_has_no_enrichment_and_a_save_can_carry_an_episode_summary(f2):
    show = f2.show(summary=None)
    show["episodes"][0]["summary"] = "The first one."
    titles.save(show)
    got = titles.title("tvmaze:1")
    assert (got["summary"], got["wikipedia_link"]) == (None, None)
    assert [e["summary"] for e in got["episodes"]] == ["The first one.", None, None]


def test_a_re_save_does_not_erase_what_enrich_found(f2):
    show_with_tvmaze_episodes(f2)
    assert titles.save_enrichment("tvmaze:1", "wikipedia_link", "https://en.wikipedia.org/wiki/Red_Dwarf") == (
        "saved", None)
    assert titles.save_enrichment("tvmaze:1", "summary", "Plain text.", replace=True) == ("saved", None)
    assert titles.save_episode_summaries("tvmaze:1", {101: "One.", 102: "Two."}) == {
        "saved": 2, "held": 0, "unmatched": 0}
    again = f2.show(summary=None)   # a re-request with nothing to say: no summary, no link, no episode summaries
    assert "wikipedia_link" not in again
    got = titles.title("tvmaze:1")
    assert got["summary"] == "Plain text."
    assert got["wikipedia_link"] == "https://en.wikipedia.org/wiki/Red_Dwarf"
    assert [e["summary"] for e in got["episodes"]] == ["One.", "Two.", None]


def test_a_re_save_that_has_a_summary_sets_it(f2):
    show_with_tvmaze_episodes(f2)
    titles.save_episode_summaries("tvmaze:1", {101: "Old."})
    show = titles.title("tvmaze:1")
    show["summary"] = "New."
    show["episodes"][0]["summary"] = "Newer."
    titles.save(show)
    got = titles.title("tvmaze:1")
    assert got["summary"] == "New." and got["episodes"][0]["summary"] == "Newer."


def test_save_enrichment_holds_a_value_that_is_already_there(f2):
    f2.show(summary="Space")
    assert titles.save_enrichment("tvmaze:1", "summary", "Something else") == ("held", "Space")
    assert titles.title("tvmaze:1")["summary"] == "Space"
    assert titles.save_enrichment("tvmaze:1", "wikipedia_link", "https://example.org/a") == ("saved", None)
    assert titles.save_enrichment("tvmaze:1", "wikipedia_link", "https://example.org/b") == (
        "held", "https://example.org/a")
    assert titles.save_enrichment("tvmaze:1", "summary", "Something else", replace=True) == ("saved", None)
    assert titles.title("tvmaze:1")["summary"] == "Something else"


def test_save_enrichment_fills_an_empty_string_and_writes_only_its_column(f2):
    f2.film("tmdb-film:1", summary="")
    before = titles.title("tmdb-film:1")
    assert titles.save_enrichment("tmdb-film:1", "summary", "A boy who never grew up.") == ("saved", None)
    after = titles.title("tmdb-film:1")
    assert after["summary"] == "A boy who never grew up."
    assert {k: v for k, v in after.items() if k != "summary"} == {k: v for k, v in before.items() if k != "summary"}


def test_save_enrichment_refuses_other_columns_empty_values_and_unknown_titles(f2):
    f2.show()
    with pytest.raises(ValueError, match="not a column"):
        titles.save_enrichment("tvmaze:1", "name", "Other")
    with pytest.raises(ValueError, match="nothing to save"):
        titles.save_enrichment("tvmaze:1", "summary", "")
    with pytest.raises(titles.UnknownTitle):
        titles.save_enrichment("nothing", "summary", "x")


def test_episode_summaries_are_saved_held_and_unmatched_counted(f2):
    show_with_tvmaze_episodes(f2)
    assert titles.save_episode_summaries("tvmaze:1", {101: "One.", 999: "Not ours.", 103: ""}) == {
        "saved": 1, "held": 0, "unmatched": 1}   # (an empty text is ignored)
    assert titles.save_episode_summaries("tvmaze:1", {101: "Changed.", 102: "Two."}) == {
        "saved": 1, "held": 1, "unmatched": 0}
    assert [e["summary"] for e in titles.title("tvmaze:1")["episodes"]] == ["One.", "Two.", None]
    assert titles.save_episode_summaries("tvmaze:1", {101: "Changed."}, replace=True) == {
        "saved": 1, "held": 0, "unmatched": 0}
    assert titles.title("tvmaze:1")["episodes"][0]["summary"] == "Changed."


def test_episode_summaries_only_touch_that_shows_episodes_and_only_shows(f2):
    show_with_tvmaze_episodes(f2)
    other = f2.show("tvmaze:2", "Other", episodes=[(1, 1)])
    other["episodes"][0]["tvmaze_id"] = 101   # (the same id in another show is not this show's episode)
    titles.save(other)
    assert titles.save_episode_summaries("tvmaze:2", {101: "Other's."})["saved"] == 1
    assert [e["summary"] for e in titles.title("tvmaze:1")["episodes"]] == [None, None, None]
    f2.film("tmdb-film:1")
    with pytest.raises(ValueError, match="only a show"):
        titles.save_episode_summaries("tmdb-film:1", {1: "x"})
