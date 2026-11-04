"""The language of an upload (title-matching R4.4): archive.org's `language` field, and what the title and description
say. The field wins; a text cue that points elsewhere is kept as a mismatch note, not acted on. Feeds the `language`
check, which agrees only for English. No network."""
import re

from .text import as_list

FIELD = {"eng": "English", "en": "English", "english": "English", "ger": "German", "deu": "German", "de": "German",
         "german": "German", "fre": "French", "fra": "French", "fr": "French", "french": "French"}
CUES = (("German", re.compile(r"\bauf deutsch\b|\bgerman (?:dub|dubbed|audio)\b|\bdeutsche? (?:fassung|synchron)", re.I)),
        ("French", re.compile(r"\bvostfr\b|\bfrench (?:dub|dubbed|audio)\b|\ben fran[cç]ais\b", re.I)),
        # Foreign audio with English subtitles: the audio's language isn't said.
        ("Other", re.compile(r"\benglish[ -]subs\b|\benglish subtitles\b|\beng subs\b", re.I)))
def from_field(value):
    """The language the field names (the first, if several), or None. An unfamiliar code is kept as it was written."""
    for v in as_list(value):
        v = str(v).strip()
        if v:
            return FIELD.get(v.lower(), v.capitalize())
    return None
def from_text(title, description):
    """The language a text cue points to, or None."""
    text = f"{title or ''} {description or ''}"
    return next((name for name, cue in CUES if cue.search(text)), None)
def detect(field, title, description):
    """(language, mismatch) for an upload: the field's language when it gives one (else the cue's), and a note
    like "field=English; text=German" when the two differ. (None, None) when nothing says."""
    said, cue = from_field(field), from_text(title, description)
    if said is None:
        return cue, None
    return said, (f"field={said}; text={cue}" if cue and cue != said else None)
