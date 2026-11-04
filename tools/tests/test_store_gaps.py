"""The read-only gaps (enrichment-display R3): only titles we would display are listed, and each field asks only the
kinds it applies to."""
import pytest

from rewind.store import archive, gaps, titles


@pytest.fixture
def catalogue(f2):
    """Alpha (displayable, one of three episodes summarised), Bravo (no copy), Charlie (only a broken copy), Delta
    (only an nsfw copy), Echo (displayable, every episode summarised, with a link), a film, a second film with no copy
    and a segment."""
    for number, (key, name) in enumerate([("tvmaze:1", "Alpha"), ("tvmaze:2", "Bravo"), ("tvmaze:3", "Charlie"),
                                          ("tvmaze:4", "Delta"), ("tvmaze:5", "Echo")], 1):
        show = f2.show(key, name, episodes=[(1, 1), (1, 2), (1, 3)], summary=None)
        for i, e in enumerate(show["episodes"]):
            e["tvmaze_id"] = number * 100 + i
        titles.save(show)
    titles.save_episode_summaries("tvmaze:1", {100: "Only one."})
    titles.save_episode_summaries("tvmaze:5", {500: "a", 501: "b", 502: "c"})
    titles.save_enrichment("tvmaze:5", "wikipedia_link", "https://en.wikipedia.org/wiki/Echo")
    titles.save_enrichment("tvmaze:5", "summary", "Echo's show summary.")
    f2.film("tmdb-film:1", "Hook", summary=None)
    f2.film("tmdb-film:2", "Unplaced Film", summary=None)
    f2.segment()
    for i, (title, season, number) in enumerate([("tvmaze:1", 1, 1), ("tvmaze:3", 1, 1), ("tvmaze:4", 1, 1),
                                                 ("tvmaze:5", 1, 1), ("tmdb-film:1", None, None),
                                                 ("name:itv-night", None, None)]):
        key = f2.file(f"up{i}", f"f{i}.mp4")
        f2.place(title, key, season, number)
    archive.mark_broken(("up1", "f1.mp4"), "does not play")
    archive.mark_nsfw(("up2", "f2.mp4"))
    return f2


def test_only_titles_with_a_usable_copy_that_is_not_nsfw_are_displayable(catalogue):
    assert [name for _, name, _ in gaps.displayable_titles()] == ["Alpha", "Echo", "Hook", "ITV night"]
    assert [name for _, name, _ in gaps.displayable_titles(("film",))] == ["Hook"]


def test_episode_summary_lists_shows_with_episodes_lacking_one_and_counts_them(catalogue):
    assert gaps.missing("episode-summary") == [("tvmaze:1", "Alpha", "show", "2 of 3 episodes")]
    # (Bravo has none and no copy, Charlie's is broken, Delta's is nsfw, Echo is complete; a film has no episodes)


def test_a_film_never_appears_under_episode_summary_and_a_segment_under_nothing(catalogue):
    assert "Hook" not in [g.name for g in gaps.missing("episode-summary")]
    for field in gaps.FIELDS:
        assert "ITV night" not in [g.name for g in gaps.missing(field)]


def test_title_summary_and_wikipedia_link_list_shows_and_films_missing_them(catalogue):
    assert [(g.name, g.kind) for g in gaps.missing("title-summary")] == [("Alpha", "show"), ("Hook", "film")]
    assert [(g.name, g.kind) for g in gaps.missing("wikipedia-link")] == [("Alpha", "show"), ("Hook", "film")]


def test_a_title_that_has_the_field_is_not_listed_and_an_empty_string_counts_as_missing(catalogue):
    titles.save_enrichment("tmdb-film:1", "summary", "A boy who never grew up.")
    assert [g.name for g in gaps.missing("title-summary")] == ["Alpha"]
    from rewind.store.connect import connection
    connection().execute("UPDATE titles SET summary = '' WHERE key = 'tmdb-film:1'")
    assert [g.name for g in gaps.missing("title-summary")] == ["Alpha", "Hook"]


def test_counts_are_missing_out_of_the_displayable_titles_the_field_applies_to(catalogue):
    assert gaps.counts() == {"episode-summary": (1, 2), "title-summary": (2, 3), "wikipedia-link": (2, 3)}


def test_an_unknown_field_is_refused(catalogue):
    with pytest.raises(ValueError, match="not a field"):
        gaps.missing("rating")


def test_the_gaps_change_nothing(catalogue):
    from rewind.store.connect import connection
    before = connection().total_changes
    gaps.counts()
    assert connection().total_changes == before
