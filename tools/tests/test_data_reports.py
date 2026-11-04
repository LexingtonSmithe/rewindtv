"""`data-reports` and `site` on a temp new-schema database: they answer from the database alone and change nothing in it;
`site` writes only the catalogue page's data."""
import json

import pytest

from rewind.library.steps import tag as tag_step
from rewind.services import data_reports, site
from rewind.store import copies, titles

DETAILS = {"genres": ["Comedy"], "ratings": {"GB": "12"}, "vote_count": 400, "keywords": [], "overview": "A sitcom."}


@pytest.fixture
def catalogue(f2, monkeypatch):
    """Red Dwarf (two of three episodes held), a show with nothing found, and an unmatched one."""
    monkeypatch.setattr(site, "load_programmes", lambda: [])
    f2.show("tvmaze:1", "Red Dwarf", episodes=((1, 1), (1, 2), (1, 3)), tmdb_id=326, tvmaze_name="Red Dwarf")
    f2.show("tvmaze:2", "Blake's 7", episodes=((1, 1), (1, 2)))
    f2.show("name:lost-show", "Lost Show", episodes=(), tvmaze_id=None, tvmaze_name=None, matched="none")
    f2.place("tvmaze:1", f2.file("rd1", "a.mp4"), 1, 1)
    f2.place("tvmaze:1", f2.file("rd2", "a.mp4"), 1, 2)
    f2.place("name:lost-show", f2.file("lost", "a.mp4"), how="none")
    for key in ("tvmaze:1", "tvmaze:2", "name:lost-show"):
        tag_step.tag_stored(key, {"details": DETAILS, "tvmaze": {"genres": ["Comedy"], "country": "GB"},
                                  "programme": {}}, {}, {})
    return f2


def snapshot():
    keys = titles.title_keys()
    return titles.titles(keys), copies.of_titles(keys)


def test_with_no_name_it_lists_the_questions(capsys):
    assert data_reports.run() == []
    err = capsys.readouterr().err
    assert all(name in err for name in ("matches", "tags", "missing"))


def test_an_unknown_question_is_refused():
    with pytest.raises(SystemExit, match="No question"):
        data_reports.run("nonsense")


@pytest.mark.parametrize("name", ["matches", "tags", "missing", "low-confidence", "language"])
def test_each_question_writes_its_report_and_list_and_changes_nothing(catalogue, name):
    before = snapshot()
    md, txt = data_reports.run(name)
    assert md.name == f"{name}.md" and txt.name == f"{name}.txt" and md.parent == data_reports.USER_REPORTS
    assert md.read_text(encoding="utf-8").startswith("# ")
    assert txt.read_text(encoding="utf-8").startswith("# Re-feedable list")
    assert snapshot() == before                                  # the database is as it was


def test_missing_lists_the_shows_with_nothing_or_episodes_missing(catalogue):
    _, txt = data_reports.run("missing")
    names = [n for n in txt.read_text(encoding="utf-8").splitlines() if not n.startswith("#")]
    assert set(names) == {"Blake's 7", "Red Dwarf"}
    assert "Lost Show" not in names                              # it has a copy (placed on no episode)
    md = data_reports.USER_REPORTS / "missing.md"
    assert "Series 1: 3" in md.read_text(encoding="utf-8")       # Red Dwarf's third episode


def test_matches_lists_the_titles_not_on_tvmaze(catalogue):
    _, txt = data_reports.run("matches")
    assert "Lost Show" in txt.read_text(encoding="utf-8")


def test_tags_lists_the_titles_the_rules_are_least_sure_of(catalogue):
    md, txt = data_reports.run("tags")
    assert "Red Dwarf" in md.read_text(encoding="utf-8")
    assert "## To check" in md.read_text(encoding="utf-8")


