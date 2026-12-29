"""Load explicit apps and assemble independent CLI definitions for a tool switcher."""

import re
import tomllib

from .assets import MODES
from .build import prepare

SOURCES = ("script", "package", "installed", "npm", "tool", "wasm")


def read_config(path, *, discover=False, bundle=False):
    cfg = tomllib.loads(path.read_text("utf8"))
    if discover and not any(isinstance(cfg.get(k), str) for k in SOURCES):
        return None
    root = path.resolve().parent
    if "tools" not in cfg:
        return resolve_config(cfg, root)

    # Multi-tool manifests are opt-in. Never expand them while scanning an app directory.
    if not bundle:
        raise ValueError("Pass a [tools.NAME] file directly to bundle")
    entries = cfg["tools"]
    if set(cfg) != {"tools"} or not isinstance(entries, dict) or not 1 <= len(entries) <= 64:
        raise ValueError("A toolbox manifest must contain only 1 to 64 [tools.NAME] tables")
    for name, item in entries.items():
        if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", name):
            raise ValueError("Use a short lowercase ID with digits, underscores or hyphens")
        if not isinstance(item, dict) or "tools" in item or sum(k in item for k in SOURCES) != 1:
            raise ValueError(f"{name}: choose exactly one of {', '.join(SOURCES)}")
        if not any(isinstance(item.get(k), str) and item[k].strip() for k in SOURCES):
            raise ValueError(f"{name}: provide a non-empty command source")
        resolve_config(item, root)
    return cfg


def resolve_config(cfg, root):
    """Normalize one ordinary app entry relative to its TOML file."""

    def local(name):
        file = root / name
        if not file.resolve().is_relative_to(root):
            raise ValueError("Configuration file paths must stay inside the config directory")
        return file

    for name in ("script", "wasm", "help_file", "notice"):
        if cfg.get(name):
            cfg[name] = local(cfg[name])
    for k in (
        "sample",
        "include",
        "dependencies",
        "helper_wasm",
        "helper_tools",
        "ocr_languages",
        "wheels",
    ):
        if k in cfg and isinstance(cfg[k], str):
            cfg[k] = [cfg[k]]
        if k in cfg and (
            not isinstance(cfg[k], list) or not all(isinstance(f, str) for f in cfg[k])
        ):
            raise ValueError(f"Expected strings for {k}")
        if k not in ("dependencies", "helper_tools", "ocr_languages") and k in cfg:
            cfg[k] = [local(f) for f in cfg[k]]
    if "mode" in cfg and cfg["mode"] not in MODES:
        raise ValueError("Mode must be offline, compact or lite")
    return cfg


def directory_apps(folder):
    """Never recurse. App configs take precedence over adjacent helpers."""
    children = sorted(
        p
        for p in folder.iterdir()
        if not p.name.startswith(".") and not p.is_symlink() and p.is_file()
    )
    found = False
    for path in children:
        if path.suffix == ".toml":
            cfg = read_config(path, discover=True)
            if cfg is not None:
                found = True
                yield path, cfg
    if not found:
        for path in children:
            if path.suffix == ".py" and not path.name.startswith("_"):
                yield path, {"script": path}


def definitions(inputs):
    from .npm import SOURCE
    from .project import is_source

    for path in inputs:
        if path.is_symlink():
            raise ValueError(f"Refusing a symbolic link: {path}")
        if path.is_dir():
            yield from directory_apps(path)
        elif not path.is_file() or path.name.startswith("."):
            raise ValueError(f"Expected a regular script or TOML config: {path}")
        elif path.name in ("pyproject.toml", "Cargo.toml", "package.json"):
            yield path, {"script": path}
        elif path.suffix == ".toml":
            yield path, read_config(path, bundle=True)
        elif path.suffix == ".wasm":
            yield path, {"wasm": path}
        elif path.suffix in SOURCE | {".py", ".whl"} or is_source(path):
            yield path, {"script": path}
        else:
            raise ValueError(f"Expected a script, command, .toml or a tool directory: {path}")


