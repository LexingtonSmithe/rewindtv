"""Where things live, and how we introduce ourselves to the services we use."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
CATALOGUE = ROOT / "catalogue" / "catalogue.json"
OVERRIDES = ROOT / "catalogue" / "overrides.json"
PROGRAMMES = ROOT / "catalogue" / "programmes.json"
SCHEDULES = ROOT / "web" / "public"   # the web player's static files: schedule-1.json to schedule-5.json and stats.json
CACHE = ROOT / "tools" / ".cache"
UA = {"User-Agent": "rewind-tv-pilot/0.1 (personal project)"}


def load_json(path, default):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default
