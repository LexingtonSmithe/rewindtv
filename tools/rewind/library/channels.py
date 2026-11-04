"""The channels: which one a tape is from, and the numbers viewers see."""
import re

# What viewers see. The real names stay internal: they're only used to find and sort the recordings.
ON_AIR = {"BBC One": 1, "BBC Two": 2, "ITV": 3, "Channel 4": 4, "CBBC": 5}

ITV_RE = re.compile(r"\bITV|Granada|Carlton|Tyne Tees|Central (?:TV|Television|News)|\bLWT\b|Thames Television|Meridian|Anglia|\bHTV\b|Yorkshire Television|GMTV|CITV|Westcountry|Border Television|Scottish Television|Grampian|Ulster Television|\bTVS\b|\bTSW\b", re.I)  # noqa: E501
# Which channel a tape is from: the one named first in its title (or, failing that, its description).
TAPE_CHANNELS = [
    ("CBBC", re.compile(r"CBBC|Children's BBC|BBC Children", re.I)),
    ("BBC One", re.compile(r"\bBBC ?(One|1)\b", re.I)),
    ("BBC Two", re.compile(r"\bBBC ?(Two|2)\b", re.I)),
    ("Channel 4", re.compile(r"\bChannel (4|Four)\b|\bC4\b", re.I)),
    ("ITV", ITV_RE),
]


def tape_channel(title, desc=""):
    for text in (title, desc[:600]):
        if TAPE_CHANNELS[0][1].search(text):
            return "CBBC"   # "CBBC on BBC1" is children's programmes
        hits = [(m.start(), ch) for ch, pattern in TAPE_CHANNELS for m in [pattern.search(text)] if m]
        if hits:
            return min(hits)[1]
    return None
