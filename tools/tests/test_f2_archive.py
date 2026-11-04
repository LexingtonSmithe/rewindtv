"""The archive and loudness owners (plan A3): what the store keeps of a file when its upload is classified again,
which files are due, the marks, and the loudness flag."""
import pytest

from rewind.store.f2 import archive, connect, loudness


def test_a_classified_item_and_its_files_round_trip(f2):
    key = f2.file("up1", "a.mp4", title="Ep 1", year=1992, chapters=[{"title": "Ep"}], timing="exact", nudity="light",
                  item={"recorded_from": "ITV", "region": "London"})
    item = archive.item("up1")
    assert (item["status"], item["recorded_from"], item["region"], item["added_at"]) == ("ok", "ITV", "London", "2020-01-01")
    got = archive.file(*key)
    assert (got["kind"], got["title"], got["year"], got["timing"], got["nudity"]) == ("episode", "Ep 1", 1992, "exact", "light")
    assert got["chapters"] == [{"title": "Ep"}]
    assert got["playable"] is None and got["fail_count"] == 0 and got["loudness_check"] is False
    assert got["broken"] is None and got["nsfw"] is False and "advert" not in got
    assert archive.file("up1", "nope.mp4") is None and archive.item("nope") is None


def test_a_new_file_starts_with_its_loudness_unmeasured(f2):
    f2.file("up1", "a.mp4")
    assert [f["file_name"] for f in archive.files_needing_loudness()] == ["a.mp4"]


def test_classifying_again_keeps_what_the_store_knows_of_the_file(f2):
    key = f2.file("up1", "a.mp4", title="Old")
    archive.set_link_state(key, True, "2026-02-01T00:00:00+00:00", 0)
    archive.mark_broken(key, "no sound")
    archive.mark_nsfw(key)
    loudness.save_level(key, -23.0, False, "v1")
    f2.file("up1", "a.mp4", title="New", year=1999, item={"title": "Renamed"})
    got = archive.file(*key)
    assert (got["title"], got["year"]) == ("New", 1999)   # the description is updated…
    assert archive.item("up1")["title"] == "Renamed"
    assert (got["playable"], got["checked_at"], got["broken"], got["nsfw"], got["loudness_check"]) == (
        True, "2026-02-01T00:00:00+00:00", "no sound", True, True)   # …and what was learned about the file is kept


def test_classifying_does_not_drop_the_raw_metadata_or_the_files_left_out(f2):
    f2.file("up1", "a.mp4")
    f2.file("up1", "b.mp4")
    archive.save_raw_metadata("up1", {"metadata": {"title": "x"}})
    f2.file("up1", "a.mp4", item={"status": "ok"})
    assert archive.raw_metadata("up1") == {"metadata": {"title": "x"}}
    assert archive.file("up1", "b.mp4") is not None


def test_a_file_must_belong_to_its_item(f2):
    item = {"identifier": "up1", "status": "ok"}
    with pytest.raises(ValueError, match="up2/a.mp4"):
        archive.save_classified(item, [{"identifier": "up2", "file_name": "a.mp4", "kind": "episode"}])


def test_raw_metadata_is_kept_and_an_unclassified_identifier_is_rejected_until_classified(f2):
    assert archive.raw_metadata("up9") is None and archive.known_identifiers() == set()
    archive.save_raw_metadata("up9", {"files": [1, 2]})
    assert archive.raw_metadata("up9") == {"files": [1, 2]}
    assert archive.known_identifiers() == {"up9"}
    item = archive.item("up9")
    assert (item["status"], item["reason"]) == ("rejected", "not classified")
    f2.file("up9", "a.mp4")
    assert archive.item("up9")["status"] == "ok" and archive.raw_metadata("up9") == {"files": [1, 2]}


def test_an_advert_keeps_its_category_rating_and_country(f2):
    f2.file("ad1", "ad.mp4", kind="advert", advert={"category": "general", "age_rating": "U", "country": "GB", "year": 1994})
    assert archive.file("ad1", "ad.mp4")["advert"] == {"category": "general", "age_rating": "U", "country": "GB", "year": 1994}


