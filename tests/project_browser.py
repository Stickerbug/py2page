"""Check the Python project path, folder replacement, module invocation and raw file descriptors."""

import csv
import io
import json
import os
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

from browser import BUILD, EXAMPLES, download
from playwright.sync_api import expect, sync_playwright
from task_browser import build

from py2page.verify import downloads


def run(page):
    page.locator("#run").click()
    page.locator("#run:enabled").wait_for(timeout=95000)
    assert page.locator("#save").is_visible(), page.locator("#log").text_content()
    return download(page)


def script_imports(page, tmp):
    package = tmp / "pricing"
    package.mkdir()
    main = tmp / "price.py"
    main.write_text("from pricing.cli import main\nmain()\n")
    (package / "__init__.py").write_text("")
    (package / "cli.py").write_text("""from argparse import ArgumentParser
from .formula import total

def main():
    parser = ArgumentParser()
    parser.add_argument('--units', type=int, default=4)
    print(total(parser.parse_args().units))
""")
    (package / "formula.py").write_text("""from pathlib import Path

def total(units):
    return int(Path(__file__).with_name('price.txt').read_text()) * units
""")
    price = package / "price.txt"
    price.write_text("7")
    (package / "unrelated.py").write_text("raise AssertionError('not in the import graph')")
    path, spec = build("sibling-imports", "build", main, "--include", price, "--compact")
    assert spec["localImports"] == ["pricing/__init__.py", "pricing/cli.py", "pricing/formula.py"]
    page.goto(path.as_uri())
    assert run(page) == ("output.txt", b"28\n")
    page.locator('[name="--units"]').fill("6")
    assert run(page) == ("output.txt", b"42\n")
    print("PASS script → package → relative import, resource and inferred argument")


def inferred_apps(page):
    path, spec = build(
        "restock",
        "build",
        EXAMPLES / "restock.py",
        "-s",
        EXAMPLES / "commands" / "store.yaml",
        "--fast-start",
        "--timeout",
        "120",
    )
    assert spec["inferredDependencies"] == {"yaml": "pyyaml"}
    page.goto(path.as_uri())
    page.locator('[name="--threshold"]').fill("8")
    name, data = run(page)
    assert name == "restock.csv"
    assert list(csv.reader(io.StringIO(data.decode())))[1:] == [["Canvas bag", "Travel", "7", "1"]]

    # Build an unannotated script without a sample, requirements file or form overrides.
    path, spec = build(
        "thumbnail",
        "build",
        EXAMPLES / "thumbnail.py",
        "--fast-start",
        "--timeout",
        "120",
    )
    assert spec["inferredDependencies"] == {"PIL": "pillow"}
    page.goto(path.as_uri())
    page.locator("#form input[type=file]").set_input_files(BUILD / "folder-report-1300.png")
    page.get_by_text("folder-report-1300.png", exact=True).first.wait_for()
    page.locator('[name="--size"]').fill("150")
    page.locator('[name="--format"]').select_option("PNG")
    name, data = run(page)
    assert name == "thumbnail.png" and data.startswith(b"\x89PNG\r\n\x1a\n")
    width, height = struct.unpack(">II", data[16:24])
    assert width == 150 and 0 < height < width
    page.locator("#compare").click()
    expect(page.locator("#canvas img")).to_have_js_property("naturalWidth", 1300)
    page.locator("#compare").click()
    expect(page.locator("#canvas img")).to_have_js_property("naturalWidth", 150)
    print("PASS locked imports, YAML filtering and image comparison")


