"""One-off import of the JSON files the tools used before the database: catalogue/catalogue.json, and in
tools/.cache/ the archive.org metadata (meta/*.json), the Wikipedia and TVmaze answers (*.json) and loudness.json.
Safe to run again: it replaces what it imports. It doesn't delete the old files; check the counts, then remove them."""
import json
import sys

from . import db
from .config import DATABASE, LEGACY_CACHE, LEGACY_CATALOGUE, load_json


def migrate():
    print(f"Importing into {DATABASE.path}", file=sys.stderr)

    cat = load_json(LEGACY_CATALOGUE, None)
    if cat:
        db.save_items(cat.get("items", []))
        for key in ("updated", "searched", "programmes_searched", "queries_searched"):
            if key in cat:
                db.set_state(key, cat[key])
        print(f"  catalogue: {len(cat.get('items', []))} entries", file=sys.stderr)

    meta_files = sorted((LEGACY_CACHE / "meta").glob("*.json"))
    with db.transaction():
        for path in meta_files:
            meta = json.loads(path.read_text(encoding="utf-8"))
            identifier = meta.get("metadata", {}).get("identifier") or path.stem
            if isinstance(identifier, list):
                identifier = identifier[0]
            db.save_archive_meta(identifier, meta)
    print(f"  archive.org metadata: {len(meta_files)} items", file=sys.stderr)

    answers = [p for p in LEGACY_CACHE.glob("*.json") if p.name != "loudness.json"]
    with db.transaction():
        for path in answers:
            db.web_cache_put(path.stem, json.loads(path.read_text(encoding="utf-8")))
    print(f"  Wikipedia and TVmaze answers: {len(answers)}", file=sys.stderr)

    levels = load_json(LEGACY_CACHE / "loudness.json", {})
    with db.transaction():
        for key, lufs in levels.items():
            db.save_loudness(key, lufs)
    print(f"  loudness: {len(levels)} videos", file=sys.stderr)