def test_an_unknown_name_is_refused_and_nothing_is_saved(f2):
    from rewind.store.f2.lookups import UnknownName
    with pytest.raises(UnknownName):
        f2.file("up1", "a.mp4", kind="podcast")
    assert archive.item("up1") is None   # the item went in the same transaction


def test_files_come_back_by_key_and_only_the_ones_that_exist(f2):
    a, b = f2.file("up1", "a.mp4"), f2.file("up2", "b.mp4")
    got = archive.files([a, b, ("up3", "c.mp4"), a])
    assert sorted(got) == [a, b]


def test_link_checks_are_due_when_never_confirmed_or_stale(f2):
    never, fresh, stale, broken = (f2.file(f"up{n}", "a.mp4") for n in range(4))
    archive.set_link_state(fresh, True, "2026-03-01T00:00:00+00:00", 0)
    archive.set_link_state(stale, True, "2026-01-01T00:00:00+00:00", 0)
    archive.set_link_state(broken, False, "2026-03-01T00:00:00+00:00", 1)
    cutoff = "2026-02-01T00:00:00+00:00"
    due = [(f["identifier"], f["file_name"]) for f in archive.files_due_link_check(cutoff)]
    assert due == sorted([never, stale, broken])   # (a confirmed-unplayable file is rechecked too: fail_count counts)
    only = archive.files_due_link_check(cutoff, only=[fresh, stale])
    assert [(f["identifier"], f["file_name"]) for f in only] == [stale]
    assert archive.files_due_link_check(cutoff, only=[]) == []


def test_the_link_state_marks_and_flag_need_a_file_the_store_has(f2):
    for call in (lambda: archive.set_link_state(("x", "y"), True, "t", 0), lambda: archive.mark_broken(("x", "y"), "why"),
                 lambda: archive.mark_nsfw(("x", "y")), lambda: archive.set_loudness_check(("x", "y"), True)):
        with pytest.raises(archive.UnknownFile, match="x"):
            call()


def test_marks_can_be_set_and_a_broken_mark_cleared(f2):
    key = f2.file()
    archive.mark_broken(key, "stops at 3 minutes")
    assert archive.file(*key)["broken"] == "stops at 3 minutes"
    archive.mark_broken(key, None)
    archive.mark_nsfw(key)
    got = archive.file(*key)
    assert got["broken"] is None and got["nsfw"] is True


def test_saving_a_level_sets_the_flag_in_the_same_change(f2):
    a, b = f2.file("up1", "a.mp4"), f2.file("up1", "b.mp4")
    loudness.save_level(a, -21.5, False, "v1")
    loudness.save_level(b, None, True, "v1")   # couldn't be measured: remembered, not tried again
    assert loudness.levels() == {a: (-21.5, False), b: (None, True)}
    assert loudness.levels([a]) == {a: (-21.5, False)}
    assert archive.files_needing_loudness() == []
    row = connect.connection().execute("SELECT method_version, measured_at FROM loudness LIMIT 1").fetchone()
    assert row[0] == "v1" and row[1].endswith("+00:00")


def test_a_level_for_a_file_that_is_not_there_changes_nothing(f2):
    with pytest.raises(archive.UnknownFile):
        loudness.save_level(("x", "y"), -20.0, False, "v1")
    assert loudness.levels() == {}


def test_the_files_needing_loudness_can_be_limited_to_a_list(f2):
    a, b = f2.file("up1", "a.mp4"), f2.file("up2", "b.mp4")
    loudness.save_level(a, -20.0, False, "v1")
    assert [(f["identifier"]) for f in archive.files_needing_loudness()] == ["up2"]
    assert archive.files_needing_loudness(only=[a]) == []   # (measured)
    assert [f["identifier"] for f in archive.files_needing_loudness(only=[a, b])] == ["up2"]
    archive.set_loudness_check(a, False)
    assert [f["identifier"] for f in archive.files_needing_loudness()] == ["up1", "up2"]
