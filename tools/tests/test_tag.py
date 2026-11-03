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


# ---------- the other labels (task 16) ----------

def test_network_names_fold_into_a_short_list():
    for given, wanted in [("BBC1", "BBC One"), ("BBC One", "BBC One"), ("BBC Television", "BBC One"),
                          ("BBC Two Northern Ireland", "BBC Two"), ("BBC Three", "BBC Two"), ("BBC Four", "BBC Two"),
                          ("U&Dave", "BBC Two"), ("Dave", "BBC Two"), ("UKTV Gold", "BBC Two"),
                          ("ITV1", "ITV"), ("ITV2", "ITV"), ("ITV3", "ITV"), ("ITVX", "ITV"), ("Granada", "ITV"),
                          ("Carlton Television", "ITV"), ("LWT", "ITV"), ("CITV", "ITV"), ("GMTV", "ITV"),
                          ("Channel 4", "Channel 4"), ("E4", "Channel 4"), ("More4", "Channel 4"), ("S4C", "Channel 4"),
                          ("5", "Channel 5"), ("Five", "Channel 5"), ("CBBC", "CBBC"), ("Children's BBC", "CBBC"),
                          ("CBeebies", "CBBC"), ("Sky One", "Sky One"), ("Sky1", "Sky One"), ("FX", "Sky One"),
                          ("Comedy Central", "Sky One"), ("HBO", "Sky One"), ("Paramount Comedy", "Sky One"),
                          ("Nickelodeon", "Nickelodeon"), ("Nick Jr.", "Nickelodeon"), ("Cartoonito", "Cartoon Network"),
                          ("Cartoon Network", "Cartoon Network"), ("Toon Disney", "Disney Channel"),
                          ("Fox Kids", "Fox Kids"), ("Jetix", "Fox Kids"), ("FOX", "US Networks"),
                          ("NBC", "US Networks"), ("The WB", "US Networks"), ("Syndication", "US Networks"),
                          ("Fuji TV", "Other"), ("YTV", "Other")]:
        assert tag.channel_name(given) == wanted, given
    assert tag.channel_name("Some US Cable", "US") == "Sky One"   # an American one we don't know: cable, mostly
    assert tag.channel_name(None) is None
    assert len(tag.FIRST_SHOWN_ON) == 13 and tag.FIRST_SHOWN_ON[0] == "BBC One" and tag.FIRST_SHOWN_ON[-1] == "Other"


def test_first_shown_on_and_countries():
    assert tag.first_shown_on("BBC Two", "BBC One") == "BBC One"          # Classic's channel first
    assert tag.first_shown_on("Nickelodeon", None, ["Nick Jr."]) == "Nickelodeon"   # else TVmaze's
    assert tag.first_shown_on(None, None, ["Fox Kids", "FOX"]) == "Fox Kids"         # else TMDB's first
    assert tag.first_shown_on("U&Dave", None, ["BBC Two", "Dave"]) == "BBC Two"     # a revival's later home
    assert tag.first_shown_on("Cartoonito", None, ["S4C"]) == "Channel 4"            # Fireman Sam: TMDB's first
    assert tag.first_shown_on("BBC Two", "CBBC") == "BBC Two"                        # Teletubbies
    assert tag.first_shown_on("Cartoonito", "CBBC", ["S4C"]) == "CBBC"               # a later home: Classic's
    assert tag.countries("GB", ["US"]) == ["GB"]
    assert tag.countries(None, ["US", "CA", "US"]) == ["US", "CA"]
    assert tag.countries(None, [], classic=True) == ["GB"] and tag.countries() == []


def test_format():
    assert tag.format_of(keywords=["Miniseries"], episodes=6) == "serial"
    assert tag.format_of(leads="Pride and Prejudice is a 1995 British television drama serial.") == "serial"
    assert tag.format_of(episodes=1, runtime=90) == "one-off"
    assert tag.format_of(episodes=52, runtime=5) == "short"            # Bob the Builder-ish
    assert tag.format_of(episodes=60, runtime=30) == "series"


def test_animated():
    assert tag.animated(tvmaze_type="Animation")
    assert tag.animated(tmdb_genres=["Animation", "Kids"])
    assert tag.animated(leads="The Simpsons is an American animated sitcom.")
    assert not tag.animated(tvmaze_type="Scripted", leads="Red Dwarf is a British sitcom about a cartoon-like crew.")


