"""The channel plan and the five settled pitfalls (task 32). The select route is built from small fixtures: tagged
titles (shaped like test_select's shows), a `copies` map keyed by title and (season, number) with each copy's
`item` pointing at a flat crawl item, and the flat items the layout slots. Nothing writes to the real reports/ or
web/public/: `run` monkeypatches schedule.SCHEDULES/ROOT to tmp_path, as test_reports.run_channel does, and the
autouse conftest fixture redirects the report/site modules."""
import json

from rewind.library import plan
from rewind.library.profile_v2 import read_channel
from rewind.services import schedule
from rewind.services.schedule import DAY, daypart

H = 3600


def channel(**kw):
    """A checked v2 channel with first_shown_on set (Classic-style), so breaks/segments make sense."""
    base = {"number": 1, "first_shown_on": "BBC One", "hours": [0, 24]}
    return read_channel({**base, **kw}, "test")


def ep_item(title_key, season, number, duration=1800, **extra):
    """A flat crawl item for one episode copy: the media the layout slots."""
    key = f"{title_key}-s{season}e{number}"
    return {"id": key, "key": key, "file": f"{title_key}-{season}-{number}.mp4", "kind": "episode", "status": "ok",
            "title": f"{title_key} {season}x{number}", "channel": "BBC One", "duration": duration,
            "chapters": [{"at": 0, "title": title_key}], "programme": title_key, **extra}


def film_item(key, duration=5400, **extra):
    return {"id": key, "key": key, "file": f"{key}.mp4", "kind": "film", "status": "ok", "title": key,
            "channel": "BBC One", "duration": duration, "year": 1995, "chapters": [{"at": 0, "title": key}], **extra}


def show(name, episodes, genres=("Drama",), **extra):
    """A tagged show title with a season of `episodes` (season 1, numbered from one), every episode available.
    first_shown_on is BBC One, so a Classic-style channel's filter lets it through."""
    eps = [{"season": 1, "number": n, "available": True, "special": False} for n in range(1, episodes + 1)]
    return {"key": name, "kind": "show", "name": name, "genres": list(genres), "subjects": [],
            "first_shown_on": "BBC One", "seasons": [{"number": 1, "year": 1995}], "episodes": eps,
            "episodes_available": episodes, **extra}


def film(name, genres=("War",), **extra):
    return {"key": name, "kind": "film", "name": name, "genres": list(genres), "subjects": [],
            "first_shown_on": "BBC One", "available": True, "year": 1995, **extra}


def segment(name, genres=("Drama",), **extra):
    return {"key": name, "kind": "segment", "name": name, "genres": list(genres), "subjects": [],
            "first_shown_on": "BBC One", "available": True, "year": 1995, **extra}


def show_copies(name, episodes):
    """The copies map for a show: one copy of each episode, pointing at its flat item."""
    return {(1, n): [{"item": f"{name}-s1e{n}", "source": "archive.org", "link": "", "file": "",
                      "playable": True, "checked": None, "fails": 0, "nsfw": False}] for n in range(1, episodes + 1)}


def film_copy(key):
    return {(None, None): [{"item": key, "source": "archive.org", "link": "", "file": "", "playable": True,
                            "checked": None, "fails": 0, "nsfw": False}]}


def prog_of(media):
    """The show a slotted media item belongs to: its first chapter's title (programme is not a schedule field)."""
    return (media.get("chapters") or [{}])[0].get("title")


def run(tmp_path, monkeypatch, ch, titles, copies, items, seed=1997):
    """Lay out a select-route plan and read back the slots as (clock, media)."""
    monkeypatch.setattr(schedule, "SCHEDULES", tmp_path)
    monkeypatch.setattr(schedule, "ROOT", tmp_path)
    schedule.schedule({"items": items}, ch, seed=seed, titles=titles, copies=copies)
    # A profile's schedules go in a folder of its own (profile_folder); the test channels carry pid "test".
    pid = ch["profile"]
    s = json.loads((tmp_path / pid / f"{pid}_schedule_{ch['number']}.json").read_text())
    clock, out = 0.0, []
    for m, length, *_ in s["slots"]:
        out.append((clock, s["media"][m]))
        clock += length
    return out


# ---------- the plan shape ----------

