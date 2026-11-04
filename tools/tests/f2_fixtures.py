"""A small F2 catalogue for the store's tests, built only through the owners (so the tests also use them as services
will). Nothing here touches the network or any file outside the test's own folder."""
from rewind.store.f2 import archive, copies, titles

PLACE = {"place": "1", "confidence": None}


class Catalogue:
    """Helpers that put titles, files and copies into the temp F2 database the `f2` fixture made."""

    def __init__(self, path):
        self.path = path

    def show(self, key="tvmaze:1", name="Red Dwarf", episodes=((1, 1), (1, 2), (1, 3)), **fields):
        eps = [{"season_number": s, "episode_number": n, "title": f"Ep {s}x{n}", "aired": f"199{s}-01-0{n}",
                "tvmaze_id": None, "special": False, "special_listed": False} for s, n in episodes]
        title = {"key": key, "kind": "show", "name": name, "year": 1988, "summary": "Space", "language": "English",
                 "origin": "discovered", "tvmaze_id": int(key.split(":")[1]) if key.startswith("tvmaze:") else None,
                 "tmdb_id": None, "tvmaze_name": name, "tvmaze_type": "Scripted", "network": "BBC Two",
                 "runtime": 30, "link": None, "matched": "exact", "first_year": 1988, "last_year": 1999,
                 "episodes": eps, "labels": None, "renown": None, "stamps": {"resolve": "1", "tag": None, "renown": None}}
        title.update(fields)
        titles.save(title)
        return title

    def film(self, key="tmdb-film:1", name="Hook", **fields):
        title = {"key": key, "kind": "film", "name": name, "year": 1991, "summary": None, "language": "English",
                 "tmdb_id": int(key.split(":")[1]), "release_year": 1991, "runtime": 142, "matched": "exact",
                 "stamps": {"resolve": "1", "tag": None, "renown": None}}
        title.update(fields)
        titles.save(title)
        return title

    def segment(self, key="name:itv-night", name="ITV night", **fields):
        title = {"key": key, "kind": "segment", "name": name, "year": 1995, "role": "programme",
                 "recorded_on": "1995-01-01", "region": "London", "channel": "ITV",
                 "stamps": {"resolve": "1", "tag": None, "renown": None}}
        title.update(fields)
        titles.save(title)
        return title

    def file(self, identifier="up1", file_name="a.mp4", kind="episode", **fields):
        item = {"identifier": identifier, "title": identifier, "description": "d", "date": None, "year": 1995,
                "region": None, "added_at": "2020-01-01", "status": "ok", "reason": None, "recorded_from": None}
        item.update(fields.pop("item", {}))
        f = {"identifier": identifier, "file_name": file_name, "kind": kind, "title": None, "year": None,
             "duration": 1800.0, "chapters": [], "timing": None, "nudity": None}
        f.update(fields)
        archive.save_classified(item, [f])
        return (identifier, file_name)

    def copy(self, title_key, file_key, season=None, number=None, how="numbers", **fields):
        c = {"id": None, "title_key": title_key, "file_key": file_key, "season_number": season,
             "episode_number": number, "start_s": None, "end_s": None, "how": how, "placed_at": "2026-01-01T00:00:00+00:00",
             "stamps": dict(PLACE), "replaced_by": None}
        c.update(fields)
        return c

    def place(self, title_key, file_key, season=None, number=None, how="numbers", checks=(), **fields):
        return copies.add(self.copy(title_key, file_key, season, number, how, **fields), list(checks))
