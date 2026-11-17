"""The `site` command: write the catalogue page's data (web/public/catalogue.json and each title's own page,
web/public/titles/<slug>.json) from the database, and nothing else. It is the one rebuild: run it once the catalogue
has changed. It only reads the database, so it takes no write lock and changes nothing in it."""
import sys

from ..library import catalogue, site_catalogue
from ..library.copies import copies
from ..library.steps.tag import completeness
from ..store import copies as copy_store


def run(out=None):
    """Write every title's page and the index, to `out` (web/public by default). Returns how many titles."""
    items = catalogue.files_by_key()
    found = copies(copy_store.placements(), items)
    titles = catalogue.titles(completeness=completeness)
    durations = {k: t.get("duration") for k, t in items.items()}
    n = site_catalogue.write(titles, found, out, durations=durations)
    print(f"Catalogue page: {n} titles -> {out or site_catalogue.OUT}", file=sys.stderr)
    return n
