"""Read local build targets as data. Discovery never runs the toolchain."""

import re
import shlex
import tomllib
from dataclasses import dataclass
from pathlib import Path

from .catalog import SENSITIVE
from .helptext import SECRET

NAME = re.compile(r"[\w][\w.+-]*")
MAX_SOURCE = 2 * 1024**2
C_SUFFIXES = {".c", ".cpp", ".cc", ".cxx", ".C"}
C_DRIVERS = ("cc", "c++")


@dataclass(frozen=True)
class Project:
    driver: str
    root: Path
    binary: str
    entry: str
    sources: tuple[Path, ...]
    headers: tuple[Path, ...] = ()
    defines: tuple[str, ...] = ()

    @property
    def target(self):
        if self.driver in C_DRIVERS:
            return "wasm32-wasi"
        return "wasip1/wasm" if self.driver == "go" else "wasm32-wasip1"

    @property
    def language(self):
        return {"cc": "C", "c++": "C++", "go": "Go", "rustc": "Rust", "cargo": "Rust"}[self.driver]


def is_source(path):
    return path is not None and (
        path.is_dir()
        or path.suffix in C_SUFFIXES | {".go", ".rs"}
        or path.name in ("go.mod", "Cargo.toml")
    )


def read_source(file):
    if not file.is_file() or file.is_symlink() or file.stat().st_size > MAX_SOURCE:
        return ""
    return file.read_text("utf8", errors="replace")


def choose(targets, requested, hint=None, default=None):
    """An explicit name wins. Examples can disambiguate the remaining targets."""
    if not targets:
        raise ValueError("No command found. Choose a Go main package or a Cargo binary package")
    names = ", ".join(sorted(targets))
    if requested is not None:
        if not isinstance(requested, str) or requested not in targets:
            raise ValueError(f"Unknown --bin. Choose one of: {names}")
        return requested
    if len(targets) == 1:
        return next(iter(targets))
    for candidate in (hint, default):
        if candidate in targets:
            return candidate
    raise ValueError(f"Several commands found. Use --bin NAME or a matching example: {names}")


def go_sources(folder):
    if not folder.is_dir() or folder.is_symlink():
        return ()
    files = tuple(
        p
        for p in sorted(folder.glob("*.go"))
        if not p.name.startswith(("_", "."))
        and not p.name.endswith("_test.go")
        and not p.is_symlink()
    )
    if any(re.search(r"(?m)^\s*package\s+main\b", read_source(f)) for f in files):
        return files
    return ()


def child_dirs(folder):
    if not folder.is_dir() or folder.is_symlink():
        return
    for p in sorted(folder.iterdir()):
        if (
            not p.is_symlink()
            and p.is_dir()
            and not p.name.startswith((".", "_"))
            and p.name not in ("vendor", "node_modules", "target", "testdata")
        ):
            yield p


def go_project(root, requested, hint):
    module = read_source(root / "go.mod")
    match = re.search(r'(?m)^\s*module\s+"?([^"\s]+)', module)
    name = root.name
    if match:
        name = re.sub(r"/v(?:[2-9]|[1-9]\d+)$", "", match[1]).split("/")[-1]
    targets = {}
    if files := go_sources(root):
        targets[name] = (root, files)
    for folder in child_dirs(root / "cmd"):
        if files := go_sources(folder):
            if folder.name in targets:
                raise ValueError("Duplicate Go command names. Select its directory directly")
            targets[folder.name] = (folder, files)
    # Some modules put their executable next to the library, not under cmd/.
    if not targets:
        for folder in child_dirs(root):
            if files := go_sources(folder):
                targets[folder.name] = (folder, files)
    binary = choose(targets, requested, hint, name)
    folder, files = targets[binary]
    entry = "." if folder == root else "./" + folder.relative_to(root).as_posix()
    return Project("go", root, binary, entry, files)


def cargo_project(root, requested, hint):
    manifest = root / "Cargo.toml"
    cfg = tomllib.loads(read_source(manifest))
    package = cfg.get("package")
    if not isinstance(package, dict) or not isinstance(package.get("name"), str):
        raise ValueError("Choose the Cargo.toml of the workspace member containing a binary")
    targets = {}
    src = root / "src"
    if package.get("autobins", True):
        if (src / "main.rs").is_file():
            targets[package["name"]] = src / "main.rs"
        for file in sorted((src / "bin").glob("*.rs")):
            targets[file.stem] = file
        for folder in child_dirs(src / "bin"):
            if (folder / "main.rs").is_file():
                targets[folder.name] = folder / "main.rs"
    for target in cfg.get("bin", []):
        if not isinstance(target, dict) or not isinstance(target.get("name"), str):
            raise ValueError("Each [[bin]] must have a name")
        name = target["name"]
        default_path = (
            src / "main.rs"
            if name == package["name"] and (src / "main.rs").exists()
            else src / "bin" / (name + ".rs")
        )
        file = targets.get(name, default_path)
        if "path" in target:
            file = root / target["path"]
        targets[name] = file
    binary = choose(targets, requested, hint, package.get("default-run"))
    file = targets[binary]
    if not file.resolve().is_relative_to(root) or file.is_symlink() or not file.is_file():
        raise ValueError("Choose a regular binary source inside the Cargo package")
    return Project("cargo", root, binary, "Cargo.toml", (file,))


