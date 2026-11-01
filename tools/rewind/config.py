"""Where things live, and how we introduce ourselves to the services we use."""
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
OVERRIDES = ROOT / "catalogue" / "overrides.json"     # hand corrections: in git
PROGRAMMES = ROOT / "catalogue" / "programmes.json"   # the popular-programme list: in git
SCHEDULES = ROOT / "web" / "public"   # the web player's static files: schedule-1.json to schedule-5.json and stats.json
UA = {"User-Agent": "rewind-tv-pilot/0.1 (personal project)"}

# Before the database, the catalogue and caches were JSON files here; `migrate` imports them.
LEGACY_CATALOGUE = ROOT / "catalogue" / "catalogue.json"
LEGACY_CACHE = ROOT / "tools" / ".cache"


def _default_database():
    """Outside the project (which may be in a synced folder like OneDrive): the data changes constantly and can be
    rebuilt, so it doesn't belong in git or cloud sync."""
    if os.name == "nt" and os.environ.get("LOCALAPPDATA"):
        base = Path(os.environ["LOCALAPPDATA"])
    else:
        base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return base / "rewind-tv" / "rewind.db"


class _Database:
    """The SQLite file's location: REWIND_DATABASE if set, otherwise the user's local data folder."""
    path = Path(os.environ.get("REWIND_DATABASE") or _default_database())


DATABASE = _Database()


def load_json(path, default):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default
