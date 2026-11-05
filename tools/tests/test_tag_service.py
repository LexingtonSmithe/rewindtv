"""`tag` on a temp new-schema database: exactly the titles it is given, nothing else written."""
import pytest

from rewind.library.steps import tag as tag_step
from rewind.services import tag as service
from rewind.store import archive, copies, lock, titles, wikipedia
from rewind.store.connect import transaction

TMDB = {326: {"genres": ["Comedy", "Sci-Fi & Fantasy"], "ratings": {"GB": "12"}, "vote_count": 468,
              "networks": ["BBC Two"], "origin_country": ["GB"], "keywords": ["sitcom"], "overview": "A sitcom."},
        14433: {"genres": ["War", "History"], "ratings": {"GB": "PG"}, "vote_count": 592, "origin_country": ["GB"],
                "keywords": [], "overview": None}}
HAND = {}


@pytest.fixture
def catalogue(f2, monkeypatch, tmp_path):
    """Red Dwarf (one episode NSFW by a viewer's report), Zulu, a tape that names Red Dwarf, and The Simpsons left
    untagged to show it is not touched."""
    eps = [(0, 1), (1, 1), (1, 2), (1, 3)]
    f2.show("tvmaze:368", "Red Dwarf", episodes=eps, tmdb_id=326, tvmaze_name="Red Dwarf", network="BBC Two",
            runtime=30, language="English")
    titles.save({**titles.title("tvmaze:368"), "episodes": [
        {**e, "special": e["season_number"] == 0, "special_listed": e["season_number"] == 0,
         "aired": "1994-12-23" if e["season_number"] == 0 else e["aired"], "title": "Smeg Ups" if e["season_number"] == 0
         else e["title"]} for e in titles.title("tvmaze:368")["episodes"]]})
    f2.place("tvmaze:368", f2.file("rd1", "a.mp4"), 1, 1)
    f2.place("tvmaze:368", f2.file("rd2", "a.mp4", nsfw=False), 1, 2)
    archive.mark_nsfw(("rd2", "a.mp4"))
    f2.film("tmdb-film:14433", "Zulu", year=1964, tmdb_id=14433, release_year=1964)
    f2.place("tmdb-film:14433", f2.file("z", "z.mp4", kind="film"))
    f2.segment("segment:tape", "BBC Two 1993 evening", year=1993, channel=None)
    f2.place("segment:tape", f2.file("tape", "t.mp4", kind="tape", chapters=[{"at": 0, "title": "Red Dwarf"}],
                                     item={"description": "BBC Two, an evening"}), how="segment")
    f2.show("tvmaze:83", "The Simpsons", episodes=((1, 1),))
    monkeypatch.setattr(tag_step, "details", lambda t: TMDB.get(t.get("tmdb")))
    monkeypatch.setattr(tag_step, "tvmaze_show", lambda i: {"genres": ["Comedy", "Science-Fiction"], "country": "GB"})
    with transaction() as conn:   # its entry in Wikipedia's popular-programme list (retire-programmes-json)
        rd = conn.execute("SELECT id FROM titles WHERE key = 'tvmaze:368'").fetchone()[0]
        wikipedia.put(conn, rd, {"channel": "BBC Two", "views": 9000}, "then")
    monkeypatch.setattr(service, "hand_corrections", lambda: HAND)
    HAND.clear()
    HAND["red dwarf"] = {"special": {"1x3": True}, "seasons": {"1": {"rating": "15"}}}
    lst = tmp_path / "list.txt"
    lst.write_text("Red Dwarf\nZulu\nBBC Two 1993 evening\n", encoding="utf-8")
    return lst


def episodes_of(key):
    return {(e["season_number"], e["episode_number"]): e for e in titles.title(key)["episodes"]}


