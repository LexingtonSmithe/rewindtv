"""Film collection coverage (film-collection-coverage R1-R5): a requested film is searched for in every collection,
classified as a film by its kind whatever its collection, held to the film checks, and corroborated against what
TMDB says of it; a show's uploads go the way they always have. Saved archive.org and TMDB answers, no network."""
import json
from pathlib import Path

import pytest

from rewind.library import corroboration, films, programme_match
from rewind.library.sources.tmdb import _trim_credits, _trim_movie
from rewind.library.steps import classify, find
from rewind.library.steps.find import request_prog

DATA = Path(__file__).parent.parent / "data"
SAVED = json.loads((DATA / "archive_films.json").read_text(encoding="utf-8"))
TMDB = json.loads((DATA / "tmdb_film_details.json").read_text(encoding="utf-8"))   # /movie and /movie/credits
LITTLE_SHOP = "little-shop-of-horrors-1986-vhs-rip"
RUNNING_SCARED_2006 = "running-scared_202610"   # Paul Walker's, in opensource_movies: no year anywhere on it
LITTLE_SHOP_ID, RUNNING_SCARED_1986_ID = 10776, 15698   # TMDB: Little Shop of Horrors (1986); Billy Crystal's


def reference(movie_id):
    """films.film_reference's answer for a saved TMDB film."""
    d = _trim_movie(TMDB["movies"][str(movie_id)])
    return {"overview": d["overview"], "keywords": d["keywords"], "genres": d["genres"],
            "year": int(d["release_date"][:4]), "title": d["title"], "tmdb": movie_id}


@pytest.fixture(autouse=True)
def cast_and_crew(monkeypatch):
    """films.film_people from the saved credits (None for a film not saved); records each film asked about."""
    asked = []

    def people(tmdb_id):
        asked.append(tmdb_id)
        saved = TMDB["credits"].get(str(tmdb_id))
        return _trim_credits(saved) if saved else None

    monkeypatch.setattr(classify, "film_people", people)
    return asked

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
    (["moviesandfilms"], "trusted"),
    ("feature_films", "trusted"),                          # archive.org gives a single collection as a string
    (["opensource_movies"], "untrusted"),                  # the open Community Video bucket (owner, 5 Nov 2026)
    (["vhsvault"], "untrusted"),
    (["vhsmovies", "vhsvault"], "untrusted"),
    (["television"], "untrusted"),
    ([], "untrusted"),
    (["twitchstreams"], "refused"),
    (["dailymotion-backup-123"], "refused"),
    (["opensource_movies", "feature_films"], "trusted"),   # trusted if any is trusted (R2.3)...
    (["twitchstreams", "feature_films"], "trusted"),       # ...even beside a refused one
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
    found = classify.classify_found(LITTLE_SHOP, request_prog("Little Shop of Horrors"), kind="film",
                                    reference=reference(LITTLE_SHOP_ID))
    assert len(found) == 1
    e = found[0]
    assert e["kind"] == "film" and e["tier"] == "untrusted" and e["year"] == 1986 and e["corroboration"] == "agrees"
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


@pytest.mark.parametrize("collection", [["feature_films"], ["moviesandfilms"]])
def test_a_trusted_copy_carries_its_tier(uploads, collection):
    """With nothing known of the film, a trusted copy is kept on trust (inconclusive)."""
    uploads["ij"] = film_upload(collection)
    found = classify.classify_found("ij", request_prog("The Italian Job"), kind="film")
    assert [(e["kind"], e["tier"], e["corroboration"]) for e in found] == [("film", "trusted", "inconclusive")]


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
    assert classify.classify_requested_film(LITTLE_SHOP, {}, reference(LITTLE_SHOP_ID))[0]["status"] == "ok"


def no_year(collection):
    upload = film_upload(collection, title="The Italian Job")
    del upload["metadata"]["year"]
    return upload


def test_a_trusted_film_with_no_year_goes_on_with_none(uploads):
    """R5.3: a trusted copy with no year isn't turned away for it; its description will be the judge."""
    uploads["ij"] = no_year(["feature_films"])
    found = classify.classify_found("ij", request_prog("The Italian Job"), kind="film")
    assert [(e["tier"], e["year"]) for e in found] == [("trusted", None)]


