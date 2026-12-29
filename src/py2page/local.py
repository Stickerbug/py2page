"""Discover a local Python entry without running setup.py, imports, or a build backend."""

import ast
import configparser
import re
import tomllib
from dataclasses import dataclass, field
from importlib.util import resolve_name
from pathlib import Path

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name
from packaging.version import Version

from .analyze import safe_path
from .entrypoints import declarations, selected_source
from .sample_tree import PRIVATE
from .syntax import parse as parse_source

COMMAND = re.compile(r"[\w][\w.+-]*")
MAX_SOURCE = 2 << 20


def is_python_project(path):
    if path is None:
        return False
    if path.name == "pyproject.toml":
        return True
    if not path.is_dir():
        return False
    # Don't steal Cargo or Go projects just because they carry Python tooling.
    if any((path / f).is_file() for f in ("Cargo.toml", "go.mod")):
        return False
    return any(
        (path / f).is_file()
        for f in ("pyproject.toml", "setup.cfg", "main.py", "cli.py", "__main__.py")
    ) or (
        next(path.glob("*.py"), None) is not None
        or next(path.glob("*/__main__.py"), None) is not None
        or next(path.glob("src/*/__main__.py"), None) is not None
    )


def dotted(value):
    return isinstance(value, str) and all(part.isidentifier() for part in value.split("."))


def checked(root, path, *, limit=MAX_SOURCE):
    if not path.is_relative_to(root):
        raise ValueError(f"Source must be inside the project: {path}")
    local = path.relative_to(root)
    safe_path(local.as_posix())
    current = root
    for part in local.parts:
        current = current / part
        if part.startswith(".") or current.is_symlink():
            raise ValueError(f"Refusing a hidden or linked project path: {local}")
    if not path.is_file() or path.stat().st_size > limit:
        raise ValueError(f"Missing or oversized project file: {local}")
    return path.read_bytes()


def requirements(text):
    """Support the portable, named subset. Reject pip flags, paths and URLs."""
    values = []
    for line in text.splitlines():
        value = line.strip().split(" #", 1)[0].strip()
        if not value or value.startswith("#"):
            continue
        try:
            req = Requirement(value)
        except ValueError as exc:
            raise ValueError(
                "Use one named PyPI requirement per line without pip flags or paths"
            ) from exc
        if req.url:
            raise ValueError("Direct URLs are not supported in project dependencies")
        values.append(str(req))
    return values


def read_metadata(root):
    project, console, settings = {}, {}, {}
    if (root / "pyproject.toml").exists():
        metadata = tomllib.loads(checked(root, root / "pyproject.toml").decode("utf-8-sig"))
        project = metadata.get("project", {})
        tools = metadata.get("tool", {})
        poetry = tools.get("poetry", {})
        settings = tools.get("setuptools", {})
        if not isinstance(project, dict):
            raise ValueError("Expected a [project] table")
        console.update(poetry.get("scripts", {}))
        console.update(project.get("scripts", {}))
        if not project and poetry:
            project = {"name": poetry.get("name"), "version": poetry.get("version")}
    if (root / "setup.cfg").exists():
        cfg = configparser.ConfigParser(interpolation=None)
        cfg.read_string(checked(root, root / "setup.cfg").decode("utf-8-sig"))
        for key in ("name", "version"):
            if cfg.has_option("metadata", key) and key not in project:
                project[key] = cfg["metadata"][key]
        if cfg.has_option("options", "install_requires") and "dependencies" not in project:
            project["dependencies"] = requirements(cfg["options"]["install_requires"])
        if cfg.has_option("options", "python_requires"):
            project.setdefault("requires-python", cfg["options"]["python_requires"])
        for line in cfg.get("options.entry_points", "console_scripts", fallback="").splitlines():
            cmd, sep, target = line.partition("=")
            if sep:
                console.setdefault(cmd.strip(), target.strip())
    if "dependencies" not in project and (root / "requirements.txt").exists():
        project["dependencies"] = requirements(
            checked(root, root / "requirements.txt").decode("utf-8-sig")
        )
    return project, console, settings


