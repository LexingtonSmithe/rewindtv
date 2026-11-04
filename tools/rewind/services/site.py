"""The `site` command: write the catalogue page's data (web/public/catalogue.json and each title's own page,
web/public/titles/<slug>.json) from the database, and nothing else. It is the one rebuild: run it once the catalogue
has changed. It only reads the database, so it takes no write lock and changes nothing in it."""
import sys

from ..library import site_catalogue
from ..library.copies import copies
from ..library.programme_match import load_programmes
from ..library.steps.tag import completeness
from ..library.text import name_key
from ..store.f2 import bridge


def run(out=None):
    """Write every title's page and the index, to `out` (web/public by default). Returns how many titles."""
    items = {t.get("key", t["id"]): t for t in bridge.legacy_items()}
    found = copies(bridge.legacy_matches(), items)
    titles = bridge.legacy_titles(completeness=completeness)
    programmes = {name_key(p["name"]): p for p in load_programmes()}
    n = site_catalogue.write(titles, found, programmes, out)
    print(f"Catalogue page: {n} titles -> {out or site_catalogue.OUT}", file=sys.stderr)
    return n
