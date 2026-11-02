from rewind.programmes import long_running, match_programme, one_word, strict, title_problem, window


def test_window(prog):
    # Began in the era: the whole run, later series too
    assert window(prog("Bargain Hunt", 2000, 9999)) == (2000, 9999)
    # Began earlier: from its first series, to its end if it finished soon after 2005
    assert window(prog("Only Fools and Horses", 1981, 2003)) == (1981, 2005)
    assert window(prog("The Royle Family", 1980, 2008)) == (1980, 2008)
    # ...but a long runner's modern episodes stay out
    assert window(prog("Antiques Roadshow", 1979, 9999)) == (1979, 2005)
    # News isn't watched as a run
    # News bulletins are a look back at the era, not a run; a panel show with "News" in its name is just a show
    assert window({**prog("Six O'Clock News", 1960, 9999), "news": True}) == (1990, 2005)
    assert window({**prog("Newsround", 1960, 9999, kids=True), "news": True}) == (1984, 2005)
    assert window(prog("Have I Got News for You", 1990, 9999)) == (1990, 9999)
    # Children's programmes count from 1984
    assert window(prog("Byker Grove", 1989, 2006, kids=True)) == (1989, 2006)
    assert window(prog("Grange Hill", 1978, 2008, kids=True)) == (1978, 2008)


def test_long_running_and_strictness(prog):
    this_morning = prog("This Morning", 1988, 9999)
    assert long_running(this_morning)
    assert strict(this_morning) == "year"
    only_fools = prog("Only Fools and Horses", 1981, 2003)
    assert not long_running(only_fools)
    assert strict(only_fools) is None
    assert one_word(prog("The Bill", 1984, 2010)) and one_word(prog("Coast", 2005, 9999))
    assert strict(prog("Coast", 2005, 9999)) == "hint"
    assert not one_word(prog("Bad Girls", 1999, 2006))


def test_match_programme_prefers_the_longest_name(prog):
    progs = sorted([prog("Girls", 1990, 1995), prog("Bad Girls", 1999, 2006)], key=lambda p: -len(p["norm"]))
    assert match_programme("Bad Girls S01E01", progs)["name"] == "Bad Girls"
    assert match_programme("Girls Aloud", progs)["name"] == "Girls"
    assert match_programme("Supergirls 1994", progs) is None   # whole words only


def test_title_problem_accepts_episodes(prog):
    only_fools = prog("Only Fools and Horses", 1981, 2003, channel="BBC One")
    assert title_problem("Only Fools and Horses - Christmas Special 1996", only_fools) is None
    assert title_problem("BBC1 - Only Fools and Horses 1981", only_fools) is None
    coach_trip = prog("Coach Trip", 2005, 9999, channel="Channel 4")
    assert title_problem("Coach Trip - S01E18", coach_trip) is None
    this_life = prog("This Life", 1996, 1997, channel="BBC Two")
    assert title_problem("BBC2 - This Life 1996", this_life) is None


def test_title_problem_reasons(prog):
    only_fools = prog("Only Fools and Horses", 1981, 2003)
    assert title_problem("Only Fools and Horses trailer 1990", only_fools) == "clip or extra, not an episode"
    assert title_problem("Only Fools and Horses dubbed", only_fools) == "dubbed or not in English"
    assert title_problem("Only Fools and Horses 1979", only_fools) == "outside the programme's run up to 2005"
    assert title_problem("Only Fools and Horses 2014 sketch", only_fools) == "outside the programme's run up to 2005"
    assert title_problem("Only Fools and Horses 1080p", only_fools) == "modern streaming or HD rip with no year"
    masterchef = prog("MasterChef", 1990, 9999)
    assert title_problem("MasterChef Au 2003", masterchef) == "another country's version"
    sweep = prog("Supermarket Sweep", 1993, 2007)
    assert title_problem("Supermarket Sweep USA 1995", sweep) == "another country's version"
    assert title_problem("Supermarket Sweep (April 18, 1990 | #1_1055)", prog("Supermarket Sweep", 1990, 2007)) \
        == "American game show recording"
    soul_music = prog("Soul Music", 1997, 1997)
    assert title_problem("Mark Reads 'Soul Music'", soul_music) == "programme name not at the start of the title"


