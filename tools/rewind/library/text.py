"""Small text helpers used across the crawl and the schedule."""
import html
import re
import unicodedata
from datetime import datetime


def norm(s):
    return re.sub(r"[^a-z0-9]+", " ", s.lower().replace("&", "and")).strip()


def fold(s):
    """'Pokémon' -> 'Pokemon': uploaders mostly leave the accents off."""
    return unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()


def name_key(name):
    """How names are compared: case, accents and punctuation folded ("Pokémon" = "pokemon"), and apostrophes dropped
    rather than made a space, as uploaders often leave them out ("The Queens Nose" is The Queen's Nose)."""
    return norm(re.sub(r"['’‘`]", "", fold(name or "")))


def strip_html(s):
    return html.unescape(re.sub(r"<[^>]+>", "", s or "")).strip()


def plain_text(s):
    """A summary as plain text: tags gone (a paragraph or line break becomes a space), entities decoded, spaces
    collapsed. None when nothing is left."""
    s = re.sub(r"</p>|<br\s*/?>", " ", s or "", flags=re.I)
    return re.sub(r"\s+", " ", strip_html(s)).strip() or None


def short(s, limit=360):
    s = re.sub(r"\s+", " ", s).strip()
    if len(s) <= limit:
        return s
    cut = s[:limit].rsplit(". ", 1)[0]
    return (cut if len(cut) > 80 else s[:limit].rsplit(" ", 1)[0]) + "…"


def clean_description(desc):
    if isinstance(desc, list):
        desc = "\n".join(desc)
    desc = re.sub(r"<br\s*/?>|</p>|</div>|</li>", "\n", desc or "", flags=re.I)
    desc = html.unescape(re.sub(r"<[^>]+>", "", desc))
    return re.sub(r"\n{3,}", "\n\n", desc).strip()


def seconds(v):
    try:
        s = 0.0
        for p in str(v).split(":"):
            s = s * 60 + float(p)
        return s
    except ValueError:
        return 0.0


def years_in(text):
    return [int(y) for y in re.findall(r"\b(19\d\d|20[0-2]\d)\b", text or "")]


DATE_RE = re.compile(r"(?:(\d{1,2})(?:st|nd|rd|th)?\s+)?(January|February|March|April|May|June|July|August|September|October|November|December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)\.?\s+(?:(\d{1,2})(?:st|nd|rd|th)?,?\s+)?(19\d\d|20\d\d)", re.I)  # noqa: E501


def find_date(text):
    m = DATE_RE.search(text)
    if not m or not (m.group(1) or m.group(3)):
        return None
    day = int(m.group(1) or m.group(3))
    month = m.group(2)[:3].title()
    try:
        return datetime.strptime(f"{day} {month} {m.group(4)}", "%d %b %Y").date().isoformat()
    except ValueError:
        return None


def programme_name(title):
    """'Who Wants to Be a Millionaire? (ITV, October 26, 2002)' -> 'Who Wants to Be a Millionaire?'"""
    name = re.sub(r"\((?![12]\d{3}\))[^)]*\)", "", title)          # drop (ITV, date) but keep (1971)
    name = re.sub(r"\b(pt\.?|part)\s*\d+\b|\bx\s*\d+\b|\bP\d\b|\(partial\)|\bpartial\b", "", name, flags=re.I)
    return re.sub(r"\s+", " ", name).strip(" -–:,;")


def file_label(name):
    stem = re.sub(r"\.(mp4|m4v|mkv|avi|mpe?g|mov|wmv|webm|ts|flv|vob)$", "", name.split("/")[-1], flags=re.I)
    stem = re.sub(r"\.ia$|_?512kb$", "", stem, flags=re.I)
    return re.sub(r"[_.]+", " ", stem).strip()


# Series and episode numbers: "S02E05", "2x05", "Series 2, Episode 5"
# ...and "S1 EP03", "02X05", "Season 3 - Episode 4"
EP_NUMBER = [re.compile(r"\bS(\d+)\s?EP?\.?\s?(\d+)", re.I), re.compile(r"\b(\d{1,2})x(\d{1,3})\b", re.I),
             re.compile(r"(?:series|season) (\d+)\D{0,20}?episode (\d+)", re.I)]


def as_list(v):
    return [] if v is None else [v] if isinstance(v, str) else list(v)


def batches(items, n):
    items = list(items)
    return [items[i:i + n] for i in range(0, len(items), n)]
