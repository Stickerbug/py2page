"""Exercise two unmodified Go commands using the same WASI host.

See docs/cli.md for the directory layout and toolchain.
"""

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

from engines import BUILD, download
from playwright.sync_api import sync_playwright

ROOT = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path("build/wasi").resolve()
CASES = {
    "gofmt": (
        "greet.go",
        "formatted.go",
        "-s",
        ROOT / "go/bin/gofmt",
        ROOT / "gofmt.wasm",
        ROOT / "go/LICENSE",
    ),
    "shfmt": (
        "hello.sh",
        "formatted.sh",
        "-i 2 -ci",
        ROOT / "gopath/bin/shfmt",
        ROOT / "gopath/bin/wasip1_wasm/shfmt",
        ROOT / "shfmt-notices.txt",
    ),
}


def exercise(browser, name):
    filename, output, options, binary, wasm, notice = CASES[name]
    sample = Path("examples/wasi") / filename
    help_file = BUILD / f"{name}.txt"
    help_result = subprocess.run([binary, "-h"], capture_output=True, timeout=10)
    help_file.write_bytes(help_result.stdout or help_result.stderr)
    path = BUILD / f"{name}.html"
    subprocess.run(
        [
            sys.executable,
            "-m",
            "py2page",
            "build",
            "--wasm",
            wasm,
            "--help-file",
            help_file,
            "-e",
            name + " " + options,
            "--sample",
            sample,
            "--stdout",
            output,
            "--language",
            "zh",
            "--notice",
            notice,
            "--compact",
            "-o",
            path,
        ],
        check=True,
    )
    page = browser.new_page(offline=True, accept_downloads=True)
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on(
        "request",
        lambda r: errors.append(r.url[:120]) if r.url.startswith(("http:", "https:")) else None,
    )
    page.goto(path.as_uri())
    assert page.locator("#command").text_content() == name + " " + options
    checks = []
    for i in range(2):
        if i:
            if name == "gofmt":
                page.locator('input[name="-s"]').uncheck()
                options = ""
            else:
                page.locator('input[name="-i"]').fill("4")
                options = "-i 4 -ci"
        page.locator("#run").click()
        file, body = download(page)
        original = subprocess.run(
            [binary, *options.split()],
            input=sample.read_bytes(),
            capture_output=True,
            check=True,
            timeout=10,
        )
        assert file == output and body == original.stdout, (file, body[:200], original.stdout[:200])
        assert page.evaluate("currentResult.rc") == original.returncode
        checks.append(dict(argv=[name, *options.split()], sha256=hashlib.sha256(body).hexdigest()))
        print("matched", name, options, file, len(body), flush=True)
    assert checks[0]["sha256"] != checks[1]["sha256"]
    page.set_viewport_size(dict(width=360, height=740))
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    assert not errors, errors[:3]
    page.close()
    return dict(
        bytes=path.stat().st_size,
        module_sha256=hashlib.sha256(wasm.read_bytes()).hexdigest(),
        comparison="bytes",
        checks=checks,
    )


def main():
    BUILD.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("CHROME"))
        tools = {name: exercise(browser, name) for name in CASES}
        report = dict(chromium=browser.version, offline=True, requests=0, tools=tools)
        (BUILD / "wasi.json").write_text(json.dumps(report, indent=2) + "\n")
        browser.close()


if __name__ == "__main__":
    main()
