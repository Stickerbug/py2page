"""Inside Pyodide only. Start in an isolated workspace and retain both files and logs."""

import hashlib
import importlib
import io
import json
import os
import runpy
import sys
import traceback
import types
import zipfile
from contextlib import ExitStack, contextmanager, redirect_stderr, redirect_stdout
from pathlib import Path

LIMIT = 32 * 1024 * 1024
WORK = Path("/work")
SCRATCH = Path("/__job")
RESULT = Path("/__results")


class Buffer(io.FileIO):
    """Share a real MEMFS descriptor between print(), .buffer and os.write."""

    def __init__(self, fd, path):
        super().__init__(fd, "wb", closefd=False)
        self.path = path

    def write(self, data):
        if self.tell() + len(data) > LIMIT:
            raise ValueError("Console output exceeds 32 MiB")
        return super().write(data)

    def close(self):
        # Some CLIs close the wrapper for stdout themselves.
        pass

    def getvalue(self):
        if self.path.stat().st_size > LIMIT:
            raise ValueError("Console output exceeds 32 MiB")
        return self.path.read_bytes()


@contextmanager
def streams(text, *, binary=False, merge_stderr=False):
    # A fresh Worker owns these files. Keep them outside the downloadable workspace.
    root = Path("/__streams")
    root.mkdir()
    if binary:
        import base64

        (root / "stdin").write_bytes(base64.b64decode(text))
    else:
        (root / "stdin").write_bytes(text.encode())
    with ExitStack() as stack:
        for fd, name in enumerate(("stdin", "stdout", "stderr")):
            original = os.dup(fd)
            stack.callback(os.close, original)
            stack.callback(os.dup2, original, fd)
            stream = stack.enter_context((root / name).open("rb" if not fd else "wb"))
            os.dup2(stream.fileno(), fd)
        # A CLI may detach the text layer and re-wrap stdin in its own encoding.
        # Closing a detached TextIOWrapper would mask a successful conversion.
        reader = stack.enter_context(open(0, "rb", closefd=False))
        stdin = io.TextIOWrapper(reader, encoding="utf-8")
        if merge_stderr:
            os.dup2(1, 2)
        yield stdin, Buffer(1, root / "stdout"), Buffer(2, root / "stderr")


def shared_path(path):
    # Workspace names stay relative for WASI tools. Only a Python child
    # receives the job's private temporary directory, in a separate namespace.
    return str(path.relative_to(WORK)) if path.is_relative_to(WORK) else str(path)


def shared_snapshot(directories=None):
    return snapshot(directories) | snapshot(directories, SCRATCH)


def snapshot(directories=None, root=WORK):
    files = {}
    total = 0
    for base, dirs, names in os.walk(root):
        dirs[:] = [
            d
            for d in dirs
            if d
            not in (
                "__pycache__",
                ".cache",
                ".pytest_cache",
                ".mypy_cache",
                ".ruff_cache",
                ".hypothesis",
            )
        ]
        if len(Path(base).parts) > 34:
            raise ValueError("Directory nesting limit exceeded")
        if directories is not None and Path(base) != root:
            directories.add(shared_path(Path(base)))
            if len(directories) > 1024:
                raise ValueError("Too many directories for a child command")
        for name in sorted(names):
            file = Path(base) / name
            if file.is_symlink() or not file.is_file():
                continue
            total += file.stat().st_size
            if total > LIMIT * 3 or len(files) >= 2048:
                raise ValueError("Too many or too large workspace files")
            with file.open("rb") as source:
                files[file] = hashlib.file_digest(source, "sha256").digest()
    return files


