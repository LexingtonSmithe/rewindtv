import pytest

from rewind.library import tags

GRANDSTAND = {"genres": ["Sport"]}
BOXING = {"genres": ["Boxing"]}
MATCH_OF_THE_DAY = {"genres": ["Football"]}
QUESTION_OF_SPORT = {"genres": ["Quiz"], "subjects": ["Sport"]}
FOOTBALL_QUIZ = {"genres": ["Quiz"], "subjects": ["Football"]}
MASTERMIND = {"genres": ["Quiz"]}
HIGNFY = {"genres": ["Panel Show"], "subjects": ["Current Affairs"]}
RED_DWARF = {"genres": ["Sitcom", "Science Fiction"]}
ONLY_FOOLS = {"genres": ["Sitcom"]}


def test_the_table_is_checked_at_import():
    tags.check_table(tags.GENRES, tags.TAKES_SUBJECT)   # the real one is fine
    with pytest.raises(ValueError, match="under Sport and Comedy"):
        tags.check_table({"Sport": ("", {"Boxing": ""}), "Comedy": ("", {"Boxing": ""})}, set())
    with pytest.raises(ValueError, match="twice"):
        tags.check_table({"Sci-Fi": ("", {}), "Sci Fi": ("", {})}, set())
    with pytest.raises(ValueError, match="TAKES_SUBJECT"):
        tags.check_table({"Game Show & Quiz": ("", {"Quiz": ""})}, {"Panel Show"})
    with pytest.raises(ValueError, match="TAKES_SUBJECT"):
        tags.check_table({"Sport": ("", {})}, {"Sport"})   # a genre, not a sub-genre
    with pytest.raises(ValueError, match="compile"):
        tags.check_table({"Sport": ("(", {})}, set())


def test_every_entry_of_the_requirements_is_there():
    assert len(tags.GENRES) == 18   # (Romance, owner 19 Nov 2026)
    for sub, genre in {"Sitcom": "Comedy", "Antiques": "Lifestyle", "Pro Wrestling": "Entertainment & Variety",
                       "Wrestling": "Sport", "Music Videos": "Music", "Motoring": "Lifestyle"}.items():
        assert tags.PARENT[sub] == genre
    assert tags.TAKES_SUBJECT == {"Quiz", "Panel Show"}


def test_expand_and_most_specific():
    assert tags.expand(["Antiques"]) == {"Lifestyle", "Antiques"}
    assert tags.expand(["Sport"]) == {"Sport"}
    assert tags.expand(["sci fi & fantasy", "Not A Genre"]) == {"Sci-Fi & Fantasy"}
    assert tags.most_specific(["Lifestyle", "Antiques", "Sport"]) == ["Antiques", "Sport"]


def test_check_entry():
    assert tags.check_entry("sport") == "Sport"
    assert tags.check_entry("quiz:sport") == "Quiz: Sport"
    with pytest.raises(ValueError, match="isn't in the genre table"):
        tags.check_entry("Spoorts")
    with pytest.raises(ValueError, match="doesn't take a subject"):
        tags.check_entry("Sitcom: Sport")
    with pytest.raises(ValueError, match="isn't in the genre table"):
        tags.check_entry("Quiz: Spoorts")


def test_all_is_a_channel_filter_keyword_matching_every_title():
    # "All" is a valid entry (check_entry tidies it) and matches every title, whatever its genres — the keyword a
    # channel uses in exclude_genres to take nothing by filter (an explicit includes-only channel).
    assert tags.check_entry("all") == "All" and tags.check_entry("All") == tags.ALL_GENRE
    for t in (GRANDSTAND, BOXING, QUESTION_OF_SPORT, RED_DWARF, {"genres": []}, {}):
        assert tags.matches(t, "All")
    # exclude_genres=["All"] rules every title out; genres=["All"] takes every title
    assert not tags.qualifies(GRANDSTAND, [], ["All"])
    assert tags.qualifies(ONLY_FOOLS, ["All"])
    # "All" is not a real genre: it's not in the table and never expands onto a title
    assert "All" not in tags.ENTRIES
    assert tags.expand(["All"]) == set()


def test_choosing_a_genre_takes_everything_under_it():
    assert tags.matches(GRANDSTAND, "Sport") and tags.matches(BOXING, "Sport")
    assert tags.matches(MATCH_OF_THE_DAY, "Sport")


def test_choosing_a_sub_genre_takes_only_that():
    assert tags.matches(BOXING, "Boxing")
    assert not tags.matches(GRANDSTAND, "Boxing") and not tags.matches(MATCH_OF_THE_DAY, "Boxing")


def test_a_subject_is_not_a_genre():
    assert not tags.matches(QUESTION_OF_SPORT, "Sport")
    assert not tags.matches(HIGNFY, "News") and not tags.matches(HIGNFY, "Documentary & Factual")
    assert tags.matches(QUESTION_OF_SPORT, "Quiz: Sport")
    assert tags.matches(FOOTBALL_QUIZ, "Quiz: Sport")        # a football quiz is a sport quiz
    assert not tags.matches(MASTERMIND, "Quiz: Sport")
    assert tags.matches(HIGNFY, "Panel Show: Current Affairs")
    assert tags.matches(QUESTION_OF_SPORT, "Quiz") and tags.matches(MASTERMIND, "Quiz")


def test_a_sport_channel_with_sport_quizzes():
    chosen = ["Sport", "Quiz: Sport", "Panel Show: Sport"]
    assert all(tags.qualifies(t, chosen) for t in (GRANDSTAND, BOXING, QUESTION_OF_SPORT))
    assert not tags.qualifies(MASTERMIND, chosen) and not tags.qualifies(HIGNFY, chosen)


def test_excludes():
    assert not tags.qualifies(RED_DWARF, ["Comedy"], ["Sci-Fi & Fantasy"])
    assert tags.qualifies(ONLY_FOOLS, ["Comedy"], ["Sci-Fi & Fantasy"])
    assert not tags.qualifies(BOXING, ["Sport"], ["Boxing"])
    assert tags.qualifies(GRANDSTAND, ["Sport"], ["Boxing"])            # it has no sub-genre
    assert tags.qualifies(QUESTION_OF_SPORT, ["Quiz"], ["Sport"])      # Sport is only its subject
    assert not tags.qualifies(QUESTION_OF_SPORT, ["Quiz"], ["Quiz: Sport"])
    assert tags.qualifies(MASTERMIND, ["Quiz"], ["Quiz: Sport"])
