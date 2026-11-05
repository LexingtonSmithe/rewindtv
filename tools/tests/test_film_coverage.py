"""Film collection coverage, stage 1 (film-collection-coverage R1, R2): a requested film is searched for in every
collection and classified as a film by its kind, whatever its collection; a show's uploads go the way they always
have. Saved archive.org metadata, no network."""
import json
from pathlib import Path

import pytest

from rewind.library import films, programme_match
from rewind.library.steps import classify, find
from rewind.library.steps.find import request_prog

DATA = Path(__file__).parent / "data"
SAVED = json.loads((DATA / "archive_films.json").read_text(encoding="utf-8"))
LITTLE_SHOP = "little-shop-of-horrors-1986-vhs-rip"

# A made-up off-air episode in a TV bucket, and the same shape of upload in other homes.
EPISODE = {"metadata": {"title": "Red Dwarf S01E01 BBC2 1988", "collection": ["television"], "date": "1988",
                        "description": "Recorded off air from BBC2.", "mediatype": "movies"},
           "files": [{"name": "rd.mp4", "format": "h.264", "length": "1740.0", "source": "original"}]}


def film_upload(collection, title="The Italian Job (1969)", year="1969"):
    return {"metadata": {"title": title, "collection": collection, "year": year, "language": "eng",
                         "description": "A heist film.", "mediatype": "movies"},
            "files": [{"name": "film.mp4", "format": "h.264", "length": "5940.0", "source": "original"}]}


@pytest.fixture
def uploads(monkeypatch):
    """The uploads classify can fetch: the saved ones, plus any a test adds."""
    known = dict(SAVED)
    monkeypatch.setattr(classify, "item_metadata", lambda identifier: known[identifier])
    return known


# ---------- R1: the film find ----------

@pytest.fixture
def asked(monkeypatch):
    """The search queries programme_hits sends (each answered with nothing)."""
    queries = []

    def fetch(url, timeout=60):
        queries.append(url)
        return {"response": {"docs": [], "numFound": 0}}

    monkeypatch.setattr(programme_match, "fetch_json", fetch)
    monkeypatch.setattr(programme_match, "SEARCH_PAUSE", 0)
    return queries


def test_the_film_search_looks_in_every_collection(asked):
    find.find_film("The Italian Job")
    assert len(asked) == 1
    assert "feature_films" not in asked[0] and "collection" not in asked[0]


def test_the_show_search_still_leaves_feature_films_out(asked):
    find.find("Red Dwarf")
    assert len(asked) == 1 and "NOT%20collection%3Afeature_films" in asked[0]


def test_find_film_searches_each_name_once_as_a_film(monkeypatch):
    calls = []
    monkeypatch.setattr(find, "programme_hits",
                        lambda progs, films=False: calls.append((progs[0]["name"], films)) or {"a": "A"})
    assert find.find_film("Alien", ["alien", "Aliens"]) == {"a": "A"}
    assert calls == [("Alien", True), ("Aliens", True)]


# ---------- R2: the trust tiers ----------

@pytest.mark.parametrize("collection, tier", [
    (["feature_films"], "trusted"),
    (["opensource_movies"], "trusted"),
    ("opensource_movies", "trusted"),                      # archive.org gives a single collection as a string
    (["vhsvault"], "untrusted"),
    (["vhsmovies", "vhsvault"], "untrusted"),
    (["television"], "untrusted"),
    ([], "untrusted"),
    (["twitchstreams"], "refused"),
    (["dailymotion-backup-123"], "refused"),
    (["community", "opensource_movies"], "trusted"),       # trusted if any is trusted (R2.3)...
    (["twitchstreams", "opensource_movies"], "trusted"),   # ...even beside a refused one
    (["community", "mnnny"], "refused"),                   # else refused if any is refused
])
def test_trust_tier(collection, tier):
    assert films.trust_tier({"collection": collection}) == tier


# ---------- R2.1: routing by the requested title's kind ----------

