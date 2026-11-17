"""teletext-games: the quiz's rules (design 4), the `trivia` service (design 5.1) and the `quiz` service (design 5.2)."""
import json
import random
import socket
from collections import Counter
from datetime import date, datetime, timezone

import pytest

from rewind.backoffice import api
from rewind.library import quiz, quiz_pool
from rewind.services import quiz as quiz_service
from rewind.services import trivia as trivia_service
from rewind.store import quiz as store
from rewind.store.connect import transaction

# ---------- the era filter ----------


def api_q(i="a", text="Who presented Blockbusters?", right="Bob Holness", wrong=("Bob Monkhouse", "Les Dennis",
                                                                                  "Jim Bowen"), **kw):
    return {"id": i, "type": "text_choice", "question": {"text": text}, "correctAnswer": right,
            "incorrectAnswers": list(wrong), "category": "film_and_tv", "tags": ["era:1990s"], "isNiche": False,
            "difficulty": "easy", **kw}


@pytest.mark.parametrize("q, why", [
    (api_q(), None),
    (api_q(text="Which film won Best Picture in 1997?"), None),
    (api_q(type="image_choice"), "type"),
    (api_q(wrong=("One", "Two")), "type"),
    (api_q(isNiche=True), "niche"),
    (api_q(tags=["era:2010s"]), "era"),
    (api_q(text="Who won the 2012 Olympic 100m?"), "year"),
    (api_q(wrong=("2006", "1999", "1998"), right="1997"), "year"),
])
def test_what_suits_the_era(q, why):
    assert quiz.suits_era(q) == why


# ---------- a question as shown ----------

def test_the_answers_are_shuffled_by_the_id_and_right_says_where():
    a = quiz.shown("x:1", "trivia", "Q?", "Right", ["W1", "W2", "W3"], hint="h")
    b = quiz.shown("x:1", "trivia", "Q?", "Right", ["W1", "W2", "W3"], hint="h")
    assert a == b and a["answers"][a["right"]] == "Right" and sorted(a["answers"]) == ["Right", "W1", "W2", "W3"]
    assert a["hint"] == "h" and "explanation" not in a and "link" not in a


# ---------- questions from the catalogue ----------

def show(key, name, year=1990, channel="BBC One", genres=("Sitcom",), episodes=(), rating="PG", **kw):
    return {"key": key, "kind": "show", "name": name, "year": year, "first_shown_on": channel,
            "genres": list(genres), "rating": rating,
            "episodes": [{"season": 1, "number": i + 1, "title": t} for i, t in enumerate(episodes)], **kw}


def film(key, name, year=1964, **kw):
    return {"key": key, "kind": "film", "name": name, "year": year, "first_shown_on": None, "genres": ["War"],
            "rating": "PG", "episodes": [], **kw}


def watchable(*titles):
    return {t["key"]: {(None, None): [{"item": t["key"], "playable": True}]} for t in titles}


CATALOGUE = [
    show("tvmaze:1", "Red Dwarf", 1988, "BBC Two", ("Sitcom",), ["Marooned", "Episode 3", "Back to Reality"]),
    show("tvmaze:2", "Bergerac", 1981, "BBC One", ("Crime",), ["Part 1", "Ghost Train"]),
    show("tvmaze:3", "Byker Grove", 1989, "CBBC", ("Children's",), ["Marooned"]),
    show("tvmaze:4", "Gladiators", 1992, "ITV", ("Game Show",)),
    show("tvmaze:5", "Friends", 1994, "US Networks", ("Sitcom",)),
    show("tvmaze:6", "Brookside", 1982, "Channel 4", ("Soap",)),
    film("tmdb-film:1", "Zulu"),
    film("tmdb-film:2", "Hook", 1991),
    film("tmdb-film:3", "Jaws", 1975),
    film("tmdb-film:4", "Heat", 1995),
]