def invoke(entry):
    target = entry["target"]
    if entry["kind"] == "git":
        return globals()["query_git"](sys.argv[1:])
    if entry["kind"] == "media":
        import media_adapter

        return media_adapter.invoke(target)
    if entry["kind"] == "console":
        module, name = target.split(":")
        func = importlib.import_module(module)
        for part in name.split("."):
            func = getattr(func, part)
        # Console installers invoke the callable from a top-level launcher.
        # A function frame silently bypasses argument parsing in CLIs that
        # distinguish a script launch from an ordinary Python call.
        launcher = types.ModuleType("__main__")
        launcher.__file__ = str(Path("/__bin") / Path(sys.argv[0]).name)
        launcher.entry_point = func
        previous = sys.modules.get("__main__")
        sys.modules["__main__"] = launcher
        try:
            code = compile("raise SystemExit(entry_point())", launcher.__file__, "exec")
            exec(code, launcher.__dict__)
        finally:
            if previous is not None:
                sys.modules["__main__"] = previous
            else:
                sys.modules.pop("__main__", None)
    if entry["kind"] == "module":
        runpy.run_module(target, run_name="__main__", alter_sys=True)
    else:
        sys.path.insert(0, str(Path(target).parent))
        initial = {"open": globals()["legacy_open"]} if entry.get("legacyScript") else None
        runpy.run_path(target, init_globals=initial, run_name="__main__")


def finish_command(status):
    # A hard Emscripten exit tears down the worker before it can return its
    # files. Unwind to the same boundary as sys.exit instead. Python finally
    # blocks can run, unlike in a native process killed with os._exit.
    raise SystemExit(status)


def install_wheel_data(packages, prefix):
    """Expose PEP 427 import roots and shared data without running installer hooks.

    The validated archives are already under /pkgs. Leave script entry paths
    there. Only map share/ into the private interpreter prefix, never arbitrary
    wheel destinations, headers or executables.
    """
    extra = []
    if not packages.is_dir():
        return extra
    for data in sorted(packages.glob("*.data")):
        for kind in ("purelib", "platlib"):
            if (data / kind).is_dir():
                extra.append(str(data / kind))
        source = data / "data/share"
        if not source.is_dir():
            continue
        for folder, _, names in os.walk(source):
            directory = prefix / "share" / Path(folder).relative_to(source)
            directory.mkdir(exist_ok=True, parents=True)
            for name in names:
                target = directory / name
                path = Path(folder) / name
                if not target.exists():
                    target.symlink_to(path)
                elif not target.is_file() or target.read_bytes() != path.read_bytes():
                    raise ValueError(f"Conflicting shared wheel data: {target}")
    return extra


def execute(payload):
    cfg = json.loads(payload)
    os.chdir(WORK)
    sys.dont_write_bytecode = True
    sys.path[:] = ["/src", "/pkgs", *(s for s in sys.path if s not in ("", "/work"))]
    if sys.platform == "emscripten":
        sys.path[2:2] = install_wheel_data(Path("/pkgs"), Path(sys.prefix))
    sys.argv = cfg["argv"]
    os._exit = finish_command
    if "posix" in sys.modules:
        sys.modules["posix"]._exit = finish_command
    os.environ.update(NO_COLOR="1", TERM="dumb")
    os.environ.update(cfg["entry"].get("publicEnv", {}))
    if cfg.get("child") or cfg.get("helpers"):
        SCRATCH.mkdir(exist_ok=True)
    if cfg.get("child") and cfg.get("environment") is not None:
        for name in cfg["directories"]:
            path = (WORK / name).resolve()
            if not path.is_relative_to((SCRATCH if name.startswith("/__job/") else WORK)):
                raise ValueError("Invalid workspace directory")
            path.mkdir(parents=True, exist_ok=True)
        directory = Path(cfg["directory"]).resolve()
        if not (directory.is_relative_to(WORK) or directory.is_relative_to(SCRATCH)):
            raise ValueError("Invalid child directory")
        directory.mkdir(parents=True, exist_ok=True)
        os.chdir(directory)
        os.environ.clear()
        os.environ.update(cfg["environment"])
    # Emscripten has no system user installation. Give site.getuserbase()
    # an actual private directory in the disposable worker, never a host path.
    if sys.platform == "emscripten":
        base = os.path.expanduser("~/.local")
        os.makedirs(os.path.join(base, "bin"), exist_ok=True)
        os.environ.setdefault("PYTHONUSERBASE", base)
    if "install_layout" in globals() and Path("/usr/lib/liblayout.so").is_file():
        globals()["install_layout"]()
    if "_ort" in globals():
        globals()["install_onnx"](globals()["_ort"], globals()["_ort_version"])
    if cfg["entry"].get("taskOnly"):
        globals()["install_limited_apis"]()
        if cfg["entry"].get("notebookTypes"):
            globals()["install_notebook_types"]()
            if cfg["entry"].get("notebookKernel"):
                globals()["install_notebook_kernel"]()
    threads = cfg["entry"].get("serialThreads")
    pool = cfg["entry"].get("serialPool")
    if threads or pool:
        globals()["install_serial_threads"](threads, pool)
    if cfg.get("helpers"):
        globals()["install_helpers"](cfg["helpers"], globals()["_browser_child"], cfg["entry"])
    merge = not cfg.get("child") and cfg["entry"].get("mergeStderr")
    with streams(cfg["stdin"], binary=cfg.get("child"), merge_stderr=merge) as (stdin, out, err):
        return run(cfg, stdin, out, err)