def test_tags_exactly_the_listed_titles_and_saves_them_whole(catalogue):
    changed = service.run(catalogue)
    assert set(changed) == {"tvmaze:368", "tmdb-film:14433", "segment:tape"}
    rd = titles.title("tvmaze:368")
    assert [g["name"] for g in rd["labels"]["genres"]] == ["Sitcom", "Science Fiction"]
    assert rd["labels"]["rating"] == "12" and rd["labels"]["rating_source"] == "tmdb:GB"
    assert rd["labels"]["first_shown_on"] == "BBC Two" and rd["stamps"]["tag"] == "1" and rd["stamps"]["renown"] == "1"
    assert rd["renown"]["tmdb_votes"] == 468 and rd["renown"]["wikipedia_views"] == 9000
    assert rd["renown"]["score"] > 0 and rd["renown"]["renown_confidence"] > 0
    eps = episodes_of("tvmaze:368")
    assert eps[(1, 3)]["special"] and not eps[(1, 3)]["special_listed"]              # a special by hand
    assert eps[(0, 1)]["seasonal"] == "Christmas"
    assert (eps[(1, 2)]["rating"], eps[(1, 2)]["rating_source"]) == ("18", "reports")   # NSFW-reported
    assert eps[(1, 1)]["rating"] == "15" and eps[(1, 1)]["rating_source"] == "hand"     # the season rated by hand
    zulu = titles.title("tmdb-film:14433")
    assert [g["name"] for g in zulu["labels"]["genres"]] == ["Period", "War"] and zulu["labels"]["rating"] == "PG"
    seg = titles.title("segment:tape")
    assert [g["name"] for g in seg["labels"]["genres"]] == ["Sitcom", "Science Fiction"]
    assert {g["source"] for g in seg["labels"]["genres"]} == {"programmes"}
    assert titles.title("tvmaze:83")["stamps"]["tag"] is None                       # not on the list: not touched


def test_tagging_again_changes_nothing_and_a_hand_correction_taken_away_goes_back(catalogue):
    service.run(catalogue)
    service.run(catalogue)   # (a renown score ranks a title among those stored, so the first title's moves once the rest are)
    assert service.run(catalogue) == []                                               # the same rules: the same answer
    HAND.clear()
    assert "tvmaze:368" in service.run(catalogue)
    assert not episodes_of("tvmaze:368")[(1, 3)]["special"]
    assert episodes_of("tvmaze:368")[(1, 1)]["rating"] is None


def test_it_writes_no_report_and_no_catalogue_page(catalogue, tmp_path):
    service.run(catalogue)
    assert not (tmp_path / "user_reports").exists() and not (tmp_path / "public").exists()
    assert not list((tmp_path / "reports").glob("*")) if (tmp_path / "reports").exists() else True


def test_keys_are_the_same_as_names(catalogue):
    assert service.run(keys=["tmdb-film:14433"]) == ["tmdb-film:14433"]
    assert titles.title("tvmaze:368")["stamps"]["tag"] is None


def test_a_name_not_in_the_catalogue_is_reported_and_the_rest_carry_on(catalogue, tmp_path, capsys):
    lst = tmp_path / "other.txt"
    lst.write_text("Zulu\nNothing Known\n", encoding="utf-8")
    assert service.run(lst) == ["tmdb-film:14433"]
    assert "Nothing Known" in capsys.readouterr().err


def test_all_is_refused_without_a_confirmed_correction(catalogue):
    with pytest.raises(SystemExit, match="confirmed correction"):
        service.run(everything=True)
    assert titles.title("tvmaze:368")["stamps"]["tag"] is None


def test_all_with_a_confirmed_correction_says_how_many_and_rewrites_every_title(catalogue, capsys):
    changed = service.run(everything=True, confirmed="absolute-renown")
    err = capsys.readouterr().err
    assert "all 4 titles" in err and "absolute-renown" in err
    assert set(changed) >= {"tvmaze:368", "tvmaze:83"} and titles.title("tvmaze:83")["stamps"]["tag"] == "1"


def test_it_needs_exactly_one_way_to_say_what_to_tag(catalogue):
    with pytest.raises(SystemExit):
        service.run()
    with pytest.raises(SystemExit):
        service.run(catalogue, keys=["tvmaze:368"])


def test_a_wrong_hand_correction_stops_it_before_anything_is_saved(catalogue):
    HAND["red dwarf"] = {"genres": ["Sitcm"]}
    with pytest.raises(SystemExit, match="titles.json"):
        service.run(catalogue)
    assert titles.title("tvmaze:368")["stamps"]["tag"] is None


def test_a_second_writer_is_refused(catalogue):
    lock.acquire("request")
    with pytest.raises(SystemExit, match="request"):
        service.run(catalogue)
    lock.release()


def test_copies_are_left_alone(catalogue):
    before = copies.of_title("tvmaze:368")
    service.run(catalogue)
    assert [(c["id"], c["file_key"]) for c in copies.of_title("tvmaze:368")] == [(c["id"], c["file_key"]) for c in before]