def test_audience():
    assert tag.audience(["Children's"], leads="Teletubbies is a British pre-school children's programme.") == "pre-school"
    assert tag.audience(["Children's"], ratings={"US": "TV-Y"}) == "pre-school"
    assert tag.audience(["Children's"]) == "children"
    assert tag.audience(["Teen", "Children's"]) == "teen"
    assert tag.audience(["Family"]) == "family"
    assert tag.audience(["Sitcom", "Family"], leads="Saved by the Bell is an American teen sitcom.") == "teen"
    assert tag.audience(["Children's"], leads="Danger Mouse is a cartoon loved by young children.") == "children"
    assert tag.audience(["Sitcom"], rating="U") == "family"
    assert tag.audience(["Panel Show"], rating="PG") == "adult"   # HIGNFY
    assert tag.audience(["Sitcom"]) == "adult"


def test_dayparts_and_language():
    assert tag.dayparts("Coronation Street", soap=True) == ["evening"]
    assert tag.dayparts("Blue Peter", "a British children's television programme") == ["morning", "afternoon"]
    assert tag.dayparts("Countdown", "a British game show") == ["afternoon", "evening"]
    assert tag.dayparts("Mystery", "") == ["morning", "lunch", "afternoon", "evening", "night"]
    assert tag.language("Swedish") == "Swedish" and tag.language(None) == "English"


def test_show_labels_together():
    labels = tag.show_labels(
        genres=["Sitcom", "Science Fiction"], episodes=52, runtime=30,
        tvmaze={"name": "Red Dwarf", "network": "BBC Two", "country": "GB", "language": "English",
                "tvmaze_type": "Scripted", "tvmaze_genres": ["Comedy", "Science-Fiction"]},
        details={"origin_country": ["GB"], "networks": ["BBC Two", "Dave"], "keywords": ["sitcom", "space"],
                 "ratings": {"GB": "12"}, "genres": ["Comedy", "Sci-Fi & Fantasy"]})
    assert labels == {"countries": ["GB"], "first_shown_on": "BBC Two", "format": "series", "animated": False,
                      "audience": "adult", "dayparts": ["evening", "night"], "language": "English"}


# ---------- ratings (task 17) ----------

@pytest.mark.parametrize("us, gb", [("TV-Y", "U"), ("TV-Y7", "U"), ("TV-G", "U"), ("G", "U"), ("TV-PG", "PG"),
                                    ("PG", "PG"), ("TV-14", "12"), ("PG-13", "12"), ("R", "15"), ("TV-MA", "18"),
                                    ("NC-17", "18")])
def test_american_ratings_are_converted(us, gb):
    assert tag.rating_of([], ratings={"US": us}) == (gb, "tmdb:US")


def test_the_british_rating_comes_first_and_hand_beats_both():
    assert tag.rating_of([], ratings={"GB": "12", "US": "TV-MA"}) == ("12", "tmdb:GB")
    assert tag.rating_of([], ratings={"GB": "12A"}) == ("12", "tmdb:GB")
    assert tag.rating_of([], ratings={"GB": "E", "US": "TV-PG"}) == ("PG", "tmdb:US")   # Exempt says nothing
    assert tag.rating_of([], ratings={"GB": "12"}, hand={"rating": "15"}) == ("15", "hand")
    assert tag.rating_of([], ratings={"DE": "16"}, hand=None)[1] == "guess"
    with pytest.raises(ValueError, match="isn't one of"):
        tag.rating_of([], hand={"rating": "PG-13"})


def test_worked_out_ratings():
    assert tag.guess_rating(["Children's", "Sitcom"]) == "U"
    assert tag.guess_rating(["Family"]) == "PG"
    assert tag.guess_rating(["Drama"], name="Queer as Folk") == "18"
    assert tag.guess_rating(["Drama"], summary="A drama with graphic sex scenes.") == "18"
    assert tag.guess_rating(["Dating"], summary="Known for its sexual innuendo.") == "PG"   # Blind Date
    assert tag.guess_rating(["Drama"], nudity="heavy", film=True) == "18"
    assert tag.guess_rating(["Comedy"], nudity="light", film=True) == "15"
    assert tag.guess_rating(["Horror"], film=True) == "15"
    assert tag.guess_rating(["Detective"]) == "12" and tag.guess_rating(["Science Fiction"]) == "12"
    assert tag.guess_rating(["Sitcom"]) == "PG" and tag.guess_rating(["Antiques"]) == "PG"
    assert tag.guess_rating([]) == "PG"