def test_the_plan_is_plain_data_resolved_to_media():
    ch = channel(genres=["Drama"])
    titles = [show("Alpha", 3)]
    copies = {"Alpha": show_copies("Alpha", 3)}
    items = [ep_item("Alpha", 1, n) for n in range(1, 4)]
    p = plan.build_plan({"items": items}, ch, 1997, titles=titles, copies=copies)
    assert set(p["queues"]) == {"Alpha"}
    assert [m["file"] for m in p["queues"]["Alpha"]] == ["Alpha-1-1.mp4", "Alpha-1-2.mp4", "Alpha-1-3.mp4"]
    assert p["knobs"]["max_share"] == ch["max_share"]   # the channel's inherited knob, not a module constant


# ---------- fair shares ----------

def test_a_two_show_channel_splits_roughly_evenly(tmp_path, monkeypatch):
    # max_share defaults to 0.06, but airtime_shares floors it at an equal split, so two shows share ~50/50.
    ch = channel(genres=["Drama"], films="no")
    titles = [show("Alpha", 20), show("Beta", 20)]
    copies = {"Alpha": show_copies("Alpha", 20), "Beta": show_copies("Beta", 20)}
    items = [ep_item(n, 1, i) for n in ("Alpha", "Beta") for i in range(1, 21)]
    slots = run(tmp_path, monkeypatch, ch, titles, copies, items)
    aired = {"Alpha": 0.0, "Beta": 0.0}
    for _clock, m in slots:
        for name in aired:
            if (prog_of(m) == name):
                aired[name] += m.get("duration", 1800)
    total = sum(aired.values()) or 1
    assert 0.4 < aired["Alpha"] / total < 0.6   # neither starved to a 6% share


# ---------- films ----------

def test_films_only_empties_the_queues_and_lays_films_back_to_back(tmp_path, monkeypatch):
    ch = channel(genres=["War"], films="only")
    titles = [show("Alpha", 3, genres=["War"]), film("Zulu"), film("Khartoum")]
    copies = {"Alpha": show_copies("Alpha", 3), "Zulu": film_copy("Zulu"), "Khartoum": film_copy("Khartoum")}
    items = [ep_item("Alpha", 1, n) for n in range(1, 4)] + [film_item("Zulu"), film_item("Khartoum")]
    slots = run(tmp_path, monkeypatch, ch, titles, copies, items)
    kinds = {m.get("title", "").split(":")[0] for _c, m in slots if m.get("title")}
    assert "Film" in kinds                                   # films laid out
    assert not any(prog_of(m) == "Alpha" for _c, m in slots)   # queues empty under "only"


def test_the_gap_wins_over_the_target_without_erroring(tmp_path, monkeypatch):
    # The films_per_day/min_film_gap pacing applies to a mixed channel (films:"yes"), spacing films among shows: 10
    # films a day with a 12h hard floor must resolve to ~2 a day, not error. (A films:"only" channel ignores this
    # pacing and shows films back-to-back; that path is covered in test_schedule.)
    ch = channel(genres=["War"], films="yes", films_per_day=10, min_film_gap=12)
    assert ch["films_per_day"] == 10 and ch["min_film_gap"] == 12
    titles = [show("Alpha", 12, genres=["War"])] + [film(f"F{i}") for i in range(4)]
    copies = {"Alpha": show_copies("Alpha", 12), **{f"F{i}": film_copy(f"F{i}") for i in range(4)}}
    items = [ep_item("Alpha", 1, n) for n in range(1, 13)] + [film_item(f"F{i}", duration=3600) for i in range(4)]
    slots = run(tmp_path, monkeypatch, ch, titles, copies, items)
    starts = [c for c, m in slots if m.get("title", "").startswith("Film")]
    first_day = [c for c in starts if c < DAY]
    assert first_day, "films are laid out"
    assert len(first_day) <= 3   # ~2/day with the 12h gap, never the 10 the target asked for


