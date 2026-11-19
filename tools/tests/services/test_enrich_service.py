"""`enrich` on a temp new-schema database (enrichment-display R4): exactly the titles it is given, only the asked column,
a held value flagged and kept, what could not be found listed, and a stopped run leaving each finished title saved. The
finding step is replaced by saved answers: no network."""
import pytest
from enrichment_fixtures import build

from rewind.library.steps.enrich import Found
from rewind.services import enrich as service
from rewind.store import lock, titles


@pytest.fixture
def catalogue(f2, monkeypatch, tmp_path):
    """The shared enrichment catalogue, and a list of names to enrich. `answers` maps a title's name to what the step
    finds for it (anything not in it is not found)."""
    build(f2)
    answers = {}
    asked = []

    def find(field, title):
        asked.append((field, title["name"]))
        answer = answers.get(title["name"])
        if isinstance(answer, BaseException):
            raise answer
        return answer or Found(None, None, "no Wikipedia page found")

    monkeypatch.setattr(service, "find_for_title", find)
    lst = tmp_path / "list.txt"
    lst.write_text("Alpha\nHook\n", encoding="utf-8")
    return lst, answers, asked


def test_it_fills_only_the_asked_column_of_the_listed_titles(catalogue):
    lst, answers, _ = catalogue
    answers.update(Alpha=Found("Alpha is a show.", "TVmaze", ""), Hook=Found("Hook is a film.", "TMDB", ""))
    before = {k: titles.title(k) for k in ("tvmaze:1", "tmdb-film:1", "tvmaze:5")}
    assert service.run(lst, "title-summary") == {"saved": 2, "held": 0, "not_found": 0, "skipped": 0}
    alpha, hook = titles.title("tvmaze:1"), titles.title("tmdb-film:1")
    assert (alpha["summary"], hook["summary"]) == ("Alpha is a show.", "Hook is a film.")
    assert alpha == {**before["tvmaze:1"], "summary": "Alpha is a show."}      # nothing else about it changed
    assert hook == {**before["tmdb-film:1"], "summary": "Hook is a film."}
    assert titles.title("tvmaze:5") == before["tvmaze:5"]                       # not on the list: not touched


def test_wikipedia_link_fills_the_link_and_not_the_summary(catalogue):
    lst, answers, _ = catalogue
    answers.update(Alpha=Found("https://en.wikipedia.org/wiki/Alpha", "Wikipedia", ""))
    service.run(lst, "wikipedia-link")
    alpha = titles.title("tvmaze:1")
    assert alpha["wikipedia_link"] == "https://en.wikipedia.org/wiki/Alpha" and alpha["summary"] is None
    assert titles.title("tmdb-film:1")["wikipedia_link"] is None


def test_a_held_value_is_flagged_with_both_values_and_kept(catalogue, capsys):
    lst, answers, _ = catalogue
    lst.write_text("Echo\n", encoding="utf-8")
    answers["Echo"] = Found("A different summary.", "TVmaze", "")
    counts = service.run(lst, "title-summary")
    assert counts == {"saved": 0, "held": 1, "not_found": 0, "skipped": 0}
    said = capsys.readouterr().err
    assert "You asked me to enrich Echo title-summary and there is data already there" in said
    assert "Echo's show summary." in said and "A different summary." in said
    assert titles.title("tvmaze:5")["summary"] == "Echo's show summary."
    held = service.HELD_FILE.read_text(encoding="utf-8")
    assert "# Echo: stored: Echo's show summary." in held and "# Echo: found: A different summary." in held
    assert held.splitlines()[-1] == "Echo"


def test_a_title_that_holds_the_field_is_flagged_even_when_nothing_is_found(catalogue):
    lst, _, _ = catalogue
    lst.write_text("Echo\n", encoding="utf-8")
    assert service.run(lst, "wikipedia-link")["held"] == 1
    assert "(nothing found)" in service.HELD_FILE.read_text(encoding="utf-8")


def test_replace_needs_a_confirmed_correction_and_then_replaces(catalogue):
    lst, answers, asked = catalogue
    lst.write_text("Echo\n", encoding="utf-8")
    answers["Echo"] = Found("A different summary.", "TVmaze", "")
    with pytest.raises(SystemExit, match="confirmed correction"):
        service.run(lst, "title-summary", replace=True)
    assert asked == [] and titles.title("tvmaze:5")["summary"] == "Echo's show summary."   # refused before any work
    assert service.run(lst, "title-summary", replace=True, confirmed="echo-summaries")["saved"] == 1
    assert titles.title("tvmaze:5")["summary"] == "A different summary."


