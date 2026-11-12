"""The import graph (foundations R3.2, R17.2; steering: architecture-principles 7): services import the library and the
store, never each other; the library imports the store and itself, never a service; the store imports nothing above it;
only the front doors (the command line and the back office) import services, and only the command line imports the
back office; and nothing imports in a circle. Every import counts, a deferred one inside a
function included."""
import ast
from pathlib import Path

PACKAGE = Path(__file__).resolve().parent.parent / "rewind"

# Phase C deleted the legacy services (crawl, match, programmes) and rebuilt the rest on the new store, so the only
# exception left is named here, not hidden: store.bridge, the sanctioned, temporary legacy reader (contract
# section 6) that counts copies with the library's copies helpers, as site does. It is kept after the cut-over
# because schedule, site and data-reports still take today's shapes; it goes when they read the F2 owners directly.
LEGACY = {"bridge"}
SHARED = {"config", "db"}   # top-level modules any layer may use (db goes with the cut-over)


def module_name(path, root):
    parts = list(path.relative_to(root).with_suffix("").parts)
    if parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


def imports_of(path, root):
    """The package modules `path` imports (dotted names under the package, without the package's own name)."""
    name = module_name(path, root)
    package = name.split(".") if path.name == "__init__.py" else name.split(".")[:-1]
    found = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.ImportFrom):
            if node.level:
                base = package[:len(package) - node.level + 1] if node.level > 1 else package
                base = base + (node.module.split(".") if node.module else [])
            elif node.module and node.module.split(".")[0] == root.name:
                base = node.module.split(".")[1:]
            else:
                continue
            for alias in node.names:   # `from . import store` names a module; `from .x import f` names x
                candidate = ".".join(base + [alias.name])
                found.add(candidate if module_path(candidate, root) else ".".join(base))
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.split(".")[0] == root.name:
                    found.add(".".join(alias.name.split(".")[1:]))
    return {m for m in found if m}


def module_path(name, root):
    p = root.joinpath(*name.split("."))
    return p.with_suffix(".py").exists() or (p / "__init__.py").exists()


FRONT_DOORS = ("cli", "backoffice")   # what the owner starts: they may import the services, library and store


def layer(name):
    top = name.split(".")[0]
    return top if top in ("store", "library", "services", "backoffice") else name


def graph(root):
    return {module_name(p, root): imports_of(p, root) for p in root.rglob("*.py")}


def problems(root, legacy=frozenset()):
    """Every broken rule in the package at `root`, as readable lines."""
    out = []
    edges = graph(root)
    for mod, deps in sorted(edges.items()):
        if mod.split(".")[-1] in legacy:
            continue
        for dep in sorted(deps):
            here, there = layer(mod), layer(dep)
            if dep in SHARED or mod == dep:
                continue
            if here == "store" and there != "store":
                out.append(f"{mod} imports {dep}: the store imports nothing above it")
            elif here == "library" and there not in ("library", "store"):
                out.append(f"{mod} imports {dep}: the library imports only the store and itself")
            elif here == "services" and there == "services" and dep not in ("services", "services._run") \
                    and mod != "services":
                out.append(f"{mod} imports {dep}: a service never imports another service")
            elif here == "services" and there not in ("library", "store", "services"):
                out.append(f"{mod} imports {dep}: services import the library and the store only")
            elif there == "services" and here not in ("services", *FRONT_DOORS):
                out.append(f"{mod} imports {dep}: only the front doors (cli, backoffice) import services")
            elif there == "backoffice" and here not in ("backoffice", "cli"):
                out.append(f"{mod} imports {dep}: only the command line imports the back office")
    out += [f"import cycle: {' -> '.join(c)}" for c in cycles(edges)]
    return out


def cycles(edges):
    """Each circle of imports once (as the path round it), packages' own __init__ re-exports aside."""
    found, state = [], {}

    def visit(node, path):
        state[node] = "open"
        for dep in sorted(edges.get(node, ())):
            if dep not in edges or dep == node or node.startswith(dep + ".") or dep == "":
                continue
            if state.get(dep) == "open":
                found.append(path[path.index(dep):] + [dep])
            elif dep not in state:
                visit(dep, path + [dep])
        state[node] = "done"

    for node in sorted(edges):
        if node not in state:
            visit(node, [node])
    return found


def test_the_package_keeps_the_import_rules():
    assert problems(PACKAGE, LEGACY) == []


def test_every_import_names_a_module_that_exists():
    """A deferred import of a module that has moved only fails when its function runs: caught here instead."""
    missing = sorted(f"{mod} imports {dep}" for mod, deps in graph(PACKAGE).items() for dep in deps
                     if not module_path(dep, PACKAGE))
    assert missing == []