def test_title_problem_long_runners_need_a_year(prog):
    this_morning = prog("This Morning", 1988, 9999)
    reason = "long-running programme: no year up to 2005 in the title or description"
    assert title_problem("This Morning with Richard and Judy", this_morning) == reason
    assert title_problem("This Morning with Richard and Judy", this_morning, "Broadcast 12 May 1995") is None
    assert title_problem("This Morning 2019", this_morning) == "outside the programme's run up to 2005"


def test_title_problem_common_names_need_a_channel_or_episode(prog):
    the_bill = prog("The Bill", 1984, 2010)
    reason = "common programme name: no channel or episode number in the title"
    assert title_problem("The Bill 1995", the_bill) == reason
    assert title_problem("The Bill ITV 1995", the_bill) is None
    assert title_problem("The Bill series 3 1987", the_bill) is None


def test_american_game_show_uploads(prog):
    from rewind.programmes import title_problem
    sweep = prog("Supermarket Sweep", 1993, 2007)
    pairs = "Supermarket Sweep - Danny & Candace/Lisa & Shaneen/Evangeline & Sandra"
    assert title_problem(pairs, sweep) == "American game show recording"
    assert title_problem("Supermarket Sweep Episode #0766 (Nov 13, 2000)", sweep) == "American game show recording"
    assert title_problem("Supermarket Sweep UK (S1,Ep 01 - Sept 6th 1993)", sweep) is None


def test_public_access_uploads():
    from rewind.classify import PUBLIC_ACCESS
    assert PUBLIC_ACCESS.match("cctv17vt-On_The_Waterfront_-_Christine_Lloyd-Newberry")
    assert PUBLIC_ACCESS.match("datv-Real_Men_Real_Stories_Real_Truth")
    assert PUBLIC_ACCESS.match("PCTV214714562-RealMenRealTalk")
    assert PUBLIC_ACCESS.match("openmind_ep778")
    assert not PUBLIC_ACCESS.match("the-animal-shelf-citv-series")


def test_news_bulletins_are_listed_by_hand():
    from rewind.programmes import load_programmes
    news = {p["name"]: p for p in load_programmes() if p.get("news")}
    assert news["Newsround"]["channel"] == "CBBC" and news["Newsround"]["kids"]
    assert news["News at Ten"]["channel"] == "ITV"
    assert "Have I Got News for You" not in news


def test_extras_kept_as_specials(prog):
    from rewind.programmes import is_special
    red_dwarf = prog("Red Dwarf", 1988, 2020, channel="BBC Two")
    only_fools = prog("Only Fools and Horses", 1981, 2003, channel="BBC One")
    # A favourite: everything about it, as a special
    assert title_problem("Red Dwarf Smeg Ups 1994", red_dwarf) is None
    assert is_special("Red Dwarf Smeg Ups bloopers 1994", red_dwarf)
    assert is_special("Red Dwarf Smeg Outs (1995 UK VHS)", red_dwarf)
    assert not is_special("Red Dwarf II: Byte One - Kryten (1992 UK VHS)", red_dwarf)
    assert title_problem("Red Dwarf X episode 1 2012", red_dwarf) is None   # its whole run, Dave's series too
    assert title_problem("Red Dwarf - Behind the Scenes 1993", red_dwarf) is None
    assert title_problem("Red Dwarf outtakes", red_dwarf) is None
    # ...but not someone else's reaction or review
    assert title_problem("Red Dwarf reaction video", red_dwarf) == "clip or extra, not an episode"
    assert title_problem("Red Dwarf review 1993", red_dwarf) == "clip or extra, not an episode"
    # Any programme: a making-of is a special, bloopers and behind the scenes are still extras
    assert title_problem("Only Fools and Horses - The Making of 1989", only_fools) is None
    assert is_special("Only Fools and Horses - The Making of 1989", only_fools)
    assert title_problem("Only Fools and Horses bloopers 1987", only_fools) == "clip or extra, not an episode"
    assert title_problem("Only Fools and Horses behind the scenes 1987", only_fools) == "clip or extra, not an episode"
    assert not is_special("Only Fools and Horses episode 1 1986", only_fools)


def test_red_dwarf_is_on_the_list():
    from rewind.programmes import load_programmes
    rd = next(p for p in load_programmes() if p["name"] == "Red Dwarf")
    assert rd["channel"] == "BBC Two" and rd["distinct"]
