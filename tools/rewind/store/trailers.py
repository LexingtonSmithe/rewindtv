"""Owner of `trailers` (rewind-video design 2, R6.1): a trailer file and the film it advertises: its TMDB id (if
found), name and release year, and that film's rating with where the rating came from. The file itself is an upload
of kind `trailer`, written through `store.archive` as every upload is.

Empty until the `trailers` service (rewind-video phase 2) fills it; `vhs-schedule` reads the pool from here.
"""
from . import lookups
from .connect import connection

RATING_SOURCES = ("title", "tmdb-gb", "tmdb-us", "unknown")


def save(conn, media_file_id, film_name, film_year, rating, rating_source, film_tmdb_id=None):
    """A trailer's row (or its update), on the caller's connection: the service saves the upload in the same
    transaction. A blank film name, a missing year or an unknown rating source is refused."""
    film_name = (film_name or "").strip()
    if not film_name:
        raise ValueError("a trailer needs the name of the film it advertises")
    if not isinstance(film_year, int):
        raise ValueError("a trailer needs the year of the film it advertises")
    if rating_source not in RATING_SOURCES:
        raise ValueError(f"rating source must be one of {RATING_SOURCES}, not {rating_source!r}")
    conn.execute(
        "INSERT INTO trailers (media_file_id, film_tmdb_id, film_name, film_year, rating_id, rating_source) "
        "VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT (media_file_id) DO UPDATE SET film_tmdb_id = excluded.film_tmdb_id, "
        "film_name = excluded.film_name, film_year = excluded.film_year, rating_id = excluded.rating_id, "
        "rating_source = excluded.rating_source",
        (media_file_id, film_tmdb_id, film_name, film_year, lookups.id_of(conn, "ratings", rating), rating_source))


def pool(conn=None):
    """Every trailer whose file may play (not known unplayable, not marked broken), as {id, file, length, film_name,
    film_year, rating, rating_source}: what the pre-roll chooses from."""
    return [{"id": identifier, "file": file_name, "length": duration, "film_name": name, "film_year": year,
             "rating": rating, "rating_source": source}
            for identifier, file_name, duration, name, year, rating, source in (conn or connection()).execute(
                "SELECT a.identifier, f.file_name, f.duration, t.film_name, t.film_year, r.name, t.rating_source "
                "FROM trailers t JOIN media_files f ON f.id = t.media_file_id JOIN archive_items a ON a.id = f.item_id "
                "JOIN ratings r ON r.id = t.rating_id "
                "WHERE f.playable IS NOT 0 AND f.broken IS NULL AND f.duration > 0 "
                "ORDER BY t.film_year, a.identifier, f.file_name")]


def identifiers(conn=None):
    """The archive.org uploads already held as trailers: a search doesn't fetch them again."""
    return {i for (i,) in (conn or connection()).execute(
        "SELECT DISTINCT a.identifier FROM trailers t JOIN media_files f ON f.id = t.media_file_id "
        "JOIN archive_items a ON a.id = f.item_id")}


def held(conn=None):
    """Every trailer held, as {media_file_id, identifier, file, film_name, film_year, film_tmdb_id, rating,
    rating_source}, by upload: what a recheck judges again."""
    return [{"media_file_id": fid, "identifier": identifier, "file": file_name, "film_name": name, "film_year": year,
             "film_tmdb_id": tmdb, "rating": rating, "rating_source": source}
            for fid, identifier, file_name, name, year, tmdb, rating, source in (conn or connection()).execute(
                "SELECT t.media_file_id, a.identifier, f.file_name, t.film_name, t.film_year, t.film_tmdb_id, r.name, "
                "t.rating_source FROM trailers t JOIN media_files f ON f.id = t.media_file_id "
                "JOIN archive_items a ON a.id = f.item_id JOIN ratings r ON r.id = t.rating_id "
                "ORDER BY a.identifier, f.file_name")]


def delete(conn, media_file_id):
    """Take a trailer off the list (a recheck that finds it isn't one), on the caller's connection."""
    return conn.execute("DELETE FROM trailers WHERE media_file_id = ?", (media_file_id,)).rowcount > 0
