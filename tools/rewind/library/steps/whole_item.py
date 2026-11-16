"""Reading a whole archive.org item the owner pastes on the Titles page ("Add a whole item"; link-request stage 2).

The owner chose the item and the title it belongs to, so two things differ from how the copy search reads an upload:

- **Placing** (`for_placing`): an item's description is about the whole item, not one file, so neither it nor a date
  found in it goes to `place`. A bundle described "aired from 27 December 1988" would otherwise give every file that
  date, which both places them all by date and stops each file's own number ("E08") counting (link-request R2a.2,
  R2a.3). A date in the file's own name, or the entry's own title, still stands.
- **The vouched reading** (`vouched_entries`): used only when the copy search's classifier finds nothing in the item
  (owner, 16 Nov 2026), each video becomes an entry for the held title, without the name and collection checks the
  search needs (the owner has vouched for it: R2.4). A show takes every video, one entry each; a film takes each
  feature-length video. Whether a file plays and is in English is still checked when it's saved (`item_save`).

Formal archive.org collections aren't read here: dropped (owner, 16 Nov 2026); each member item is pasted on its own.
"""
from ..language import detect as detect_language
from ..text import as_list, clean_description, file_label, find_date, years_in
from .files import video_files

FILM_SHORTEST = 40 * 60   # a vouched film: one video at least this long (a fan edit may run short of an hour)


def own_date(entry):
    """A date the entry carries in its own title or file name, or None: never the item's description's."""
    return find_date(entry.get("title") or "") or find_date(file_label(entry.get("file") or ""))


def for_placing(entry):
    """The entry as a whole item is placed and checked: without the item's description, and with a date only if it's
    the file's own."""
    return {**entry, "description": "", "date": own_date(entry)}


def _first(value):
    values = [str(v) for v in as_list(value) if v not in (None, "")]
    return values[0] if values else None


def vouched_entries(identifier, meta, name, kind):
    """Entries for the item's videos as copies of the held title `name` (`kind` show or film), one per video: a show's
    every video, a film's each of FILM_SHORTEST or more. Each is named after the title and its file ("Barney: Barney
    (1989) E08 - Barney's TV Act"), so `place` reads the file's own number, title and date. [] if none fits."""
    md, files = meta.get("metadata", {}), meta.get("files", [])
    item_title = _first(md.get("title")) or identifier
    description = clean_description(_first(md.get("description")) or "")[:4000]
    videos = sorted(video_files(files), key=lambda v: v["file"]["name"])
    if kind == "film":
        videos = [v for v in videos if v["length"] >= FILM_SHORTEST]
    many = len(videos) > 1
    out = []
    for v in videos:
        file_name = v["file"]["name"]
        label = file_label(file_name) if many else item_title
        title = f"{name}: {label}"
        years = [y for y in years_in(label) if 1900 < y < 2100]
        language, mismatch = detect_language(md.get("language"), title, "")
        entry = {"id": identifier, "kind": "film" if kind == "film" else "episode", "status": "ok", "title": title,
                 "programme": name, "item_title": item_title, "channel": None, "region": None,
                 "date": find_date(label), "year": years[0] if years else None, "file": file_name,
                 "duration": round(v["length"], 2), "description": description, "timing": "none", "chapters": [],
                 "nudity": None, "language": language, "language_mismatch": mismatch, "vouched": True}
        if many:
            entry["key"] = f"{identifier}/{file_name}"
        out.append(entry)
    return out
