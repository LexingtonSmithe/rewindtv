"""Rewind Video's trailers (rewind-video phase 2, R6, design 3): which uploads are trailers of their era
(`library.trailers`), the film each advertises and its rating, the search a year at a time (`steps.find.find_trailers`)
and the `trailers` service, with archive.org, TMDB and the link check stood in for."""
import pytest

from rewind.library import trailers as rules
from rewind.library.steps.find import find_trailers
from rewind.services import trailers as service
from rewind.store import trailers as store
from rewind.store import upload_excludes
from rewind.store.connect import connection, transaction


def video(name, length=120, height=480, source="original"):
    return {"name": name, "source": source, "length": str(length), "height": str(height)}


def classify(title, files=None, md=None, desc=""):
    return rules.classify_trailer("up", md or {"year": "1993"}, files or [video("a.mp4")], title, desc)


# ---------- what is a trailer (R6.4, R6.5) ----------

def test_a_trailer_of_its_era_names_its_film_and_year():
    assert classify("Jurassic Park (1993) Theatrical Trailer") == [
        {"file": "a.mp4", "length": 120.0, "label": "Jurassic Park (1993) Theatrical Trailer", "film": "Jurassic Park",
         "year": 1993}]


@pytest.mark.parametrize("title, why", [
    ("Jurassic Park (1993)", "not a trailer"),
    ("Jurassic Park full movie trailer", "not a trailer: a film"),
    ("Jurassic Park trailer - behind the scenes", "not a trailer: a film"),
    ("Jurassic Park 4K trailer", "not of its era"),
    ("Jurassic Park Trailer HD 1080p", "not of its era"),
    ("Jurassic Park trailer remastered", "not of its era"),
    ("Jurassic Park fan made trailer", "not of its era"),
    ("Jurassic Park trailer reaction", "not of its era"),
    ("Jurassic Park PS2 game trailer", "not a trailer: a film"),
    ("Jurassic World (2015) trailer", "a trailer from after 2010"),
    ("Jurassic Park trailer (German dub)", "not in English"),
])
def test_what_isnt_a_trailer_of_its_era_is_turned_away_with_why(title, why):
    assert classify(title).startswith(why)


def test_language_from_archive_org_counts():
    assert classify("Le Fabuleux Destin trailer", md={"year": "2001", "language": "fre"}) == "not in English"


def test_taller_than_a_tape_is_a_modern_upload():
    assert classify("Speed (1994) trailer", [video("a.mp4", height=1080)]).startswith("not off a tape")


def test_too_short_or_a_long_reel_is_turned_away():
    assert classify("Speed (1994) trailer", [video("a.mp4", length=12)]) == "shorter than 30 seconds"
    assert classify("Trailers from 1994", [video("a.mp4", length=1800)]) == "a reel of trailers in one file (not split yet)"


def test_an_upload_of_many_trailers_gives_one_each_named_by_its_file():
    files = [video("Speed (1994) trailer.mp4"), video("True Lies 1994 trailer.mp4"), video("clip.mp4", length=10)]
    found = classify("1994 movie trailers", files, md={"year": "1994"})
    assert [(t["film"], t["year"]) for t in found] == [("Speed", 1994), ("True Lies", 1994)]


@pytest.mark.parametrize("label, year, film", [
    ("Jurassic Park (1993) Official Theatrical Trailer", None, ("Jurassic Park", 1993)),
    ("TRUE LIES - UK VHS TRAILER", 1994, ("True Lies", 1994)),
    ("US Marshals trailer #2", 1998, ("US Marshals", 1998)),
    ("The Final Countdown teaser", 1980, ("The Final Countdown", 1980)),
])
def test_the_film_comes_from_the_title_with_the_trailer_words_taken_off(label, year, film):
    assert rules.film_from(label, year) == film


# ---------- its rating (R6.3) ----------

