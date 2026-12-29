"""Real file:// deliveries. The Lite test serves local, pinned bytes for the five CDN URLs."""

import hashlib
import json
import os
import re
import subprocess
import sys
import zipfile
from pathlib import Path

from browser import BUILD, EXAMPLES, ROOT, download, ready
from playwright.sync_api import expect, sync_playwright

from py2page.assets import CDN
from py2page.packages import runtime

REFERENCE = json.loads((ROOT / "docs/verification.json").read_text())["cases"]
TOOLS = ["palette", "subtitles", "spreadsheet", "qr", "sql", "black"]


def build(name, *args):
    path = BUILD / (name + ".html")
    result = subprocess.check_output([sys.executable, "-m", "py2page", *args, "--json", "-o", path])
    spec = json.loads(result)
    assert spec["bytes"] == path.stat().st_size
    if "archive" in spec:
        assert spec["archive_bytes"] == path.with_suffix(".zip").stat().st_size
        with zipfile.ZipFile(spec["archive"]) as archive:
            assert archive.namelist() == [path.name]
            assert archive.read(path.name) == path.read_bytes()
    return spec


def check_result(page, name):
    filename, data = download(page)
    assert filename == REFERENCE[name]["file"]
    assert hashlib.sha256(data).hexdigest() == REFERENCE[name]["sha256"]
    print(f"PASS {Path(page.url).name} → {filename}", flush=True)


def offline(browser, report):
    compact = build("compact", "demo", "--compact", "--zip")
    toolbox = build("toolbox", "bundle", *(EXAMPLES / f"{key}.toml" for key in TOOLS), "--zip")
    assert compact["bytes"] < REFERENCE["palette"]["bytes"] * 0.8
    assert toolbox["bytes"] < REFERENCE["palette"]["bytes"]
    assert [tool["id"] for tool in toolbox["tools"]] == TOOLS
    context = browser.new_context(offline=True, accept_downloads=True)
    issues = report["issues"]
    context.on(
        "request",
        lambda r: issues.append(r.url[:120]) if r.url.startswith(("http:", "https:")) else None,
    )
    page = context.new_page()
    page.set_default_timeout(70000)
    page.on("pageerror", lambda exc: issues.append(str(exc)[:160]))
    page.goto(Path(compact["output"]).as_uri())
    check_result(page, "palette")
    page.goto(Path(toolbox["output"]).as_uri())
    for i, tool in enumerate(toolbox["tools"]):
        if i:
            page.locator("#tool-picker").select_option(tool["id"])
            expect(page).to_have_title(tool["title"])
        if not tool["autorun"]:
            assert not page.locator("#save").is_visible()
            page.locator("#run").click()
        ready(page)
        if not i:
            for w in (320, 390, 1366):
                page.set_viewport_size({"width": w, "height": 850})
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                page.screenshot(path=BUILD / f"toolbox-{w}.png")
        check_result(page, tool["id"])
    assert not issues, issues
    context.close()
    report.update(
        compact=compact["bytes"],
        archive=compact["archive_bytes"],
        bundle=toolbox["bytes"],
        tools=TOOLS,
    )


def lite(browser, report):
    # Never send test inputs or depend on a live CDN in CI.
    spec = build("subtitles-lite", "build", "-c", EXAMPLES / "subtitles.toml", "--lite")
    assert spec["bytes"] < 320 * 1024
    core = {CDN + key: data for key, data in runtime().items()}
    seen = []
    corrupt = True

    def reply(route):
        r = route.request
        assert r.url in core and r.method == "GET" and r.post_data is None
        assert not r.headers.get("cookie") and not r.headers.get("referer")
        seen.append(r.url)
        data = core[r.url]
        if corrupt and r.url.endswith("pyodide-lock.json"):
            # Same length, still valid JSON, but the browser must reject the digest.
            data = data.replace(b"pyodide", b"py0dide", 1)
            assert data != core[r.url]
        route.fulfill(status=200, headers={"Access-Control-Allow-Origin": "*"}, body=data)

    ctx = browser.new_context(accept_downloads=True, offline=True)
    ctx.route(re.compile(r"^https?://"), reply)
    page = ctx.new_page()
    page.set_default_timeout(70000)
    page.on("pageerror", lambda exc: report["issues"].append(str(exc)[:160]))
    page.goto(Path(spec["output"]).as_uri())
    assert not seen and page.locator(".network-note").is_visible()
    page.locator("#about").click()
    summaries = page.locator("dialog details summary")
    assert "ffmpeg" not in summaries.all_text_contents()
    python_notice = page.locator("dialog details").filter(
        has=page.get_by_text("cpython", exact=True)
    )
    python_notice.locator("summary").click()
    notice = (ROOT / "src/py2page/licenses/cpython.txt").read_text("utf-8")
    expect(python_notice.locator("pre")).to_have_text(notice)
    assert python_notice.locator("pre").text_content() == notice
    page.keyboard.press("Escape")
    expect(page.locator("dialog")).not_to_be_visible()
    page.locator("#run").click()
    page.locator("#message").wait_for()
    assert CDN + "pyodide-lock.json" in seen
    assert "verify Python" in page.locator("#message").text_content()
    assert not page.locator("#save").is_visible()
    corrupt = False
    seen.clear()
    page.locator("#run").click()
    check_result(page, "subtitles")
    assert sorted(seen) == sorted(core)
    assert page.evaluate(
        """() => Array.from(document.head.querySelectorAll("meta[http-equiv]"))
                       .some(m => m.content === "connect-src 'none'")"""
    )
    seen.clear()
    page.locator("input[type=file]").set_input_files(
        {
            "name": "local.srt",
            "mimeType": "text/plain",
            "buffer": b"1\n00:00:10,000 --> 00:00:11,000\nPrivate sample\n\n",
        }
    )
    page.get_by_text("local.srt", exact=True).first.wait_for()
    page.locator("#run").click()
    name, result = download(page)
    assert name == "local.vtt" and b"Private sample" in result and not seen
    assert not report["issues"]
    report.update(
        lite=spec["bytes"],
        runtime_files=len(core),
        rejected_corrupt_file=True,
        repeat_requests=len(seen),
    )
    ctx.close()
    print("PASS Lite integrity, retry and offline repeat", flush=True)


def main():
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("CHROME") or None)
        report = {"chromium": browser.version, "issues": []}
        lite(browser, report)
        offline(browser, report)
        browser.close()
    (BUILD / "delivery.json").write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
