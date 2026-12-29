"""Package JavaScript and TypeScript commands without executing the target on the builder."""

import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import tempfile
from pathlib import Path, PurePosixPath

from . import npm
from .analyze import safe_path
from .build import WEB
from .entrypoints import conversion_pair, conversion_title, sample_command
from .environment import public_environment
from .helptext import declarations, parse_row, usage_patterns
from .inference import FORMATS
from .js_sources import stage_script
from .packages import fetch
from .sample_tree import PRIVATE
from .wasi import command_app, plan_tasks, read

WASM_UTIL = ("0.11.3", "26f1121744e3c38433d3825ee0ede33d24b8bd2e4df0b01acdf1f70628a12b09")
ACORN = ("8.19.2", "1ba033910f0e1ad8619193ab37c1319eaea004a103501f346585732f4bf1cba8")
NATIVE_HOST = "e045f94c235c7adc50e77ba2a579c7bec41b496b6b47c3a7845f7c1e19959a88"
CORE = ("2.1.0", "03f58f124bc351a4d965291ab4d961794508b612ec116ad215700a28e3b43b44")
WINPATH = ("2.0.1", "43f7789c617fb55e17b53c515ea2bc81a1db9ec0df27233ecee4dcfa49885d0c")
PARSEARGS = ("0.11.0", "56b159ed7f5c2bc0df8516522fdea4966cb8708a017fbfa3e148cd9fc3367425")
ALLOWED = {
    "npm",
    "auto_deps",
    "js_codegen",
    "merge_stderr",
    "dependencies",
    "public_env",
    "script",
    "example",
    "examples",
    "sample",
    "bin",
    "help_file",
    "notice",
    "more_options",
    "fields",
    "title",
    "description",
    "action",
    "language",
    "stdin",
    "stdout",
    "timeout",
    "directory",
    "include",
}


def is_javascript(path):
    if path is None:
        return False
    if path.name == "package.json" or path.suffix in npm.SOURCE:
        return True
    if not path.is_dir() or not (path / "package.json").is_file():
        return False
    # A website next to a language project need not own the command.
    if any((path / name).is_file() for name in ("Cargo.toml", "go.mod", "pyproject.toml")):
        return False
    return bool(npm.manifest(read(path / "package.json", 1)).get("bin"))


def choose_bin(meta, requested, hint=None, *, samples=(), warnings=None):
    bins = meta.get("bin", {})
    default = meta.get("name", "").split("/")[-1]
    if isinstance(bins, str):
        bins = {default: bins}
    if not isinstance(bins, dict) or not bins:
        raise ValueError("No package.json bin command. Supply the JS or TS entry file directly.")
    name = requested or (hint if hint in bins else default)
    if not (requested or hint) and name not in bins and default == "cli":
        scope = meta.get("name", "").partition("/")[0].removeprefix("@")
        if scope in bins:
            name = scope
            if warnings is not None:
                warnings.append(f"Selected {name} from the npm scope. Use --bin to change it.")
    if name not in bins and not requested and len(bins) == 1:
        name = next(iter(bins))
    if name not in bins and not (requested or hint):
        # Only collapse aliases when every bin dispatches to the same file.
        short = [key for key in bins if key + "-cli" in bins and re.fullmatch(npm.SEGMENT, key)]
        if len(short) == 1 and all(value == bins[short[0]] for value in bins.values()):
            name = short[0]
            if warnings is not None:
                warnings.append(
                    f"Selected {name} among aliases for one npm entry. Use --bin to change it."
                )
        elif inferred := sample_command(bins, samples, default):
            name = inferred
            if warnings is not None:
                warnings.append(f"Selected {name} for the supplied sample. Use --bin to change it.")
    if name not in bins:
        raise ValueError("Choose --bin from: " + ", ".join(sorted(bins)))
    if not re.fullmatch(npm.SEGMENT, name) or not isinstance(bins[name], str):
        raise ValueError("Invalid package.json bin entry")
    path = safe_path(bins[name].removeprefix("./"))
    if not npm.source_file(PurePosixPath(path)):
        raise ValueError("Expected JavaScript or TypeScript source as the bin entry")
    return name, path


