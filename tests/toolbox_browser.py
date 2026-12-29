"""Switch between offline runtimes, replace a sample and verify the downloaded bytes."""

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

from py2page.verify import downloads

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "build" / "mixed-tools.html"


def cli(*args, error=""):
    run = subprocess.run(
        [sys.executable, "-m", "py2page", *args, "--json"],
        capture_output=True,
        text=True,
        cwd=ROOT,
        check=False,
    )
    if error:
        assert run.returncode and error in run.stdout + run.stderr, (run.stdout + run.stderr)[-400:]
    else:
        assert not run.returncode, (run.stdout + run.stderr)[-500:]
        return json.loads(run.stdout)


def verify_bundle():
    spec = cli(
        "bundle",
        "--demo",
        "pysubs2",
        "--demo",
        "marked",
        "--demo",
        "pyflakes",
        "--tool",
        "jq",
        "--verify",
        "--task",
        "all",
        "--language",
        "zh",
        "-o",
        OUT,
    )
    tools = spec["verification"]["tools"]
    assert [r["tool"] for r in tools] == ["python-pysubs2", "npm-marked", "python-pyflakes", "jq"]
    assert not any(r["requests"] for r in tools)
    assert [x["exit_code"] for row in tools for x in row["tasks"]] == [0, 0, 1, 0, 0, 0]
    assert "转换" in spec["tools"][0]["action"]
    result = cli("verify", OUT, "--tool", "npm-marked", "--expect", "<h1>Offline</h1>")
    assert result["status"] == "verified" and result["tool"] == "npm-marked"
    cli("verify", OUT, "--tool", "missing", error="Unknown tool")
    digest = hashlib.sha256(OUT.read_bytes()).digest()
    cli(
        "bundle",
        "--tool",
        "jq",
        "--verify",
        "--expect-file",
        "never.txt",
        "-o",
        OUT,
        error="Expected file missing",
    )
    assert hashlib.sha256(OUT.read_bytes()).digest() == digest
    single = OUT.with_name("single-tool.html")
    cli("bundle", "--tool", "jq", "-o", single)
    result = cli("verify", single, "--tool", "jq", "--expect-file", "result.txt")
    assert result["tool"] == "jq"


def check_page(page):
    page.goto(OUT.as_uri())
    picker = page.locator("#tool-picker")
    order = ["python-pysubs2", "npm-marked", "jq", "python-pysubs2"]
    for index, name in enumerate(order):
        if index:
            with page.expect_event("load"):
                picker.select_option(name)
        page.locator("#run:enabled").wait_for()
        assert picker.input_value() == name == page.evaluate("spec.id")
        assert not page.locator("script[data-asset]").count()
        assert page.evaluate("!bundle.catalog && !bundle.slots")
        assert page.evaluate("Object.hasOwn(bundle.assets, 'pyodide.mjs')") == name.startswith(
            "python-"
        )
        if name != "jq":
            assert not page.locator("#save").is_visible()
            assert not page.evaluate("currentResult")
        if index == 0:
            page.locator("#form input[type=file]").first.set_input_files(
                {
                    "name": "custom.srt",
                    "mimeType": "text/plain",
                    "buffer": b"1\n00:00:01,200 --> 00:00:04,000\nStudio 43\n\n",
                }
            )
            page.locator("#form").get_by_text("custom.srt", exact=True).wait_for()
            page.locator("#form input[type=number]").first.fill("2")
        for width in (320, 390, 1250):
            page.set_viewport_size({"width": width, "height": 844})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (
                name,
                width,
            )
        if not page.evaluate("!!spec.autorun"):
            page.locator("#run").click()
        page.locator("#run:enabled").wait_for()
        paths = page.evaluate("currentResult?.files.map(f => f.name)")
        assert paths, page.locator("#log").inner_text()[-160:]
        result = downloads(page, paths)
        if index == 0:
            assert b"00:00:03.200" in result["custom.vtt"] and b"Studio 43" in result["custom.vtt"]
        elif index == 1:
            assert b"<h1>Offline</h1>" in result["output.html"]
        elif index == 2:
            assert result["result.txt"]
        else:
            assert b"00:00:02.000" in result["demo.vtt"] and b"Winter" in result["demo.vtt"]
        print(f"PASS {name} → {', '.join(paths)}", flush=True)


if __name__ == "__main__":
    verify_bundle()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.environ.get("CHROMIUM"))
        p = browser.new_page(offline=True, service_workers="block", color_scheme="dark")
        p.set_default_timeout(30000)
        issues = []
        p.on("pageerror", lambda exc: issues.append(str(exc)[:120]))
        p.on(
            "request",
            lambda r: issues.append(r.url[:80]) if r.url.startswith(("http:", "https:")) else None,
        )
        check_page(p)
        browser.close()
        assert not issues, issues