def test_little_shop_used_to_get_through_as_an_episode_without_the_film_checks(uploads):
    """What happened before: searched outside feature films and classified as a show's would be, Little Shop of
    Horrors (vhsvault) came back as an *episode* entry, which place then puts on the film without any film check."""
    found = classify.classify_found(LITTLE_SHOP, request_prog("Little Shop of Horrors"))
    assert [e["kind"] for e in found] == ["episode"]


def test_little_shop_requested_as_a_film_goes_through_the_film_checks(uploads):
    found = classify.classify_found(LITTLE_SHOP, request_prog("Little Shop of Horrors"), kind="film")
    assert len(found) == 1
    e = found[0]
    assert e["kind"] == "film" and e["tier"] == "untrusted" and e["year"] == 1986
    assert e["file"] == "LITTLE SHOP OF HORRORS 1986 VHS RIP.ia.mp4" and e["duration"] == 6404.77
    assert e["language"] is None   # archive.org gives it no language: not known, so not turned away for it


def test_a_show_upload_in_a_tv_bucket_is_classified_as_before(uploads):
    """The show-regression guard: an off-air episode in `television` (a film collection's untrusted tier) still goes
    through the show path when a show is requested, and comes back an episode."""
    uploads["rd-tv"] = EPISODE
    found = classify.classify_found("rd-tv", request_prog("Red Dwarf"))
    assert [e["kind"] for e in found] == ["episode"]


def test_the_same_upload_requested_as_a_film_is_held_to_the_film_checks(uploads):
    uploads["rd-tv"] = EPISODE
    assert classify.classify_found("rd-tv", request_prog("Red Dwarf"), kind="film") == []
    reason = classify.classify_requested_film("rd-tv", {})[0]["reason"]
    assert reason == "film: not feature length in one file"


@pytest.mark.parametrize("collection, tier", [(["feature_films"], "trusted"), (["opensource_movies"], "trusted"),
                                               (["community"], "untrusted")])
def test_a_requested_films_copy_carries_its_tier(uploads, collection, tier):
    uploads["ij"] = film_upload(collection)
    found = classify.classify_found("ij", request_prog("The Italian Job"), kind="film")
    assert [(e["kind"], e["tier"]) for e in found] == [("film", tier)]


def test_a_refused_collection_is_turned_away_before_the_film_checks(uploads):
    uploads["ij"] = film_upload(["twitchstreams"])
    assert classify.classify_found("ij", request_prog("The Italian Job"), kind="film") == []
    assert classify.classify_requested_film("ij", {})[0]["reason"] == "film: refused collection"


def test_a_hand_exclude_still_turns_a_film_away(uploads):
    uploads["ij"] = film_upload(["feature_films"])
    assert classify.classify_found("ij", request_prog("The Italian Job"), {"exclude": "wrong film"}, kind="film") == []


def test_a_film_that_cannot_be_fetched_is_no_copy(monkeypatch):
    def down(identifier):
        raise OSError("archive.org is down")

    monkeypatch.setattr(classify, "item_metadata", down)
    assert classify.classify_found("ij", request_prog("The Italian Job"), kind="film") == []


# ---------- R5: the junk guards ----------

def rip_upload(collection, name="film.mp4", subjects=None):
    upload = film_upload(collection)
    upload["files"][0]["name"] = name
    if subjects:
        upload["metadata"]["subject"] = subjects
    return upload


@pytest.mark.parametrize("collection", [["feature_films"], ["vhsvault"]])
@pytest.mark.parametrize("name, subjects", [
    ("The.Italian.Job.1969.1080p.BluRay.x264.mp4", None),   # the marker only in the file name...
    ("film.mp4", ["heist", "BDRip"]),                      # ...or only in the subject tags
])
def test_a_modern_disc_rip_is_turned_away_wherever_it_says_so(uploads, collection, name, subjects):
    """R5.2, on every tier: the title is clean, the marker is in the file name or the subjects."""
    uploads["ij"] = rip_upload(collection, name, subjects)
    assert classify.classify_requested_film("ij", {})[0]["reason"] == "film: modern disc rip"


def test_a_vhs_rip_is_not_a_disc_rip(uploads):
    """Little Shop's subjects say "VHS rip": an off-tape copy, which is what's wanted."""
    assert classify.classify_requested_film(LITTLE_SHOP, {})[0]["status"] == "ok"


