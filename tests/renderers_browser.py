"""One offline toolbox checks real editable inputs, cancellation and downloads."""

import json
import os
import xml.etree.ElementTree as ET
from pathlib import Path

from playwright.sync_api import sync_playwright
from toolbox_browser import cli

from py2page.verify import downloads

TARGET = Path("build/renderers.html").resolve()


def run(page, text):
    page.locator("textarea[name=stdin]").fill(text)
    page.locator("#run").click()
    page.locator("#run:enabled").wait_for()


def verify(page):
    page.goto(TARGET.as_uri())
    picker = page.locator("#tool-picker")

    def get(name):
        assert page.locator("#save").is_visible(), page.locator("#log").text_content()[:500]
        return downloads(page, [name])[name]

    def select(name):
        if picker.input_value() != name:
            with page.expect_event("load"):
                picker.select_option(name)
        page.locator("#run:enabled").wait_for()
        for width in (320, 390, 1280):
            page.set_viewport_size({"width": width, "height": 860})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert picker.input_value() == name

    select("mmdc")
    source = get("diagram.svg")
    assert "审核" in source.decode(), source[:200]
    page.locator('[name="--theme"]').select_option("dark")
    run(page, "sequenceDiagram\n  Bea->>Lin: Tuesday?\n  Lin-->>Bea: 2pm")
    svg = get("diagram.svg")
    root = ET.fromstring(svg)
    assert "Tuesday?" in "".join(root.itertext()) and b"<script" not in svg
    assert not page.locator("iframe").count()
    for bad in (
        'graph LR\n  A["<img src=https://example.invalid/test>"]',
        'graph LR\n  A --> B\n  click B "https://example.invalid/"',
        '%%{init: {"securityLevel":"loose"}}%%\nflowchart LR\nA-->B',
        "invalid syntax ?",
    ):
        run(page, bad)
        assert not page.locator("#save").is_visible()
        assert not page.locator("iframe").count()
    page.locator("#reset").click()
    page.locator("#run").click()
    page.locator("#cancel").click()
    assert not page.locator("iframe").count()
    run(page, "flowchart LR\n    Start --> End")
    assert "Start" in get("diagram.svg").decode()
    print("PASS Mermaid SVG, diagram types, labels, blocked links, cancellation and retry")

    select("tailwindcss")
    css = get("styles.css")
    assert b"text-decoration-line: underline" in css and b"font-weight:" in css
    run(page, '@source inline("hidden");\n@tailwind utilities;')
    css = get("styles.css")
    assert b"display: none" in css and b"underline" not in css
    for invalid in (
        '@import "private.css";',
        '@source "./input";\n@tailwind utilities;',
        '@plugin "local";',
    ):
        run(page, invalid)
        assert not page.locator("#save").is_visible()
    print("PASS Tailwind CSS inline sources, real compiler and unsupported scans")

    select("biome")
    assert b"let total: number" in get("sample.ts")
    run(page, "const scale=(x:number)=>x*2")
    assert b"(x: number) => x * 2" in get("sample.ts")
    page.get_by_role("tab").nth(1).click()
    run(page, "debugger;")
    errors = json.loads(get("diagnostics.json"))
    assert any("noDebugger" in e["category"] for e in errors), errors
    print("PASS Biome formatting, task switch and nonempty lint diagnostics")


if __name__ == "__main__":
    TARGET.parent.mkdir(parents=True, exist_ok=True)
    cli(
        "bundle",
        "--tool",
        "mmdc",
        "--tool",
        "tailwindcss",
        "--tool",
        "biome",
        "--compact",
        "--language",
        "zh",
        "-o",
        TARGET,
    )
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.environ.get("CHROMIUM"))
        p = browser.new_page(offline=True, accept_downloads=True, service_workers="block")
        p.set_default_timeout(20000)
        issues = []
        p.on("pageerror", lambda exc: issues.append(str(exc)[:120]))
        p.on(
            "request",
            lambda r: issues.append(r.url[:96]) if r.url.startswith(("https:", "http:")) else None,
        )
        verify(p)
        assert not issues, issues
        browser.close()
