"""TVmaze's episode list keeps each episode's summary as plain text (enrichment-display R4.2, R8.2), from a saved
answer; no network."""
import json
from pathlib import Path

from rewind.library.sources import tvmaze
from rewind.library.steps import resolve
from rewind.library.text import plain_text

SAVED = json.loads((Path(__file__).parent.parent / "data" / "tvmaze_episodes.json").read_text(encoding="utf-8"))["episodes"]


def test_plain_text_strips_html_keeps_paragraphs_apart_and_is_none_when_empty():
    assert plain_text("<p>One.</p><p>Two &amp; three.</p>") == "One. Two & three."
    assert plain_text("Line<br/>break") == "Line break"
    assert plain_text("<p></p>") is None and plain_text(None) is None and plain_text("  ") is None


def test_episodes_keep_their_summary_as_plain_text(fake_web):
    asked, answers = fake_web
    answers["/shows/7/episodes"] = SAVED
    episodes = tvmaze.tvmaze_episodes(7)
    assert [e["summary"] for e in episodes] == ["Lister wakes up. Rimmer & the Cat do not.", None, None]
    assert "image" not in episodes[0] and episodes[0]["airdate"] == "1988-02-15"
    assert tvmaze.tvmaze_episodes(7) == episodes
    assert len(asked) == 1   # the second came from the cache


def test_refresh_asks_again_for_a_list_cached_before_summaries_were_kept(fake_web):
    asked, answers = fake_web
    answers["/shows/7/episodes"] = [{k: v for k, v in e.items() if k != "summary"} for e in SAVED]
    assert [e["summary"] for e in tvmaze.tvmaze_episodes(7)] == [None, None, None]
    answers["/shows/7/episodes"] = SAVED
    assert tvmaze.tvmaze_episodes(7)[0]["summary"] is None          # still the old answer
    assert tvmaze.tvmaze_episodes(7, refresh=True)[0]["summary"].startswith("Lister")
    assert len(asked) == 2


def test_tvmaze_show_carries_the_episode_summaries(fake_web):
    asked, answers = fake_web
    answers["/shows/7/episodes"] = SAVED
    answers["/shows/7"] = {"id": 7, "name": "Red Dwarf", "type": "Scripted", "premiered": "1988-02-15"}
    show = tvmaze.tvmaze_show(7)
    assert [e["summary"] for e in show["episodes"]] == ["Lister wakes up. Rimmer & the Cat do not.", None, None]


def test_a_resolved_title_hands_each_episodes_summary_to_the_store():
    tv = {"id": 7, "name": "Red Dwarf", "episodes": tvmaze_trimmed()}
    seasons, episodes = resolve.listing(tv)
    row = {"key": "tvmaze:7", "kind": "show", "name": "Red Dwarf", "year": 1988, "tvmaze": 7, "tmdb": None,
           "matched": "exact", "years": [1988, 1988]}
    title = resolve.to_title(row, episodes, "red dwarf", "1")
    assert [(e["episode_number"], e["summary"]) for e in title["episodes"]] == [
        (1, "Lister wakes up. Rimmer & the Cat do not."), (2, None), (1, None)]


def tvmaze_trimmed():
    return [{"id": e["id"], "season": e["season"], "number": e["number"], "name": e["name"],
             "airdate": e["airdate"], "type": e["type"], "runtime": e["runtime"], "summary": plain_text(e["summary"])}
            for e in SAVED]