def no_year(collection):
    upload = film_upload(collection)
    del upload["metadata"]["year"]
    return upload


def test_a_trusted_film_with_no_year_goes_on_with_none(uploads):
    """R5.3: a trusted copy with no year isn't turned away for it; its description will be the judge."""
    uploads["ij"] = no_year(["opensource_movies"])
    found = classify.classify_found("ij", request_prog("The Italian Job"), kind="film")
    assert [(e["tier"], e["year"]) for e in found] == [("trusted", None)]


def test_an_untrusted_film_with_no_year_is_still_turned_away(uploads):
    uploads["ij"] = no_year(["vhsvault"])
    assert classify.classify_requested_film("ij", {})[0]["reason"] == "film: no year"


def test_a_trusted_film_from_outside_the_years_is_still_turned_away(uploads):
    uploads["ij"] = film_upload(["feature_films"], year="1955")
    assert classify.classify_requested_film("ij", {})[0]["reason"] == "film: not from 1960-2005"


# ---------- R4: what we know of the film, before any upload is judged ----------

LITTLE_SHOP_TMDB = {  # TMDB's /movie answer, cut to what film_reference reads
    "id": 10776, "title": "Little Shop of Horrors", "release_date": "1986-12-19",
    "genres": [{"name": "Comedy"}, {"name": "Horror"}, {"name": "Music"}],
    "overview": "Seymour, a meek floral assistant, discovers a mysterious plant with an appetite for human blood.",
    "keywords": {"keywords": [{"name": "musical"}, {"name": "dark comedy"}, {"name": "carnivorous plant"}]},
    "production_countries": [], "vote_count": 1500}
LITTLE_SHOP_FILM = {"key": "tmdb-film:10776", "kind": "film", "name": "Little Shop of Horrors", "year": 1986,
                    "tmdb_id": 10776, "release_year": 1986}


def test_the_reference_is_tmdbs_overview_keywords_genres_and_year(fake_web):
    asked, answers = fake_web
    answers["/movie/10776"] = LITTLE_SHOP_TMDB
    assert films.film_reference(LITTLE_SHOP_FILM) == {
        "overview": LITTLE_SHOP_TMDB["overview"], "keywords": ["musical", "dark comedy", "carnivorous plant"],
        "genres": ["Comedy", "Horror", "Music"], "year": 1986}


def test_tag_reads_the_same_details_from_the_cache(fake_web):
    """R4.1: the reference is asked for exactly as tag asks (sources.tmdb.details), so one request serves both."""
    from rewind.library.sources.tmdb import details
    asked, answers = fake_web
    answers["/movie/10776"] = LITTLE_SHOP_TMDB
    films.film_reference(LITTLE_SHOP_FILM)
    details({"tmdb": LITTLE_SHOP_FILM["tmdb_id"], "kind": LITTLE_SHOP_FILM["kind"]})   # as tag.gather does
    assert len(asked) == 1


def test_without_a_release_date_the_titles_year_stands_in(fake_web):
    asked, answers = fake_web
    answers["/movie/10776"] = {**LITTLE_SHOP_TMDB, "release_date": ""}
    assert films.film_reference(LITTLE_SHOP_FILM)["year"] == 1986


@pytest.mark.parametrize("answer", [
    500,                                                              # TMDB can't be asked now (R4.2)...
    404,                                                              # ...or hasn't the film...
    {**LITTLE_SHOP_TMDB, "overview": "", "keywords": {"keywords": []}},   # ...or says nothing to judge by
])
def test_nothing_to_judge_by_is_no_reference_not_a_crash(fake_web, answer):
    asked, answers = fake_web
    answers["/movie/10776"] = answer
    assert films.film_reference(LITTLE_SHOP_FILM) is None


def test_a_film_not_on_tmdb_asks_nothing(fake_web):
    asked, answers = fake_web
    assert films.film_reference({**LITTLE_SHOP_FILM, "tmdb_id": None}) is None
    assert asked == []