def test_the_rating_is_the_held_films_then_tmdbs_gb_then_us_else_15():
    details = {1: {"ratings": {"GB": "12A", "US": "PG-13"}}, 2: {"ratings": {"US": "R"}}, 3: {"ratings": {}}}.get
    assert rules.rate(1, {1: "PG"}, details) == ("PG", "title")
    assert rules.rate(1, {}, details) == ("12", "tmdb-gb")
    assert rules.rate(2, {}, details) == ("15", "tmdb-us")
    assert rules.rate(3, {}, details) == ("15", "unknown")
    assert rules.rate(None, {}, details) == ("15", "unknown")


# ---------- the search (design 3) ----------

def test_the_search_pages_through_a_year():
    asked = []

    def fetch(url):
        asked.append(url)
        page = int(url.split("page=")[1].split("&")[0])
        docs = [{"identifier": f"t{page}-{i}", "title": "A trailer"} for i in range(2)]
        return {"response": {"numFound": 1500, "docs": docs}}

    found = find_trailers(1994, fetch=fetch, pause=0)
    assert len(asked) == 2 and "year%3A1994" in asked[0]
    assert list(found) == ["t1-0", "t1-1", "t2-0", "t2-1"]


# ---------- the service ----------

UPLOADS = {
    "jaws-2-vhs-trailer": ("Jaws 2 (1978) Theatrical Trailer", [video("Jaws 2.mp4")]),
    "titanic-hd": ("Titanic 4K trailer", [video("t.mp4")]),
    "speed-trailer": ("Speed (1994) trailer", [video("Speed.mp4")]),
    "dead-link-trailer": ("Heat (1995) trailer", [video("Heat.mp4")]),
    "excluded-trailer": ("Alien (1979) trailer", [video("Alien.mp4")]),
    "held-film": ("Hook (1991) trailer", [video("Hook.mp4")]),
}
TMDB = {"Jaws 2": {"id": 579, "title": "Jaws 2", "original_title": "Jaws 2", "release_date": "1978-06-16"},
        "Speed": {"id": 1637, "title": "Speed", "original_title": "Speed", "release_date": "1994-06-09"}}


def fakes():
    asked = {"metadata": [], "probe": []}

    def metadata(identifier):
        asked["metadata"].append(identifier)
        title, files = UPLOADS[identifier]
        return {"metadata": {"title": title, "year": "1995", "description": "<p>From a VHS</p>"}, "files": files}

    def search(q, year=None):
        film = TMDB.get(q)
        return [film] if film else []

    def probe(identifier, file_name):
        asked["probe"].append(identifier)
        return "gone" if identifier == "dead-link-trailer" else "ok"

    return asked, dict(find=lambda year: {k: v[0] for k, v in UPLOADS.items()}, metadata=metadata, search=search,
                       details={579: {"ratings": {"GB": "PG"}}, 1637: {"ratings": {"US": "R"}}}.get, probe=probe)


def test_the_service_keeps_trailers_of_their_era_and_says_why_it_turned_the_rest_away(f2):
    f2.file("held-film", "Hook.mp4", kind="film")
    with transaction() as conn:
        upload_excludes.put(conn, "excluded-trailer", "not wanted")
    asked, sources = fakes()
    log = service.run([1995], **sources)

    pool = {(t["film_name"], t["film_year"]): (t["rating"], t["rating_source"]) for t in store.pool()}
    assert pool == {("Jaws 2", 1978): ("PG", "tmdb-gb"), ("Speed", 1994): ("15", "tmdb-us")}
    # The ones left alone were never fetched
    assert "excluded-trailer" not in asked["metadata"] and "held-film" not in asked["metadata"]
    assert any("titanic-hd: not of its era" in x for x in log["turned away"])
    assert any("dead-link-trailer/Heat.mp4: doesn't play" in x for x in log["turned away"])
    assert sorted(x.split(":")[0] for x in log["left"]) == ["excluded-trailer", "held-film"]
    # Saved as trailers, link-checked, waiting for their loudness
    kind, playable, loudness = connection().execute(
        "SELECT k.name, f.playable, f.loudness_check FROM media_files f JOIN media_kinds k ON k.id = f.kind_id "
        "WHERE f.file_name = 'Jaws 2.mp4'").fetchone()
    assert (kind, playable, loudness) == ("trailer", 1, 0)
    report = service.REPORT.read_text(encoding="utf-8")
    assert report.startswith("trailers --years 1995") and "Kept (2):" in report