def made(titles=CATALOGUE, found=None, summaries=None):
    qs, refused = quiz.catalogue_questions(titles, watchable(*titles) if found is None else found, summaries or {})
    return {q["id"]: q for q in qs}, refused


def test_which_channel_first_showed_it_only_for_the_uk_channels():
    qs, refused = made()
    q = qs["cat:channel:tvmaze:1"]
    assert q["text"] == "Which channel first showed Red Dwarf?" and q["answers"][q["right"]] == "BBC Two"
    assert set(q["answers"]) <= set(quiz.UK_CHANNELS) and q["link"] == "title.html?t=tvmaze-1"
    assert "cat:channel:tvmaze:5" not in qs and refused["channel"] == 1   # Friends: first shown in America


def test_the_year_a_show_began_only_in_era_and_a_films_year():
    qs, _ = made()
    q = qs["cat:began:tvmaze:1"]
    assert q["answers"][q["right"]] == "1988" and len(set(q["answers"])) == 4
    assert all(abs(int(a) - 1988) <= 5 for a in q["answers"])
    assert q["hint"] == "A sitcom from the 1980s"
    assert "cat:began:tvmaze:2" not in qs   # Bergerac began in 1981, before 1984
    assert qs["cat:film:tmdb-film:1"]["text"] == "In which year was the film Zulu released?"
    assert qs["cat:film:tmdb-film:1"]["hint"] == "A film from the 1960s"


def test_an_episode_title_only_when_distinctive_and_its_own():
    qs, _ = made()
    eps = [i for i in qs if i.startswith("cat:episode:")]
    # Red Dwarf's Marooned is shared with Byker Grove's; Episode 3 is dull; Back to Reality is its own
    assert "cat:episode:tvmaze:1:1x3" in eps and "cat:episode:tvmaze:2:1x2" in eps
    assert not any(i.startswith("cat:episode:tvmaze:3") for i in eps)
    q = qs["cat:episode:tvmaze:1:1x3"]
    assert q["text"] == "Which programme had an episode called 'Back to Reality'?"
    assert q["answers"][q["right"]] == "Red Dwarf" and all(a in {t["name"] for t in CATALOGUE if t["kind"] == "show"}
                                                           for a in q["answers"])


def test_a_summary_with_its_name_taken_out():
    summaries = {"tvmaze:1": "Red Dwarf is a British science fiction comedy about the last human alive, three million "
                             "years in deep space. It ran for years.",
                 "tvmaze:4": "Gladiators pitted contestants against Gladiators.",           # too short once masked
                 "tvmaze:2": "Jim Bergerac is a detective on Jersey in this long-running BBC drama."}
    qs, _ = made(summaries=summaries)
    q = qs["cat:summary:tvmaze:1"]
    assert q["text"] == ("Which programme is this? “… is a British science fiction comedy about the last human alive, "
                         "three million years in deep space.”")
    assert "cat:summary:tvmaze:4" not in qs
    assert "Bergerac" not in qs["cat:summary:tvmaze:2"]["text"]


def test_masking_takes_out_whole_words_and_possessives():
    assert quiz.masked("ER is set in a Chicago hospital and follows its staff for years.", "ER") == (
        "… is set in a Chicago hospital and follows its staff for years.")
    assert quiz.masked("Pupils at Grange Hill's school.", "Grange Hill") == "Pupils at …'s school."
    assert quiz.masked("The Hill's pupils grow up.", "Grange Hill") == "The … pupils grow up."
    assert quiz.masked("Nobody here.", "") is None
    assert quiz.masked("The Bill follows the officers of Sun Hill.", "The Bill") == "… follows the officers of Sun Hill."


def test_only_watchable_titles_not_rated_18_and_never_a_segment():
    titles = [*CATALOGUE, show("tvmaze:9", "Adult Show", rating="18"), {"key": "seg", "kind": "segment",
                                                                         "name": "ITV night", "year": 1995}]
    found = watchable(*titles)
    del found["tvmaze:4"]
    qs, _ = made(titles, found)
    assert not any(":tvmaze:9" in i or ":seg" in i or ":tvmaze:4" in i for i in qs)