def imports(data, module, package):
    """Names are probes inside the two local roots, never host imports."""
    parent = module if package else module.rpartition(".")[0]
    try:
        tree = parse_source(data)
    except (SyntaxError, RecursionError, ValueError):
        return
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            yield from (alias.name for alias in node.names)
        if isinstance(node, ast.ImportFrom):
            name = node.module or ""
            if node.level:
                try:
                    name = resolve_name("." * node.level + name, parent)
                except ImportError:
                    continue
            if name:
                yield name
                yield from (name + "." + alias.name for alias in node.names if alias.name != "*")


@dataclass
class SourceTree:
    """A bounded import walk. A script has no implicit project metadata or data globs."""

    root: Path
    sources: dict[str, bytes] = field(default_factory=dict, init=False)
    warnings: list[str] = field(default_factory=list, init=False)
    scanned: set[str] = field(default_factory=set, init=False)
    total: int = field(default=0, init=False)

    def __post_init__(self):
        if self.root.is_symlink():
            raise ValueError("Choose the real project folder, not a link")
        self.root = self.root.resolve()
        self.roots = [self.root]
        self.package_data = {}

    def source_root(self, path):
        return next((base for base in self.roots if path.is_relative_to(base)), self.root)

    def include(self, path):
        path = path.absolute()
        name = (
            path.relative_to(self.source_root(path)).as_posix()
            if path.is_relative_to(self.root)
            else ""
        )
        if not name or any(PRIVATE.search(part) for part in Path(name).parts):
            raise ValueError(f"Refusing a private or external resource: {path}")
        data = checked(self.root, path, limit=MAX_SOURCE if path.suffix == ".py" else 16 << 20)
        if name in self.sources:
            if self.sources[name] != data:
                raise ValueError(f"Conflicting project sources: {name}")
            return name
        self.total += len(data)
        if self.total > 32 << 20 or len(self.sources) >= 1024:
            raise ValueError("Project exceeds 32 MiB or 1,024 files")
        self.sources[name] = data
        return name

    def find(self, module, *, main=False):
        if not dotted(module):
            return None
        for root in self.roots:
            stem = root.joinpath(*module.split("."))
            for path in (
                stem / ("__main__.py" if main else "__init__.py"),
                stem.with_suffix(".py"),
            ):
                if path.is_file():
                    return path
        return None

    def visit(self, file):
        """Walk static imports and package initializers, ignoring unrelated files."""
        todo = [file]
        while todo:
            path = todo.pop()
            name = path.relative_to(self.source_root(path)).as_posix()
            if name in self.scanned:
                continue
            self.scanned.add(name)
            if name not in self.sources:
                self.include(path)
            pkg = path.name == "__init__.py"
            module = name.removesuffix(".py").removesuffix("/__init__").replace("/", ".")
            parent = path.parent
            while parent != self.source_root(path):
                if (parent / "__init__.py").is_file():
                    todo.append(parent / "__init__.py")
                parent = parent.parent
            for target in imports(self.sources[name], module, pkg):
                sibling = path.parent.joinpath(*target.split(".")).with_suffix(".py")
                if child := self.find(target):
                    todo.append(child)
                elif path == file and sibling.is_file():
                    todo.append(sibling)
            if pkg:
                for target in (module, "*"):
                    patterns = self.package_data.get(target, [])
                    if not isinstance(patterns, list):
                        raise ValueError("Expected a list of package data patterns")
                    for pattern in patterns:
                        safe_path(pattern)
                        if "**" in pattern or pattern.count("/") > 6:
                            raise ValueError(
                                "Use bounded package-data patterns, or explicit --include files"
                            )
                        for resource in path.parent.glob(pattern):
                            if resource.is_file():
                                self.include(resource)


