import pytest

from rewind import tag


def genres(name, **kw):
    return tag.show_genres(name, **kw)[0]


def test_red_dwarf_is_sitcom_and_science_fiction():
    assert set(genres("Red Dwarf", tvmaze_genres=["Comedy", "Science-Fiction"], tvmaze_type="Scripted", runtime=30,
                      summaries=["Red Dwarf is a British science fiction comedy franchise."])) == {
        "Sitcom", "Science Fiction"}


def test_the_simpsons_is_a_sitcom_not_animation():
    assert genres("The Simpsons", tvmaze_genres=["Comedy", "Family"], tvmaze_type="Animation", runtime=30,
                  summaries=["The Simpsons is an American animated sitcom created by Matt Groening."]) == [
        "Sitcom", "Family"]


def test_coronation_street_is_soap():
    assert genres("Coronation Street", tvmaze_genres=["Drama", "Romance"], tvmaze_type="Scripted", soap=True,
                  summaries=["Coronation Street is a British soap opera set in Weatherfield."]) == ["Soap"]


def test_newsround_is_news_and_childrens():
    assert set(genres("Newsround", tvmaze_type="News", news=True, kids=True,
                      summaries=["Newsround is a BBC children's news programme."])) == {"News", "Children's"}


def test_grandstand_is_sport_alone():
    assert genres("Grandstand", tvmaze_type="Sports", summaries=[
        "Grandstand is a BBC television sport programme covering football, horse racing, rugby and cricket."]) == [
        "Sport"]


def test_antiques_roadshow_is_antiques_not_factual():
    assert genres("Antiques Roadshow", tvmaze_type="Documentary", summaries=[
        "Antiques Roadshow is a British television programme in which antiques appraisers travel the country."]) == [
        "Antiques"]


def test_top_gear_is_motoring():
    assert genres("Top Gear", tvmaze_type="Reality", summaries=[
        "Top Gear is a British motoring magazine programme."]) == ["Motoring"]


def test_wrestling_by_the_wwf_is_entertainment_and_world_of_sport_is_sport():
    assert genres("WWF Superstars", tvmaze_type="Sports", summaries=[
        "WWF Superstars of Wrestling was a professional wrestling programme produced by the WWF."]) == [
        "Pro Wrestling"]
    assert genres("World of Sport Wrestling", tvmaze_type="Sports", summaries=[
        "British wrestling from World of Sport, with Big Daddy and Giant Haystacks."]) == ["Wrestling"]


def test_broad_kinds_of_tv_give_way_to_what_the_lead_says():
    # TVmaze types magazines as Talk Show
    assert genres("Grandstand", tvmaze_type="Talk Show", summaries=[
        "Grandstand is a British television sport programme."]) == ["Sport"]
    assert genres("Top of the Pops", tvmaze_type="Reality", tmdb_genres=["Reality"], summaries=[
        "Top of the Pops is a British music chart television programme."]) == ["Chart Show"]
    assert genres("Match of the Day", tvmaze_type="Talk Show", keywords=["football"], tvmaze_genres=["Sports"],
                  summaries=["Match of the Day is the BBC's football highlights programme."]) == ["Football"]
    # a summary that doesn't say "is a…" says nothing about what it is
    assert genres("Red Dwarf", tvmaze_genres=["Comedy", "Science-Fiction"], tvmaze_type="Scripted", runtime=30,
                  summaries=["The adventures of the last human alive, three million years from Earth."]) == [
        "Sitcom", "Science Fiction"]
    # TMDB's Soap is loose: Casualty is a medical drama
    assert genres("Casualty", tvmaze_genres=["Drama", "Medical"], tmdb_genres=["Soap", "Drama"], summaries=[
        "Casualty is a British medical drama television series."]) == ["Medical"]


def test_hignfy_is_a_panel_show_about_current_affairs_and_not_news():
    g, subjects, _ = tag.show_genres("Have I Got News for You", tvmaze_genres=["Comedy"], tvmaze_type="Panel Show",
                                     summaries=["Have I Got News for You is a British television panel show "
                                                "based on topical news stories."])
    assert g == ["Panel Show"] and subjects == ["Current Affairs"]


def test_a_question_of_sport_is_a_quiz_about_sport_and_not_sport():
    g, subjects, _ = tag.show_genres("A Question of Sport", tvmaze_type="Game Show", summaries=[
        "A Question of Sport is a British sports quiz show."])
    assert g == ["Quiz"] and subjects == ["Sport"]


def test_never_mind_the_buzzcocks_is_a_panel_show_about_music():
    g, subjects, _ = tag.show_genres("Never Mind the Buzzcocks", tvmaze_genres=["Comedy"], summaries=[
        "Never Mind the Buzzcocks is a British comedy panel game with a music theme."])
    assert g == ["Panel Show"] and subjects == ["Music"]


def test_football_in_a_sitcoms_summary_adds_nothing():
    assert genres("The Lads", tvmaze_genres=["Comedy"], tvmaze_type="Scripted", runtime=30, summaries=[
        "The Lads is a British sitcom about five friends who play football every Sunday."]) == ["Sitcom"]


def test_the_summary_alone_when_there_are_no_listings():
    g, _, source = tag.show_genres("Bodger & Badger", summaries=["Bodger & Badger is a British children's sitcom."])
    assert set(g) == {"Sitcom", "Children's"} and source == "summary"
    assert tag.show_genres("Mystery", summaries=[]) == ([], [], "none")


def test_hand_corrections():
    hand = {"genres+": ["Game Show"], "genres-": ["Sport"]}
    g, _, source = tag.show_genres("Gladiators", tvmaze_type="Sports", hand=hand)
    assert g == ["Game Show"] and source == "hand"
    assert tag.show_genres("X", tvmaze_type="Sports", hand={"genres": ["antiques"]})[0] == ["Antiques"]
    with pytest.raises(ValueError, match="isn't in the genre table"):
        tag.show_genres("X", hand={"genres": ["Antiqes"]})


def test_film_genres_from_tmdb_and_todays_tags():
    g, _, source = tag.film_genres(tmdb_genres=["Horror", "Thriller"], keywords=["slasher"], old_genres=["horror"])
    assert g == ["Horror", "Thriller"] and source == "listings"
    assert tag.film_genres(tmdb_genres=["Action"], keywords=["martial arts"])[0] == ["Martial Arts"]


SHOWS = {"gladiators": ["Game Show"], "only fools and horses": ["Sitcom"], "red dwarf": ["Sitcom", "Science Fiction"],
         "mastermind": ["Quiz"]}


def test_segments():
    seg = {"role": "programme", "first_shown_on": "ITV"}
    assert tag.segment_genres({**seg, "first_shown_on": "MTV"}, {"title": "MTV Europe 1996"}, SHOWS) == (
        ["Music Videos"], "channel")
    assert tag.segment_genres(seg, {"title": "Kerrang! TV 2002 rock videos"}, SHOWS)[0] == ["Music Videos"]
    tape = {"title": "BBC Two 1993 evening", "chapters": [{"title": "Red Dwarf"}, {"title": "Only Fools and Horses"},
                                                          {"title": "Mastermind"}]}
    g, source = tag.segment_genres(seg, tape, SHOWS)
    assert set(g) == {"Sitcom", "Quiz", "Science Fiction"} and source == "programmes"
    assert tag.segment_genres({**seg, "role": "breaks"}, {"title": "ITV adverts 1994"}, SHOWS) == ([], "none")
    assert tag.segment_genres(seg, {"title": "Old tape"}, SHOWS, {"genres": ["News"]}) == (["News"], "hand")
