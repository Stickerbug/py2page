"""Measure repeated runs of one or two trusted, deterministic JS pages in offline Chromium."""

import argparse
import hashlib
import json
import os
import statistics
from pathlib import Path

from playwright.sync_api import sync_playwright

from py2page.verify import downloads

# Both versions get a fresh worker on every click. Polling granularity is
# deliberate. Browser automation and saving files are outside the interval.
CLICK = """async () => {
  discardStandby()
  const btn=document.getElementById("run")
  if (btn.disabled) throw Error("Page is not ready")
  const reuse=bundle.assets.module instanceof Blob
  const start=performance.now()
  btn.click()
  while(btn.disabled){
    if (performance.now()-start>180000) throw Error("Timed out")
    await new Promise(resolve=>setTimeout(resolve,4))
  }
  const ms=Math.round(performance.now()-start)
  return {ms,reuse,files:currentResult?.files.map(f=>f.name)}
}"""


def measure(browser, paths, rounds):
    pages = []
    results = []
    errors = []
    baseline = None
    for path in paths:
        p = browser.new_page(offline=True, service_workers="block", accept_downloads=True)
        p.on("pageerror", lambda e: errors.append(str(e)[:160]))
        p.on(
            "request",
            lambda r: (
                errors.append("External request") if r.url.startswith(("http:", "https:")) else None
            ),
        )
        p.goto(path.resolve().as_uri())
        p.locator("#run:enabled").wait_for()
        pages.append(p)
        results.append({"name": path.name, "bytes": path.stat().st_size, "ms": [], "cached": []})
    for i in range(rounds + 1):
        order = list(range(len(paths)))
        if i % 2:
            order.reverse()
        for j in order:
            p = pages[j]
            sample = p.evaluate(CLICK)
            if not sample.get("files") or errors:
                raise ValueError(f"Missing result or page error for {paths[j]}: {errors}")
            data = downloads(p, sample["files"])
            digests = {k: hashlib.sha256(v).hexdigest() for k, v in sorted(data.items())}
            if baseline is None:
                baseline = digests
            if not digests or digests != baseline or errors:
                raise ValueError("Different downloads or a browser error during timing")
            results[j]["ms"].append(sample["ms"])
            results[j]["cached"].append(sample["reuse"])
    for p, r in zip(pages, results, strict=True):
        p.close()
        r["medianAfterWarmupMs"] = statistics.median(r["ms"][1:])
    return dict(chromium=browser.version, offline=True, outputs=baseline, runs=results)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("pages", type=Path, nargs="+")
    cli.add_argument("--rounds", type=int, default=7)
    args = cli.parse_args()
    if len(args.pages) > 2 or not 1 <= args.rounds <= 100:
        cli.error("Use one or two files and 1 to 100 measured rounds.")
    with sync_playwright() as pw:
        engine = pw.chromium.launch(executable_path=os.environ.get("CHROMIUM"))
        measurements = measure(engine, args.pages, args.rounds)
        engine.close()
    print(json.dumps(measurements, indent=2))
