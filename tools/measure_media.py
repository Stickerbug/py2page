"""Measure a verified local media export. Use --startup for fresh-process timings."""

import argparse
import hashlib
import json
import os
from pathlib import Path
from statistics import median

from playwright.sync_api import sync_playwright

# Observe the worker *handling the job*. A discarded sample worker may have
# started while the user was still choosing the Local tab.
OBSERVE = """
const post = Worker.prototype.postMessage;
const python = new WeakSet();
let active;
Worker.prototype.postMessage = function(data, ...args) {
    if (data?.assets) python.add(this);
    if (data?.config) active = this;
    return post.call(this, data, ...args);
};
document.addEventListener('click', event => {
    if (!event.target.closest('#run')) return;
    const start = performance.now();
    const save = document.querySelector('#save');
    const observer = new MutationObserver(() => {
        if (save.hidden) return;
        const end = performance.now();
        window.mediaTiming = {
            open_to_ready_ms: Math.round(end),
            click_to_ready_ms: Math.round(end - start),
            job_received_python: python.has(active)
        };
        observer.disconnect();
    });
    observer.observe(save, {attributes:true, attributeFilter:['hidden']});
}, true);
"""


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def measure(browser, html, source, startup):
    page = browser.new_page(offline=True, accept_downloads=True)
    page.set_default_timeout(90000)
    page.add_init_script(OBSERVE)
    page.goto(html.resolve().as_uri())
    if not startup:
        # Only the historical heap test modifies an in-memory copy of the worker.
        page.evaluate("""()=>{
            discardStandby();
            bundle.worker=bundle.worker.replace(
              'const result = media',
              'const before = py._module.HEAPU8.byteLength; const result = media'
            ).replace('...result, files, zip', '...result, before, after:py._module.HEAPU8.byteLength, files, zip');
            warm();
        }""")
    page.locator('[data-source="local"]').click()
    page.locator('[name="source"]').set_input_files(source)
    page.locator("button[data-field=source]").get_by_text(source.name).wait_for()
    page.locator("#run").click()
    page.locator("#save:visible,#message:visible").first.wait_for()
    assert page.locator("#save").is_visible(), page.locator("#message").text_content()
    timing = page.evaluate("window.mediaTiming")
    if not startup:
        before, after = page.evaluate("()=>[currentResult.before,currentResult.after]")
        if timing["job_received_python"]:
            assert before and after
        timing = dict(before=before, after=after, job_received_python=timing["job_received_python"])
    with page.expect_download() as event:
        page.locator("#save").click()
    assert digest(event.value.path()) == digest(source)
    page.close()
    return dict(page=html.name, html_bytes=html.stat().st_size, download_matches=True, **timing)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", type=Path)
    parser.add_argument("pages", nargs="+", type=Path)
    parser.add_argument("--startup", action="store_true")
    parser.add_argument("--rounds", type=int, default=1)
    parser.add_argument("-o", type=Path)
    args = parser.parse_args()
    if args.rounds < 1 or len({p.name for p in args.pages}) != len(args.pages):
        parser.error("Use at least one round and distinct HTML filenames.")
    target = args.o or Path(
        "build/media-startup.json" if args.startup else "build/media-memory.json"
    )
    results = []
    with sync_playwright() as pw:
        for i in range(args.rounds):
            for html in args.pages if i % 2 == 0 else reversed(args.pages):
                with pw.chromium.launch(executable_path=os.getenv("CHROME")) as browser:
                    version = browser.version
                    result = measure(browser, html, args.video, args.startup)
                    print(result, flush=True)
                    results.append(result)
    report = dict(
        chromium=version,
        input_bytes=args.video.stat().st_size,
        input_sha256=digest(args.video),
        metric=(
            "Offline, fresh browser per run, navigation start or Run click to enabled download. Includes automated file selection in navigation time. Verified each downloaded file afterwards."
            if args.startup
            else "Wasm capacity before execution and result transfer in bytes. Null for jobs without Python. Excludes browser memory."
        ),
        results=results,
    )
    if args.startup:
        report["medians"] = {
            html.name: {
                key: median(row[key] for row in results if row["page"] == html.name)
                for key in ("click_to_ready_ms", "open_to_ready_ms")
            }
            for html in args.pages
        }
        print(report["medians"])
    target.parent.mkdir(exist_ok=True, parents=True)
    target.write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
