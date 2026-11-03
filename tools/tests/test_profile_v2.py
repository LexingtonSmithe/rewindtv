import pytest

from rewind import profile_v2
from rewind.profile_v2 import ProfileError, read, read_channel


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


def test_one_year_bound_is_enough_for_a_range():
    assert ch(year_from=1990)["years"] == [1990, None]
    assert ch(year_to=2005)["years"] == [None, 2005]


def test_the_defaults_a_bare_channel_gets():
    c = ch()
    assert c["years"] is None and c["years_mode"] is None            # no range, no mode
    assert c["genres"] == [] and c["countries"] is None and c["max_rating"] is None
    assert c["watershed"] is False and c["films"] == "yes" and c["breaks"] is False
    assert c["advert_categories"] == [] and c["children_adverts"] is False
    assert c["hours"] == [0, 24] and c["segments"] is False


@pytest.mark.parametrize("ch_kw, message", [
    ({"genres": ["Sitcm"]}, "isn't in the genre table"),
    ({"exclude_genres": ["Sitcom: Sport"]}, "doesn't take a subject"),
    ({"max_rating": "PG-13"}, "isn't one of"),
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


def test_a_v1_file_reads_as_the_same_channels():
    v1 = {"name": "Alex", "channels": [
        {"number": 1, "theme": "Primetime", "file": "primetime.md", "programmes": ["Red Dwarf", "Blackadder"]},
        {"number": 5, "theme": "Children's", "programmes": ["Bananaman"]}]}
    p = read("alex", v1)
    assert p["name"] == "Alex" and p["version"] == 2 and len(p["channels"]) == 2
    one, five = p["channels"]
    assert one["name"] == "Primetime" and one["include"] == ["Red Dwarf", "Blackadder"]
    assert one["children_adverts"] is False and one["films"] == "yes" and one["watershed"] is False
    assert five["children_adverts"] is True   # the children's channel
    assert all(c["hours"] == [0, 24] and c["breaks"] is True for c in p["channels"])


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


def test_exclude_items_are_kept_without_the_about_note():
    p = read("alex", {"version": 2, "exclude_items": {"_about": "why", "bad-id": "a horror film, not the show"},
                      "channels": [{"number": 1}]})
    assert p["exclude_items"] == {"bad-id": "a horror film, not the show"}


def test_the_real_alex_file_reads():
    import json
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    data = json.loads((root / "catalogue" / "profiles" / "alex.json").read_text(encoding="utf-8"))
    p = read("alex", data)
    assert [c["number"] for c in p["channels"]] == [1, 2, 3, 4, 5]
    five = p["channels"][4]
    assert five["name"] == "Children's" and five["children_adverts"] is True and five["nsfw"] is False
    assert five["breaks"] is True and five["advert_categories"] == []
    assert five["max_rating"] == "PG" and len(five["include"]) > 70
    assert "the-tick-2001_202606" in p["exclude_items"]


def test_the_classic_preset_file_reads():
    import json
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    data = json.loads((root / "catalogue" / "profiles" / "classic.json").read_text(encoding="utf-8"))
    p = read("classic", data)
    channels = p["channels"]
    assert [c["number"] for c in channels] == [1, 2, 3, 4, 5]
    assert [c["first_shown_on"] for c in channels] == [["BBC One"], ["BBC Two"], ["ITV"], ["Channel 4"], ["CBBC"]]
    bbc1, bbc2, itv, c4, cbbc = channels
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