def test_every_name_imported_from_the_package_is_there():
    """...and so is each name a deferred `from x import name` asks for."""
    import importlib
    absent = []
    for path in sorted(PACKAGE.rglob("*.py")):
        name = module_name(path, PACKAGE)
        package = name.split(".") if path.name == "__init__.py" else name.split(".")[:-1]
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(node, ast.ImportFrom) or not node.level:
                continue
            base = (package[:len(package) - node.level + 1] if node.level > 1 else package) + \
                (node.module.split(".") if node.module else [])
            module = importlib.import_module(".".join(["rewind", *base]))
            absent += [f"{name}: {'.'.join(base)}.{a.name}" for a in node.names
                       if not hasattr(module, a.name) and not module_path(".".join(base + [a.name]), PACKAGE)]
    assert absent == []


def test_the_layout_is_there():
    """R3.1: store/, library/ with sources/ and steps/, services/ with one module per command."""
    for folder in ("store", "library", "library/sources", "library/steps", "services"):
        assert (PACKAGE / folder / "__init__.py").exists(), folder
    for source in ("archive", "tvmaze", "tmdb", "wikipedia"):
        assert (PACKAGE / "library" / "sources" / f"{source}.py").exists(), source
    assert not list(PACKAGE.glob("*.py")) or {p.stem for p in PACKAGE.glob("*.py")} <= {"__init__", "cli", "config", "db"}


def test_the_services_are_the_commands_and_the_legacy_ones_are_gone():
    commands = {"request", "tag", "enrich", "link_check", "loudness", "viewer_reports", "site", "data_reports",
                "schedule", "import_legacy", "migrate_schema", "backup", "vhs_schedule", "trailers"}
    no_command = {"link_request", "title_values", "upload_excludes"}   # the back office's services: called per save
    assert {p.stem for p in (PACKAGE / "services").glob("*.py")} - {"__init__", "_run"} == commands | no_command
    for gone in ("crawl", "match", "programmes", "reports"):
        assert not (PACKAGE / "services" / f"{gone}.py").exists(), gone
    assert not (PACKAGE / "store" / "state.py").exists() and not (PACKAGE / "library" / "match_report.py").exists()


def test_the_tag_step_does_not_reach_back_into_resolving():
    edges = graph(PACKAGE)
    assert "library.steps.resolve" not in edges["library.steps.tag"]
    assert "library.steps.tag" not in edges["library.steps.resolve"]


def write(root, files):
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


def test_a_service_importing_another_is_caught(tmp_path):
    root = tmp_path / "rewind"
    write(root, {"__init__.py": "", "cli.py": "from .services import a\n", "store/__init__.py": "",
                 "library/__init__.py": "", "library/text.py": "from ..store import x\n", "store/x.py": "",
                 "services/__init__.py": "", "services/_run.py": "", "services/b.py": "def run(): pass\n",
                 "services/a.py": "from . import _run\nfrom ..library import text\n\n\ndef run():\n"
                                  "    from .b import run as b\n    b()\n"})
    assert problems(root) == ["services.a imports services.b: a service never imports another service"]


def test_the_back_office_may_import_a_service_but_nothing_but_cli_imports_it(tmp_path):
    root = tmp_path / "rewind"
    write(root, {"__init__.py": "", "cli.py": "from .backoffice import server\n", "store/__init__.py": "",
                 "library/__init__.py": "", "library/x.py": "from ..backoffice import api\n",
                 "services/__init__.py": "", "services/s.py": "", "backoffice/__init__.py": "",
                 "backoffice/server.py": "from . import api\n", "backoffice/api.py": "from ..services import s\n"})
    assert problems(root) == ["library.x imports backoffice.api: the library imports only the store and itself"]


def test_the_library_reaching_up_and_a_cycle_are_caught(tmp_path):
    root = tmp_path / "rewind"
    write(root, {"__init__.py": "", "store/__init__.py": "", "store/x.py": "from ..library import y\n",
                 "library/__init__.py": "", "library/y.py": "from ..services import s\n", "library/z.py": "from . import w\n",
                 "library/w.py": "from . import z\n", "services/__init__.py": "", "services/s.py": ""})
    found = problems(root)
    assert "store.x imports library.y: the store imports nothing above it" in found
    assert "library.y imports services.s: the library imports only the store and itself" in found
    assert any(p.startswith("import cycle: library.w -> library.z -> library.w") for p in found)
