"""Six workflows. Build with the public CLI, then open the delivered bytes offline."""

import csv
import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

from openpyxl import Workbook
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "build"
EXAMPLES = ROOT / "examples"


def ready(page):
    page.locator("#save:visible, #message:visible").first.wait_for(timeout=65000)
    assert not page.locator("#message").is_visible(), page.locator("#log").text_content()


def download(page, selector="#save"):
    ready(page)
    with page.expect_download() as pending:
        page.locator(selector).click()
    item = pending.value
    return item.suggested_filename, item.path().read_bytes()


def layout(page, name):
    for width in (1280, 768, 390, 320):
        page.set_viewport_size({"width": width, "height": 820})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (name, width)
        assert page.locator("#run").is_visible() and page.locator("#save").is_visible()
        if width == 390 and name == "subtitles":
            page.locator("#theme").click()
            page.screenshot(path=BUILD / "mobile.png", full_page=True)
            page.locator("#theme").click()
    page.set_viewport_size({"width": 1366, "height": 850})
    page.mouse.move(0, 0)
    page.screenshot(path=BUILD / (name + ".png"), full_page=True)


def subtitles(page, data):
    assert data.startswith(b"WEBVTT") and b"00:00:02.000 --> 00:00:04.500" in data
    assert b"harbor" in data and page.locator(".cue").count() == 5
    picker = page.locator("input[type=file]")
    picker.set_input_files({"name": "empty.srt", "mimeType": "text/plain", "buffer": b""})
    page.locator("#message").wait_for()
    assert not page.locator("#save").is_visible()
    page.locator("#reset").click()
    page.locator("#run").click()
    page.locator("#cancel").click()
    assert page.locator("#run").is_enabled() and not page.locator("#save").is_visible()
    sample = "1\n00:00:10,000 --> 00:00:11,000\n海岸 <script>bad()</script>\n\n"
    filename = "旅行" * 44 + ".srt"
    picker.set_input_files({"name": filename, "mimeType": "text/plain", "buffer": sample.encode()})
    page.get_by_text(filename, exact=True).first.wait_for()
    page.set_viewport_size({"width": 390, "height": 844})
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert not page.locator("#canvas script").count()
    page.locator('[name="--shift"]').fill("3")
    page.locator("#run").click()
    name, second = download(page)
    assert (
        name.startswith("旅行")
        and name.endswith(".vtt")
        and "海岸" in second.decode()
        and b"00:00:13.000" in second
    )
    assert b"harbor" not in second


def spreadsheet(page, data):
    rows = list(csv.reader(io.StringIO(data.decode())))
    assert rows[4] == ["笔记本, A5", "NB-036", "12", "$12.00"]
    assert page.locator("#canvas tr").count() == len(rows)
    book = Workbook()
    book.active.append(["first"])
    book.create_sheet().append(["冬至", 42])
    stream = io.BytesIO()
    book.save(stream)
    page.locator("input[type=file]").set_input_files(
        {"name": "fresh.xlsx", "mimeType": "application/octet-stream", "buffer": stream.getvalue()}
    )
    page.get_by_text("fresh.xlsx", exact=True).first.wait_for()
    page.locator('[name="--sheet"]').fill("2")
    page.locator('[name="--delimiter"]').select_option(";")
    page.locator("#run").click()
    name, csv_data = download(page)
    assert name == "fresh.csv" and csv_data.decode().strip() == "冬至;42"


def qr(page, data):
    svg = ET.fromstring(data)
    assert svg.tag.endswith("svg") and b"#193884" in data
    assert any(len(node.get("d", "")) > 100 for node in svg.iter())
    assert page.locator("#canvas img").evaluate("img=>img.complete && img.naturalWidth>50")


def sql(page, data):
    assert b"SELECT p.name" in data and b"\nFROM products" in data and b"LIMIT 10" in data
    page.get_by_role("button", name="Expand editor").click()
    page.locator("dialog textarea").fill("SELECT name FROM cities")
    page.get_by_text("Apply changes").click()
    page.locator('[name="-k"]').select_option("lower")
    page.locator('[name="-r"]').uncheck()
    page.locator("#run").click()
    assert download(page)[1].strip() == b"select name from cities"


def black(page, data):
    assert b"def scale(items, factor=2):" in data
    assert b"x * factor for x in items if x != 0" in data
    assert "reformatted" in page.locator("#log").text_content()


def palette(page, data):
    # Only execute this repository's own small example for the reference comparison.
    with tempfile.TemporaryDirectory(dir=BUILD) as work:
        subprocess.run([sys.executable, EXAMPLES / "palette.py"], check=True, cwd=work)
        assert data == (Path(work) / "palette.svg").read_bytes()
    assert page.locator("input[type=color]").count() == 1
    assert page.locator("input[type=checkbox]").count() == 1
    page.get_by_label("Color (hex)", exact=True).fill("234567")
    assert page.locator("input[type=color]").input_value() == "#234567"
    assert not page.locator("#save").is_visible() and page.locator("#canvas img").is_visible()
    page.locator("#reset").click()
    assert page.locator("input[type=color]").input_value() == "#ff7048"


def main():
    BUILD.mkdir(exist_ok=True)
    cases = [subtitles, spreadsheet, qr, sql, black, palette]
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("CHROME") or None)
        context = browser.new_context(offline=True, accept_downloads=True, color_scheme="light")
        issues = []
        report = dict(
            chromium=browser.version, offline=True, protocol="file:", cases={}, issues=issues
        )
        context.on(
            "request",
            lambda req: (
                issues.append(req.url[:160]) if req.url.startswith(("http:", "https:")) else None
            ),
        )
        for check in cases:
            name = check.__name__
            file = BUILD / f"{name}.html"
            cfg = (
                ["-c", EXAMPLES / f"{name}.toml"]
                if name != "palette"
                else [EXAMPLES / "palette.py"]
            )
            result = subprocess.check_output(
                [sys.executable, "-m", "py2page", "build", *cfg, "-o", file, "--json"]
            )
            spec = json.loads(result)
            page = context.new_page()
            page.on("pageerror", lambda exc: issues.append(str(exc)[:200]))
            page.goto(file.as_uri())
            if not spec["autorun"]:
                page.locator("#run").click()
            ready(page)
            layout(page, name)
            filename, data = download(page)
            assert data
            check(page, data)
            page.close()
            assert not issues, issues
            report["cases"][name] = dict(
                bytes=file.stat().st_size,
                file=filename,
                sha256=hashlib.sha256(data).hexdigest(),
                packages={p["name"]: p["version"] for p in spec["packages"]},
            )
            print(f"PASS {name} → {filename} ({len(data)} bytes)", flush=True)
        browser.close()
        (BUILD / "verification.json").write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