def test_max_rating_caps_the_film_pool(tmp_path, monkeypatch):
    # A channel's max_rating caps the film pool the same way episodes_for caps a show's episodes: a PG films
    # channel drops a 15/18 film, keeps U/PG ones, and (matching episodes_for's keep-unrated behaviour) keeps an
    # unrated film. With no max_rating the cap is a no-op, so the channel keeps all of them — the cap is opt-in.
    titles = [film("Mild", rating="U"), film("Family", rating="PG"), film("Teen", rating="15"),
              film("Adult", rating="18"), film("Unrated")]
    copies = {t["name"]: film_copy(t["name"]) for t in titles}
    items = [film_item(t["name"]) for t in titles]

    capped = channel(genres=["War"], films="only", max_rating="PG")
    p = plan.build_plan({"items": items}, capped, 1997, titles=titles, copies=copies)
    assert {m["id"] for m in p["films"]} == {"Mild", "Family", "Unrated"}   # U/PG and unrated kept, 15/18 dropped

    uncapped = channel(genres=["War"], films="only")
    assert uncapped["max_rating"] is None   # opt-in: no cap set
    p2 = plan.build_plan({"items": items}, uncapped, 1997, titles=titles, copies=copies)
    assert {m["id"] for m in p2["films"]} == {"Mild", "Family", "Teen", "Adult", "Unrated"}   # all kept


def test_min_rating_floors_the_film_pool(tmp_path, monkeypatch):
    # The mirror of max_rating on the film pool: min_rating is a floor. A min_rating=12 channel drops U/PG films,
    # keeps 12/15/18, and (matching max_rating's keep-unrated behaviour) keeps an unrated film. With no min_rating
    # the floor is a no-op, so all are kept — the floor is opt-in.
    titles = [film("Mild", rating="U"), film("Family", rating="PG"), film("Tween", rating="12"),
              film("Teen", rating="15"), film("Adult", rating="18"), film("Unrated")]
    copies = {t["name"]: film_copy(t["name"]) for t in titles}
    items = [film_item(t["name"]) for t in titles]

    floored = channel(genres=["War"], films="only", min_rating="12")
    p = plan.build_plan({"items": items}, floored, 1997, titles=titles, copies=copies)
    assert {m["id"] for m in p["films"]} == {"Tween", "Teen", "Adult", "Unrated"}   # 12/15/18 + unrated, U/PG dropped

    unfloored = channel(genres=["War"], films="only")
    assert unfloored["min_rating"] is None   # opt-in: no floor set
    p2 = plan.build_plan({"items": items}, unfloored, 1997, titles=titles, copies=copies)
    assert {m["id"] for m in p2["films"]} == {"Mild", "Family", "Tween", "Teen", "Adult", "Unrated"}   # all kept


def test_min_equals_max_rating_is_a_single_rating_channel(tmp_path, monkeypatch):
    # The owner's rule: when min_rating == max_rating only that exact rating passes. An 18-only channel schedules
    # just the 18-rated films and drops U/PG/12/15. Unrated is still kept (the band is about known ratings).
    titles = [film("Mild", rating="U"), film("Family", rating="PG"), film("Tween", rating="12"),
              film("Teen", rating="15"), film("Adult", rating="18"), film("Unrated")]
    copies = {t["name"]: film_copy(t["name"]) for t in titles}
    items = [film_item(t["name"]) for t in titles]

    only18 = channel(genres=["War"], films="only", min_rating="18", max_rating="18")
    p = plan.build_plan({"items": items}, only18, 1997, titles=titles, copies=copies)
    assert {m["id"] for m in p["films"]} == {"Adult", "Unrated"}   # only the 18, plus unrated


# ---------- dayparts ----------

def test_an_all_one_daypart_channel_is_not_starved(tmp_path, monkeypatch):
    # Soaps suit the evening only (parts_for); with dayparts a tie-breaker, the channel still fills, not just the
    # evenings — the one show would be starved if its single daypart were a hard tier.
    ch = channel(genres=["Soap"], films="no")
    titles = [show("Street", 30, genres=["Soap"])]
    copies = {"Street": show_copies("Street", 30)}
    items = [ep_item("Street", 1, n, soap=True) for n in range(1, 31)]
    slots = run(tmp_path, monkeypatch, ch, titles, copies, items)
    parts = {daypart(c % DAY) for c, m in slots if prog_of(m) == "Street"}
    assert len(parts) > 1   # not confined to the evening


def test_a_soap_on_a_mixed_channel_keeps_to_the_evening(tmp_path, monkeypatch):
    """Soaps went out in the evening: held there more firmly than the soft daypart target, among other shows."""
    ch = channel(genres=["Drama", "Soap"], films="no")
    day = ["Alpha", "Beta", "Gamma", "Delta", "Epsilon", "Zeta"]
    titles = [show("Street", 30, genres=["Soap"], dayparts=["evening"])] + [show(n, 30) for n in day]
    copies = {t["name"]: show_copies(t["name"], 30) for t in titles}
    items = [ep_item(t["name"], 1, e) for t in titles for e in range(1, 31)]
    slots = run(tmp_path, monkeypatch, ch, titles, copies, items)
    street = [daypart(c % DAY) for c, m in slots if prog_of(m) == "Street"]
    assert street and street.count("evening") / len(street) > 0.9


