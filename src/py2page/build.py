"""Build a page from explicit sources. All user content travels through one JSON block."""

import base64
import gzip
import json
import re
import shlex
import sys
import tomllib
from pathlib import Path

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

from . import BRAND, STAMP
from .analyze import analyze, make_fields, safe_path, title
from .packages import PYODIDE, resolve, runtime

ROOT = Path(__file__).parent
WEB = ROOT / "web"
MAX_INPUT = 16 * 1024 * 1024
KEYS = {
    "script",
    "package",
    "example",
    "sample",
    "include",
    "dependencies",
    "title",
    "description",
    "action",
    "stdout",
    "stdin",
    "timeout",
    "fields",
    "language",
    "autorun",
}


def encode(data):
    return base64.b64encode(data).decode("ascii")


def explicit_files(files, *, sources=False):
    items = {}
    for path in files:
        name = safe_path(path.name)
        if name.startswith(".") or path.is_symlink() or not path.is_file():
            raise ValueError(f"Expected a regular, non-hidden file: {path}")
        if sources and path.suffix != ".py":
            raise ValueError("Only .py files are supported by --include")
        if path.stat().st_size > MAX_INPUT:
            raise ValueError(f"{path} exceeds the 16 MiB limit")
        if name in items:
            raise ValueError(f"Duplicate filename: {name}")
        items[name] = encode(path.read_bytes())
    if sum(map(len, items.values())) > 48 * 1024 * 1024:
        raise ValueError("Too many embedded files")
    return items


def inline_dependencies(source):
    block = re.search(rb"(?ms)^# /// script\r?\n((?:^#[^\n]*\n)*?)^# ///\r?$", source)
    if not block:
        return []
    toml = "\n".join(line[1:].removeprefix(" ") for line in block[1].decode().splitlines())
    return tomllib.loads(toml).get("dependencies", [])


def prepare(config):
    if config.keys() - KEYS:
        raise ValueError(f"Unknown settings: {sorted(config.keys() - KEYS)}")
    script, package = config.get("script"), config.get("package")
    if bool(script) == bool(package):
        raise ValueError("Provide one .py file or --package NAME")
    argv = shlex.split(config.get("example", ""))
    if any(x in {"|", "||", "&&", ">", ">>", "<", ";"} for x in argv):
        raise ValueError("Use a single command without shell pipes or redirection")
    samples = explicit_files(config.get("sample", []))
    dependencies = list(config.get("dependencies", []))
    sources = {}
    if script:
        sources = explicit_files([script, *config.get("include", [])], sources=True)
        source = base64.b64decode(sources[script.name])
        dependencies += inline_dependencies(source)
        if argv and re.fullmatch(r"(python(w|3(\.\d+)?)?|py)(\.exe)?", Path(argv[0]).name):
            argv.pop(0)
        if argv and Path(argv.pop(0)).name != script.name:
            raise ValueError(f"Start the example with {script.name} or python {script.name}")
        name = script.stem
        entry = dict(kind="script", target="/src/" + script.name, command=script.name)
    else:
        if config.get("include"):
            raise ValueError("--include is for local scripts")
        name = canonicalize_name(Requirement(package).name)
        dependencies.insert(0, package)
    core = runtime()
    lock = json.loads(core["pyodide-lock.json"])
    wheels = resolve(dependencies, lock)
    if package:
        if name not in wheels:
            raise ValueError("Package is excluded by the target environment marker")
        entry, source = wheels[name].entry(argv.pop(0) if argv else None)
    info = analyze(
        source,
        local=bool(script),
        wheel=wheels.get(name) if package else None,
        module=entry["target"].split(":")[0],
    )
    if script:
        known = sys.stdlib_module_names | {Path(f).stem for f in sources}
        for wheel in wheels.values():
            with wheel.archive() as archive:
                known |= {p.split("/")[0].split(".")[0] for p in archive.namelist()}
        unknown = sorted({n.split(".")[0] for n in info.imports} - known)
        if unknown:
            info.warnings.append(
                f"Review imports {', '.join(unknown)}. Add --with PACKAGE or --include FILE.py."
            )
    fields = make_fields(
        info,
        argv,
        samples,
        config.get("fields", {}),
        local=bool(script),
        stdin=config.get("stdin", False),
    )
    timeout = config.get("timeout", 60)
    if not isinstance(timeout, int) or not 1 <= timeout <= 600:
        raise ValueError("Timeout must be 1–600 seconds")
    for key in ("autorun", "stdin"):
        if key in config and not isinstance(config[key], bool):
            raise ValueError(f"{key} must be true or false")
    language = config.get("language", "en")
    if language not in ("en", "zh"):
        raise ValueError("Language must be en or zh")
    stdout = safe_path(config.get("stdout", "output.txt"))
    spec = dict(
        schema=1,
        name=name,
        brand=BRAND,
        language=language,
        title=config.get("title") or title(name),
        description=config.get("description", info.description if script else ""),
        action=config.get("action", ""),
        fields=fields,
        entry=entry,
        stdout=stdout,
        autorun=config.get("autorun", False),
        timeout=timeout,
        warnings=info.warnings,
        pyodide=PYODIDE,
        python=lock["info"]["python"],
        sources=list(sources),
        samples=list(samples),
        packages=[
            dict(
                name=w.name,
                version=w.version,
                file=w.filename,
                url=w.url,
                sha256=w.sha256,
                builtin=w.builtin,
            )
            for w in wheels.values()
        ],
    )
    return spec, sources, samples, core, wheels


def notices(wheels):
    texts = {p.stem: p.read_text("utf8") for p in sorted((ROOT / "licenses").glob("*.txt"))}
    for wheel in wheels.values():
        with wheel.archive() as z:
            for n in z.namelist():
                if re.match(r"(licen[cs]e|copyright|notice|copying)", Path(n).name, re.I):
                    texts[n] = z.read(n).decode("utf-8", "replace")
    return texts


def render(spec, sources, samples, core, wheels):
    def read(name):
        return (WEB / name).read_text("utf8")

    assets = {**core, **{w.filename: w.data for w in wheels.values()}}
    data = dict(
        spec=spec,
        sources=sources,
        samples=samples,
        notices=notices(wheels),
        assets={k: encode(gzip.compress(v, 6, mtime=0)) for k, v in assets.items()},
        worker=read("worker.js"),
        runner=read("run.py"),
    )
    packed = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    return (
        read("index.html")
        .replace("__STAMP__", STAMP)
        .replace("__STYLE__", read("style.css"))
        .replace("__FONT__", encode((WEB / "inter.woff2").read_bytes()))
        .replace("__UI__", "\n".join(read(x) for x in ("ui.js", "preview.js", "app.js")))
        .replace("__DATA__", packed)
    )