def inputs_for(inputs, demos, tools):
    from .recipes import projects

    seen = set()
    for path, cfg in definitions(inputs):
        if path.resolve() in seen:
            continue
        seen.add(path.resolve())
        if "tools" in cfg:
            for label, entry in cfg["tools"].items():
                yield label, entry, None
            continue
        slug = path.parent.name if path.stem == "page" and path.parent.name else path.stem
        yield slug, cfg, None
    yield from projects(demos)
    for name in dict.fromkeys(tools):
        yield name, {"tool": name}, None


def prepare_member(cfg, mode, fast_start, cores):
    """Reuse ordinary builders. A collection must not broaden any entry's permissions."""
    from .engines import prepare_tool
    from .javascript import is_javascript, javascript_app
    from .local import is_python_project
    from .project import is_source

    tool = cfg.get("tool")
    if (
        cfg.get("js_codegen")
        or tool in ("github", "git-repo", "api", "gh")
        or any(key.startswith(("media_", "git_", "api_")) for key in cfg)
    ):
        raise ValueError("Dynamic code, media profiles and network clients need standalone pages")
    script = cfg.get("script")
    if "npm" in cfg or is_javascript(script):
        apps, paths, report = javascript_app(cfg, mode, compile_now=True)
        return apps[0], paths, report
    if is_source(script) and not is_python_project(script):
        from .compiler import source_app

        apps, paths, report = source_app(cfg, mode, compile_now=True, trusted=False)
        return apps[0], paths, report
    if tool or "wasm" in cfg:
        paths = [cfg[k] for k in ("wasm", "help_file", "notice") if k in cfg]
        app = prepare_tool(cfg, mode)
        return app, paths, app.spec
    cfg["fast_start"] = fast_start
    app = prepare(cfg, runtimes=cores)
    return (
        app,
        [
            *cfg.get("helper_wasm", []),
            *cfg.get("include", []),
            *cfg.get("wheels", []),
            *(cfg[k] for k in ("help_file",) if k in cfg),
        ],
        app.spec,
    )


def collect(inputs, mode, *, fast_start=False, demos=(), tools=(), language=None):
    from .pdf_preview import configure
    from .toolbox import validate

    if mode == "lite" and fast_start:
        raise ValueError("Fast start requires --offline or --compact")
    apps, samples, protected, ids = [], [], [], set()
    cores, checks, reports = {}, {}, []
    for label, cfg, demo in inputs_for(inputs, demos, tools):
        if len(apps) >= 64:
            raise ValueError("A toolbox can include at most 64 commands")
        cfg.pop("mode", None)
        if language:
            cfg["language"] = language
        try:
            preview = cfg.pop("pdf_preview", None)
            app, paths, details = prepare_member(cfg, mode, fast_start, cores)
            configure(app.spec, details, preview)
            validate(app.spec, mode)
        except (ValueError, OSError) as exc:
            raise ValueError(f"{label}: {exc}") from exc
        slug = re.sub(r"[^a-z0-9._-]+", "-", label.lower()).strip("-.") or "tool"
        key, counter = slug, 1
        while key in ids:
            counter += 1
            key = f"{slug}-{counter}"
        ids.add(key)
        if demo:
            checks[key] = {"exitCode": demo["exitCode"], "output": demo["output"]}
        app.spec.update(id=key, mode=mode)
        apps.append(app)
        # Compiler reports include build-time metadata and warnings. Keep them
        # in --json, outside the spec read by the browser.
        reports.append(dict(details, id=key, mode=mode))
        samples.extend(cfg.get("sample", []))
        protected.extend(paths)
    if not apps:
        raise ValueError(
            "No apps found. Pass scripts, app TOMLs, a folder, --demo NAME or --tool NAME."
        )
    if mode == "lite" and len({a.spec.get("python") for a in apps}) > 1:
        raise ValueError("A Lite collection requires one Python version")
    report = {
        "name": "toolbox",
        "mode": mode,
        "fast_start": any(a.spec.get("fast_start") for a in apps),
        "tools": reports,
        "samples": [p.name for p in samples],
        "warnings": [f"{r['id']}: {w}" for r in reports for w in r["warnings"]],
    }
    if checks:
        report["sampleChecks"] = checks
    return apps, [*samples, *protected], report