def test_a_one_episode_show_does_not_fill_a_thin_channel(tmp_path, monkeypatch):
    """Four shows, one with a single episode: the equal split would give it a quarter of the airtime, its one file
    over and over. A file isn't shown again within a day while another show has a fresher one."""
    ch = channel(genres=["Drama"], films="no")
    sizes = {"Once": 1, "Alpha": 30, "Beta": 30, "Gamma": 30}
    titles = [show(n, k) for n, k in sizes.items()]
    copies = {n: show_copies(n, k) for n, k in sizes.items()}
    items = [ep_item(n, 1, e) for n, k in sizes.items() for e in range(1, k + 1)]
    slots = run(tmp_path, monkeypatch, ch, titles, copies, items)
    days = (slots[-1][0] + 1) / DAY
    once = [c for c, m in slots if prog_of(m) == "Once"]
    assert once and len(once) / days <= 1.5   # about once a day, not a quarter of every day


def test_a_channels_dayparts_setting_is_retired_pointing_to_hours():
    import pytest

    from rewind.library.profile_v2 import ProfileError
    with pytest.raises(ProfileError, match="`dayparts` is retired: use `hours`"):
        channel(genres=["Drama"], dayparts=["night"])


def test_a_titles_own_dayparts_steer_when_it_airs_but_never_past_its_share(tmp_path, monkeypatch):
    """The title's tagged dayparts go onto its episodes' media, and the layout leans on them: Late Show (tagged night,
    the only one) goes out at night far more than the daytime shows do. But it's a soft target: being the one show
    that suits the night doesn't let it take the night over — it keeps to about its share of the airtime (the old
    hard priority gave it every night slot, a third of the channel)."""
    ch = channel(genres=["Drama"], films="no")
    day = ["Alpha", "Beta", "Gamma", "Delta", "Epsilon", "Zeta", "Eta", "Theta", "Iota", "Kappa", "Lambda"]
    names = ["Late Show", *day]
    titles = [show(n, 20, dayparts=["night"] if n == "Late Show" else ["morning", "lunch", "afternoon", "evening"])
              for n in names]
    copies = {n: show_copies(n, 20) for n in names}
    items = [ep_item(n, 1, e) for n in names for e in range(1, 21)]
    p = plan.build_plan({"items": items}, ch, 1997, titles=titles, copies=copies)
    assert p["queues"]["Late Show"][0]["dayparts"] == ["night"]
    slots = run(tmp_path, monkeypatch, ch, titles, copies, items)
    late = [daypart(c % DAY) for c, m in slots if prog_of(m) == "Late Show"]
    others = [daypart(c % DAY) for c, m in slots if prog_of(m) in day]
    assert late.count("night") / len(late) > 1.4 * others.count("night") / len(others)   # it leans to the night
    assert len(late) / (len(late) + len(others)) < 2 / len(names)                       # but keeps to its share


# ---------- loop length ----------

def test_loop_length_is_an_output_capped_at_max_loop_days(tmp_path, monkeypatch):
    ch = channel(genres=["Drama"], films="no", max_loop_days=2)
    titles = [show("Alpha", 100)]
    copies = {"Alpha": show_copies("Alpha", 100)}
    items = [ep_item("Alpha", 1, n) for n in range(1, 101)]
    monkeypatch.setattr(schedule, "SCHEDULES", tmp_path)
    monkeypatch.setattr(schedule, "ROOT", tmp_path)
    about = schedule.schedule({"items": items}, ch, titles=titles, copies=copies)
    assert about["loop_days"] <= 2   # the ceiling holds; the length is worked out, not an input


# ---------- watershed ----------

def test_the_watershed_holds_an_eighteen_back(tmp_path, monkeypatch):
    ch = channel(genres=["Drama"], watershed=True, films="no")
    strong = show("Strong", 6, rating="18")
    mild = show("Mild", 6)
    titles = [strong, mild]
    copies = {"Strong": show_copies("Strong", 6), "Mild": show_copies("Mild", 6)}
    # The rating lives on the tagged title, not the flat media item: the plan resolves it onto the media so the
    # watershed can read it. The items deliberately carry no rating of their own.
    items = ([ep_item("Strong", 1, n) for n in range(1, 7)]
             + [ep_item("Mild", 1, n) for n in range(1, 7)])
    slots = run(tmp_path, monkeypatch, ch, titles, copies, items)
    strong_at = [c for c, m in slots if prog_of(m) == "Strong"]
    assert strong_at, "the 18-rated show still goes out"
    assert all(daypart(c % DAY) == "night" for c in strong_at)   # only at night