def test_the_same_catalogue_makes_the_same_questions():
    assert made()[0] == made()[0]


def test_alike_needs_three_others_of_its_kind():
    rng = random.Random(1)
    assert quiz.alike(film("f", "Zulu"), [film("f", "Zulu"), film("g", "Hook")], rng) is None
    wrong = quiz.alike(film("f", "Zulu"), [f for f in CATALOGUE if f["kind"] == "film"], rng)
    assert sorted(wrong) == ["Heat", "Hook", "Jaws"]


# ---------- planning days ----------

def qset(source, n):
    return [{"id": f"{source}:{i}", "source": source} for i in range(n)]


TODAY = date(2026, 11, 17)


def test_each_day_six_from_the_catalogue_and_four_trivia_none_repeated_for_sixty_days():
    rows = quiz.plan_days(qset("catalogue", 400) + qset("trivia", 300), {}, TODAY, days=28)
    days = Counter(r["day"] for r in rows)
    assert len(days) == 28 and set(days.values()) == {10} and min(days) == "2026-11-18"
    for d in days:
        sources = Counter(r["question"]["source"] for r in rows if r["day"] == d)
        assert sources == {"catalogue": 6, "trivia": 4}
    ids = [r["question"]["id"] for r in rows]
    assert len(ids) == len(set(ids))


def test_one_kind_short_is_made_up_from_the_other():
    rows = quiz.plan_days(qset("catalogue", 300) + qset("trivia", 2), {}, TODAY, days=1)
    assert Counter(r["question"]["source"] for r in rows) == {"catalogue": 8, "trivia": 2}


def test_a_day_begun_counts_as_used_and_the_plan_is_the_same_twice():
    stored = {"2026-11-17": qset("catalogue", 6) + qset("trivia", 4)}
    pool = qset("catalogue", 12) + qset("trivia", 8)
    rows = quiz.plan_days(pool, stored, TODAY, days=1)
    assert not {r["question"]["id"] for r in rows} & {q["id"] for q in stored["2026-11-17"]}
    assert rows == quiz.plan_days(pool, stored, TODAY, days=1)


def test_the_pool_is_split_into_files():
    chunks = quiz.pool(qset("trivia", 600), "seed")
    assert [len(c) for c in chunks] == [250, 250, 100] and quiz.pool(qset("trivia", 600), "seed") == chunks


# ---------- the trivia service ----------

def test_trivia_keeps_what_suits_and_stops_when_nothing_new_comes(f2):
    answers = iter([[api_q("a"), api_q("b", tags=["era:2010s"])], [api_q("a")], [api_q("a")]])
    log = trivia_service.run(["era:1990s"], draws=2, fetch=lambda tag: next(answers))
    assert log["era:1990s"]["new"] == 1 and log["era:1990s"]["turned"] == {"era": 1}
    assert [q["trivia_id"] for q in store.trivia()] == ["a"]
    report = trivia_service.REPORT.read_text(encoding="utf-8")
    assert report.startswith("trivia --tags era:1990s") and "turned away, tagged after 2009: 1" in report


def test_a_failed_request_moves_on_to_the_next_tag(f2):
    def fetch(tag):
        if tag == "bad":
            raise OSError("down")
        return []
    log = trivia_service.run(["bad", "good"], fetch=fetch)
    assert log["bad"]["failed"] == "down" and log["good"]["failed"] is None
    assert "failed: down" in trivia_service.REPORT.read_text(encoding="utf-8")


def test_tags_are_parsed():
    assert trivia_service.parse_tags("era:1990s, topic:british-tv,era:1990s") == ["era:1990s", "topic:british-tv"]
    with pytest.raises(ValueError):
        trivia_service.parse_tags(" , ")