def folder_app(page, tmp):
    source = EXAMPLES / "folder-report"
    path, spec = build(
        "folder-report", "build", "-c", source / "page.toml", "--compact", "--fast-start", "--zip"
    )
    assert "folder_report/columns.json" in spec["sources"]
    assert "folder_report/profile.py" in spec["sources"]
    assert "folder_report/__main__.py" not in spec["sources"]
    page.goto(path.as_uri())
    assert page.locator("[name='--format']").count() == 0
    assert page.locator(".file-row").count() == 2
    name, result = run(page)
    assert name == "summary.csv"
    rows = list(csv.DictReader(io.StringIO(result.decode())))
    assert [(r["file"], r["rows"], r["empty"], r["uneven"]) for r in rows] == [
        ("coast/market.csv", "4", "1", "1"),
        ("north.csv", "3", "1", "0"),
    ]
    for width in (1300, 390, 320):
        page.set_viewport_size({"width": width, "height": 830})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.screenshot(path=BUILD / f"folder-report-{width}.png", full_page=True)
    page.set_viewport_size({"width": 1200, "height": 830})
    replacement = tmp / "new"
    (replacement / "east").mkdir(parents=True)
    (replacement / "east" / "test.csv").write_text("name;stock\nCedar;42\n")
    subprocess.run(
        [
            sys.executable,
            "-m",
            "py2page",
            "verify",
            path,
            "--task",
            "all",
            "--input",
            replacement,
            "--expect",
            "east/test.csv",
        ],
        check=True,
        capture_output=True,
    )
    page.locator("input[name=directory]").set_input_files(str(replacement))
    page.get_by_text("east/test.csv", exact=True).wait_for()
    page.get_by_role("tab").nth(1).click()
    page.locator("[name='--delimiter']").select_option("semicolon")
    name, result = run(page)
    assert name == "summary.json"
    assert json.loads(result) == [dict(file="east/test.csv", rows=1, columns=2, empty=0, uneven=0)]
    page.locator("#reset").click()
    assert page.locator(".file-row").count() == 2
    assert not page.get_by_text("east/test.csv", exact=True).count()


def uri_app(page, tmp):
    script = tmp / "source.py"
    script.write_text(
        "from pathlib import Path\nimport sys\nurl=sys.argv[1]\nprint(url, Path(url.removeprefix('sqlite:///')).read_text())\n"
    )
    sample = tmp / "shop.sqlite"
    sample.write_text("spring")
    path, _ = build(
        "uri-input",
        "build",
        script,
        "-s",
        sample,
        "-e",
        "python source.py sqlite:///shop.sqlite",
        "--fast-start",
    )
    page.goto(path.as_uri())
    assert run(page)[1].strip() == b"sqlite:///shop.sqlite spring"
    page.locator("input[type=file]").set_input_files(
        {"name": "notes.sqlite", "mimeType": "application/octet-stream", "buffer": b"winter"}
    )
    page.get_by_text("notes.sqlite", exact=True).first.wait_for()
    # A named sample reserves a stable path for the program, even after replacement.
    assert run(page)[1].strip() == b"sqlite:///shop.sqlite winter"


def adaptive_build(tmp):
    script = tmp / "jobs.py"
    script.write_text("""import sys
from threading import Thread
if sys.argv[1] == "run":
    job = Thread(target=lambda: print("result B"))
    job.start()
    job.join()
else:
    print("result A")
""")
    args = [
        "build",
        script,
        "-e",
        "python jobs.py show",
        "-e",
        "python jobs.py run",
        "--fast-start",
        "--adapt",
    ]
    path, spec = build("jobs", *args, "--expect", "result")
    assert spec["adaptation"]["attempts"] == 2
    assert spec["adaptation"]["changes"][0]["flag"] == "--serial-threads"
    assert len(spec["verification"]["tasks"]) == 2
    before = path.read_bytes()
    failed = subprocess.run(
        [sys.executable, "-m", "py2page", *args, "--expect", "result A", "-o", path],
        capture_output=True,
    )
    assert failed.returncode and b"Task 2" in failed.stderr, failed.stderr
    assert path.read_bytes() == before
    script.write_text("""import argparse
p = argparse.ArgumentParser()
p.add_argument("filename")
with open(p.parse_args().filename, "rU") as f:
    print(f.read().upper())
""")
    example = tmp / "spring.txt"
    example.write_bytes(b"apple\r\npear")
    _, demo = build(
        "sample-only",
        "build",
        script,
        "--sample",
        example,
        "--adapt",
        "--expect",
        "APPLE",
        "--fast-start",
    )
    assert demo["adaptation"]["changes"][0]["flag"] == "--task-only"
    assert demo["verification"]["status"] == "verified"
    print(
        "PASS automatic recovery checks sample-only builds, both tasks and protects an existing page"
    )


