from rewind.library.channels import tape_channel
from rewind.library.listings import estimate_chapters, parse_chapters, parse_run_order

DESC = ("0:00:00 - Popstars (ITV, Oct 26, 2002)\n"
        "1:04:08 - Who Wants to Be a Millionaire?\n"
        "1:30:00 - Adverts\n"
        "2:00:00 - Late film")


def test_parse_chapters():
    assert parse_chapters(DESC, 3 * 3600) == [
        {"at": 0, "title": "Popstars (ITV, Oct 26, 2002)"},
        {"at": 3848.0, "title": "Who Wants to Be a Millionaire?"},
        {"at": 5400.0, "title": "Adverts"},
        {"at": 7200.0, "title": "Late film"},
    ]


def test_parse_chapters_stops_at_the_end_of_the_video():
    assert [c["at"] for c in parse_chapters(DESC, 6000)] == [0, 3848.0, 5400.0]


def test_parse_chapters_needs_three():
    assert parse_chapters("0:00 Intro\n5:00 News", 3600) == []


def test_parse_chapters_skips_end_times_and_typos():
    desc = "0:00 Opening\n12:00 Middle\n11:00 Typo\n20:00 End\n25:00 until"
    # an out-of-order stamp is a typo, and a stamp followed by "until" is the end of a range
    assert parse_chapters(desc, 3600) == [{"at": 0, "title": "Opening"}, {"at": 720.0, "title": "Middle"},
                                          {"at": 1200.0, "title": "End"}]


def test_parse_chapters_late_start():
    chapters = parse_chapters("5:00 One\n10:00 Two\n20:00 Three", 3600)
    assert chapters[0] == {"at": 0, "title": "Start of tape"}
    assert [c["at"] for c in chapters] == [0, 300.0, 600.0, 1200.0]


def test_parse_run_order_with_channel_headers():
    desc = "BBC One 20/11/2004\n\n1. Ident\n2. Bedknobs and Broomsticks (1971) P1\n3. Trailer"
    assert parse_run_order(desc) == [
        {"title": "Ident", "channel": "BBC One 20/11/2004"},
        {"title": "Bedknobs and Broomsticks (1971) P1", "channel": "BBC One 20/11/2004"},
        {"title": "Trailer", "channel": "BBC One 20/11/2004"},
    ]
    assert parse_run_order("1. One\n2. Two") == []


def test_estimate_chapters_snaps_programmes_to_quarter_hours():
    items = [{"title": t, "channel": None} for t in ("Ident", "This Morning", "Adverts", "Supermarket Sweep")]
    chapters = estimate_chapters(items, 3600, "ITV")
    assert [c["at"] for c in chapters] == [0.0, 10.0, 1810.0, 1990.0]
    assert all(c["approx"] for c in chapters)


def test_estimate_chapters_names_other_channels():
    items = [{"title": t, "channel": ch} for t, ch in (("A", None), ("B", "BBC Two"), ("C", "ITV1"))]
    titles = [c["title"] for c in estimate_chapters(items, 3600, "ITV")]
    assert titles == ["A", "B (BBC Two)", "C"]


def test_tape_channel():
    assert tape_channel("ITV Granada 1994 adverts") == "ITV"
    assert tape_channel("BBC1 then ITV 1995") == "BBC One"            # the first one named
    assert tape_channel("Channel 4 and BBC Two 1998") == "Channel 4"
    assert tape_channel("CBBC on BBC1 1992") == "CBBC"                 # children's programmes, whichever channel
    assert tape_channel("Overnight tape 1996", "Recorded off BBC 2 in London") == "BBC Two"   # failing that, the description
    assert tape_channel("Overnight tape 1996", "nothing here") is None