# ---------- the quiz service ----------

NOW = datetime(2026, 11, 17, 12, 0, tzinfo=timezone.utc)


@pytest.fixture
def catalogue(f2, monkeypatch):
    items = {t["key"]: {"id": t["key"], "file": "f.mp4", "kind": "film", "status": "ok", "duration": 1800.0,
                        "playable": True} for t in CATALOGUE}
    matches = {t["key"]: {"title": t["key"], "season": None, "number": None, "score": None} for t in CATALOGUE}
    monkeypatch.setattr(quiz_pool.catalogue, "files_by_key", lambda: items)
    monkeypatch.setattr(quiz_pool.copy_store, "placements", lambda: matches)
    monkeypatch.setattr(quiz_pool.catalogue, "titles", lambda **kw: CATALOGUE)
    monkeypatch.setattr(quiz_pool.wikipedia, "entries", lambda: {})
    monkeypatch.setattr(quiz_pool.listed, "hand_entries", lambda: {})
    with transaction() as conn:
        for i in range(30):
            store.save_trivia(conn, api_q(f"t{i}"))
    return CATALOGUE


def test_the_service_plans_days_and_writes_the_games_data(catalogue, tmp_path):
    out = tmp_path / "games"
    result = quiz_service.run(out=out, days=3, now=NOW)
    assert result["days"] == 3 and result["questions"]["trivia"] == 30
    days = json.loads((out / "quiz_days.json").read_text(encoding="utf-8"))["days"]
    assert [d["day"] for d in days] == ["2026-11-18", "2026-11-19", "2026-11-20"]
    assert days[0]["starts"] == "2026-11-18T00:00:00Z" and days[0]["ends"] == "2026-11-19T00:00:00Z"
    assert all(len(d["questions"]) == 10 for d in days)
    index = json.loads((out / "quiz_pool.json").read_text(encoding="utf-8"))
    pooled = [q for f in index["files"] for q in json.loads((out / f).read_text(encoding="utf-8"))]
    assert len(pooled) == index["questions"] and {q["source"] for q in pooled} == {"trivia", "catalogue"}
    first = json.loads((out / "first_pool.json").read_text(encoding="utf-8"))
    assert {"name": "Zulu", "kind": "film", "year": 1964, "first_shown_on": None,
            "link": "title.html?t=tmdb-film-1"} in first
    assert "Days planned from 2026-11-18: 3" in quiz_service.REPORT.read_text(encoding="utf-8")


def test_a_day_begun_is_kept_and_struck_questions_are_left_out(catalogue, tmp_path):
    out = tmp_path / "games"
    quiz_service.run(out=out, days=3, now=NOW)
    tomorrow = store.days("2026-11-18")["2026-11-18"]
    with transaction() as conn:
        store.strike(conn, tomorrow[0]["id"], "wrong")
    quiz_service.run(out=out, days=3, now=datetime(2026, 11, 18, 9, 0, tzinfo=timezone.utc))
    assert store.days("2026-11-18")["2026-11-18"] == tomorrow   # begun: kept, struck question and all
    later = [q["id"] for qs in store.days("2026-11-19").values() for q in qs]
    assert tomorrow[0]["id"] not in later
    index = json.loads((out / "quiz_pool.json").read_text(encoding="utf-8"))
    pooled = {q["id"] for f in index["files"] for q in json.loads((out / f).read_text(encoding="utf-8"))}
    assert tomorrow[0]["id"] not in pooled


def test_the_guard(catalogue, tmp_path):
    from rewind.store import lock
    lock.acquire("quiz")
    try:
        with pytest.raises(SystemExit):
            quiz_service.run(out=tmp_path / "games", now=NOW)
    finally:
        lock.release("quiz")


# ---------- the back office's Quiz page (R8) ----------