def discover(path, requested=None, example=None, *, include=(), define=()):
    if path.is_symlink() or not path.exists():
        raise ValueError(f"Choose a local source file or project directory: {path}")
    path = path.resolve()
    hint = None
    if isinstance(example, dict):
        example = example.get("command")
    if isinstance(example, str) and (tokens := shlex.split(example)):
        hint = tokens[0]
    if path.is_file() and path.suffix in C_SUFFIXES:
        from .csource import c_project

        project = c_project(path, requested, hint, include, define)
    elif path.is_file() and path.suffix in (".go", ".rs"):
        if requested is not None:
            raise ValueError(
                "Use --bin with a directory or manifest, --program to rename a command"
            )
        driver = "go" if path.suffix == ".go" else "rustc"
        project = Project(driver, path.parent, path.stem, path.name, (path,))
    else:
        root = path if path.is_dir() else path.parent
        if path.is_dir() and (path / "go.mod").is_file() and (path / "Cargo.toml").is_file():
            raise ValueError("Both Go and Rust found. Pass go.mod or Cargo.toml explicitly")
        if path.name == "Cargo.toml" or path.is_dir() and (root / "Cargo.toml").is_file():
            project = cargo_project(root, requested, hint)
        elif path.name == "go.mod" or (root / "go.mod").is_file() or go_sources(root):
            project = go_project(root, requested, hint)
        else:
            from .csource import c_project

            project = c_project(root, requested, hint, include, define)
    if project.driver not in C_DRIVERS and (include or define):
        raise ValueError("--include and --define are unsupported for Go and Rust builds")
    if not NAME.fullmatch(project.binary):
        raise ValueError(
            "Use a source or binary name starting with a letter or digit and no spaces"
        )
    return project


# Read only simple declarations of the Go standard flag package. Everything
# else uses the normal example binder or explicit saved help.
GO_FLAG = re.compile(
    r"\bflag\.(Bool|String|Int64|Uint64|Float64|Int|Uint)(?:Var\(\s*&?[\w.]+\s*,|\()\s*"
    r'"([\w.-]+)"\s*,\s*(?:"(?:[^"\\]|\\.)*"|[\w+.-]+)\s*,\s*"([^"\\\n]{0,240})"\s*,?\s*\)'
)
GO_TOKENS = re.compile(
    r"//[^\n]*|/\*.*?\*/|" r'`[^`]*`|"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'', re.S
)


def go_flags(text):
    """Retain offsets so a string or comment cannot declare an option."""
    masked = GO_TOKENS.sub(lambda m: " " * len(m[0]), text)
    for match in GO_FLAG.finditer(text):
        if not masked.startswith("flag.", match.start()):
            continue
        kind, name, description = match.groups()
        alias = "--" + name
        opt = dict(
            flag="-" + name,
            aliases=["-" + name, alias],
            arity=int(kind != "Bool"),
            hint=kind.lower(),
            help=description,
            label=name,
        )
        if kind == "Bool":
            # Go accepts both -verbose and -verbose=false. A following token
            # separated by whitespace still belongs to the next argument.
            opt.update(arity=1, optional=True, join="=", suggestions=["true", "false"])
        if kind not in ("Bool", "String"):
            opt["numeric"] = "float" if kind == "Float64" else "int"
        if SENSITIVE.search(alias) or SECRET.fullmatch(alias):
            opt["sensitive"] = True
        yield opt


def inspect_sources(project):
    flags = {}
    warnings = set()
    for p in project.sources:
        text = read_source(p)
        if not text:
            warnings.add("Some files could not be inspected or exceed 2 MiB.")
        if project.driver == "go":
            if '"flag"' in text:
                for opt in go_flags(text):
                    flags[opt["flag"]] = opt
            if re.search(r'(?m)^\s*import\s+"C"', text):
                warnings.add("cgo is disabled for wasip1. Select a pure Go implementation.")
            if "//go:embed" in text:
                warnings.add("Check //go:embed assets before sharing this app.")
        if re.search(r'"os/exec"|std::process::Command|process::Command::new', text):
            warnings.add("External processes are unavailable in the browser.")
        if re.search(r'"net(?:/http)?"|std::net\b', text):
            warnings.add("Browser WASI has no general network or socket access.")
        if re.search(r"\b(?:include_bytes|include_str|env|option_env)!\s*\(", text):
            warnings.add("Review Rust compile-time files and environment values before sharing.")
    return list(flags.values()), sorted(warnings)