def examples(cfg, file):
    if "example" in cfg and "examples" in cfg:
        raise ValueError("Choose example or examples")
    raw = cfg.get("example", cfg.get("examples", []))
    if isinstance(raw, str):
        raw = [raw]
    if not isinstance(raw, list) or len(raw) > 64:
        raise ValueError("Supply up to 64 examples")
    records = []
    for item in raw:
        if isinstance(item, str):
            item = dict(command=item)
        if not isinstance(item, dict) or not isinstance(item.get("command"), str):
            raise ValueError("Each example needs a command")
        parts = shlex.split(item["command"])
        if not parts:
            raise ValueError("Use a non-empty example")
        if file and parts[:1] in (["node"], ["tsx"], ["ts-node"]):
            if len(parts) < 2 or Path(parts[1]).name != file.name:
                raise ValueError(f"Start your example with node {file.name}")
            item = {**item, "command": shlex.join([file.name, *parts[2:]])}
        if parts[:1] == ["npx"]:
            raise ValueError("Start the example with the installed command name, without npx")
        records.append(item)
    return records


def stage_project(tree, root):
    """Only source files go into staging. Only the bundler's import graph goes into the page."""
    if root.is_symlink() or not root.is_dir():
        raise ValueError("Choose a regular project directory")
    meta = npm.manifest(read(root / "package.json", 1))
    safe_meta = {
        k: meta[k]
        for k in (
            "name",
            "type",
            "version",
            "bin",
            "main",
            "imports",
            "exports",
            "description",
            "license",
        )
        if k in meta
    }
    tree.put(tree.root / "package.json", json.dumps(safe_meta).encode())
    visits = 0
    for base, dirs, files in os.walk(root, followlinks=False):
        dirs[:] = [d for d in dirs if not PRIVATE.search(d) and not (Path(base) / d).is_symlink()]
        visits += len(dirs) + len(files)
        if visits > 20000 or len(Path(base).relative_to(root).parts) > 16:
            raise ValueError("Project too large. Choose a smaller JavaScript project directory")
        for name in files:
            path = Path(base) / name
            if (
                name in ("package-lock.json", "package.json")
                or PRIVATE.search(name)
                or path.is_symlink()
            ):
                continue
            if (
                path.suffix.lower() in npm.SOURCE | {".json"}
                or path.parent.name == "bin"
                and not path.suffix
            ):
                tree.put(tree.root / path.relative_to(root), read(path, 8))
            elif Path(base) == root and npm.NOTICE.fullmatch(name):
                tree.notices[name] = read(path, 1).decode("utf-8", "replace")
    return meta


def stage_wasi(root, notices):
    """A WASI preview1 adapter that shares the worker's in-memory filesystem."""
    version, digest = WASM_UTIL
    url = f"{npm.REGISTRY}@tybys/wasm-util/-/wasm-util-{version}.tgz"
    for path, content in npm.entries(fetch(url, digest)):
        if str(path) == "LICENSE":
            notices["@tybys/wasm-util@" + version] = content.decode()
        elif str(path) == "dist/wasm-util.js":
            (root / "core" / "node-wasi-engine.js").write_bytes(content)
    shutil.copyfile(WEB / "node-wasi.mjs", root / "core" / "node-wasi.mjs")


