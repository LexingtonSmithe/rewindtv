import pytest

from rewind.library import profile_v2
from rewind.library.profile_v2 import ProfileError, read, read_channel
from rewind.store import copies


def ch(**kw):
    return read_channel({"number": 2, **kw}, "brother")


def test_adverts_split_into_a_switch_and_a_category_list():
    c = ch(breaks=True, advert_categories=["toys", "SWEETS", "food"], children_adverts=True)
    assert c["breaks"] is True and c["advert_categories"] == ["toys", "sweets", "food"] and c["children_adverts"] is True
    assert ch()["breaks"] is False and ch()["advert_categories"] == []   # no breaks, all categories
    with pytest.raises(ProfileError, match="isn't an advert category"):
        ch(advert_categories=["spaceships"])


def test_a_v2_channel_reads_with_its_settings():
    c = ch(name="Sci-Fi", year_from=1990, year_to=2009, years_mode="inclusive",
           genres=["Sci-Fi & Fantasy", "quiz: sci-fi & fantasy"],
           exclude_genres=["Horror"], countries=["gb", "us"], max_rating="15", watershed=True, films="yes",
           include=["Red Dwarf"], exclude=["Lexx"])
    assert c["name"] == "Sci-Fi" and c["years"] == [1990, 2009] and c["years_mode"] == "inclusive"
    assert c["genres"] == ["Sci-Fi & Fantasy", "Quiz: Sci-Fi & Fantasy"]   # tidied by check_entry
    assert c["exclude_genres"] == ["Horror"] and c["countries"] == ["GB", "US"]
    assert c["max_rating"] == "15" and c["watershed"] is True and c["include"] == ["Red Dwarf"]


def test_the_schema_accepts_all_in_genres_and_exclude_genres():
    # "All" is a valid genre-filter keyword: the schema accepts it in both lists and tidies it to "All".
    c = ch(exclude_genres=["all"], genres=["All"], include=["Red Dwarf"])
    assert c["exclude_genres"] == ["All"] and c["genres"] == ["All"]


def test_the_rating_band_min_and_max():
    # min_rating defaults to null (opt-in), reads like max_rating, and min == max is valid (a single-rating channel).
    assert ch()["min_rating"] is None
    c = ch(min_rating="12", max_rating="15")
    assert c["min_rating"] == "12" and c["max_rating"] == "15"
    same = ch(min_rating="18", max_rating="18")
    assert same["min_rating"] == "18" and same["max_rating"] == "18"
    with pytest.raises(ProfileError, match="above max_rating"):
        ch(min_rating="15", max_rating="12")


def test_one_year_bound_is_enough_for_a_range():
    assert ch(year_from=1990)["years"] == [1990, None]
    assert ch(year_to=2005)["years"] == [None, 2005]


def test_the_defaults_a_bare_channel_gets():
    c = ch()
    assert c["years"] is None and c["years_mode"] is None            # no range, no mode
    assert c["genres"] == [] and c["countries"] is None and c["max_rating"] is None and c["min_rating"] is None
    assert c["watershed"] is False and c["films"] == "yes" and c["breaks"] is False
    assert c["advert_categories"] == [] and c["children_adverts"] is False
    assert c["hours"] == [0, 24] and c["segments"] is False


@pytest.mark.parametrize("ch_kw, message", [
    ({"genres": ["Sitcm"]}, "isn't in the genre table"),
    ({"exclude_genres": ["Sitcom: Sport"]}, "doesn't take a subject"),
    ({"max_rating": "PG-13"}, "isn't one of"),
    ({"min_rating": "PG-13"}, "isn't one of"),
    ({"min_rating": "15", "max_rating": "PG"}, "above max_rating"),
    ({"years_mode": "inclusive-middle"}, "isn't one of"),
    ({"year_from": 2005, "year_to": 1990}, "after year_to"),
    ({"year_from": "1990s"}, "a year like 1990"),
    ({"first_shown_on": "Sky Two"}, "isn't one of"),
    ({"format": "boxset"}, "isn't one of"),
    ({"audience": "grown-ups"}, "isn't one of"),
    ({"animated": "yes"}, "true or false"),
    ({"countries": ["Britain"]}, "two-letter codes"),
    ({"hours": [18, 6]}, "open, close"),
    ({"min_completeness": 2}, "between 0 and 1"),
    ({"films": "maybe"}, "isn't one of"),
    ({"nonsense": 1}, "unknown setting"),
])
def test_a_wrong_value_fails_with_a_clear_message(ch_kw, message):
    with pytest.raises(ProfileError, match=message):
        ch(**ch_kw)


def test_a_channel_needs_a_number_1_to_5():
    with pytest.raises(ProfileError, match="number 1"):
        read_channel({"name": "x"}, "brother")
    with pytest.raises(ProfileError, match="number 1"):
        read_channel({"number": 9}, "brother")


