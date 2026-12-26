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
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

LIMIT = 32 * 1024 * 1024
WORK = Path("/work")
RESULT = Path("/__results")


class Buffer(io.BytesIO):
    def write(self, data):
        if self.tell() + len(data) > LIMIT:
            raise ValueError("Console output exceeds 32 MiB")
        return super().write(data)

    def close(self):
        # Some CLIs close the wrapper for stdout themselves.
        pass


def snapshot():
    files = {}
    total = 0
    for base, dirs, names in os.walk(WORK):
        dirs[:] = [d for d in dirs if d not in ("__pycache__", ".cache")]
        if len(Path(base).parts) > 12:
            raise ValueError("Directory nesting limit exceeded")
        for name in sorted(names):
            file = Path(base) / name
            if file.is_symlink() or not file.is_file():
                continue
            total += file.stat().st_size
            if total > LIMIT * 3 or len(files) >= 512:
                raise ValueError("Too many or too large workspace files")
            with file.open("rb") as source:
                files[file] = hashlib.file_digest(source, "sha256").digest()
    return files


def invoke(entry):
    target = entry["target"]
    if entry["kind"] == "console":
        module, name = target.split(":")
        func = importlib.import_module(module)
        for part in name.split("."):
            func = getattr(func, part)
        raise SystemExit(func())
    if entry["kind"] == "module":
        runpy.run_module(target, run_name="__main__", alter_sys=True)
    else:
        runpy.run_path(target, run_name="__main__")


def execute(payload):
    cfg = json.loads(payload)
    os.chdir(WORK)
    sys.dont_write_bytecode = True
    sys.path[:] = ["/src", "/pkgs", *(s for s in sys.path if s not in ("", "/work"))]
    sys.argv = cfg["argv"]
    os.environ.update(NO_COLOR="1", TERM="dumb")
    sys.stdin = io.TextIOWrapper(io.BytesIO(cfg["stdin"].encode()), encoding="utf8")
    out, err = Buffer(), Buffer()
    before = snapshot()
    rc, trace = 0, ""
    stdout = io.TextIOWrapper(out, encoding="utf8", write_through=True)
    stderr = io.TextIOWrapper(err, encoding="utf8", write_through=True)
    with redirect_stdout(stdout), redirect_stderr(stderr):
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
    output = out.getvalue()
    errors = err.getvalue().decode("utf8", "replace")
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
        if total > LIMIT or len(files) >= 128:
            raise ValueError("More than 128 results or 32 MiB of output")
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
    if len(files) > 1:
        with zipfile.ZipFile(RESULT / "all", "w", compression=zipfile.ZIP_DEFLATED) as bundle:
            for i, name in enumerate(files):
                bundle.write(RESULT / str(i), name)
    return json.dumps(
        dict(
            files=files,
            rc=rc,
            logs=(errors[:16000] + "\n" + output[:16000].decode("utf8", "replace")).strip(),
        )
    )