def test_the_quiz_routes_list_strike_and_lift(catalogue):
    rows = api.get_quiz({})[1]["rows"]
    assert {r["source"] for r in rows} == {"trivia", "catalogue", "hangman"} and all(r["struck"] is None for r in rows)
    red_dwarf = next(r for r in rows if r["id"] == "cat:channel:tvmaze:1")
    assert (red_dwarf["text"], red_dwarf["answer"]) == ("Which channel first showed Red Dwarf?", "BBC Two")
    assert api.post_quiz_strike({"id": "cat:channel:tvmaze:1", "why": " "})[0] == 422
    assert api.post_quiz_strike({"why": "x"})[0] == 422
    assert api.post_quiz_strike({"id": "cat:channel:tvmaze:1", "why": "too easy"}) == (
        200, {"id": "cat:channel:tvmaze:1", "struck": True})
    assert api.post_quiz_strike({"id": "tta:gone", "why": "about 2012"})[0] == 200
    rows = {r["id"]: r for r in api.get_quiz({})[1]["rows"]}
    assert rows["cat:channel:tvmaze:1"]["struck"]["why"] == "too easy"
    assert rows["tta:gone"]["text"] == "(no longer made)"   # (listed, so it can be lifted)
    assert api.post_quiz_lift({"id": "cat:channel:tvmaze:1"}) == (200, {"id": "cat:channel:tvmaze:1", "lifted": True})
    assert api.post_quiz_lift({"id": "cat:channel:tvmaze:1"})[0] == 404
    assert ("GET", "/api/quiz") in api.ROUTES and ("POST", "/api/quiz-strike") in api.ROUTES


def test_a_schema_command_running_refuses_a_strike(f2):
    with transaction() as conn:
        conn.execute("INSERT INTO run_locks (command, pid, host, since) VALUES ('migrate-schema', 1, ?, 'then')",
                     (socket.gethostname() + "-elsewhere",))
    assert api.post_quiz_strike({"id": "tta:a", "why": "why"})[0] == 409
    assert api.post_quiz_lift({"id": "tta:a"})[0] == 409
    assert store.strikes() == {}


@pytest.mark.parametrize("text, first", [
    ("Stephen Fry and Hugh Laurie were a hit. Then more.", "Stephen Fry and Hugh Laurie were a hit."),
    ('A series came in 1989."My father wouldn\'t have a television," he said.', "A series came in 1989."),
    ("Mr. Bean is a man. He is odd.", "Mr. Bean is a man."),
    ('He said "Stop." Then left.', 'He said "Stop."'),
    ("<p>No end here</p>", "No end here"),
])
def test_the_first_sentence(text, first):
    assert quiz.first_sentence(text) == first


def test_a_summary_too_long_to_read_at_a_glance_is_refused():
    long = "Red Dwarf is " + "a very long description of space, " * 8 + "and more."
    qs, refused = made(summaries={"tvmaze:1": long})
    assert "cat:summary:tvmaze:1" not in qs and refused["summary"] >= 1


def test_alike_titles_share_a_genre_before_a_channel():
    t = show("a", "Sketch Show", 1990, "BBC Two", ("Sitcom",))
    pool = [t, show("b", "Cartoon", 1990, "BBC Two", ("Animation",)),
            *(show(f"c{i}", f"Comedy {i}", 1992, "ITV", ("Sitcom",)) for i in range(3)),
            *(show(f"d{i}", f"Kids {i}", 1990, "BBC Two", ("Children's",)) for i in range(12))]
    picked = quiz.alike(t, pool, random.Random(1))
    assert sorted(picked) == ["Comedy 0", "Comedy 1", "Comedy 2"]


@pytest.mark.parametrize("title", ["Michael McIntyre, Jan Ravens", "Wendy Brown (25), Hilary Carr (26)",
                                   "One two three four five six seven eight nine", "monday 6"])
def test_a_list_of_guests_is_not_an_episode_title(title):
    assert not quiz._distinctive(title, "Mock the Week")