def test_a_profile_rejects_duplicate_channel_numbers():
    with pytest.raises(ProfileError, match="share a number"):
        read("brother", {"version": 2, "channels": [{"number": 1}, {"number": 1}]})
    with pytest.raises(ProfileError, match="no channels"):
        read("brother", {"version": 2, "channels": []})


def test_a_version_1_file_is_rejected():
    # The version 1 list conversion went with Alex (task 34): every scheduled profile is version 2 now.
    v1 = {"name": "Alex", "channels": [{"number": 1, "theme": "Primetime", "programmes": ["Red Dwarf"]}]}
    with pytest.raises(ProfileError, match="not a version 2 profile"):
        read("alex", v1)


def test_the_classic_preset_reads(tmp_path):
    classic = {"version": 2, "name": "Classic", "channels": [
        {"number": 1, "name": "BBC One", "first_shown_on": ["BBC One"], "year_from": 1990, "year_to": 2005,
         "years_mode": "inclusive-pre", "min_renown": 50, "watershed": True, "films": "yes",
         "breaks": False, "junctions": True, "segments": True},
        {"number": 5, "name": "CBBC", "first_shown_on": ["CBBC"], "year_from": 1984, "year_to": 2005,
         "years_mode": "inclusive-pre", "segments": True}]}
    p = read("classic", classic)
    bbc1, cbbc = p["channels"]
    assert bbc1["first_shown_on"] == ["BBC One"] and bbc1["years_mode"] == "inclusive-pre"
    assert bbc1["min_renown"] == 50 and bbc1["junctions"] is True
    assert cbbc["years"] == [1984, 2005]
    assert profile_v2.FIRST_SHOWN_ON[0] == "BBC One"


def test_global_settings_default_inherit_and_override():
    p = read("brother", {"version": 2, "settings": {"max_share": 0.1, "films_per_day": 3},
                         "channels": [{"number": 1}, {"number": 2, "max_share": 0.5, "min_film_gap": 12}]})
    assert p["settings"]["max_share"] == 0.1 and p["settings"]["min_film_gap"] == 6   # set, and defaulted
    one, two = p["channels"]
    assert one["max_share"] == 0.1 and one["films_per_day"] == 3 and one["max_loop_days"] == 365   # inherited
    assert two["max_share"] == 0.5 and two["min_film_gap"] == 12 and two["films_per_day"] == 3     # overridden + inherited


def test_a_profile_with_no_settings_gets_the_defaults():
    p = read("brother", {"version": 2, "channels": [{"number": 1}]})
    assert p["settings"]["max_share"] == 0.06 and p["settings"]["max_per_day"] == 4
    assert p["channels"][0]["min_film_gap"] == 6


def test_a_wrong_global_setting_is_caught():
    with pytest.raises(ProfileError, match="settings: unknown"):
        read("brother", {"version": 2, "settings": {"nonsense": 1}, "channels": [{"number": 1}]})
    with pytest.raises(ProfileError, match="max_share"):
        read("brother", {"version": 2, "settings": {"max_share": 2}, "channels": [{"number": 1}]})
    with pytest.raises(ProfileError, match="films_per_day"):
        read("brother", {"version": 2, "settings": {"films_per_day": 0}, "channels": [{"number": 1}]})


def test_double_bills_is_off_by_default_and_a_channel_can_override_it():
    p = read("brother", {"version": 2, "channels": [{"number": 1}]})
    assert p["settings"]["double_bills"] == 0 and p["channels"][0]["double_bills"] == 0
    p = read("brother", {"version": 2, "settings": {"double_bills": 0.4},
                         "channels": [{"number": 1}, {"number": 2, "double_bills": 0}]})
    one, two = p["channels"]
    assert one["double_bills"] == 0.4 and two["double_bills"] == 0   # inherited, and turned off for one channel


@pytest.mark.parametrize("chance", [1.5, -0.1, True, "0.4"])
def test_a_wrong_double_bills_chance_is_caught(chance):
    with pytest.raises(ProfileError, match="double_bills"):
        read("brother", {"version": 2, "settings": {"double_bills": chance}, "channels": [{"number": 1}]})
    with pytest.raises(ProfileError, match="channel 1, double_bills"):
        read("brother", {"version": 2, "channels": [{"number": 1, "double_bills": chance}]})


def test_double_bills_reaches_the_layout_knobs():
    from rewind.library import plan
    ch = read("brother", {"version": 2, "settings": {"double_bills": 0.4}, "channels": [{"number": 1}]})["channels"][0]
    assert plan._channel_knobs(ch)["double_bills"] == 0.4