def run(cfg, stdin, out, err):
    before = shared_snapshot() if cfg.get("child") else snapshot()
    rc, trace = 0, ""
    stdout = io.TextIOWrapper(out, encoding="utf8", write_through=True)
    stderr = io.TextIOWrapper(err, encoding="utf8", write_through=True)
    # Some CLIs temporarily silence logging and restore the original streams
    # before printing results. Keep those writes inside the same bounded buffers.
    original = sys.__stdin__, sys.__stdout__, sys.__stderr__
    with redirect_stdout(stdout), redirect_stderr(stderr):
        sys.stdin = stdin
        sys.__stdin__, sys.__stdout__, sys.__stderr__ = sys.stdin, stdout, stderr
        try:
            invoke(cfg["entry"])
        except SystemExit as exc:
            if isinstance(exc.code, int):
                rc = int(exc.code)
            elif exc.code is not None:
                rc = 1
                err.write(str(exc.code).encode())
        except BaseException:
            rc, trace = -1, traceback.format_exc()[-6000:]
        finally:
            sys.__stdin__, sys.__stdout__, sys.__stderr__ = original
            sys.stdin = original[0]
    output = out.getvalue()
    errors = err.getvalue().decode("utf8", "replace")
    if cfg.get("child"):
        directories = set()
        after = shared_snapshot(directories)
        previous = set(cfg["directories"])
        return json.dumps(
            dict(
                rc=1 if trace else rc,
                trace=trace,
                createdDirs=sorted(directories - previous),
                removedDirs=sorted(previous - directories, reverse=True),
                files=[shared_path(p) for p in after if before.get(p) != after[p]],
                removed=[shared_path(p) for p in before.keys() - after.keys()],
            )
        )
    if trace:
        if cfg["entry"].get("mergeStderr"):
            errors = output[:16000].decode("utf8", "replace")
        return json.dumps({"error": trace, "logs": errors[:16000]})

    files = []
    RESULT.mkdir()
    total = 0

    def emit(name, data):
        nonlocal total
        if "\\" in name or ":" in name or name.startswith("/") or ".." in name.split("/"):
            raise ValueError("Unsupported output path")
        total += len(data)
        if total > LIMIT or len(files) >= 1024:
            raise ValueError("More than 1,024 results or 32 MiB of output")
        (RESULT / str(len(files))).write_bytes(data)
        files.append(name)

    changed = {
        str(p.relative_to(WORK)): p for p, digest in snapshot().items() if before.get(p) != digest
    }
    # Some tools create hidden cache files even for read-only queries.
    # Preserve them, but keep the requested console result first in that case.
    if all(name.startswith(".") for name in changed):
        if output and cfg["stdout"] not in changed:
            emit(cfg["stdout"], output)
        elif errors and not output and "diagnostics.txt" not in changed:
            emit("diagnostics.txt", err.getvalue())
    for name, path in changed.items():
        emit(name, path.read_bytes())
    # Chromium sanitizes leading dots on individual downloads. Also offer
    # the original name in a ZIP, including single nested paths.
    archive = len(files) > 1 or any("/" in name or name.startswith(".") for name in files)
    if archive:
        with zipfile.ZipFile(RESULT / "all", "w", compression=zipfile.ZIP_DEFLATED) as bundle:
            for i, name in enumerate(files):
                bundle.write(RESULT / str(i), name)
    return json.dumps(
        dict(
            files=files,
            archive=archive,
            rc=rc,
            logs=(errors[:16000] + "\n" + output[:16000].decode("utf8", "replace")).strip(),
        )
    )
