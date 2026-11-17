"""UK time without `zoneinfo` (there's no `tzdata` on this machine): BST runs from 01:00 UTC on the last Sunday of March
to 01:00 UTC on the last Sunday of October. Used by the video shop's weeks and the quiz's days (teletext-games design 3).
"""
from datetime import date, datetime, timedelta, timezone


def last_sunday(year, month):
    d = date(year, month + 1, 1) - timedelta(days=1) if month < 12 else date(year, 12, 31)
    return d - timedelta(days=(d.weekday() - 6) % 7)


def bst(day):
    """Whether UK clocks are on summer time at midnight starting `day` (a changeover is at 01:00 UTC on a Sunday, so
    that Sunday's midnight is on the old time)."""
    return last_sunday(day.year, 3) < day <= last_sunday(day.year, 10)


def midnight(day):
    """The UTC instant of 00:00 UK time on `day` (a date)."""
    start = datetime(day.year, day.month, day.day, tzinfo=timezone.utc)
    return start - timedelta(hours=1) if bst(day) else start


def today(now):
    """The UK date at `now` (an aware datetime)."""
    tomorrow = now.astimezone(timezone.utc).date() + timedelta(days=1)
    return tomorrow if midnight(tomorrow) <= now else tomorrow - timedelta(days=1)


def iso(instant):
    return instant.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