def test_the_watershed_resolves_a_season_rating(tmp_path, monkeypatch):
    # The 18 is on the season, not the episode or the show: effective_rating's episode -> season -> show precedence
    # must still hold it to the night.
    ch = channel(genres=["Drama"], watershed=True, films="no")
    strong = show("Strong", 6)
    strong["seasons"][0]["rating"] = "18"   # season-level 18
    titles = [strong, show("Mild", 6)]
    copies = {"Strong": show_copies("Strong", 6), "Mild": show_copies("Mild", 6)}
    items = [ep_item("Strong", 1, n) for n in range(1, 7)] + [ep_item("Mild", 1, n) for n in range(1, 7)]
    slots = run(tmp_path, monkeypatch, ch, titles, copies, items)
    strong_at = [c for c, m in slots if prog_of(m) == "Strong"]
    assert strong_at and all(daypart(c % DAY) == "night" for c in strong_at)


def test_off_the_watershed_does_not_hold_an_eighteen_back(tmp_path, monkeypatch):
    ch = channel(genres=["Drama"], watershed=False, films="no")
    titles = [show("Strong", 20, rating="18")]
    copies = {"Strong": show_copies("Strong", 20)}
    items = [ep_item("Strong", 1, n) for n in range(1, 21)]
    slots = run(tmp_path, monkeypatch, ch, titles, copies, items)
    parts = {daypart(c % DAY) for c, m in slots if prog_of(m) == "Strong"}
    assert len(parts) > 1   # with the watershed off, the 18 isn't confined to the night


# ---------- news from the genre ----------

def test_news_comes_from_the_news_genre_not_the_subject(tmp_path, monkeypatch):
    ch = channel(genres=["News", "Drama", "Game Show & Quiz"], films="no")
    news = show("Newsroom", 6, genres=["News"])
    quiz = show("Quiz Night", 6, genres=["Game Show & Quiz"], subjects=["News"])  # News only as subject
    drama = show("Alpha", 6, genres=["Drama"])
    titles = [news, quiz, drama]
    copies = {t["name"]: show_copies(t["name"], 6) for t in titles}
    items = [ep_item(t["name"], 1, n) for t in titles for n in range(1, 7)]
    p = plan.build_plan({"items": items}, ch, 1997, titles=titles, copies=copies)
    assert {m["programme"] for m in p["news"]} == {"Newsroom"}      # the News-genre show pooled as news
    assert "Newsroom" not in p["queues"]                            # and kept out of the queues
    assert "Quiz Night" in p["queues"]                              # the News subject is not news


# ---------- segments ----------

def test_segments_show_whole_on_a_classic_style_channel(tmp_path, monkeypatch):
    ch = channel(genres=["Drama"], segments=True, films="no")
    seg = segment("Evening Block")
    titles = [show("Alpha", 6), seg]
    copies = {"Alpha": show_copies("Alpha", 6), "Evening Block": film_copy("Evening Block")}
    items = [ep_item("Alpha", 1, n) for n in range(1, 7)] + [film_item("Evening Block", duration=3600)]
    p = plan.build_plan({"items": items}, ch, 1997, titles=titles, copies=copies)
    assert [s["key"] for s in p["segments"]] == ["Evening Block"]   # the segment is in the plan, shown whole
    slots = run(tmp_path, monkeypatch, ch, titles, copies, items)
    assert any(m.get("id") == "Evening Block" for _c, m in slots)   # and laid out


def test_segments_are_suppressed_under_films_only(tmp_path, monkeypatch):
    # A films-"only" channel shows nothing but films back-to-back, so the segments flag is suppressed too — segment
    # blocks must not interleave between the films.
    ch = channel(genres=["War"], segments=True, films="only")
    seg = segment("Evening Block", genres=["War"])
    titles = [film("Zulu"), seg]
    copies = {"Zulu": film_copy("Zulu"), "Evening Block": film_copy("Evening Block")}
    items = [film_item("Zulu"), film_item("Evening Block", duration=3600)]
    p = plan.build_plan({"items": items}, ch, 1997, titles=titles, copies=copies)
    assert p["segments"] == []                                  # no segments under "only"
    assert "Evening Block" not in p["queues"]                   # and nothing in the queues