def stage_tools(root, notices, native=False):
    """Only these checksum-pinned tooling files may be loaded as host JavaScript."""
    from .engines import ENGINES

    esbuild = ENGINES["esbuild"]
    wanted = {
        "lib/main.js",
        "bin/esbuild",
        "esbuild.wasm",
        "wasm_exec.js",
        "wasm_exec_node.js",
        "package.json",
    }
    if native:
        url = f"{npm.REGISTRY}esbuild/-/esbuild-{esbuild.version}.tgz"
        compiler = fetch(url, NATIVE_HOST)
        wanted = {"lib/main.js", "package.json"}
    else:
        compiler = fetch(esbuild.url, esbuild.digest)
    for path, content in npm.entries(compiler):
        if str(path) in wanted:
            local = root / "compiler" / path
            local.parent.mkdir(exist_ok=True, parents=True)
            local.write_bytes(content)
    version, checksum = CORE
    url = f"{npm.REGISTRY}@jspm/core/-/core-{version}.tgz"
    for path, content in npm.entries(fetch(url, checksum)):
        if path.as_posix() == "LICENSE":
            notices["@jspm/core@" + version] = content.decode()
        if path.parts[:2] == ("nodelibs", "browser") and path.suffix == ".js":
            local = root / "core" / path.relative_to("nodelibs/browser")
            local.parent.mkdir(exist_ok=True, parents=True)
            if local.name == "events.js":
                # This pinned JSPM build references an absent iterator helper
                # and uses the wrong parameter when once() handles an error.
                content += b"\nfunction createIterResult(value, done){return {value, done}}\n"
                content = content.replace(
                    b"emitter.removeListener(name, eventListener)",
                    b"emitter.removeListener(event, eventListener)",
                )
            local.write_bytes(content)
    version, digest = WINPATH
    url = f"{npm.REGISTRY}path-browserify-win32/-/path-browserify-win32-{version}.tgz"
    for path, content in npm.entries(fetch(url, digest)):
        if str(path) == "LICENSE":
            notices["path-browserify-win32@" + version] = content.decode()
        elif str(path) == "index.js":
            (root / "core" / "browser-path.cjs").write_bytes(content)
    version, digest = ACORN
    parser_url = f"{npm.REGISTRY}acorn/-/acorn-{version}.tgz"
    for path, content in npm.entries(fetch(parser_url, digest)):
        if str(path) == "dist/acorn.js":
            (root / "parser.cjs").write_bytes(content)
    version, digest = PARSEARGS
    parse_url = f"{npm.REGISTRY}@pkgjs/parseargs/-/parseargs-{version}.tgz"
    for path, content in npm.entries(fetch(parse_url, digest)):
        if str(path) == "LICENSE":
            notices["@pkgjs/parseargs@" + version] = content.decode()
        elif path.suffix == ".js" and (path.parts[0] == "internal" or len(path.parts) == 1):
            local = root / "core" / "parseargs" / path
            local.parent.mkdir(exist_ok=True, parents=True)
            local.write_bytes(content)
    for helper in (
        "node-lines.mjs",
        "node-expat.mjs",
        "node-http.mjs",
        "node-fork.mjs",
        "node-tracing.mjs",
        "node-context.mjs",
        "node-ports.mjs",
        "node-threads.mjs",
        "node-system.mjs",
        "node-glob.mjs",
        "node-v8.mjs",
        "node-vm.mjs",
    ):
        shutil.copyfile(WEB / helper, root / "core" / helper)
    for file in (
        "link.cjs",
        "inspect.cjs",
        "imports.cjs",
        "local-modules.cjs",
        "runtime-graph.cjs",
        "esbuild-service.cjs",
        "node-runtime.mjs",
        "node-clock.mjs",
    ):
        shutil.copyfile(WEB / file, root / file)


def pack_resources(tree):
    """Keep Wasm and sidecar data outside the JS parser. Ship one compressed buffer."""
    index = []
    payload = bytearray()
    for name in sorted(set(tree.resources)):
        path = tree.root / name
        if not path.is_relative_to(tree.root) or ".." in path.parts or path.is_symlink():
            raise ValueError("Invalid runtime data path")
        size = path.stat().st_size
        if len(payload) + size > 32 << 20 or len(index) >= 8192:
            raise ValueError("Runtime data exceeds 32 MiB or 8,192 files")
        index.append(["/app/" + name, len(payload), size])
        payload.extend(path.read_bytes())
    if not index:
        return b""
    # Encode only the file table as JSON. The payload contains raw bytes,
    # including resources discovered by the static linker.
    header = json.dumps(index, separators=(",", ":")).encode()
    return len(header).to_bytes(4, "little") + header + payload


def brotli_resource(tree):
    """Ship the codec as compressed sidecar data, outside the JS parser."""
    import zstandard

    digest = "8ac8e730141af213df2d827239b249c6f08614285d0ba69055a9154f17a6e2c6"
    data = zstandard.ZstdDecompressor().decompress(
        (WEB.parent / "vendor/brotli-1.2.1.wasm.zst").read_bytes(), max_output_size=1 << 20
    )
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError("Brotli runtime integrity check failed")
    name = ".runtime/brotli.wasm"
    if (tree.root / name).exists():
        raise ValueError(f"Reserved codec location: {name}")
    tree.put(tree.root / name, data)
    tree.resources.append(name)
    tree.notices["Brotli 1.2.1"] = (WEB.parent / "licenses/brotli.txt").read_text("utf8")