def test_news_defaults_to_a_mild_rating():
    assert tag.guess_rating(["News"]) == "PG"                                   # the Six O'Clock News
    assert tag.guess_rating(["News", "Children's"]) == "U"                      # Newsround, by the Children's genre
    assert tag.guess_rating(["News"], ratings={"US": "TV-Y7"}) == "U"           # a children's-audience news bulletin
    assert tag.guess_rating(["News"], leads="A pre-school news round-up.") == "U"
    # the News default is the guess step, and doesn't override a rating from listings or by hand
    assert tag.rating_of(["News"], keywords=[], leads="") == ("PG", "guess")
    assert tag.rating_of(["News"], leads="A pre-school news round-up.") == ("U", "guess")
    assert tag.rating_of(["News"], ratings={"GB": "15"}) == ("15", "tmdb:GB")
    assert tag.rating_of(["News"], hand={"rating": "12"}) == ("12", "hand")
    assert tag.guess_rating(["Antiques"]) == "PG"   # other unrated genres are unchanged


def test_a_season_rated_by_hand_and_nsfw_episodes():
    assert tag.season_ratings({"seasons": {"3": {"rating": "15"}, "4": {"special": True}}}) == {3: "15"}
    assert tag.season_ratings(None) == {}
    matches = {"a": {"title": "tvmaze:1", "season": 2, "number": 5, "how": "numbers"},
               "b": {"title": "tvmaze:1", "season": None, "number": None, "how": "none"},
               "c": {"title": "tvmaze:1", "season": 1, "number": 1, "how": "date"}}
    items = {"a": {"nsfw": True}, "b": {"nsfw": True}, "c": {}}
    assert tag.nsfw_episodes(matches, items) == {("tvmaze:1", 2, 5)}   # "b" isn't matched: it keeps its flag


# ---------- seasonal, completeness, renown (task 18) ----------

def test_seasonal_episodes():
    assert tag.episode_seasonal({"title": "Christmas Special", "aired": "1991-12-25"}) == ["Christmas"]
    assert tag.episode_seasonal({"title": "The Xmas Party"}) == ["Christmas"]
    assert tag.episode_seasonal({"title": "Noel's House Party", "aired": "1993-05-01"}) == []
    assert tag.episode_seasonal({"title": "Smeg Ups", "aired": "1994-12-23", "special": True}) == ["Christmas"]
    assert tag.episode_seasonal({"title": "Back to Reality", "aired": "1988-12-22"}) == []   # regular, not a special
    assert tag.episode_seasonal({"title": "Treehouse of Horror", "aired": "1990-10-25"}) == ["Halloween"]
    assert tag.episode_seasonal({"title": "Spooky Special", "aired": "1995-10-31", "special": True}) == ["Halloween"]
    assert tag.episode_seasonal({"title": "Hornsea", "aired": "2004-10-31"}) == []   # Antiques Roadshow
    assert tag.episode_seasonal({"title": "Big Brother Special: Jarred Christmas, Brian Belo"}) == []


def test_seasonal_films():
    assert tag.film_seasonal(["christmas", "family"]) == ["Christmas"]
    assert tag.film_seasonal([], "Santa Claus: The Movie") == ["Christmas"]
    assert tag.film_seasonal(["halloween", "slasher"]) == ["Halloween"]
    assert tag.film_seasonal(["holiday", "beach"], "Summer Holiday") == []


def test_completeness_of_a_show_and_its_seasons():
    episodes = [{"season": 1, "number": n} for n in range(1, 7)] + [{"season": 2, "number": n} for n in range(1, 5)]
    episodes.append({"season": 0, "number": 1, "special": True})
    matched = {(1, n) for n in range(1, 7)} | {(2, 1), (0, 1)}
    assert tag.completeness(episodes, matched) == {"show": 0.7, "seasons": {1: 1.0, 2: 0.25}}
    assert tag.completeness(episodes, matched, listed=False) is None
    assert tag.completeness([], set()) is None


