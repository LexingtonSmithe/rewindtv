"""`data-reports enrichment-gaps` (enrichment-display R3): counts per field, the titles missing the asked field, a list
`enrich` can read, and nothing changed in the database."""
import pytest
from enrichment_fixtures import build

from rewind.cli import main
from rewind.library import enrichment_report, request_list
from rewind.services import data_reports
from rewind.store import gaps, titles


@pytest.fixture
def catalogue(f2):
    return build(f2)


def snapshot():
    return titles.titles(titles.title_keys())


def listed(txt):
    return [n for n in txt.read_text(encoding="utf-8").splitlines() if n and not n.startswith("#")]


def test_with_no_field_it_gives_the_counts_per_field_and_an_empty_list(catalogue):
    before = snapshot()
    md, txt = data_reports.run("enrichment-gaps")
    assert md.name == "enrichment-gaps.md" and txt.name == "enrichment-gaps.txt"
    assert md.parent == data_reports.USER_REPORTS == txt.parent
    text = md.read_text(encoding="utf-8")
    assert "| `episode-summary` | an episode's own summary | 1 | 2 shows |" in text
    assert "| `title-summary` | the show's or film's summary | 2 | 3 shows and films |" in text
    assert "| `wikipedia-link` | the link to the title's Wikipedia page | 2 | 3 shows and films |" in text
    assert listed(txt) == [] and txt.read_text(encoding="utf-8").startswith("# Re-feedable list")
    assert snapshot() == before


@pytest.mark.parametrize("field, names, detail", [
    ("episode-summary", ["Alpha"], "2 of 3 episodes"),
    ("title-summary", ["Alpha", "Hook"], "**Hook** (film)"),
    ("wikipedia-link", ["Alpha", "Hook"], "**Alpha** (show)"),
])
def test_each_field_lists_its_missing_titles_in_the_report_and_the_list(catalogue, field, names, detail):
    before = snapshot()
    md, txt = data_reports.run("enrichment-gaps", field=field)
    assert listed(txt) == names
    assert detail in md.read_text(encoding="utf-8")
    assert snapshot() == before


def test_the_list_is_one_enrich_can_read_back(catalogue):
    _, txt = data_reports.run("enrichment-gaps", field="title-summary")
    keys, missing = request_list.keys_for(request_list.read_list(txt), titles.names())
    assert keys == ["tvmaze:1", "tmdb-film:1"] and missing == []   # (Alpha, Hook: the report's order)


def test_an_unknown_field_is_refused(catalogue):
    with pytest.raises(SystemExit, match="No field called 'rating'"):
        data_reports.run("enrichment-gaps", field="rating")


def test_it_is_listed_among_the_questions(capsys):
    data_reports.run()
    assert "enrichment-gaps" in capsys.readouterr().err


def test_the_command_line_takes_field(catalogue, capsys):
    main(["data-reports", "enrichment-gaps", "--field", "wikipedia-link"])
    assert "(2 titles)" in capsys.readouterr().err


def test_the_report_with_nothing_missing_says_so():
    text = enrichment_report.render({f: (0, 4) for f in gaps.FIELDS}, "title-summary", [])
    assert "0 of 4 shows and films missing it" in text and "None." in text