def compile_program(tree, entries, warnings, *, codegen=False, modules=()):
    node = shutil.which("node")
    if not node:
        raise ValueError("JavaScript builds need Node.js 20+ on the builder only")
    work = tree.root.parent
    native = os.getenv("PY2PAGE_ESBUILD")
    if native and not (Path(native).is_absolute() and Path(native).is_file()):
        raise ValueError("PY2PAGE_ESBUILD needs the absolute path to a trusted esbuild executable")
    stage_tools(work, tree.notices, bool(native))
    if tree.uses_wasi:
        stage_wasi(work, tree.notices)
    if tree.uses_brotli:
        shutil.copyfile(WEB / "node-brotli.mjs", work / "core/node-brotli.mjs")
    (work / "commands.json").write_text(json.dumps(entries), "utf8")
    (work / "modules.json").write_text(json.dumps(sorted(modules)), "utf8")
    # Use a clean environment, never NODE_OPTIONS, .npmrc, package hooks or local plugins.
    env = {k: os.environ[k] for k in ("SYSTEMROOT", "TMPDIR", "TEMP", "TMP") if k in os.environ}
    env["PATH"] = str(Path(node).resolve().parent)
    if native:
        env["ESBUILD_BINARY_PATH"] = native
    try:
        job = subprocess.run(
            [
                str(Path(node).resolve()),
                "link.cjs",
                "registry" if tree.published else "local",
                "codegen" if codegen else "static",
                "loader" if tree.uses_module_loader else "basic",
            ],
            env=env,
            cwd=work,
            timeout=240,
            capture_output=True,
        )
    except subprocess.TimeoutExpired as exc:
        raise ValueError("JavaScript bundling exceeded 240 seconds") from exc
    if job.returncode:
        error = job.stderr.decode("utf8", "replace").strip()
        raise ValueError("Cannot bundle this JavaScript command. " + error[:1200])
    summary = json.loads((work / "compiled.json").read_text("utf8"))
    if summary.get("brotli"):
        brotli_resource(tree)
    tree.resources.extend(summary["sourceFiles"])
    warnings.extend(summary["warnings"])
    return read(work / "bundle.mjs", 24), summary


def script_options(rows):
    """Prefer a working example when several subcommands reuse an option differently."""
    parsed = {}
    conflicts = set()
    for signature, help_text in rows:
        if not (option := parse_row(signature, "Options", help_text)):
            continue
        option["declared"] = True
        if option.get("optional"):
            option["optionalOperand"] = True
        for alias in option["aliases"]:
            if alias in parsed and parsed[alias] != option:
                conflicts.add(alias)
            parsed[alias] = option
    return [
        opt
        for key, opt in parsed.items()
        if key == opt["flag"] and not conflicts.intersection(opt["aliases"])
    ]


def output_slots(details):
    """Only use explicit output labels on a single list of positional arguments."""
    positions = details.get("positions", [])
    if len({p["name"] for p in positions}) != len(positions):
        return []
    return [
        i
        for i, p in enumerate(positions, 1)
        if re.match(r"^(?:output|dest(?:ination)?|out)(?:file|path|\b|_)", p["name"], re.I)
        or re.match(r"^(?:output|destination)\b", p["help"], re.I)
    ]


def multi_bin_tasks(cfg, records, entries, details, options, warnings):
    """Infer each binary independently. Restore example order before assigning shared inputs."""
    groups = {name: [] for name in entries}
    for index, item in enumerate(records):
        command = shlex.split(item["command"])[0]
        groups[command].append((index, item))
    tasks = [None] * len(records)
    for command, examples in groups.items():
        info = details.get(command, {})
        choices = options if "help_file" in cfg else script_options(info.get("options", []))
        local = dict(cfg, _output_slots=output_slots(info), _written_args=info.get("writes", []))
        batch = plan_tasks(local, [r for _, r in examples], command, choices, warnings)
        for (index, item), task in zip(examples, batch, strict=True):
            task["id"] = f"task-{index + 1}"
            pair = conversion_pair(command)
            if pair and set(pair) <= FORMATS:
                src, dst = pair
                task["title"] = task["title"] or f"{src.upper()} → {dst.upper()}"
                if not (item.get("stdout") or cfg.get("stdout")) and task["stdout"] == "output.txt":
                    task["stdout"] = "output." + dst
            if not cfg.get("sample") or len(cfg["sample"]) > 1:
                task["_readsStdin"] = info.get("readsStdin", True)
            tasks[index] = task
    return tasks


def command_names(sources):
    """Only infer verbs from the command's own linked implementation files."""
    for name in sources:
        path = PurePosixPath(name)
        if (
            "node_modules" not in path.parts
            and path.suffix in npm.SOURCE
            and path.parent.name in {"commands", "cmds", "subcommands"}
            and re.fullmatch(r"[a-z][a-z0-9-]+", path.stem)
            and path.stem not in ("index", "common", "utils", "base", "helpers")
        ):
            yield path.stem


