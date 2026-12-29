"""Record the README from the shipped offline page. Needs Playwright and ffmpeg."""

import math
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
PAGE = ROOT / "build" / "readme" / "palette.html"
COLOR = "#545de8"

# Only the caption and pointer are recording overlays. Crop to the actual two panels.
OVERLAY = """
() => {
  const rect = document.querySelector(".workspace").getBoundingClientRect();
  const y = Math.floor(rect.top - 86);
  const header = document.createElement('aside');
  header.style.cssText = "position:absolute;left:0;right:0;height:64px;display:flex;" +
    "align-items:center;justify-content:space-between;background:#19202e;color:#fff;" +
    "padding:0 30px;font:600 21px var(--mono);top:" + y + "px";
  header.innerHTML = '<span><b style="color:#87e6c0">❯</b> py2page demo --compact --fast-start --open</span>' +
    '<span id="caption" style="color:#d5dcea;font:17px var(--mono)">palette.py ' +
    '<b style="color:#87e6c0">→</b> palette.html</span>';
  const cursor = document.createElement('aside');
  cursor.id = "cursor";
  cursor.style.cssText = "pointer-events:none;position:fixed;top:-40px;z-index:3";
  cursor.innerHTML = '<svg width="26" height="30" viewBox="0 0 26 30">' +
    '<path d="M2 2L23 17L13 18L8 27Z" stroke="white" stroke-width="2.3" ' +
    'stroke-linejoin="round" fill="#131924"/></svg>';
  document.querySelector('.heading').style.visibility = 'hidden';
  document.body.append(header, cursor);
  return {x:0, y, width:innerWidth, height:Math.ceil(rect.bottom - y) + 22};
}
"""


def record(page, work):
    page.set_default_timeout(65000)
    page.goto(PAGE.as_uri())
    page.evaluate("document.fonts.ready")

    def ready():
        page.locator("#save:visible, #message:visible").first.wait_for()
        assert page.locator("#save").is_visible(), page.locator("#log").text_content()
        page.locator("#canvas img").evaluate("img => img.decode()")

    ready()
    clip = page.evaluate(OVERLAY)
    frame = 0

    def capture(count=1):
        nonlocal frame
        data = page.screenshot(clip=clip)
        if not frame:
            (DOCS / "demo.png").write_bytes(data)
        for _ in range(count):
            (work / f"{frame:04}.png").write_bytes(data)
            frame += 1

    start = (clip["width"] * 0.43, clip["y"] + 165)

    def move(selector, frames):
        nonlocal start
        rect = page.locator(selector).bounding_box()
        target = (rect["x"] + rect["width"] / 2, rect["y"] + rect["height"] / 2)
        for i in range(1, frames + 1):
            t = (1 - math.cos(math.pi * i / frames)) / 2
            pos = [a + (b - a) * t for a, b in zip(start, target)]
            page.mouse.move(*pos)
            page.evaluate(
                """([x, y]) => Object.assign(document.querySelector('#cursor').style,
                    {left:x-2+'px', top:y-2+'px'})""",
                pos,
            )
            capture()
        start = target
        page.mouse.down()
        capture(3)
        page.mouse.up()

    capture(21)
    move(f'[data-color="{COLOR}"]', 13)
    assert page.locator("input[type=color]").input_value() == COLOR
    assert not page.locator("#save").is_visible()
    capture(9)
    move("#run", 15)
    # Keep the actual transition. Cut idle time while WebAssembly starts.
    capture(5)
    ready()
    capture(21)
    with page.expect_download() as pending:
        move("#save", 19)
    item = pending.value
    assert item.suggested_filename == "palette.svg"
    subprocess.run(
        [sys.executable, ROOT / "examples/palette.py", "--color", COLOR], cwd=work, check=True
    )
    assert item.path().read_bytes() == (work / "palette.svg").read_bytes()
    page.evaluate(
        """() => {
          document.querySelector('#cursor').remove();
          const label = document.querySelector('#caption');
          label.textContent = '✓ Downloaded palette.svg';
          label.style.color = '#87e6c0';
        }"""
    )
    capture(28)


def main():
    subprocess.run(
        [sys.executable, "-m", "py2page", "demo", "--compact", "--fast-start", "--zip", "-o", PAGE],
        check=True,
    )
    issues = []
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("CHROME") or None)
        page = browser.new_page(
            offline=True, color_scheme="light", viewport={"width": 960, "height": 780}
        )
        page.on("pageerror", lambda error: issues.append(str(error)))
        page.on(
            "request",
            lambda r: issues.append(r.url) if r.url.startswith(("http:", "https:")) else None,
        )
        record(page, Path(tmp))
        browser.close()
        assert not issues, issues
        subprocess.run(
            [
                "ffmpeg",
                "-loglevel",
                "error",
                "-y",
                "-framerate",
                "20",
                "-i",
                "%04d.png",
                "-filter_complex",
                "split[a][b];[a]palettegen[p];[b][p]paletteuse=dither=none:diff_mode=rectangle",
                "-loop",
                "0",
                DOCS / "demo.gif",
            ],
            check=True,
            cwd=tmp,
        )
    archive = DOCS / "try/palette.zip"
    archive.parent.mkdir(exist_ok=True)
    shutil.copyfile(PAGE.with_suffix(".zip"), archive)
    for path in [DOCS / "demo.gif", DOCS / "demo.png", archive]:
        print(f"{path.name} · {path.stat().st_size:,} bytes")


if __name__ == "__main__":
    main()
