"""Describe available Python child commands without probing an executable on the host."""

import hashlib
import re
from collections import defaultdict

from .packages import console_scripts
from .wasm_interface import check_interface


def helper_programs(config, registry):
    """Validate all guest commands. Never use an executable on the builder's PATH."""
    from .engines import ENGINES
    from .wasi import read

    programs = {}
    total = 0
    metadata = {}

    def reserve(name):
        if name in metadata or name in registry["commands"] or name in ("python", "python3"):
            raise ValueError(f"Duplicate helper name: {name}")
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.+-]{0,79}", name) or len(metadata) >= 8:
            raise ValueError("Choose up to eight helper commands with simple names")

    for name in config.get("helper_tools", []):
        if name != "jq":
            raise ValueError("Only jq is supported as a built-in helper. For WASI use helper_wasm.")
        reserve(name)
        engine = ENGINES[name]
        metadata[name] = dict(kind="builtin", version=engine.version, sha256=engine.digest)
    for path in config.get("helper_wasm", []):
        if path.suffix != ".wasm":
            raise ValueError("Use a .wasm file for a WASI helper")
        name = path.stem
        reserve(name)
        data = read(path, 32)
        total += len(data)
        if total > 32 << 20:
            raise ValueError("Combined WASI helpers exceed 32 MiB")
        imports = check_interface(data)
        programs[name] = data
        metadata[name] = dict(kind="wasi", sha256=hashlib.sha256(data).hexdigest(), imports=imports)
    if metadata:
        registry["tools"] = metadata
    return programs


def pack_tools(app, mode, notices):
    """Each app has its own command set. Share the WASI shim across its commands."""
    from .assets import compact_asset, gzip_asset
    from .build import ROOT
    from .engines import ENGINES, resources
    from .wasi import wasi_shim

    pack = compact_asset if mode == "compact" else gzip_asset
    tools = {}
    for name, info in app.spec.get("helpers", {}).get("tools", {}).items():
        if info["kind"] == "wasi":
            tools[name] = dict(kind="wasi", data=pack(app.programs[name]))
        else:
            engine = ENGINES[name]
            assets, license = resources(engine)
            notices[engine.package] = license
            for n in engine.notices:
                folder = "licenses" if n == "emscripten" else "notices"
                notices[n] = (ROOT / folder / (n + ".txt")).read_text("utf8")
            tools[name] = dict(kind="builtin", data=pack(assets["module"]))
    result = dict(commands=tools)
    if app.programs:
        result["shim"] = pack(wasi_shim())
        notices["browser-wasi"] = (ROOT / "notices" / "browser-wasi.txt").read_text("utf8")
    return result


def available_helpers(wheels, sources):
    # Resolve ambiguous names as missing, independent of wheel installation order.
    commands = defaultdict(set)
    modules = set()

    def include(names):
        for name in names:
            if name.endswith("/__main__.py"):
                module = name.removesuffix("/__main__.py").replace("/", ".")
            elif "/" not in name and name.endswith(".py") and name != "__init__.py":
                module = name[:-3]
            else:
                continue
            if all(part.isidentifier() for part in module.split(".")):
                modules.add(module)

    include(sources)
    for wheel in wheels.values():
        with wheel.archive() as archive:
            include(archive.namelist())
            for command, value in console_scripts(archive).items():
                target = value.split("[")[0].strip()
                module, _, function = target.partition(":")
                if re.fullmatch(r"[\w][\w.+-]{0,99}", command) and all(
                    p.isidentifier() for p in (module + "." + function).split(".")
                ):
                    commands[command].add(target)
    return {
        "commands": {k: next(iter(v)) for k, v in sorted(commands.items()) if len(v) == 1},
        "modules": sorted(modules),
    }