def raw_app(page, tmp):
    code = tmp / "demo"
    code.mkdir()
    (code / "__init__.py").write_text("")
    (code / "__main__.py").write_text(
        "import os,sys\nfrom .data import encode\n"
        "stream=sys.stdin.detach()\n"
        "os.write(sys.stdout.fileno(),encode(os.read(stream.fileno(),128)))\n"
        "os.write(2,b'local log')\n"
        "os._exit(0)\n"
        "raise RuntimeError('unreachable')\n"
    )
    (code / "data.py").write_text("def encode(b): return b.upper() + b'\\x00\\xff'\n")
    (tmp / "discard.py").write_text("raise RuntimeError('do not bundle me')")
    sample = tmp / "note.txt"
    sample.write_text("Seed")
    path, spec = build(
        "module-io", "build", tmp, "-e", "python -m demo", "--stdin", "-s", sample, "--fast-start"
    )
    assert spec["entry"]["kind"] == "module" and "discard.py" not in spec["sources"]
    page.goto(path.as_uri())
    editor = page.locator("textarea[name=stdin]")
    assert editor.input_value() == "Seed"
    page.locator("input[name=stdinSource]").set_input_files(
        dict(name="tree.txt", mimeType="text/plain", buffer=b"Birch")
    )
    expect(page.locator("textarea[name=stdin]")).to_have_value("Birch")
    assert run(page) == ("output.txt", b"BIRCH\x00\xff")
    assert "local log" in page.locator("#log").text_content()
    assert page.locator("#command").text_content() == "python -m demo"


def child_app(page, tmp):
    parent, child = tmp / "parent.py", tmp / "child.py"
    parent.write_text(
        """import sys, subprocess, os, errno
from pathlib import Path
assert os.environ["REPORT_UNIT"] == "ft"
try:
    os.openpty()
except OSError as err:
    assert err.errno == errno.ENOSYS, err
else:
    raise RuntimeError("Unexpected PTY")
Path("erase").write_bytes(b"old")
Path("edit").write_bytes(b"start")
for args, opts, error in [
    (["missing"], {}, FileNotFoundError),
    (["missing"], {"env":{"MODE":"quiet"}}, FileNotFoundError),
    (["echo"], {"shell": True}, ValueError),
    (["python", "-c", "print(2)"], {}, ValueError),
]:
    try:
        subprocess.run(args, **opts)
    except error:
        pass
    else:
        raise RuntimeError("Unexpected child")
payload = "abc樹".encode() + bytes([0,255])
reply = subprocess.run([sys.executable, "-m", "child", "a b"], input=payload,
                       capture_output=True, check=True)
assert reply.stdout == payload * 2, reply
assert reply.stderr == b"warning", reply
assert not Path("erase").exists()
assert Path("edit").read_bytes() == b"start+end"
assert Path("out/test.bin").read_bytes() == payload
"""
    )
    child.write_text(
        """import sys, os
from pathlib import Path
assert sys.argv[1:] == ["a b"]
assert os.environ["REPORT_UNIT"] == "ft"
with open("edit", "rU") as handle:
    assert handle.read() == "start"
data = sys.stdin.buffer.read()
os.write(1, data * 2)
os.write(2, b"warning")
Path("erase").unlink()
with open("edit", "ab") as f:
    f.write(b"+end")
Path("out").mkdir()
Path("out/test.bin").write_bytes(data)
"""
    )
    path, spec = build(
        "helpers",
        "build",
        parent,
        "--include",
        child,
        "--fast-start",
        "--timeout",
        "150",
        "--task-only",
        "-e",
        "python parent.py",
        "--public-env",
        "REPORT_UNIT=ft",
    )
    assert "child" in spec["helpers"]["modules"]
    page.goto(path.as_uri())
    page.locator("#run").click()
    page.locator("#run:enabled").wait_for(timeout=165000)
    assert page.locator("#zip").is_visible(), page.locator("#log").text_content()
    assert downloads(page, ["edit", "out/test.bin"]) == {
        "edit": b"start+end",
        "out/test.bin": "abc樹".encode() + b"\x00\xff",
    }


def main():
    BUILD.mkdir(exist_ok=True)
    with sync_playwright() as pw, tempfile.TemporaryDirectory() as tmp:
        browser = pw.chromium.launch(executable_path=os.environ.get("CHROMIUM"))
        page = browser.new_page(
            accept_downloads=True, offline=True, viewport={"width": 1300, "height": 830}
        )
        issues = []
        page.on("pageerror", lambda exc: issues.append(str(exc)))
        page.on(
            "request",
            lambda req: issues.append(req.url) if req.url.startswith(("http:", "https:")) else None,
        )
        folder_app(page, Path(tmp))
        uri_app(page, Path(tmp))
        adaptive_build(Path(tmp))
        inferred_apps(page)
        raw_app(page, Path(tmp))
        child_app(page, Path(tmp))
        script_imports(page, Path(tmp))
        assert not issues, issues
        print(
            "Project, folder, module, raw I/O and child commands passed in Chromium",
            browser.version,
        )
        browser.close()


if __name__ == "__main__":
    main()
