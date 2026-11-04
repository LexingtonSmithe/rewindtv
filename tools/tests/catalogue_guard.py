"""A guard that fails any write under catalogue/ (foundations R5.1): the folder holds only hand-owned inputs, which tools
read and never write. Every test runs inside it (conftest), so a tool's write path that reaches catalogue/ fails the
test that exercised it; `snapshot` also checks the folder is byte-for-byte as it was over the whole run."""
import builtins
import hashlib
import io
import os
import pathlib

WRITE_MODES = set("wax+")


class CatalogueWritten(AssertionError):
    """Something tried to write under catalogue/."""


def snapshot(folder):
    """{relative path: sha1} of every file under `folder`."""
    return {str(p.relative_to(folder)): hashlib.sha1(p.read_bytes()).hexdigest()
            for p in sorted(folder.rglob("*")) if p.is_file()}


def install(monkeypatch, folder):
    """Make every write, create, rename or delete under `folder` raise CatalogueWritten."""
    folder = pathlib.Path(folder).resolve()

    def under(path):
        try:
            return pathlib.Path(os.fsdecode(path)).resolve().is_relative_to(folder)
        except (TypeError, ValueError, OSError):
            return False

    def refuse(what, path):
        raise CatalogueWritten(f"{what} {path}: tools never write under catalogue/ (R5.1)")

    real_open = io.open

    def guarded_open(file, mode="r", *args, **kwargs):
        if not isinstance(file, int) and WRITE_MODES & set(mode) and under(file):
            refuse(f"open({mode!r})", file)
        return real_open(file, mode, *args, **kwargs)

    monkeypatch.setattr(io, "open", guarded_open)
    monkeypatch.setattr(builtins, "open", guarded_open)
    for name in ("mkdir", "touch", "unlink", "rmdir", "rename", "replace", "symlink_to", "write_text", "write_bytes"):
        real = getattr(pathlib.Path, name)

        def guarded(self, *args, _real=real, _name=name, **kwargs):
            targets = [self] + [a for a in args[:1] if _name in ("rename", "replace") and isinstance(a, (str, os.PathLike))]
            if any(under(t) for t in targets):
                refuse(f"Path.{_name}", self)
            return _real(self, *args, **kwargs)

        monkeypatch.setattr(pathlib.Path, name, guarded)
    for name in ("replace", "rename", "remove", "unlink"):
        real = getattr(os, name)

        def guarded_os(*args, _real=real, _name=name, **kwargs):
            if any(under(a) for a in args[:2] if isinstance(a, (str, bytes, os.PathLike))):
                refuse(f"os.{_name}", args[0])
            return _real(*args, **kwargs)

        monkeypatch.setattr(os, name, guarded_os)