# ---------- continuity junctions on a BBC channel ----------

def test_classic_bbc_channel_gets_continuity_junctions(tmp_path, monkeypatch):
    # A BBC-style channel has no adverts (breaks false), but continuity reels (segments tagged "junctions") become
    # the junctions between programmes, as the legacy route gives the BBC. Non-commercial, so the layout labels
    # them continuity rather than ad breaks.
    ch = channel(genres=["Drama"], breaks=False, junctions=True, segments=True, films="no")
    junction = segment("Continuity 1995")
    junction["role"] = "junctions"
    titles = [show("Alpha", 6), junction]
    copies = {"Alpha": show_copies("Alpha", 6), "Continuity 1995": film_copy("Continuity 1995")}
    # A continuity reel item (kind tape), long enough to cut into JUNCTION_LEN pieces.
    reel = {"id": "Continuity 1995", "key": "Continuity 1995", "file": "continuity.mp4", "kind": "tape",
            "status": "ok", "title": "BBC One Continuity 1995", "channel": "BBC One", "duration": 360,
            "chapters": [{"at": 0, "title": "Continuity"}]}
    items = [ep_item("Alpha", 1, n) for n in range(1, 7)] + [reel]
    p = plan.build_plan({"items": items}, ch, 1997, titles=titles, copies=copies)
    assert p["commercial"] is False                       # the BBC has no ad breaks
    assert p["pieces"], "continuity junctions were cut from the junction reel"
    assert "Continuity 1995" not in p["queues"]           # a junction reel isn't shown whole
    slots = run(tmp_path, monkeypatch, ch, titles, copies, items)
    assert any(m.get("title") == "Continuity" for _c, m in slots)   # junctions laid out between programmes


def test_segments_need_first_shown_on(tmp_path, monkeypatch):
    # Without first_shown_on a channel isn't Classic-style, so segments stay out even with the flag on.
    ch = read_channel({"number": 1, "segments": True, "hours": [0, 24]}, "test")
    seg = segment("Block")
    titles = [show("Alpha", 6), seg]
    copies = {"Alpha": show_copies("Alpha", 6), "Block": film_copy("Block")}
    items = [ep_item("Alpha", 1, n) for n in range(1, 7)] + [film_item("Block")]
    p = plan.build_plan({"items": items}, ch, 1997, titles=titles, copies=copies)
    assert p["segments"] == []


# ---------- a copy-confidence floor (title-matching R6.7) ----------


def scored(copies, episode, **score):
    """Put a score on the copy of one episode."""
    copies[(1, episode)][0]["score"] = {"agrees": 0, "disagrees": 0, "basis": 0, "total": 0, **score}


def queue_files(ch, copies, n=3):
    cat = {"items": [ep_item("Alpha", 1, i) for i in range(1, n + 1)]}
    built = plan.build_plan(cat, ch, 1997, titles=[show("Alpha", n)], copies={"Alpha": copies})
    return [m["file"] for m in built["queues"].get("Alpha", [])]


def test_a_channel_with_a_floor_skips_an_episode_whose_only_copy_is_weak():
    copies = show_copies("Alpha", 3)
    scored(copies, 1, agrees=4, basis=4, total=9)           # strong (settled is (4, 4))
    scored(copies, 2, agrees=1, basis=1, total=9)           # weak
    scored(copies, 3, agrees=4, disagrees=1, basis=5, total=9)   # disagreeing
    assert queue_files(channel(genres=["Drama"], min_copy_confidence="settled"), copies) == ["Alpha-1-1.mp4"]
    assert queue_files(channel(genres=["Drama"]), copies) == [f"Alpha-1-{n}.mp4" for n in (1, 2, 3)]   # no floor
    assert queue_files(channel(genres=["Drama"], min_copy_confidence="1/1"), copies) == ["Alpha-1-1.mp4", "Alpha-1-2.mp4"]


