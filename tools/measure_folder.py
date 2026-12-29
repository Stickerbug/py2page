"""Run one or more standalone ripgrep pages on the same synthetic folder."""

import argparse
import hashlib
import json
import os
import statistics
import tempfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

# Timestamp in the browser, before Playwright polling and downloading.
MEASURE = """async () => {
  const button = document.getElementById('run');
  const done = new Promise(resolve => {
    const observer = new MutationObserver(() => {
      if (!button.disabled) {
        observer.disconnect();
        resolve(performance.now());
      }
    });
    observer.observe(button, {attributes: true, attributeFilter: ['disabled']});
  });
  const start = performance.now();
  button.click();
  return (await done) - start;
}"""


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("pages", nargs="+", type=Path)
    cli.add_argument("--files", type=int, default=1024)
    cli.add_argument("--runs", type=int, default=5)
    args = cli.parse_args()
    if not 1 <= args.files <= 1024 or not 1 <= args.runs <= 100:
        cli.error("Use 1–1024 files and 1–100 runs")
    sample = b"pub fn demo() {}\n" + b"// no matches!\n" * 1780
    names = sorted(f"test{i}.rs" for i in range(args.files))
    expected = b"".join(b"./" + name.encode() + b":1:pub fn demo() {}\n" for name in names)
    with tempfile.TemporaryDirectory() as temp, sync_playwright() as pw:
        for name in names:
            (Path(temp) / name).write_bytes(sample)
        browser = pw.chromium.launch(executable_path=os.getenv("CHROME"))
        pages = {}
        for path in args.pages:
            page = browser.new_page(offline=True, accept_downloads=True)
            page.goto(path.resolve().as_uri())
            page.locator("#save:visible").wait_for()
            page.locator('[name="-e"]').fill("pub fn ")
            page.locator('[name="--glob"]').fill("*.rs")
            page.locator('input[name="directory"]').set_input_files(temp)
            expect(page.locator(".folder-drop strong")).to_have_text(Path(temp).name)
            pages[path.name] = (page, [])
        if len(pages) != len(args.pages):
            cli.error("Choose different filenames")
        for i in range(args.runs):
            order = list(pages.values())
            for page, samples in reversed(order) if i % 2 else order:
                duration = page.evaluate(MEASURE)
                if not page.locator("#save").is_visible():
                    raise RuntimeError(page.locator("#log").text_content()[:250])
                with page.expect_download() as event:
                    page.locator("#save").click()
                assert event.value.path().read_bytes() == expected
                samples.append(round(duration))
        report = dict(
            chromium=browser.version,
            files=len(names),
            bytes=len(sample) * len(names),
            output_sha256=hashlib.sha256(expected).hexdigest(),
            timings={
                name: dict(ms=runs, median_ms=statistics.median(runs))
                for name, (_, runs) in pages.items()
            },
        )
        print(json.dumps(report, indent=2))
        browser.close()


if __name__ == "__main__":
    main()