def test_an_untrusted_film_with_no_year_is_still_turned_away(uploads):
    uploads["ij"] = no_year(["vhsvault"])
    assert classify.classify_requested_film("ij", {})[0]["reason"] == "film: no year"


def test_a_trusted_film_from_outside_the_years_is_still_turned_away(uploads):
    uploads["ij"] = film_upload(["feature_films"], title="Plan 9 from Outer Space", year="1957")
    assert classify.classify_requested_film("ij", {})[0]["reason"] == "film: not from 1960-2005"


@pytest.mark.parametrize("title, year, date, expected", [
    ("Quadrophenia (1979)", None, "2026-09-15", 1979),   # the title's year, not the upload's date
    ("Quadrophenia", None, "2026-09-15", "film: no year"),   # an upload's date is no year at all (untrusted)
    ("Quadrophenia", "1979", None, 1979),
    ("Quadrophenia (1979)", "1983", None, 1979),         # the title's year comes first
])
def test_the_films_year_is_the_titles_never_an_upload_date(title, year, date, expected):
    upload = film_upload(["vhsvault"], title=title, year=year)
    md = {k: v for k, v in upload["metadata"].items() if v is not None}
    if date:
        md["date"] = date
    e = films.classify_film("q", md, upload["files"], title, "", lambda reason: {"reason": reason})
    assert e.get("year", e.get("reason")) == expected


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
        "genres": ["Comedy", "Horror", "Music"], "year": 1986, "title": "Little Shop of Horrors", "tmdb": 10776}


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


# ---------- R3: corroboration, and the matrix ----------

def film(identifier, **fields):
    """classify_found for a requested film, against a saved film's reference (or `ref`), naming it `name`."""
    ref = fields.pop("ref", None)
    name = fields.pop("name", "Little Shop of Horrors")
    rejected = {}
    found = classify.classify_found(identifier, request_prog(name), kind="film", reference=ref, rejected=rejected)
    return found, rejected.get(identifier)


def upload(collection, title, description="", year="1986", subjects=None):
    md = {"title": title, "collection": collection, "description": description, "mediatype": "movies",
          **({"year": year} if year else {}), **({"subject": subjects} if subjects else {})}
    return {"metadata": md, "files": [{"name": "film.mp4", "format": "h.264", "length": "5400.0",
                                       "source": "original"}]}


def test_little_shop_agrees_and_is_kept_though_untrusted(uploads, cast_and_crew):
    """R3.6: vhsvault, but it names Seymour and carries the film's keywords."""
    found, why = film(LITTLE_SHOP, ref=reference(LITTLE_SHOP_ID))
    assert [(e["tier"], e["corroboration"]) for e in found] == [("untrusted", "agrees")] and why is None
    assert cast_and_crew == []   # agreeing needs no cast list: it's only asked for before a "disagrees"


def test_the_wrong_running_scared_is_turned_away_though_trusted(uploads, cast_and_crew):
    """R3.6: Paul Walker's 2006 film, offered as Billy Crystal's 1986 one, from a trusted collection; the
    upload has no year to give it away, but it names Joey Gazelle, Oleg, Rydell and its cast, none of them the 1986
    film's people or places, nor its cast or crew. (Since opensource_movies became untrusted, it's turned away for
    having no year before it's judged; here it's offered from a trusted collection to keep the judging tested.)"""
    uploads[RUNNING_SCARED_2006] = {**uploads[RUNNING_SCARED_2006], "metadata": {
        **uploads[RUNNING_SCARED_2006]["metadata"], "collection": "feature_films"}}
    found, why = film(RUNNING_SCARED_2006, ref=reference(RUNNING_SCARED_1986_ID), name="Running Scared")
    assert found == []
    assert why.startswith("corroboration: disagrees (trusted): names ")
    assert cast_and_crew == [RUNNING_SCARED_1986_ID]


def test_a_sparse_trusted_copy_is_kept_on_trust(uploads):
    uploads["sparse"] = upload(["feature_films"], "Little Shop of Horrors")
    found, why = film("sparse", ref=reference(LITTLE_SHOP_ID))
    assert [(e["tier"], e["corroboration"]) for e in found] == [("trusted", "inconclusive")]


