"""A tape's programme listing: exact from the uploader's timestamps, or estimated from a numbered running order."""
import re

from .channels import tape_channel
from .text import seconds

STAMP = re.compile(r"(?<![\d:])(\d{1,2}:\d{2}(?::\d{2})?)(?![\d:])")
# Chapters that are breaks between programmes rather than programmes
FILLER = re.compile(r"^(adverts?|ad break|commercials?|continuity|ident|trailers?|promo|junction|closedown|break|sting|weather|.*\b(trailer|advert|promo|ident|sponsorship|sting|continuity)\b)", re.I)  # noqa: E501


def parse_chapters(desc, duration):
    """'0:00:00 - Popstars (ITV, Oct 26, 2002)1:04:08 - Millionaire…' -> [{at, title}]"""
    marks = list(STAMP.finditer(desc))
    chapters = []
    for i, m in enumerate(marks):
        end = marks[i + 1].start() if i + 1 < len(marks) else len(desc)
        text = desc[m.end():end]
        text = text.split("\n")[0].strip(" \t-–—:|•.")
        if not text or text.lower() in ("to", "until"):
            continue  # a range like "0:00 - 5:43 Title": the second stamp is an end time
        at = seconds(m.group(1))
        if chapters and at <= chapters[-1]["at"]:
            continue  # out-of-order typo
        if at >= duration:
            break
        chapters.append({"at": at, "title": text[:140]})
    if len(chapters) < 3:
        return []
    if chapters[0]["at"] > 90:
        chapters.insert(0, {"at": 0, "title": "Start of tape"})
    chapters[0]["at"] = 0
    return chapters


CHANNEL_HEADER = re.compile(r"^(ITV\d?|BBC|Channel 4|Channel 5|Five|Sky|Granada|Carlton|Tyne Tees|Central|LWT|Meridian|Anglia|HTV|Yorkshire|GMTV|CITV|Film ?4|E4|UK |Unknown Channel)", re.I)  # noqa: E501


def parse_run_order(desc):
    """Numbered lists ('1. Ident', '2. Bedknobs and Broomsticks (1971) P1', …) -> [title].
    Channel headers between items ('BBC One 20/11/2004') are attached to the items that follow."""
    text = desc.replace("\xa0", " ")
    items, channel = [], None
    for para in re.split(r"\n\s*\n", text):
        para = para.strip()
        if not para:
            continue
        parts = re.split(r"\n(?=\s*\d{1,3}[.)]\s)", para)
        numbered = [p for p in parts if re.match(r"\s*\d{1,3}[.)]\s*\S", p)]
        if not numbered:
            if len(para) <= 40 and CHANNEL_HEADER.match(para):
                channel = para
            continue
        for p in numbered:
            t = re.sub(r"^\s*\d{1,3}[.)]\s*", "", p)
            t = re.sub(r"\s*\n\s*", " ", t).strip(" ?-–")
            if t:
                items.append({"title": t[:140], "channel": channel})
    return items if len(items) >= 3 else []


# Rough lengths for the bits between programmes, in seconds
BREAK_LENGTHS = [
    (re.compile(r"sponsorship|\bsting\b|\bident\b|movie premieres|^(ITV|CITV) (presents|movie|film)\b", re.I), 10),
    (re.compile(r"trailer|promo", re.I), 40),
    (re.compile(r"^adverts?\b|advert break|ad break|commercials", re.I), 180),
    (re.compile(r"continuity|junction|closedown|announcement|start of tape", re.I), 60),
    (re.compile(r"weather", re.I), 120),
    (re.compile(r"news (summary|update|headlines)|headlines", re.I), 120),
    (re.compile(r"\bnews\b", re.I), 900),
]
SLOT = 15 * 60


def estimate_chapters(items, duration, channel="ITV"):
    """Give each run-order item a start time. Breaks get typical lengths; programmes share
    the rest of the tape in 15-minute steps, the last one absorbing whatever is left."""
    fixed = {}
    for i, it in enumerate(items):
        for pattern, secs in BREAK_LENGTHS:
            if pattern.search(it["title"]):
                fixed[i] = secs
                break
    progs = [i for i in range(len(items)) if i not in fixed]
    lengths = dict(fixed)
    fixed_total = sum(fixed.values())
    if not progs or fixed_total > duration * 0.6:
        scale = duration / max(fixed_total + 1800 * len(progs), 1)
        lengths = {i: fixed.get(i, 1800) * scale for i in range(len(items))}
    else:
        remaining = duration - fixed_total
        share = remaining / len(progs)
        snapped = [max(SLOT, round(share / SLOT) * SLOT) for _ in progs]
        if sum(snapped[:-1]) + 60 > remaining:
            snapped = [share] * len(progs)          # too tight for 15-minute steps
        snapped[-1] = remaining - sum(snapped[:-1])
        lengths.update(zip(progs, snapped))
    chapters, at = [], 0.0
    for i, it in enumerate(items):
        title = it["title"]
        if it["channel"] and tape_channel(it["channel"]) != channel:
            title += f" ({it['channel']})"
        chapters.append({"at": round(at, 1), "title": title, "approx": True})
        at += lengths[i]
    return chapters