def test_site_writes_only_the_catalogue_pages(catalogue, tmp_path):
    out = tmp_path / "public"
    before = snapshot()
    assert site.run(out) == 3
    written = sorted(p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file())
    assert written == ["catalogue.json", "titles/name-lost-show.json", "titles/tvmaze-1.json", "titles/tvmaze-2.json"]
    index = json.loads((out / "catalogue.json").read_text(encoding="utf-8"))["titles"]
    assert {e["name"] for e in index} == {"Red Dwarf", "Blake's 7", "Lost Show"}
    page = json.loads((out / "titles" / "tvmaze-1.json").read_text(encoding="utf-8"))
    assert "wanted_by" not in page and page["name"] == "Red Dwarf"
    assert snapshot() == before
    assert not (tmp_path / "user_reports").exists()               # no reports as a side effect


# ---------- low-confidence (title-matching R6.6) ----------

STRONG = [{"check": c, "result": "agrees"} for c in ("placing", "number", "runtime", "link")]
WEAK = [{"check": "placing", "result": "agrees"}]
BAD = [{"check": "placing", "result": "agrees"}, {"check": "runtime", "result": "disagrees", "detail": "60 min"}]


def names_in(txt):
    return [n for n in txt.read_text(encoding="utf-8").splitlines() if not n.startswith("#")]


def test_low_confidence_lists_the_weak_copies_and_the_episodes_held_only_by_one(catalogue):
    catalogue.show("tvmaze:3", "Strong Show", episodes=((1, 1),))
    catalogue.place("tvmaze:3", catalogue.file("s1", "a.mp4"), 1, 1, checks=STRONG)
    catalogue.place("tvmaze:2", catalogue.file("b1", "a.mp4"), 1, 1, checks=WEAK)
    catalogue.place("tvmaze:2", catalogue.file("b2", "a.mp4"), 1, 2, checks=BAD)
    catalogue.place("tvmaze:1", catalogue.file("rd3", "a.mp4"), 1, 3, checks=STRONG)
    before = snapshot()
    md, txt = data_reports.run("low-confidence")
    assert md.name == "low-confidence.md" and txt.name == "low-confidence.txt" and md.parent == data_reports.USER_REPORTS
    assert names_in(txt) == ["Blake's 7"]                       # the strong show and Red Dwarf's unscored copies are not
    report = md.read_text(encoding="utf-8")
    assert report.startswith("# Low confidence")
    assert "## Blake's 7" in report and "Held only by a weak or disagreeing copy: 1x1, 1x2." in report
    assert "1x1 b1/a.mp4: 1/1 of 1 weak" in report
    assert "1x2 b2/a.mp4: 1/2 of 2 disagreeing" in report and "runtime disagrees (60 min)" in report
    assert "Strong Show" not in report
    assert snapshot() == before                                  # the database is as it was


def test_low_confidence_with_nothing_weak_writes_an_empty_list(catalogue):
    md, txt = data_reports.run("low-confidence")
    assert names_in(txt) == [] and "None." in md.read_text(encoding="utf-8")
    assert "no checks recorded yet" in md.read_text(encoding="utf-8")     # (the legacy copies are unscored)


# ---------- language (title-matching R4.4) ----------

def test_language_lists_the_files_whose_text_disagreed_with_the_field(catalogue):
    from rewind.store import archive, connect
    # One file placed on Red Dwarf 1x3 with a flagged mismatch (set directly through the owner's back-fill writer).
    catalogue.place("tvmaze:1", catalogue.file("de", "a.mp4", title="Red Dwarf (German dub)"), 1, 3)
    conn = connect.connection()
    conn.execute("BEGIN")
    archive.fill_language(conn, {archive.file_id(("de", "a.mp4"), conn): ("English", "field=English; text=German")})
    conn.execute("COMMIT")
    before = snapshot()
    md, txt = data_reports.run("language")
    report = md.read_text(encoding="utf-8")
    assert report.startswith("# Language mismatches")
    assert "de/a.mp4: English — field=English; text=German [tvmaze:1]" in report
    assert names_in(txt) == ["Red Dwarf"]
    assert snapshot() == before                                  # the database is as it was