@dataclass
class Project(SourceTree):
    requested: str | None = None

    def __post_init__(self):
        super().__post_init__()
        project, self.commands, settings = read_metadata(self.root)
        self.name = project.get("name") or self.root.name
        if not isinstance(self.name, str) or not COMMAND.fullmatch(self.name):
            raise ValueError("Use a valid project name in pyproject.toml")
        self.requires = project.get("requires-python", "")
        self.dependencies = project.get("dependencies", [])
        if not isinstance(self.dependencies, list) or not all(
            isinstance(r, str) for r in self.dependencies
        ):
            raise ValueError("Project dependencies must be a list of package requirements")
        if "dependencies" in project.get("dynamic", []) and not self.dependencies:
            self.warnings.append(
                "Dynamic dependencies are not evaluated. Add --with or requirements.txt."
            )
        package_dir = settings.get("package-dir", {}).get("", "src")
        if package_dir not in ("", "."):
            safe_path(package_dir)
        prefix = self.root / package_dir
        if prefix.is_symlink():
            raise ValueError("Source roots cannot be symbolic links")
        self.roots = list(dict.fromkeys([prefix, self.root])) if prefix.is_dir() else [self.root]
        self.package_data = settings.get("package-data", {})
        version = project.get("version")
        if version and not str(version).startswith(("attr:", "file:")):
            dist = canonicalize_name(self.name).replace("-", "_")
            version = Version(version)
            self.sources[f"{dist}-{version}.dist-info/METADATA"] = (
                f"Metadata-Version: 2.1\nName: {self.name}\nVersion: {version}\n\n".encode()
            )

    def discover(self, command=None, *, module=False):
        if self.requested and command and self.requested != command:
            raise ValueError("The example command must match --bin")
        command = command or self.requested
        if not command and self.commands:
            command = next(
                (n for n in self.commands if canonicalize_name(n) == canonicalize_name(self.name)),
                None,
            )
            if not command and len(self.commands) == 1:
                command = next(iter(self.commands))
            if not command:
                raise ValueError(
                    "Choose --bin or --example from: " + ", ".join(sorted(self.commands))
                )
        if module:
            path = self.find(command, main=True)
            entry = dict(kind="module", target=command, command=command)
        elif command in self.commands:
            target = self.commands[command]
            if not isinstance(target, str) or not COMMAND.fullmatch(command):
                raise ValueError("Expected a console script with a module:function target")
            target = target.split("[")[0].strip()
            mod, _, func = target.partition(":")
            if not dotted(mod) or not dotted(func):
                raise ValueError(f"Invalid console target for {command}")
            path = self.find(mod)
            entry = dict(kind="console", target=target, command=command)
        else:
            if not command:
                choices = [
                    n for n in ("__main__.py", "main.py", "cli.py") if (self.root / n).is_file()
                ]
                if not choices:
                    packages = sorted(
                        {
                            p.parent.name
                            for r in self.roots
                            for p in r.glob("*/__main__.py")
                            if p.parent.name.isidentifier()
                        }
                    )
                    if len(packages) == 1:
                        return self.discover(packages[0], module=True)
                    choices = sorted(
                        p.name
                        for p in self.root.glob("*.py")
                        if not p.name.startswith((".", "_")) and p.name != "setup.py"
                    )
                if len(choices) != 1:
                    raise ValueError(
                        "Choose an entry via --example 'python main.py …' or 'python -m package …'"
                    )
                command = choices[0]
            path = self.root / safe_path(command.removeprefix("./"))
            if path.suffix != ".py":
                raise ValueError(
                    f"Unknown entry {command!r}. Available: {', '.join(self.commands) or 'Python scripts'}"
                )
            entry = dict(
                kind="script",
                target="/src/" + path.relative_to(self.source_root(path)).as_posix(),
                command=command,
            )
        if not path or not path.is_file():
            raise ValueError(
                f"Missing source for {command}. Check the project root and src layout."
            )
        self.visit(path)
        name = path.relative_to(self.source_root(path)).as_posix()
        symbol = entry["target"].partition(":")[2].split(".", 1)[0]
        source = selected_source(self.sources[name], entry["target"], self.commands)
        return entry, declarations(name, source, self.sources.get, symbol)
