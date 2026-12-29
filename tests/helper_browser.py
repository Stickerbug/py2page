"""Test Python → packaged jq and WASI via the actual offline page, without a host service."""

import os
import subprocess
import sys
import tempfile
from pathlib import Path

from browser import BUILD
from playwright.sync_api import sync_playwright
from task_browser import build

from py2page.verify import observe

GO = b'package main\nfunc main(){println("hello")}\n'

# No host executable or shell is passed through. The guest deliberately uses PATH
# lookup, manually closed pipes, redirected files and nonzero child exit codes.
SCRIPT = r"""
import subprocess as sp
import shutil
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Thread

data = []
with ThreadPoolExecutor(max_workers=2, initializer=data.append, initargs=("start",)) as pool:
    assert list(pool.map(str.upper, ["cat","dog"])) == ["CAT", "DOG"]
    err = pool.submit(int, "false")
    assert isinstance(err.exception(), ValueError)

def stream():
    child.stdin.write('{"name": "樹"}')
    child.stdin.close()
    data.append(child.stdout.read())

with sp.Popen([shutil.which("jq"), "-r", ".name"], stdin=sp.PIPE, stdout=sp.PIPE, text=True) as child:
    task = Thread(target=stream)
    task.start()
    task.join()
    assert not task.is_alive()
    assert child.wait() == 0

assert data == ["start", "樹\n"], data
assert sp.run(["jq", "."], input=b"{", capture_output=True).returncode != 0
Path("lookup.json").write_text('{"city":"Paris"}')
assert sp.check_output(["jq", "-r", "--arg", "key","city", ".[$key]", "lookup.json"]) == b"Paris\n"
Path("lookup.json").unlink()
source = Path("main.go")
stdin = sp.check_output(["gofmt"], input=source.read_bytes())
p = sp.run(["gofmt", "-w", source], capture_output=True, check=True)
assert p.stdout == p.stderr == b""
assert source.read_bytes() == stdin
"""


def main():
    BUILD.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        root = Path(tmp)
        script = root / "format.py"
        script.write_text(SCRIPT, encoding="utf-8")
        go = root / "main.go"
        go.write_bytes(GO)
        if len(sys.argv) > 1:
            wasm = Path(sys.argv[1]).resolve()
        else:
            wasm = root / "gofmt.wasm"
            subprocess.run(
                ["go", "build", "-o", wasm, "cmd/gofmt"],
                check=True,
                env=dict(os.environ, GOOS="wasip1", GOARCH="wasm", GOTOOLCHAIN="local"),
            )
        page, spec = build(
            "packaged-tools",
            "build",
            script,
            "-s",
            go,
            "-e",
            "python format.py main.go",
            "--helper-tool",
            "jq",
            "--helper-wasm",
            wasm,
            "--serial-threads",
            "--compact",
            "--fast-start",
            "--timeout",
            "120",
        )
        tools = spec["helpers"]["tools"]
        assert tools["jq"]["kind"] == "builtin" and tools["gofmt"]["kind"] == "wasi"
        browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM"))
        result = {}
        try:
            files, log = observe(browser, page, result)
            assert result["requests"] == result["rc"] == 0, (result, log)
            assert files == {"main.go": subprocess.check_output(["gofmt"], input=GO)}, files
            print("PASS jq, serial jobs and WASI gofmt match native file bytes", browser.version)
        finally:
            browser.close()


if __name__ == "__main__":
    main()
