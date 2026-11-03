"""`schedule --compare` (task 33, design 5.2): the per-channel diff between today's legacy route (which groups a
channel's uploads by the channel they were recorded off) and the version 2 preset's select route (which takes a
title by its tagged network and inclusive-pre years). Built from a tiny fixture catalogue — no database, no network.
The compare prints to stdout, so the test reads it back with capsys."""
from rewind import schedule


def ep_item(programme, season, number, channel="BBC One", **extra):
    """A flat crawl item for one episode copy of a programme, as the legacy route reads them."""
    key = f"{programme}-s{season}e{number}"
    return {"id": key, "key": key, "file": f"{key}.mp4", "kind": "episode", "status": "ok", "playable": True,
            "title": f"{programme} {season}x{number}", "channel": channel, "duration": 1800,
            "chapters": [{"at": 0, "title": programme}], "programme": programme, **extra}


def show(name, seasons, episodes_per=2, first_shown_on="BBC One", **extra):
    """A tagged show title with a season each of `seasons` (a list of years), every episode available."""
    season_rows = [{"number": n, "year": year} for n, year in enumerate(seasons, start=1)]
    eps = [{"season": n, "number": e, "available": True, "special": False}
           for n in range(1, len(seasons) + 1) for e in range(1, episodes_per + 1)]
    return {"key": name, "kind": "show", "name": name, "genres": ["Drama"], "subjects": [],
            "first_shown_on": first_shown_on, "seasons": season_rows, "episodes": eps,
            "episodes_available": len(eps), "renown": {"score": 50}, **extra}


def show_copies(name, item_programme, seasons, episodes_per=2):
    """The copies map for a show, each copy pointing at its crawl item (keyed by `item_programme`, which may be the
    channel the upload was recorded off rather than the title's own name)."""
    return {(n, e): [{"item": f"{item_programme}-s{n}e{e}", "source": "archive.org", "link": "", "file": "",
                      "playable": True, "checked": None, "fails": 0, "nsfw": False}]
            for n in range(1, len(seasons) + 1) for e in range(1, episodes_per + 1)}


def test_compare_reports_a_show_only_the_preset_puts_on_its_true_network(capsys):
    # Red Dwarf's uploads were recorded off BBC One (so today's legacy BBC One shows it), but its title is tagged
    # first shown on BBC Two. The preset takes a title by its tagged network, so Red Dwarf moves to BBC Two: a
    # name-level difference the compare reports, "only today" on BBC One and "only in the preset" on BBC Two.
    alpha = [ep_item("Alpha", 1, e) for e in range(1, 3)]
    dwarf = [ep_item("Red Dwarf", 1, e, channel="BBC One") for e in range(1, 3)]   # recorded off BBC One
    items = alpha + dwarf
    titles = [show("Alpha", [1995], first_shown_on="BBC One"),
              show("Red Dwarf", [1995], first_shown_on="BBC Two")]   # tagged as a BBC Two show
    copies = {"Alpha": show_copies("Alpha", "Alpha", [1995]),
              "Red Dwarf": show_copies("Red Dwarf", "Red Dwarf", [1995])}
    schedule.compare_classic({"items": items}, titles, copies, seed=1)
    out = capsys.readouterr().out
    bbc_one = out.split("Channel 2 (BBC Two)")[0]
    bbc_two = out.split("Channel 2 (BBC Two)")[1].split("Channel 3 (ITV)")[0]
    assert "Red Dwarf" in bbc_one and "Only today" in bbc_one      # today it's on BBC One (from the crawl channel)
    assert "Red Dwarf" in bbc_two and "Only in the preset" in bbc_two   # the preset puts it on its tagged network


def test_compare_reports_a_later_season_as_more_episodes_in_the_preset(capsys):
    # Doctors began in the era (2000) and ran on past 2005. Today's window() keeps the whole run of a show that
    # began in the era, later seasons too, so the crawl has all four episodes grouped under "Doctors". The preset's
    # years are inclusive-pre, which keeps the in-range and earlier seasons but drops the 2007 one — so the preset's
    # "Doctors" has only two episodes. That is exactly the difference design 5.2 expects (Bargain Hunt, Doctors):
    # later seasons today, dropped by the preset, shown here as fewer episodes in the preset.
    alpha = [ep_item("Alpha", 1, e) for e in range(1, 3)]
    doctors = [ep_item("Doctors", s, e) for s in (1, 2) for e in range(1, 3)]   # both seasons, one "Doctors" label
    items = alpha + doctors
    titles = [show("Alpha", [1995]), show("Doctors", [2000, 2007])]
    copies = {"Alpha": show_copies("Alpha", "Alpha", [1995]),
              "Doctors": show_copies("Doctors", "Doctors", [2000, 2007])}
    schedule.compare_classic({"items": items}, titles, copies, seed=1)
    out = capsys.readouterr().out
    bbc_one = out.split("Channel 2 (BBC Two)")[0]
    assert "Doctors (4 -> 2)" in bbc_one   # four episodes today, two in the preset (the 2007 season dropped)


def test_compare_reports_nothing_when_the_lists_match(capsys):
    items = [ep_item("Alpha", 1, e) for e in range(1, 3)]
    titles = [show("Alpha", [1995])]
    copies = {"Alpha": show_copies("Alpha", "Alpha", [1995])}
    schedule.compare_classic({"items": items}, titles, copies, seed=1)
    out = capsys.readouterr().out
    assert "Channel 1 (BBC One)" in out
    assert "The same programmes on both." in out
