"""Compare the same app before and after the changes, in offline Chromium."""

import argparse
import hashlib
import json
import os
from pathlib import Path

from playwright.sync_api import sync_playwright

here = Path(__file__).resolve().parent
repo = here.parent
report = []
ref = json.loads((repo / "docs/verification.json").read_text())["cases"]
observer = """() => {
  window.runs=[];
  window.Worker=class extends Worker {
    constructor(...args){
      super(...args);
      this.mark={start:performance.now()};
      runs.push(this.mark);
      this.addEventListener("message",({data})=>{
        if(data.phase==='running') this.mark.running=performance.now();
        if(data.error || data.files) this.mark.reply=performance.now();
      });
    }
    postMessage(msg,...args){
      if (msg.assets) {this.mark.cache = msg.compiled instanceof WebAssembly.Module;this.mark.blob=msg.assets['python_stdlib.zip'] instanceof Blob;}
      if (msg.config) this.mark.sent=performance.now();
      super.postMessage(msg,...args);
    }
  };
  document.addEventListener("click",e=>{if(e.target.closest("#run")) window.clicked=performance.now()},true);
  new MutationObserver(()=>{
    let m=runs.findLast(x=>x.reply);
    if(m && !m.visible && !document.querySelector("#save")?.hidden){
      m.visible=performance.now();m.click=window.clicked||0;
    }
  }).observe(document,{childList:true,subtree:true,attributes:true,attributeFilter:["hidden"]});
}"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "pages", nargs="+", type=Path, help="Generated demo.html, compact.html or black.html"
    )
    parser.add_argument(
        "--cold",
        type=int,
        metavar="N",
        default=0,
        help="Measure only first results, in a fresh browser process per file, for N rounds",
    )
    parser.add_argument("-o", type=Path, default=repo / "build/performance.json")
    args = parser.parse_args()
    if args.cold < 0:
        parser.error("--cold must be nonnegative")
    with sync_playwright() as pw:
        browser = None
        rounds = range(args.cold or 1)
        sequence = [
            (i, page)
            for i in rounds
            for page in (args.pages if i % 2 == 0 else reversed(args.pages))
        ]
        for trial, rel in sequence:
            if not browser:
                browser = pw.chromium.launch(executable_path=os.environ.get("CHROME"))
                print("browser", browser.version)
            src = Path(rel).resolve()
            name = src.stem
            ctx = browser.new_context(offline=True, accept_downloads=True)
            p = ctx.new_page()
            p.set_default_timeout(91000)
            p.add_init_script("(" + observer + ")()")
            err = []
            p.on("pageerror", lambda e: err.append(str(e)[:300]))
            p.on(
                "request",
                lambda r: (
                    err.append(r.url[:100]) if r.url.startswith(("http:", "https:")) else None
                ),
            )
            p.goto(src.as_uri(), wait_until="domcontentloaded")
            scenarios = ["initial"] if args.cold else ["initial", "repeat-1", "repeat-2", "warm"]
            for i, scenario in enumerate(scenarios):
                if scenario == "warm":
                    p.evaluate(
                        "document.querySelector('#fields').dispatchEvent(new Event('change',{bubbles:true}))"
                    )
                    if p.evaluate(
                        "typeof standby !=='undefined' && !!standby && 'prepared' in standby"
                    ):
                        p.wait_for_function("()=>standby?.prepared")
                    else:
                        p.workers[-1].evaluate(
                            """async ()=>{while(typeof ready==='undefined')await new Promise(r=>setTimeout(r,20));await ready;}"""
                        )
                if i or name not in ("demo", "compact"):
                    p.evaluate("document.querySelector('#run').click()")
                p.wait_for_function(
                    "n=>!!runs[n]?.visible || !document.querySelector('#message').hidden", arg=i
                )
                assert not p.locator("#message").is_visible(), p.locator("#log").text_content()[
                    :360
                ]
                d = p.evaluate("n=>runs[n]", i)
                with p.expect_download() as saved:
                    p.locator("#save").click()
                digest = hashlib.sha256(saved.value.path().read_bytes()).hexdigest()
                assert digest == ref["palette" if name in ("demo", "compact") else name]["sha256"]
                assert not err, err
                stats = dict(
                    src=src.parent.name,
                    name=name,
                    scenario=scenario,
                    warm_ms=round(max(0, d["click"] - d["start"])),
                    elapsed_ms=round(d["visible"] - d["click"]),
                    prepare_ms=round(d["running"] - d["click"]),
                    execute_ms=round(d["reply"] - d["running"]),
                    wasm=d["cache"],
                    blobs=d["blob"],
                )
                if args.cold:
                    stats.update(
                        round=trial + 1,
                        page_ms=round(d["visible"]),
                        bytes=src.stat().st_size,
                        chromium=browser.version,
                        sha256=digest,
                    )
                print(stats, flush=True)
                report.append(stats)

            ctx.close()
            if args.cold:
                browser.close()
                browser = None
        if browser:
            browser.close()

    args.o.parent.mkdir(parents=True, exist_ok=True)
    args.o.write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