def test_renown():
    assert tag.renown({"vote_count": 468}, {"views": 51234}) == {"tmdb_votes": 468, "wikipedia_views": 51234}
    assert tag.renown(None, None) == {"tmdb_votes": None, "wikipedia_views": None}
    assert tag.renown({"vote_count": 468}, {"views": 0})["wikipedia_views"] is None   # a hand list's: not known


def test_score_renown_ranks_and_weights_the_sources():
    titles = [
        {"renown": {"wikipedia_views": 90000, "tmdb_votes": 2000}},  # top on both sources
        {"renown": {"wikipedia_views": 40000, "tmdb_votes": 50}},
        {"renown": {"wikipedia_views": 5000, "tmdb_votes": 5}},      # low, and few votes
        {"renown": {"wikipedia_views": None, "tmdb_votes": 500}},    # votes only
        {"renown": {"wikipedia_views": None, "tmdb_votes": None}},   # nothing
    ]
    tag.score_renown(titles)
    scores = [t["renown"]["score"] for t in titles]
    assert scores[0] == 100 and scores[4] == 0                      # top on both sources, and nothing known
    assert scores[0] > scores[1] > scores[2]                        # order follows the sources
    assert titles[4]["renown"]["confidence"] == 0.0
    # few TMDB votes carry little weight; many carry near-full
    assert titles[2]["renown"]["confidence"] < titles[0]["renown"]["confidence"]
    assert titles[0]["renown"]["confidence"] > 0.9                  # 2000 votes: near full weight


def test_score_renown_handles_no_data_at_all():
    titles = [{"renown": {"wikipedia_views": None, "tmdb_votes": None}}, {}]
    tag.score_renown(titles)
    assert all(t["renown"]["score"] == 0 and t["renown"]["confidence"] == 0.0 for t in titles)


# ---------- hand corrections to labels (task 19) ----------

WORKED_OUT = {"countries": ["US"], "first_shown_on": "US Networks", "format": "series", "animated": False,
              "audience": "family", "dayparts": ["evening", "night"], "language": "English"}


def test_each_label_can_be_set_by_hand():
    hand = {"first_shown_on": "sky one", "countries": ["gb", "us"], "format": "Serial", "animated": True,
            "audience": "teen"}
    labels, by_hand = tag.apply_label_hand(WORKED_OUT, hand)
    assert labels == {**WORKED_OUT, "first_shown_on": "Sky One", "countries": ["GB", "US"], "format": "serial",
                      "animated": True, "audience": "teen"}
    assert by_hand == ["first_shown_on", "countries", "format", "animated", "audience"]
    assert tag.apply_label_hand(WORKED_OUT, {}) == (WORKED_OUT, [])
    assert tag.apply_label_hand(WORKED_OUT, {"countries": "gb"})[0]["countries"] == ["GB"]


@pytest.mark.parametrize("hand, wrong", [({"first_shown_on": "Sky Two"}, "first_shown_on"),
                                         ({"countries": ["Britain"]}, "countries"),
                                         ({"format": "film"}, "format"), ({"animated": "yes"}, "animated"),
                                         ({"audience": "grown-ups"}, "audience")])
def test_a_wrong_hand_label_is_refused(hand, wrong):
    with pytest.raises(ValueError, match=wrong):
        tag.apply_label_hand(WORKED_OUT, hand)


def test_specials_by_episode():
    assert tag.episode_specials({"special": {"0x2": True, "3x4": False}}) == {(0, 2): True, (3, 4): False}
    assert tag.episode_specials({}) == {}
    with pytest.raises(ValueError, match="season"):
        tag.episode_specials({"special": {"S3E4": True}})


def test_check_hand_lists_every_problem():
    assert tag.check_hand({"genres": ["Sitcom"], "rating": "15", "audience": "adult"}) == []
    problems = tag.check_hand({"genres": ["Sitcm"], "rating": "X", "audience": "grown-ups",
                               "seasons": {"2": {"rating": "Z"}}, "special": {"bad": True}})
    assert len(problems) == 5


