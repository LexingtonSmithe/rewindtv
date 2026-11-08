"""The find step for a request by link (link-request design 5): the archive.org item a link names, and the one file
of it the copy will be. Network through the cached, paced `sources.archive.item_metadata`; nothing written here
(an item's metadata is kept by the source, as for any fetch). A request that can't go on gets a `Divert` with the
reason the back office shows.
"""
import urllib.error
from dataclasses import dataclass, field

from ..sources.archive import download_url, item_metadata
from .files import video_files


@dataclass(frozen=True)
class Divert:
    reason: str
    links: tuple = ()      # download links to choose from, when the reason is "link the file"


@dataclass(frozen=True)
class Item:
    identifier: str
    title: str
    description: str
    metadata: dict = field(repr=False)
    files: list = field(repr=False)
    videos: list = field(repr=False)     # video_files(files): the playable pick for each uploaded video


def _one(value):
    return (value[0] if value else "") if isinstance(value, list) else (value or "")


def item(identifier, fetch=item_metadata):
    """The item `identifier` names, or a Divert: no such item, archive.org not answering, or a collection (a link
    to a collection is stage 2: link an item in it, or a file)."""
    try:
        meta = fetch(identifier)
    except urllib.error.HTTPError as e:
        if 400 <= e.code < 500:
            return Divert(f"no item {identifier} on archive.org")
        return Divert("archive.org isn't answering just now: try again later")
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        return Divert("archive.org isn't answering just now: try again later")
    md = (meta or {}).get("metadata") or {}
    files = (meta or {}).get("files") or []
    if not md and not files:
        return Divert(f"no item {identifier} on archive.org")
    if _one(md.get("mediatype")).lower() == "collection":
        return Divert(f"{identifier} is a collection: link an item or a file")
    return Item(identifier, _one(md.get("title")) or identifier, _one(md.get("description")), md, files,
                video_files(files))


def _chosen(it, video):
    return {"identifier": it.identifier, "file": video["file"]["name"], "original": video["original"]["name"],
            "length": video["length"], "link": download_url(it.identifier, video["file"]["name"])}


def linked_file(it, file_name=None):
    """The one file of `it` the copy will be: {identifier, file (the one to play), original, length, link}, or a
    Divert. A named file is found by its own name or by its original's (a download link may name either). With
    none named, an item of one playable video takes it; of several, the owner must link the file (their download
    links are given); of none, there's nothing to play."""
    if file_name:
        video = next((v for v in it.videos if file_name in (v["file"]["name"], v["original"]["name"])), None)
        if video:
            return _chosen(it, video)
        if any(f.get("name") == file_name for f in it.files):
            return Divert(f"{file_name} in {it.identifier} has no browser-playable copy")
        return Divert(f"no file {file_name} in {it.identifier}")
    if not it.videos:
        return Divert(f"no browser-playable video in {it.identifier}")
    if len(it.videos) > 1:
        return Divert(f"{it.identifier} has {len(it.videos)} videos: link the file",
                      tuple(download_url(it.identifier, v["file"]["name"]) for v in it.videos))
    return _chosen(it, it.videos[0])
