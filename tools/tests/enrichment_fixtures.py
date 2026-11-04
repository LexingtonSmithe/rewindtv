"""A small catalogue for the enrichment tests: which titles are displayable and which fields they lack."""
from rewind.store import archive, titles


def build(f2):
    """Alpha (displayable, one of three episodes summarised), Bravo (no copy), Charlie (only a broken copy), Delta
    (only an nsfw copy), Echo (displayable, every episode summarised, with a link and a summary), a film, a second film
    with no copy and a segment."""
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