def test_exclude_items_are_kept_without_the_about_note():
    p = read("alex", {"version": 2, "exclude_items": {"_about": "why", "bad-id": "a horror film, not the show"},
                      "channels": [{"number": 1}]})
    assert p["exclude_items"] == {"bad-id": "a horror film, not the show"}


def test_the_classic_preset_file_reads():
    import json
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    data = json.loads((root / "catalogue" / "profiles" / "preset_0_profile.json").read_text(encoding="utf-8"))
    p = read("preset_0", data)
    channels = p["channels"]
    assert [c["number"] for c in channels] == [1, 2, 3, 4, 5]
    # The first four channels take their network; children's content is routed to CBBC by genre, not network, so
    # CBBC has no first_shown_on and the other four exclude the Children's genre (the owner's final preset).
    assert [c["first_shown_on"] for c in channels] == [["BBC One"], ["BBC Two"], ["ITV"], ["Channel 4"], []]
    bbc1, bbc2, itv, c4, cbbc = channels
    for c in (bbc1, bbc2, itv, c4):
        assert c["exclude_genres"] == ["Children's"]
    assert cbbc["genres"] == ["Children's"] and cbbc["first_shown_on"] == []
    # The BBC channels carry continuity junctions, never adverts; ITV and Channel 4 carry era adverts.
    for bbc in (bbc1, bbc2, cbbc):
        assert bbc["junctions"] is True and bbc["breaks"] is False
    for commercial in (itv, c4):
        assert commercial["breaks"] is True and commercial["advert_categories"] == []
    # The era is 1990-2005 inclusive-pre; CBBC reaches back to 1984 (children's content ran earlier).
    for c in channels:
        assert c["years_mode"] == "inclusive-pre" and c["min_renown"] == 0
        assert c["watershed"] is True and c["films"] == "yes" and c["segments"] is True
    assert bbc1["years"] == [1990, 2005] and cbbc["years"] == [1984, 2005]
    # CBBC is the children's channel: NSFW-flagged content is kept off it (owner's decision); the rest default on.
    assert cbbc["nsfw"] is False
    for c in (bbc1, bbc2, itv, c4):
        assert c["nsfw"] is True
    # The task-32a global defaults apply, no override.
    assert p["settings"]["max_share"] == 0.06 and p["settings"]["films_per_day"] == 1.5
    # No `wanted` setting anywhere: the wanted list is only the crawl/match seed now (user's decision, R9.1).
    assert all("wanted" not in c for c in data["channels"])


def test_min_copy_confidence_is_a_level_name_or_a_score_over_basis():
    from rewind.store import copies
    def floor(value):
        return read("brother", {"version": 2, "channels": [{"number": 1, "min_copy_confidence": value}]})["channels"][0][
            "min_copy_confidence"]
    assert floor("settled") == copies.LEVELS["settled"]
    assert floor("Placed") == copies.LEVELS["placed"]
    assert floor("2/3") == (2.0, 3) and floor("1.5/2") == (1.5, 2)
    assert floor(None) is None
    assert read("brother", {"version": 2, "channels": [{"number": 1}]})["channels"][0]["min_copy_confidence"] is None


@pytest.mark.parametrize("bad", ["strong", "4/3", "2/0", 3, "2-3", True])
def test_a_bad_min_copy_confidence_is_refused(bad):
    with pytest.raises(ProfileError, match="min_copy_confidence"):
        read("brother", {"version": 2, "channels": [{"number": 1, "min_copy_confidence": bad}]})


def test_the_copy_floor_is_a_profile_setting_a_channel_overrides():
    p = read("brother", {"version": 2, "settings": {"min_copy_confidence": "2/2"},
                         "channels": [{"number": 1}, {"number": 2, "min_copy_confidence": "settled"}]})
    one, two = p["channels"]
    assert p["settings"]["min_copy_confidence"] == (2.0, 2) and one["min_copy_confidence"] == (2.0, 2)
    assert two["min_copy_confidence"] == copies.LEVELS["settled"]   # a level name resolves to its floor


def test_long_programme_pacing_defaults_and_reaches_the_layout_knobs():
    from rewind.library import plan
    p = read("brother", {"version": 2, "settings": {"long_per_day": 1},
                         "channels": [{"number": 1}, {"number": 2, "min_long_gap": 10}]})
    one, two = p["channels"]
    assert (one["long_from"], one["long_per_day"], one["min_long_gap"]) == (90, 1, 6)
    assert two["min_long_gap"] == 10
    knobs = plan._channel_knobs(two)
    assert knobs["long_from"] == 90 * 60 and knobs["min_long_gap"] == 10 * 3600 and knobs["long_per_day"] == 1
    with pytest.raises(ProfileError, match="long_per_day"):
        read("brother", {"version": 2, "settings": {"long_per_day": 0}, "channels": [{"number": 1}]})