def test_a_sparse_untrusted_copy_is_turned_away(uploads):
    uploads["sparse"] = upload(["vhsvault"], "Little Shop of Horrors")
    found, why = film("sparse", ref=reference(LITTLE_SHOP_ID))
    assert found == [] and why == "corroboration: inconclusive (untrusted): too little to judge by"


def test_a_generic_untrusted_upload_is_turned_away(uploads):
    uploads["generic"] = upload(["community"], "Little Shop of Horrors - Classic Movie Collection Vol 3",
                                "Great films from the golden age of cinema, restored for you to enjoy.")
    found, why = film("generic", ref=reference(LITTLE_SHOP_ID))
    assert found == [] and why.startswith("corroboration: inconclusive (untrusted)")


def test_an_untrusted_copy_of_a_film_tmdb_knows_nothing_of_is_turned_away(uploads):
    found, why = film(LITTLE_SHOP, ref=None)
    assert found == [] and why == "corroboration: inconclusive (untrusted): nothing known of the film"


CAST_LIST = ("Starring Rick Moranis, Ellen Greene, Vincent Gardenia and Steve Martin, with Bill Murray and John "
             "Candy. Directed by Frank Oz from the off-Broadway hit by Howard Ashman and Alan Menken, with songs "
             "and a giant puppet built by Lyle Conway.")


def test_a_cast_list_is_judged_by_the_films_cast_not_its_characters(uploads, cast_and_crew):
    """A trusted upload describing the film by its cast and crew names nobody TMDB's overview does (that names
    characters), so the cast and crew are asked for, and they agree: kept, not a false "disagrees"."""
    uploads["cast"] = upload(["feature_films"], "Little Shop of Horrors", CAST_LIST)
    found, why = film("cast", ref=reference(LITTLE_SHOP_ID))
    assert [e["corroboration"] for e in found] == ["agrees"] and cast_and_crew == [LITTLE_SHOP_ID]


def test_with_no_cast_and_crew_to_ask_a_trusted_copy_is_kept(uploads, cast_and_crew):
    """R4.2: TMDB's credits can't be had, so the mismatch of names proves nothing: inconclusive, kept on trust."""
    uploads["cast"] = upload(["feature_films"], "Little Shop of Horrors", CAST_LIST)
    found, why = film("cast", ref={**reference(LITTLE_SHOP_ID), "tmdb": 1})   # (no credits saved for 1)
    assert [e["corroboration"] for e in found] == ["inconclusive"] and cast_and_crew == [1]


def test_a_year_well_away_from_the_films_is_a_different_film(uploads):
    uploads["remake"] = upload(["feature_films"], "Running Scared (1999)", year=None)
    found, why = film("remake", ref=reference(RUNNING_SCARED_1986_ID), name="Running Scared")
    assert found == [] and why == "corroboration: disagrees (trusted): year 1999, the film is 1986"


def test_a_later_year_on_an_off_air_recording_is_when_it_was_shown(uploads):
    uploads["bbc"] = upload(["feature_films"], "Running Scared - BBC One, 2004", year=None)
    found, why = film("bbc", ref=reference(RUNNING_SCARED_1986_ID), name="Running Scared")
    assert [e["corroboration"] for e in found] == ["inconclusive"]


# ---------- the scorer itself ----------

@pytest.mark.parametrize("year, title, description, expected", [
    (1986, "Little Shop", "", 1986),
    (1986, "Running Scared (2006)", "", 2006),            # the title's year comes first
    (None, "Running Scared", "Made in 2006.", 2006),
    (None, "Little Shop", "From 1986, after the 1960 film.", None),   # two years: it isn't saying
    (2024, "Little Shop", "", None),                      # an upload's date, not the film's
])
def test_the_uploads_year(year, title, description, expected):
    assert corroboration.upload_year(year, title, description) == expected


def test_a_year_in_the_films_own_name_is_not_its_year():
    assert corroboration.upload_year(None, "2001 A Space Odyssey", "", ("2001: A Space Odyssey",)) is None
    assert corroboration.upload_year(None, "2001 A Space Odyssey (1968)", "", ("2001: A Space Odyssey",)) == 1968


def test_names_are_capitalised_words_but_not_a_sentences_first():
    text = "Mafia flunky Joey Gazelle hides the gun. Oleg finds it. He gives it to Mr. Rydell's men. VHS TAPE"
    assert corroboration.names(text) == {"joey", "gazelle", "rydell"}