def javascript_app(cfg, mode, *, compile_now):
    if extra := set(cfg) - ALLOWED:
        raise ValueError(f"Unsupported JavaScript options: {', '.join(sorted(extra))}")
    if mode not in ("compact", "offline"):
        raise ValueError("JavaScript apps support --offline or --compact")
    timeout = cfg.get("timeout", 30)
    if (
        cfg.get("language", "en") not in ("en", "zh")
        or type(timeout) is not int
        or not 1 <= timeout <= 600
    ):
        raise ValueError("Use en or zh and a timeout of 1 to 600 seconds")
    if "stdin" in cfg and not isinstance(cfg["stdin"], bool):
        raise ValueError("stdin must be true or false")
    path = cfg.get("script")
    if bool(path) == bool(cfg.get("npm")):
        raise ValueError("Choose one JavaScript entry or --npm NAME")
    single = path if path and path.suffix in npm.SOURCE else None
    records = examples(cfg, single)
    hint = (shlex.split(records[0]["command"]) or [None])[0] if records else None
    protected = [*cfg.get("sample", []), *cfg.get("include", [])]
    warnings, options = [], []
    direct = npm.overrides(cfg.get("dependencies", []))
    if direct:
        warnings.append("Explicit npm dependencies: " + ", ".join(cfg["dependencies"]))
    public_env = public_environment(cfg.get("public_env", {}))
    if public_env:
        warnings.append("Embedded public settings: " + ", ".join(sorted(public_env)))
    if not isinstance(cfg.get("auto_deps", True), bool):
        raise ValueError("auto_deps must be true or false")
    if not isinstance(cfg.get("merge_stderr", False), bool):
        raise ValueError("merge_stderr must be true or false")
    if not isinstance(cfg.get("js_codegen", False), bool):
        raise ValueError("js_codegen must be true or false")
    if cfg.get("js_codegen"):
        warnings.append(
            "Dynamic JavaScript evaluation enabled. Only open trusted input and templates. "
            "The offline page still disallows network connections."
        )
    if path:
        protected.append(path)
    if "help_file" in cfg:
        help_text = read(cfg["help_file"], 2).decode("utf8")
        options, ambiguous = declarations(help_text)
        cfg = dict(cfg, _usage=usage_patterns(help_text))
        protected.append(cfg["help_file"])
        if ambiguous:
            warnings.append("Ambiguous declarations: " + ", ".join(ambiguous))
    with tempfile.TemporaryDirectory(prefix="py2page-js-") as temp:
        tree = npm.Tree(Path(temp) / "program")
        if single:
            if "bin" in cfg:
                raise ValueError("Use --bin with a package.json project or --npm")
            command = entry = safe_path(path.name)
            stage_script(tree, path, cfg.get("include", []))
            meta = {}
        else:
            if cfg.get("include"):
                raise ValueError("Use --include with a single JavaScript entry")
            if path:
                meta = stage_project(tree, path.parent if path.name == "package.json" else path)
            else:
                name, version = npm.parse_spec(cfg["npm"])
                meta = tree.package(tree.root, name, version)
            command, entry = choose_bin(
                meta,
                cfg.get("bin"),
                hint,
                samples=[]
                if cfg.get("stdin")
                else [p.name for p in cfg.get("sample", []) if p.is_file()],
                warnings=warnings,
            )
        entries = {command: entry}
        for record in records:
            name = shlex.split(record["command"])[0]
            if name in entries:
                continue
            if single or cfg.get("bin"):
                raise ValueError(f"Start each example with {command}")
            entries[name] = choose_bin(meta, name)[1]
        for item in entries.values():
            if not (tree.root / item).is_file():
                raise ValueError(f"Missing {item}. Supply the package's JS or TS entry point")
        if not records and not cfg.get("stdin") and len(cfg.get("sample", [])) == 1:
            sample = cfg["sample"][0]
            if sample.is_file():
                records = [dict(command=shlex.join([command, sample.name]))]
                warnings.append(
                    "Using the sample as a file argument. Use --stdin to feed its text instead."
                )
        if "notice" in cfg:
            tree.notices[command + " · license"] = read(cfg["notice"], 1).decode("utf8")
            protected.append(cfg["notice"])
        elif path and not tree.notices:
            warnings.append("Review redistribution rights or supply --notice FILE.")
        clean = {k: v for k, v in cfg.items() if k not in ("examples", "example")}
        if tree.published:
            from .js_launchers import dispatch

            for name, item in entries.items():
                target, verbs = dispatch(tree, name, item, records)
                if target != item:
                    entries[name] = target
                    clean.setdefault("_subcommands", set()).update(verbs)
                    warnings.append(
                        f"Linked the JavaScript entry behind {name}. Shell setup and shell commands are unavailable."
                    )
        version = str(meta.get("version") or "local")
        engine = dict(
            version=version,
            abi="javascript",
            package=meta.get("name") or command,
            url=path.name if path else npm.REGISTRY + meta["name"] + "/" + version,
            sha256=None,
            note=f"Browser JavaScript · @jspm/core {CORE[0]} · in-memory files",
            label=command if single else f"{command} {version}",
            jsCodegen=cfg.get("js_codegen", False),
        )
        if tree.published and engine["jsCodegen"]:
            from .js_launchers import file_runner

            if loader := file_runner(tree, meta, entries, records):
                engine["loader"] = loader
                engine["note"] += f" · {loader}"
                warnings.append(
                    f"Running the selected file through {loader}. No watch mode, Node flags or ESM loader."
                )
        core = {"assets": {}, "notices": tree.notices}
        sources = sorted(set(entries.values()))
        details = {}
        if len(entries) > 1:
            clean.setdefault(
                "title", conversion_title(entries, FORMATS) or meta.get("name") or command
            )
            engine.update(commands=list(entries), label=f"{clean['title']} {version}")
        if compile_now:
            if tree.published and engine["jsCodegen"] and cfg.get("auto_deps", True):
                if pin := npm.browser_compiler(meta, direct):
                    direct["esbuild"] = "npm:esbuild-wasm@" + pin
                    warnings.append(
                        f"Using the browser build of esbuild {pin} for the declared compiler dependency."
                    )
            try:
                tree.install(meta, direct=direct)
            except npm.ArchiveLimit as error:
                if cfg.get("npm"):
                    error.browser_root = (meta["name"], version)
                raise
            # Node launchers can canonicalize or read process.argv[1]. Retain
            # short bin scripts in the virtual app tree, never the host path.
            for item in sources:
                if (tree.root / item).stat().st_size <= 32 << 10 and item not in tree.resources:
                    tree.resources.append(item)
            module, summary = compile_program(
                tree, entries, warnings, codegen=engine["jsCodegen"], modules=direct
            )
            if cfg.get("npm") and len(entries) == 1 and cfg.get("auto_deps", True):
                if peer := npm.native_peer(meta, tree.packages, direct):
                    engine["nativePeer"] = peer
                dependency = npm.launcher_requirement(
                    meta, summary.get("missingAtStartup", []), direct
                )
                if dependency:
                    engine["launcherDependency"] = dependency
                    warnings.append(
                        "The launcher exits without "
                        + dependency["name"]
                        + ". Verify the sample with --adapt to try its declared CLI dependency."
                    )
            resources = pack_resources(tree)
            if resources:
                core["assets"]["resources"] = resources
                engine["resourceSha256"] = hashlib.sha256(resources).hexdigest()
            sources = summary["sources"]
            details = summary["commands"]
            if len(entries) == 1:
                clean.setdefault("_subcommands", set()).update(command_names(sources))
                clean["_output_slots"] = output_slots(details[command])
                clean["_written_args"] = details[command].get("writes", [])
                if "help_file" not in cfg:
                    options = script_options(details[command]["options"])
                if (not cfg.get("sample") or len(cfg["sample"]) > 1) and not details[command][
                    "readsStdin"
                ]:
                    clean.setdefault("stdin", False)
            engine["sha256"] = hashlib.sha256(module).hexdigest()
            core["assets"]["module"] = module
        else:
            warnings.append("Use check --compile to resolve npm dependencies and test the bundle.")
        tasks = None
        if len(entries) > 1:
            tasks = multi_bin_tasks(clean, records, entries, details, options, warnings)
        app = command_app(
            clean, mode, records, timeout, command, options, warnings, engine, core, tasks=tasks
        )
        for task in app.spec.get("tasks", [app.spec]):
            if public_env:
                task["entry"]["publicEnv"] = public_env
            if cfg.get("merge_stderr"):
                task["entry"]["mergeStderr"] = True
        app.spec["sources"] = sources
        app.spec["resources"] = sorted(set(tree.resources))
        engine["packages"] = tree.packages
        app.spec["compiler"] = dict(
            language="TypeScript"
            if PurePosixPath(entry).suffix in (".ts", ".cts", ".mts", ".tsx")
            else "JavaScript",
            compiled=compile_now,
            target="Web Worker",
            binary=command,
        )
        return [app], protected, app.spec