def test_a_hand_correction_survives_re_tagging():
    hand = {"genres": ["Antiques"], "audience": "family", "rating": "U"}
    for _ in range(2):   # tag works everything out again each time, then applies the hand values
        g, _, source = tag.show_genres("Bargain Hunt", tvmaze_type="Reality", hand=hand)
        labels, by_hand = tag.apply_label_hand(WORKED_OUT, hand)
        rating = tag.rating_of(g, ratings={"GB": "PG"}, hand=hand)
        assert (g, source, labels["audience"], by_hand, rating) == (["Antiques"], "hand", "family", ["audience"],
                                                                     ("U", "hand"))


# ---------- the tag command (task 20) ----------

def test_tag_run_labels_every_title_and_keeps_them_in_the_database(database, monkeypatch):
    from rewind import db

    db.save_items([
        {"id": "rd1", "kind": "episode", "status": "ok", "programme": "Red Dwarf", "title": "Red Dwarf 1x1"},
        {"id": "rd2", "kind": "episode", "status": "ok", "programme": "Red Dwarf", "title": "Red Dwarf 1x2",
         "nsfw": True},
        {"id": "z", "kind": "film", "status": "ok", "title": "Zulu", "year": 1964, "genres": ["war"]},
        {"id": "tape", "kind": "tape", "status": "ok", "title": "BBC Two 1993 evening", "channel": "BBC Two",
         "chapters": [{"title": "Red Dwarf"}]},
    ])
    episodes = [{"season": 1, "number": n, "title": t, "aired": a} for n, t, a in
                [(1, "The End", "1988-02-15"), (2, "Future Echoes", "1988-02-22"), (3, "Balance of Power", "1988-02-29")]]
    episodes.append({"season": 0, "number": 1, "title": "Smeg Ups", "aired": "1994-12-23", "special": True})
    db.save_title({"key": "tvmaze:368", "kind": "show", "name": "Red Dwarf", "year": 1988, "tvmaze": 368, "tmdb": 326,
                   "tvmaze_type": "Scripted", "tvmaze_genres": ["Comedy", "Science-Fiction"], "runtime": 30,
                   "network": "BBC Two", "country": "GB", "language": "English"},
                  [{"number": 1, "first_aired": "1988-02-15"}, {"number": 0, "first_aired": None}], episodes,
                  [{"item": "rd1", "season": 1, "number": 1, "how": "numbers"},
                   {"item": "rd2", "season": 1, "number": 2, "how": "numbers"}])
    db.save_title({"key": "tmdb-film:14433", "kind": "film", "name": "Zulu", "year": 1964, "tmdb": 14433,
                   "uploads": ["z"]}, matches=[{"item": "z", "how": "film"}])
    db.save_title({"key": "segment:tape", "kind": "segment", "name": "BBC Two 1993 evening", "year": 1993,
                   "first_shown_on": "BBC Two", "role": "programme"}, matches=[{"item": "tape", "how": "segment"}])
    tmdb = {326: {"genres": ["Comedy", "Sci-Fi & Fantasy"], "ratings": {"GB": "12"}, "vote_count": 468,
                  "networks": ["BBC Two"], "origin_country": ["GB"], "keywords": ["sitcom"]},
            14433: {"genres": ["War", "History"], "ratings": {"GB": "PG"}, "vote_count": 592, "origin_country": ["GB"],
                    "keywords": []}}
    monkeypatch.setattr(tag, "details", lambda t: tmdb.get(t.get("tmdb")))
    monkeypatch.setattr(tag, "tmdb_details", lambda titles: 0)
    monkeypatch.setattr(tag, "load_programmes", lambda: [{"name": "Red Dwarf", "channel": "BBC Two", "views": 9000}])
    hand = {"red dwarf": {"special": {"1x3": True}, "seasons": {"1": {"rating": "15"}}}}
    monkeypatch.setattr(tag, "hand_corrections", lambda: hand)

    report = database.parent / "tags.md"
    for _ in range(2):   # and again: re-tagging gives the same
        tag.run(report)
        text = report.read_text(encoding="utf-8")
        assert "| Red Dwarf | 1988 | Comedy › Sitcom, Sci-Fi & Fantasy › Science Fiction |  | 12 |" in text
        assert "| BBC Two 1993 evening" not in text and tag.ESTIMATE_NOTE in text   # tapes aren't listed one by one
        assert "| › Sitcom | 1 | 0 | 1 |" in text   # the show and the tape
        got = {t["key"]: t for t in db.load_titles()}
        rd = got["tvmaze:368"]
        assert rd["genres"] == ["Sitcom", "Science Fiction"] and rd["rating"] == "12"
        assert rd["rating_source"] == "tmdb:GB" and rd["first_shown_on"] == "BBC Two"
        assert rd["renown"]["tmdb_votes"] == 468 and rd["renown"]["wikipedia_views"] == 9000
        # top on views (only one with them), below Zulu on votes: a high score, from both sources
        assert 70 <= rd["renown"]["score"] <= 100 and rd["renown"]["confidence"] > 0
        assert rd["completeness"] == 1.0   # episodes 1 and 2 of the two regular ones (3 is a special by hand)
        assert (rd["episodes_listed"], rd["episodes_available"], rd["copies"]) == (2, 2, 2)
        assert got["tmdb-film:14433"]["copies"] == 1 and got["tmdb-film:14433"]["available"]
        assert next(s for s in rd["seasons"] if s["number"] == 1)["rating"] == "15"
        eps = {(e["season"], e["number"]): e for e in rd["episodes"]}
        assert (eps[(1, 1)]["copies"], eps[(1, 1)]["available"]) == (1, True)
        assert (eps[(0, 1)]["copies"], eps[(0, 1)]["available"]) == (0, False)
        assert eps[(1, 3)]["special"] and not eps[(1, 3)]["special_listed"]
        assert eps[(0, 1)]["seasonal"] == ["Christmas"]
        assert eps[(1, 2)]["rating"] == "18" and "rating" not in eps[(1, 1)]   # NSFW-reported
        assert db.load_matches()["rd1"]["title"] == "tvmaze:368"                # matches left alone
        zulu = got["tmdb-film:14433"]
        assert zulu["genres"] == ["Period", "War"] and zulu["rating"] == "PG" and zulu["countries"] == ["GB"]
        seg = got["segment:tape"]
        assert seg["genres"] == ["Sitcom", "Science Fiction"] and seg["genres_source"] == "programmes"
    hand.clear()   # a hand correction taken away goes back to what TVmaze listed
    tag.run(report)
    rd = next(t for t in db.load_titles() if t["key"] == "tvmaze:368")
    eps = {(e["season"], e["number"]): e for e in rd["episodes"]}
    assert not eps[(1, 3)]["special"] and "rating" not in next(s for s in rd["seasons"] if s["number"] == 1)