def test_a_thin_description_never_disagrees():
    """Three names of its own, none the film's, but too short to be prose: inconclusive, not disagrees."""
    verdict, why = corroboration.corroborate({"title": "Running Scared", "description": "Joey Gazelle, Oleg, Rydell.",
                                              "subjects": [], "year": None},
                                             reference(RUNNING_SCARED_1986_ID), "Running Scared",
                                             lambda: pytest.fail("cast asked for a thin description"))
    assert verdict == "inconclusive"


def test_genre_words_alone_never_agree():
    verdict, why = corroboration.corroborate({"title": "Little Shop", "description": "A musical horror comedy.",
                                              "subjects": ["Comedy", "Horror", "Musical"], "year": 1986},
                                             reference(LITTLE_SHOP_ID), "Little Shop of Horrors")
    assert verdict == "inconclusive"


# ---------- R6: a feature film attached to a show ----------

RUNNING_SCARED_SHOW = {"key": "tvmaze:36113", "kind": "show", "name": "Running Scared", "runtime": 25,
                       "first_year": 1986, "last_year": 1986}


@pytest.mark.parametrize("title, minutes, how, clash", [
    (RUNNING_SCARED_SHOW, 122, "none", True),     # R6.3: the stored Running Scared file, on the 25-minute BBC show
    (RUNNING_SCARED_SHOW, 122, "date", False),    # placed on an episode or special: never a clash
    (RUNNING_SCARED_SHOW, 50, "none", False),     # unplaced, but not feature length
    ({**RUNNING_SCARED_SHOW, "runtime": 45}, 90, "none", False),   # a 90-minute special of a 45-minute show: 2x
    ({**RUNNING_SCARED_SHOW, "runtime": None}, 122, "none", False),   # no slot known: can't say
    ({"key": "tmdb-film:15698", "kind": "film", "runtime": 106}, 122, "none", False),   # a film is a film
])
def test_kind_clash(title, minutes, how, clash):
    from rewind.library.steps import place
    assert place.kind_clash(title, {"duration": minutes * 60.0}, how) is clash


def test_a_kind_clash_is_split_off_and_the_rest_kept():
    from rewind.library.steps import place
    film_file, episode = {"id": "rs", "duration": 7323.58}, {"id": "ep", "duration": 1500.0}
    kept, clashes = place.without_kind_clashes(RUNNING_SCARED_SHOW, [(film_file, None, None, "none"),
                                                                      (episode, 1, 1, "numbers")])
    assert kept == [(episode, 1, 1, "numbers")] and clashes == [(film_file, None, None, "none")]


# ---------- the community bucket untrusted, the title's year, other scripts (owner decision, 5 Nov 2026) ----------

def test_the_community_bucket_is_untrusted_so_the_real_running_scared_upload_goes(uploads):
    found, why = film(RUNNING_SCARED_2006, ref=reference(RUNNING_SCARED_1986_ID), name="Running Scared")
    assert found == [] and why == "film: no year"


def test_a_thin_untrusted_copy_titled_with_the_films_year_agrees(uploads):
    uploads["ls"] = upload(["opensource_movies"], "Little Shop of Horrors (1986)")
    found, why = film("ls", ref=reference(LITTLE_SHOP_ID))
    assert [(e["tier"], e["corroboration"]) for e in found] == [("untrusted", "agrees")] and why is None


@pytest.mark.parametrize("title", [
    "Little Shop of Horrors",              # no year in the title (the upload's own year field doesn't count)
    "Little Shop of Horrors (1983)",       # another year
    "Horror Shop Live 1986",               # the year, but not the film's name
])
def test_a_thin_untrusted_copy_without_the_films_name_and_year_in_its_title_is_turned_away(uploads, title):
    uploads["ls"] = upload(["opensource_movies"], title)
    found, why = film("ls", ref=reference(LITTLE_SHOP_ID))
    assert found == [] and why == "corroboration: inconclusive (untrusted): too little to judge by"


def test_a_title_in_another_script_is_turned_away_as_not_in_english(uploads):
    uploads["ls"] = upload(["feature_films"], "فيلم (Little Shop of Horrors) 1986")
    found, why = film("ls", ref=reference(LITTLE_SHOP_ID))
    assert found == [] and why == "film: not in English (title in another script)"