def test_a_second_run_leaves_the_trailers_it_holds_alone(f2):
    asked, sources = fakes()
    service.run([1995], **sources)
    kept = store.pool()
    asked2, sources2 = fakes()
    log = service.run([1995], **sources2)
    assert "jaws-2-vhs-trailer: already held as a trailer" in log["left"]
    assert "jaws-2-vhs-trailer" not in asked2["metadata"]
    assert store.pool() == kept


def test_tmdb_out_of_reach_keeps_the_trailer_by_its_own_name(f2):
    _, sources = fakes()

    def broken(q, year=None):
        raise OSError("no TMDB key")

    service.run([1995], **{**sources, "search": broken})
    assert {t["rating_source"] for t in store.pool()} == {"unknown"}
    assert {t["film_name"] for t in store.pool()} >= {"Jaws 2", "Speed"}


@pytest.mark.parametrize("text, years", [("1997", [1997]), ("1985-1988", [1985, 1986, 1987, 1988])])
def test_years_are_one_or_a_range(text, years):
    assert service.parse_years(text) == years


@pytest.mark.parametrize("text", ["nineties", "2000-1990", "97"])
def test_other_years_are_refused(text):
    with pytest.raises(ValueError):
        service.parse_years(text)


def test_an_upload_or_a_search_that_cant_be_fetched_is_noted_and_the_run_carries_on(f2):
    """archive.org's odd bad minute (a timeout in 1987 stopped the first real run): the failure is noted, the rest
    are kept, and a second run picks up what failed."""
    import urllib.error

    asked, sources = fakes()
    metadata = sources["metadata"]

    def flaky(identifier):
        if identifier == "jaws-2-vhs-trailer":
            raise urllib.error.URLError("timed out")
        return metadata(identifier)

    def find(year):
        if year == 1996:
            raise urllib.error.URLError("search down")
        return sources["find"](year)

    log = service.run([1995, 1996], **{**sources, "metadata": flaky, "find": find})
    assert any(x.startswith("jaws-2-vhs-trailer: couldn't be fetched") for x in log["failed"])
    assert any(x.startswith("the search for 1996") for x in log["failed"])
    assert {t["film_name"] for t in store.pool()} >= {"Speed"} and "Jaws 2" not in {t["film_name"] for t in store.pool()}
    assert "Failed (2):" in service.REPORT.read_text(encoding="utf-8")

    _, again = fakes()
    service.run([1995], **again)
    assert "Jaws 2" in {t["film_name"] for t in store.pool()}


def test_the_report_is_written_however_the_run_ends(f2):
    _, sources = fakes()

    def interrupted(identifier):
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        service.run([1995], **{**sources, "metadata": interrupted})
    assert service.REPORT.read_text(encoding="utf-8").startswith("trailers --years 1995")


def test_a_date_given_as_a_list_is_its_first_value(f2):
    """The 2002 run stopped on an upload whose date archive.org gives as a list."""
    _, sources = fakes()
    metadata = sources["metadata"]

    def listed(identifier):
        meta = metadata(identifier)
        return {**meta, "metadata": {**meta["metadata"], "date": ["2002", "2002-05-01"], "addeddate": ["2010-01-01"]}}

    service.run([1995], **{**sources, "metadata": listed})
    assert connection().execute("SELECT date FROM archive_items WHERE identifier = 'speed-trailer'").fetchone() == (
        "2002",)
    assert rules.year_of({"date": ["", "1994-01-01"]}) == 1994 and rules.year_of({"date": []}) is None


def test_an_upload_only_looked_at_before_is_still_taken(f2):
    """Fetching an upload's metadata keeps a "not classified" row: that isn't an upload held as something else."""
    from rewind.store import archive
    archive.save_raw_metadata("speed-trailer", {"metadata": {"title": "Speed (1994) trailer"}, "files": []})
    _, sources = fakes()
    log = service.run([1995], **sources)
    assert not any(x.startswith("speed-trailer") for x in log["left"])
    assert "Speed" in {t["film_name"] for t in store.pool()}