def test_tag_stops_on_a_wrong_hand_correction(database, monkeypatch):
    monkeypatch.setattr(tag, "hand_corrections", lambda: {"red dwarf": {"genres": ["Sitcm"]}})
    with pytest.raises(SystemExit, match="shows.json"):
        tag.run()


# ---------- ratings as today (task 22, the owner's review) ----------

def test_horror_is_softer_today_and_nudity_harder():
    assert tag.as_today("18", ["Horror"], year=1980) == ("15", "horror is rated softer today")
    assert tag.as_today("18", ["Horror"], year=2003) == ("18", None)                  # not old enough
    assert tag.as_today("18", ["Horror"], year=1980, nudity="heavy") == ("18", None)
    assert tag.as_today("15", ["Comedy"], nudity="light") == ("18", "nudity outside horror is rated harder today")
    assert tag.as_today("12", ["Drama"], nudity="heavy")[0] == "18"
    assert tag.as_today("15", ["Horror"], year=1980, nudity="light") == ("15", None)    # horror keeps its 15
    assert tag.as_today("PG", ["Comedy"]) == ("PG", None)


def test_a_guessed_rating_is_shown_with_an_asterisk():
    assert tag.shown_rating({"rating": "18", "rating_source": "guess"}) == "18*"
    assert tag.shown_rating({"rating": "12", "rating_source": "tmdb:GB"}) == "12"
    assert tag.shown_rating({"rating": "15", "rating_source": "hand"}) == "15"
    assert tag.shown_rating({}) == ""
