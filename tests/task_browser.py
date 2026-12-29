"""Exercise task changes, cache isolation and argv using the public CLI in Chromium."""

import csv
import io
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from browser import BUILD, download
from playwright.sync_api import sync_playwright


def build(name, *args):
    path = BUILD / f"{name}.html"
    result = subprocess.check_output([sys.executable, "-m", "py2page", *args, "-o", path, "--json"])
    return path, json.loads(result)


def csv_tasks(p):
    path, spec = build("csv-tasks", "demo", "--tasks", "--compact", "--zip", "--fast-start")
    assert [t["title"] for t in spec["tasks"]] == ["Sort", "Filter", "Summary"]
    p.goto(path.as_uri())
    tabs = p.get_by_role("tab")
    assert tabs.count() == 3 and p.locator("datalist option").count() == 5
    p.locator("#run").click()
    filename, data = download(p)
    assert filename == "sorted.csv"
    rows = list(csv.DictReader(io.StringIO(data.decode())))
    assert len(rows) == 12 and rows[0]["Sales"] == "450.00" and rows[-1]["Sales"] == "70.00"
    p.mouse.move(0, 0)
    p.screenshot(path=BUILD / "csv-tasks.png", full_page=True)
    p.locator('[name="--order"]').select_option("ascending")
    # Change input, then use it in two other commands without another upload.
    p.locator("input[type=file]").set_input_files(
        {
            "name": "local.csv",
            "mimeType": "text/csv",
            "buffer": b"Region,Sales,Class\nWest,400,X\nWest,5,Y\nEast,20,Z\n",
        }
    )
    p.get_by_text("local.csv", exact=True).first.wait_for()
    assert p.locator("datalist option").count() == 3
    tabs.first.press("ArrowRight")
    assert p.locator("#save").is_hidden() and "filter" in p.locator("#command").text_content()
    assert p.locator('[name="--column"]').input_value() == "Region"
    p.locator("#run").click()
    filename, data = download(p)
    assert filename == "selected.csv" and data.splitlines() == [
        b"Region,Sales,Class",
        b"West,400,X",
        b"West,5,Y",
    ]
    tabs.last.click()
    assert "summary" in p.locator("#command").text_content()
    p.locator("#run").click()
    filename, data = download(p)
    assert filename == "totals.csv" and data.splitlines() == [
        b"Region,Total Sales",
        b"East,20",
        b"West,405",
    ]
    tabs.first.click()
    assert p.locator('[name="--order"]').input_value() == "ascending"
    assert p.get_by_text("local.csv", exact=True).first.is_visible()
    p.locator("#reset").click()
    assert p.locator('[name="--order"]').input_value() == "descending"
    assert p.get_by_text("orders.csv", exact=True).first.is_visible()
    for width in (768, 390, 320):
        p.set_viewport_size({"width": width, "height": 840})
        assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
        if width == 390:
            p.locator("#theme").click()
            p.screenshot(path=BUILD / "csv-tasks-mobile.png", full_page=True)
            p.locator("#theme").click()
    print("PASS CSV sort, filter, summary and task-local drafts", flush=True)


def isolation(p):
    with tempfile.TemporaryDirectory(dir=BUILD) as temp:
        script = Path(temp) / "test.py"
        script.write_text("""
import argparse
import builtins
from pathlib import Path
p = argparse.ArgumentParser()
p.add_argument('--extract-audio', action='store_true')
p.add_argument('--audio-format', choices=['wav','ogg'])
g = p.add_mutually_exclusive_group()
g.add_argument('--large',action='store_true')
g.add_argument('--small',action='store_true')
a=p.parse_args()
assert not hasattr(builtins, 'previous_task')
assert not Path('/work/out.txt').exists()
builtins.previous_task=True
Path('out.txt').write_text(str(a.audio_format))
""")
        path, _ = build(
            "isolated",
            "build",
            script,
            "-e",
            "test.py --extract-audio --audio-format wav",
            "-e",
            "test.py --small",
            "-e",
            "test.py --large",
            "-e",
            "test.py --audio-format ogg",
            "-e",
            "test.py --audio-format wav",
            "-e",
            "test.py --extract-audio",
        )
        p.goto(path.as_uri())
        picker = p.locator("#task-picker")
        picker.wait_for()
        p.locator('[name="--extract-audio"]').uncheck()
        assert p.locator('[name="--audio-format"]').is_hidden()
        assert "--audio-format" not in p.locator("#command").text_content()
        p.locator("#run").click()
        assert download(p)[1] == b"None"
        picker.select_option("3")
        assert p.locator("#save").is_hidden()
        p.locator("#run").click()
        assert download(p)[1] == b"ogg"
        assert p.evaluate("conserve || bundle.assets['python_stdlib.zip'] instanceof Blob")
        path, _ = build("exclusive", "build", script)
        p.goto(path.as_uri())
        p.locator('[name="--large"]').check()
        p.locator('[name="--small"]').check()
        assert not p.locator('[name="--large"]').is_checked()
        assert "--large" not in p.locator("#command").text_content()
    print("PASS clean workers, independent outputs, menu, conditions and exclusions", flush=True)


def advanced(p):
    # A hidden legend used to stretch the page after opening a group on mobile.
    with tempfile.TemporaryDirectory(dir=BUILD) as temp:
        script = Path(temp) / "options.py"
        script.write_text("""
import argparse
parser=argparse.ArgumentParser()
network=parser.add_argument_group("Network")
network.add_argument("--retries",type=int)
network.add_argument("--timeout",type=int)
logs=parser.add_argument_group("Diagnostics")
logs.add_argument("--verbose",action="store_true")
logs.add_argument("--debug",action="store_true")
logs.add_argument("--log-level")
logs.add_argument("--no-progress",action="store_true")
parser.add_argument("url")
parser.parse_args()
""")
        path, _ = build(
            "options",
            "build",
            script,
            "-e",
            "options.py --retries 3 --timeout 10 --verbose --debug --log-level info --no-progress https://example.invalid",
        )
        p.goto(path.as_uri())
        command = p.locator("#command").text_content()
        p.locator("#advanced > summary").click()
        p.locator("#find-options").fill("retries")
        assert p.locator("#extra .field:visible").count() == 1
        assert p.locator("#command").text_content() == command
        p.locator("#find-options").fill("")
        p.locator(".option-section summary").filter(has_text="Network").click()
        assert p.locator('[name="--retries"]').is_visible()
        assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
        print("PASS long form layout and option search", flush=True)


def main():
    BUILD.mkdir(exist_ok=True)
    issues = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("CHROME") or None)
        p = browser.new_page(
            offline=True, accept_downloads=True, viewport={"width": 1366, "height": 850}
        )
        p.set_default_timeout(70000)
        p.on("pageerror", lambda exc: issues.append(str(exc)[:240]))
        p.on(
            "request",
            lambda r: issues.append(r.url[:90]) if r.url.startswith(("http:", "https:")) else None,
        )
        csv_tasks(p)
        isolation(p)
        advanced(p)
        assert not issues, issues
        browser.close()


if __name__ == "__main__":
    main()
