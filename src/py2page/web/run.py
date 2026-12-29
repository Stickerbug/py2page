"""Inside Pyodide only. Start in an isolated workspace and retain both files and logs."""

import hashlib
import importlib
import io
import json
import os
import runpy
import sys
import traceback
import zipfile
from contextlib import ExitStack, contextmanager, redirect_stderr, redirect_stdout
from pathlib import Path

LIMIT = 32 * 1024 * 1024
WORK = Path("/work")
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
def streams(text, *, binary=False):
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
        yield stdin, Buffer(1, root / "stdout"), Buffer(2, root / "stderr")


def snapshot():
    files = {}
    total = 0
    for base, dirs, names in os.walk(WORK):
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
    if entry["kind"] == "media":
        import media_adapter

        return media_adapter.invoke(target)
    if entry["kind"] == "console":
        module, name = target.split(":")
        func = importlib.import_module(module)
        for part in name.split("."):
            func = getattr(func, part)
        raise SystemExit(func())
    if entry["kind"] == "module":
        runpy.run_module(target, run_name="__main__", alter_sys=True)
    else:
        sys.path.insert(0, str(Path(target).parent))
        runpy.run_path(target, run_name="__main__")


def finish_command(status):
    # A hard Emscripten exit tears down the worker before it can return its
    # files. Unwind to the same boundary as sys.exit instead. Python finally
    # blocks can run, unlike in a native process killed with os._exit.
    raise SystemExit(status)


def execute(payload):
    cfg = json.loads(payload)
    os.chdir(WORK)
    sys.dont_write_bytecode = True
    sys.path[:] = ["/src", "/pkgs", *(s for s in sys.path if s not in ("", "/work"))]
    sys.argv = cfg["argv"]
    os._exit = finish_command
    if "posix" in sys.modules:
        sys.modules["posix"]._exit = finish_command
    os.environ.update(NO_COLOR="1", TERM="dumb")
    os.environ.update(cfg["entry"].get("publicEnv", {}))
    if cfg["entry"].get("taskOnly"):
        globals()["install_limited_apis"]()
    if cfg["entry"].get("serialThreads"):
        globals()["install_serial_threads"]()
    if cfg.get("helpers"):
        globals()["install_helpers"](cfg["helpers"], globals()["_browser_child"], cfg["entry"])
    with streams(cfg["stdin"], binary=cfg.get("child")) as (stdin, out, err):
        return run(cfg, stdin, out, err)


def run(cfg, stdin, out, err):
    before = snapshot()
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
        after = snapshot()
        return json.dumps(
            dict(
                rc=1 if trace else rc,
                trace=trace,
                files=[str(p.relative_to(WORK)) for p in after if before.get(p) != after[p]],
                removed=[str(p.relative_to(WORK)) for p in before.keys() - after.keys()],
            )
        )
    if trace:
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

    for path, digest in snapshot().items():
        if before.get(path) != digest:
            emit(str(path.relative_to(WORK)), path.read_bytes())
    if not files:
        if output:
            emit(cfg["stdout"], output)
        elif errors:
            emit("diagnostics.txt", err.getvalue())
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