def test_a_copy_with_no_checks_passes_the_floor_and_a_second_copy_can_carry_the_episode():
    copies = show_copies("Alpha", 2)                        # unscored, as the import's are
    weak = {**copies[(1, 2)][0], "score": {"agrees": 1, "disagrees": 0, "basis": 1, "total": 9}}
    strong = {**copies[(1, 2)][0], "score": {"agrees": 4, "disagrees": 0, "basis": 4, "total": 4}}
    copies[(1, 2)] = [weak, strong]
    assert queue_files(channel(genres=["Drama"], min_copy_confidence="settled"), copies, 2) == [
        "Alpha-1-1.mp4", "Alpha-1-2.mp4"]


# ---------- the PanelInfo the schedule writes (scheduler-rebuild R1) ----------

def info_of(media):
    """The PanelInfo the plan put on a resolved media item."""
    return media.get("info")


def test_a_show_episode_carries_a_full_panelinfo():
    ch = channel(genres=["Comedy"], films="no")
    show_t = show("Red Dwarf", 2, genres=["Comedy", "Sci-Fi"], summary="<p>Mining ship in deep space.</p>",
                  wikipedia_link="https://en.wikipedia.org/wiki/Red_Dwarf", rating="12", year=1988)
    # The chosen episodes carry their own title/aired/summary (now surfaced through the widened bridge).
    show_t["episodes"][0].update(title="The End", aired="1988-02-15", summary="Lister wakes three million years on.")
    show_t["episodes"][1].update(title="Future Echoes", aired="1988-02-22")   # no episode summary
    copies = {"Red Dwarf": show_copies("Red Dwarf", 2)}
    items = [ep_item("Red Dwarf", 1, n) for n in (1, 2)]
    p = plan.build_plan({"items": items}, ch, 1997, titles=[show_t], copies=copies)
    first = info_of(p["queues"]["Red Dwarf"][0])
    assert first == {
        "show": "Red Dwarf", "kind": "show", "season": 1, "episode": 1, "episodeTitle": "The End",
        "episodeSummary": "Lister wakes three million years on.", "aired": "1988-02-15",
        "showSummary": "Mining ship in deep space.",   # HTML stripped, stored value untouched
        "year": 1988, "rating": "12", "tags": ["Comedy", "Sci-Fi"],
        "wikipediaLink": "https://en.wikipedia.org/wiki/Red_Dwarf",
        "archive": {"id": "Red Dwarf-s1e1"},
    }
    # An episode with no summary of its own leaves the key off, so the panel falls back to the show's.
    second = info_of(p["queues"]["Red Dwarf"][1])
    assert "episodeSummary" not in second
    assert (second["season"], second["episode"], second["episodeTitle"], second["aired"]) == (1, 2, "Future Echoes", "1988-02-22")
    assert "ratingEstimated" not in first   # a confirmed rating carries no estimated flag


def test_a_guessed_show_rating_carries_the_estimated_flag():
    # The panel shows a "*" beside a guessed rating; the signal is the show's rating_source, as site_catalogue uses.
    ch = channel(genres=["Comedy"], films="no")
    guessed = show("Alpha", 1, genres=["Comedy"], rating="PG", rating_source="guess")
    confirmed = show("Beta", 1, genres=["Comedy"], rating="PG", rating_source="tvmaze")
    copies = {"Alpha": show_copies("Alpha", 1), "Beta": show_copies("Beta", 1)}
    items = [ep_item("Alpha", 1, 1), ep_item("Beta", 1, 1)]
    p = plan.build_plan({"items": items}, ch, 1997, titles=[guessed, confirmed], copies=copies)
    assert info_of(p["queues"]["Alpha"][0])["ratingEstimated"] is True
    assert "ratingEstimated" not in info_of(p["queues"]["Beta"][0])


def test_a_film_has_no_episode_fields():
    ch = channel(genres=["War"])
    zulu = film("Zulu", genres=["War", "Drama"], summary="A 1964 war film.", year=1964, rating="PG",
                wikipedia_link="https://en.wikipedia.org/wiki/Zulu_(film)")
    p = plan.build_plan({"items": [film_item("Zulu")]}, ch, 1997, titles=[zulu], copies={"Zulu": film_copy("Zulu")})
    info = info_of(p["films"][0])
    assert info == {
        "show": "Zulu", "kind": "film", "showSummary": "A 1964 war film.", "year": 1964, "rating": "PG",
        "tags": ["War", "Drama"], "wikipediaLink": "https://en.wikipedia.org/wiki/Zulu_(film)",
        "archive": {"id": "Zulu"},
    }
    assert not {"season", "episode", "episodeTitle", "aired", "episodeSummary"} & set(info)


