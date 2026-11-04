import pytest

from rewind.library.films import film_name
from rewind.library.steps.classify import in_period
from rewind.library.text import file_label, find_date, norm, programme_name, seconds, years_in


@pytest.mark.parametrize("title, expected", [
    ("MADAME AND HER NIECE(1969)", "Madame and Her Niece"),
    ("Rio Lobo (1970 John Wayne Western)", "Rio Lobo"),
    ("Night of the Living Dead [1968", "Night of the Living Dead"),          # unclosed bracket
    ("The Stranger 1946 HD", "The Stranger"),
    ("McLintock! - Full Movie", "McLintock!"),                                # " - " and what follows
    ("THE MAN WHO KNEW TOO MUCH", "The Man Who Knew Too Much"),             # all caps: title case, small words lower
])
def test_film_name(title, expected):
    assert film_name(title) == expected


@pytest.mark.parametrize("title, desc, earliest, expected", [
    ("ITV adverts 1995", "", 1990, True),
    ("ITV adverts 1988", "", 1990, False),                  # before 1990
    ("CITV 1986", "", 1984, True),                          # children's go back to 1984
    ("ITV 2006 night", "", 1990, False),                    # after 2005
    ("ITV 1989-1991", "", 1990, True),                      # a run that starts just before (from 1985) still counts
    ("ITV 1980-1991", "", 1990, False),                     # ...but not from long before
    ("ITV continuity", "Recorded in May 1997", 1990, True),  # no year in the title: the description's
    ("ITV 1975 tape", "Recorded in 1997", 1990, False),     # the title's years win over the description's
    ("ITV continuity", "", 1990, False),                    # no year anywhere
])
def test_in_period(title, desc, earliest, expected):
    assert in_period(title, desc, earliest) is expected


@pytest.mark.parametrize("text, expected", [
    ("Popstars (ITV, Oct 26, 2002)", "2002-10-26"),
    ("BBC1 - Continuity - 5th May 1997", "1997-05-05"),
    ("ITV 3 September 1994", "1994-09-03"),
    ("Sept 3rd 1994", "1994-09-03"),
    ("ITV May 1997", None),             # a month without a day isn't a date
    ("31 February 1997", None),         # nor is an impossible one
    ("no date here", None),
])
def test_find_date(text, expected):
    assert find_date(text) == expected


@pytest.mark.parametrize("title, expected", [
    ("Who Wants to Be a Millionaire? (ITV, October 26, 2002)", "Who Wants to Be a Millionaire?"),
    ("Bedknobs and Broomsticks (1971) P1", "Bedknobs and Broomsticks (1971)"),   # the film's year stays
    ("Coronation Street Part 2", "Coronation Street"),
    ("The Bill pt.3 (partial)", "The Bill"),
    ("Blind Date - ", "Blind Date"),
])
def test_programme_name(title, expected):
    assert programme_name(title) == expected


def test_small_helpers():
    assert norm("Mr. & Mrs.") == "mr and mrs"
    assert years_in("1950s 1989 2005 2031 12000") == [1989, 2005]
    assert seconds("1:04:08") == 3848
    assert seconds("bad") == 0.0
    assert file_label("dir/Only_Fools_and_Horses_S01E02_512kb.mp4") == "Only Fools and Horses S01E02"