def test_what_could_not_be_found_is_listed_with_why(catalogue):
    lst, answers, _ = catalogue
    answers["Alpha"] = Found("Alpha is a show.", "TVmaze", "")
    counts = service.run(lst, "title-summary")
    assert counts == {"saved": 1, "held": 0, "not_found": 1, "skipped": 0}
    assert service.NOT_FOUND_FILE.read_text(encoding="utf-8").splitlines()[1:] == [
        "# Hook: no Wikipedia page found", "Hook"]
    assert titles.title("tmdb-film:1")["summary"] is None


def test_the_lists_are_written_every_run_so_an_old_one_never_misleads(catalogue):
    lst, answers, _ = catalogue
    service.run(lst, "title-summary")
    assert "Alpha" in service.NOT_FOUND_FILE.read_text(encoding="utf-8")
    answers.update(Alpha=Found("a", "TVmaze", ""), Hook=Found("h", "TMDB", ""))
    service.run(lst, "title-summary")
    assert service.NOT_FOUND_FILE.read_text(encoding="utf-8").count("\n") == 1   # the header only


def test_a_run_stopped_part_way_keeps_each_finished_title_and_can_run_again(catalogue):
    lst, answers, _ = catalogue
    answers.update(Alpha=Found("Alpha is a show.", "TVmaze", ""), Hook=KeyboardInterrupt())
    with pytest.raises(KeyboardInterrupt):
        service.run(lst, "title-summary")
    assert titles.title("tvmaze:1")["summary"] == "Alpha is a show."
    assert titles.title("tmdb-film:1")["summary"] is None
    assert service.NOT_FOUND_FILE.exists()                                       # (a stopped run still reports)
    answers["Hook"] = Found("Hook is a film.", "TMDB", "")
    assert service.run(lst, "title-summary")["held"] == 1                         # Alpha: there already, flagged, kept
    assert titles.title("tmdb-film:1")["summary"] == "Hook is a film."
    assert titles.title("tvmaze:1")["summary"] == "Alpha is a show."


def test_episode_summaries_are_filled_held_and_a_film_is_skipped(catalogue, capsys):
    lst, answers, _ = catalogue
    answers["Alpha"] = Found({100: "Changed.", 101: "Second.", 999: "Not ours."}, "TVmaze", "")
    counts = service.run(lst, "episode-summary")
    assert counts == {"saved": 0, "held": 1, "not_found": 0, "skipped": 1}      # Alpha: held (1 kept, 1 saved); Hook: skipped
    said = capsys.readouterr().err
    assert "Hook: a film has no episode-summary, skipped" in said
    assert "1 TVmaze episodes are not among its stored episodes" in said
    assert "Episodes: 1 summaries saved, 1 already had one (kept)" in said
    assert [e["summary"] for e in titles.title("tvmaze:1")["episodes"]] == ["Only one.", "Second.", None]
    held = service.HELD_FILE.read_text(encoding="utf-8")
    assert "1 episodes already have a summary, e.g. Only one." in held and "found: Changed." in held


def test_episode_summaries_replaced_only_with_a_confirmed_correction(catalogue):
    lst, answers, _ = catalogue
    lst.write_text("Alpha\n", encoding="utf-8")
    answers["Alpha"] = Found({100: "Changed."}, "TVmaze", "")
    service.run(lst, "episode-summary", replace=True, confirmed="alpha-episodes")
    assert titles.title("tvmaze:1")["episodes"][0]["summary"] == "Changed."


def test_a_segment_is_not_enriched(catalogue):
    lst, answers, asked = catalogue
    lst.write_text("ITV night\n", encoding="utf-8")
    counts = service.run(lst, "wikipedia-link")
    assert counts["skipped"] == 1 and asked == []


def test_names_not_in_the_catalogue_are_said_and_the_rest_carry_on(catalogue, capsys):
    lst, answers, _ = catalogue
    lst.write_text("Hook\nNothing Known\n", encoding="utf-8")
    answers["Hook"] = Found("Hook is a film.", "TMDB", "")
    assert service.run(lst, "title-summary")["saved"] == 1
    assert "Not in the catalogue, skipped (1): Nothing Known" in capsys.readouterr().err


def test_an_unknown_field_is_refused(catalogue):
    with pytest.raises(SystemExit, match="No field called"):
        service.run(catalogue[0], "rating")


def test_a_second_writer_is_refused(catalogue):
    lock.acquire("enrich")
    with pytest.raises(SystemExit, match="enrich"):
        service.run(catalogue[0], "title-summary")
    lock.release("enrich")


def test_it_writes_nothing_beside_its_own_reports(catalogue, tmp_path):
    lst, answers, _ = catalogue
    answers["Alpha"] = Found("Alpha is a show.", "TVmaze", "")
    service.run(lst, "title-summary")
    assert not (tmp_path / "user_reports").exists() and not (tmp_path / "public").exists()
    assert sorted(p.name for p in (tmp_path / "reports").glob("*")) == [
        "enrich_held.txt", "enrich_not_found.txt", "enrich_timings.tsv"]