def test_a_field_sparse_tape_keeps_only_what_it_has():
    # A segment (shown whole like a tape) with almost nothing tagged: just a show name and the archive id, so the
    # panel's fallbacks apply (R1.3).
    ch = channel(genres=["Drama"], segments=True, films="no")
    seg = segment("Saturday Continuity", genres=["Drama"])
    seg["year"] = None   # not even a year, no summary, no rating, no wikipedia link
    p = plan.build_plan({"items": [film_item("Saturday Continuity")]}, ch, 1997, titles=[show("Alpha", 1), seg],
                        copies={"Alpha": show_copies("Alpha", 1), "Saturday Continuity": film_copy("Saturday Continuity")})
    info = info_of(p["segments"][0])
    assert info == {"show": "Saturday Continuity", "kind": "segment", "tags": ["Drama"],
                    "archive": {"id": "Saturday Continuity"}}
    assert not {"year", "rating", "showSummary", "wikipediaLink", "season", "episode"} & set(info)


def test_slot_stamps_the_panelinfo_onto_each_chapter():
    # The plan's media carries `info`; schedule.slot() writes it onto the programme's chapters, where the web panel
    # reads it. The shared crawl item's chapters are left untouched.
    media = {"id": "rd1", "file": "rd1.mp4", "title": "Red Dwarf", "duration": 1500,
             "chapters": [{"at": 0, "title": "Red Dwarf"}], "info": {"show": "Red Dwarf", "archive": {"id": "rd1"}}}
    it = schedule.slot(media, length=1500)
    assert it["chapters"] == [{"at": 0, "title": "Red Dwarf", "info": {"show": "Red Dwarf", "archive": {"id": "rd1"}}}]
    assert media["chapters"] == [{"at": 0, "title": "Red Dwarf"}]   # the source chapters untouched
    assert "info" not in it   # info lives on the chapters, not as a top-level media key


def test_slot_without_chapters_still_carries_its_panelinfo():
    # A film with no chapter listing: the info goes on one whole-file chapter, so the panel shows it (and its
    # archive.org link) rather than treating it as a break. Every part of a film in parts gets it.
    info = {"show": "The Indian in the Cupboard", "kind": "film", "archive": {"id": "indian"}}
    media = {"id": "indian", "file": "indian.mp4", "title": "The Indian in the Cupboard", "duration": 5760,
             "chapters": [], "info": info}
    parts = schedule.film_slots(media, commercial=True)
    assert len(parts) > 1
    for p in parts:
        assert p["chapters"] == [{"at": 0, "title": "Film: The Indian in the Cupboard", "info": info}]
    assert media["chapters"] == []


def test_a_channel_of_every_network_still_has_its_adverts():
    # first_shown_on unset (a channel taking every network) once lost its breaks: adverts aren't a channel's own
    ch = read_channel({"number": 2, "first_shown_on": None, "hours": [0, 24], "genres": ["Drama"], "breaks": True,
                       "films": "no"}, "test")
    p = plan.build_plan({"items": [ep_item("Alpha", 1, n) for n in range(1, 4)]}, ch, 1997,
                        titles=[show("Alpha", 3)], copies={"Alpha": show_copies("Alpha", 3)})
    assert p["commercial"] is True


def test_films_shuffle_on_their_own_seed_and_shows_keep_theirs():
    ch = channel(genres=["War"], films="yes")
    names = [f"F{i}" for i in range(12)]
    titles = [show("Alpha", 4, genres=["War"])] + [film(n) for n in names]
    copies = {"Alpha": show_copies("Alpha", 4), **{n: film_copy(n) for n in names}}
    items = [ep_item("Alpha", 1, n) for n in range(1, 5)] + [film_item(n) for n in names]

    def built(film_seed):
        return plan.build_plan({"items": items}, ch, 1997, titles=titles, copies=copies, film_seed=film_seed)

    def order(p):
        return [f["id"] for f in p["films"]]

    assert order(built(5)) == order(built(5))                    # a film seed repeats its order
    assert len({tuple(order(built(s))) for s in range(6)}) > 1   # and other seeds shuffle them differently
    assert order(built(None)) == order(built(1997))              # no film seed: the layout's seed, as before
    assert [e["id"] for e in built(5)["queues"]["Alpha"]] == [e["id"] for e in built(99)["queues"]["Alpha"]]
