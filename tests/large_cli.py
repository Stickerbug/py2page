"""Optional, version-sensitive measurement. Runs the listed help/version commands
only, then round-trips example argv through generated, offline command editors.
None of the examples are submitted to a shell or executed.
"""

import json
import os
import shlex
import subprocess
from pathlib import Path

from playwright.sync_api import sync_playwright
from reference_options import compare

from py2page.catalog import render_catalog
from py2page.helptext import from_help
from py2page.output import write_page

CASES = {
    "rg": [
        "-in --hidden -g '*.py' -g '!test*' 'Hello World' src",
        "-C3 --color=never --json -- 'a-b' .",
    ],
    "docker run": [
        "--rm -it --name temp -p 8080:80 -p 8443:443 nginx:alpine",
        "--cpus=1.5 -m 512m --read-only alpine echo 'two words'",
    ],
    "ruff check": [
        "--select E,F --output-format=json --target-version py312 src",
        "--fix --ignore E501 --isolated -",
    ],
    "git diff": [
        "--stat --color=always -U3 -- 'my file.py'",
        "--no-color --name-only HEAD~1 HEAD -- src",
    ],
    "git commit": ["-am 'handle spaces'", "--amend --no-edit --no-verify"],
    "gh pr list": [
        "-s open -l bug -l 'needs review' -L 10",
        "--json title,number --jq '.[].title'",
    ],
    "uv pip install": [
        "-p 3.12 --dry-run -r requirements.txt",
        "--no-deps --upgrade 'ruff==0.17.8'",
    ],
    "ruff format": ["--line-length 92 --target-version py311 -", "--check --diff src"],
    "tar": ["-czf out.tar.gz --exclude='*.pyc' -C src .", "-xf archive.tar -C output"],
    "pandoc": [
        "-f markdown -t html --toc -o out.html 'my book.md'",
        "--from=markdown --to=plain --standalone input.md",
    ],
    "magick": [
        "input.jpg -auto-orient -resize 320x -quality 85 thumb.jpg",
        "input.png -set label 'Red cat' -strip out.png",
    ],
    "ffmpeg": [
        "-ss 5 -i demo.mp4 -c:v libx264 -vf scale=720:-2 -an clip.mp4",
        "-i demo.mp4 -map 0:v -map 0:a -c copy copy.mkv",
        "-i demo.mp4 -c:v libx264 -crf 23 output.mp4",
    ],
    "jq": ["-r '.[] | .name' data.json", "--arg name 'a b' -c '.[] | select(.name == $name)'"],
    "prettier": ["--parser typescript --single-quote --print-width 90 src.ts", "--check '**/*.js'"],
    "esbuild": [
        "--loader=ts --target=es2019 --minify",
        "--bundle --define:DEBUG=false --format=esm app.js --outfile=out.js",
    ],
    # Held out from parser development. No URL below is visited.
    "curl": [
        "-fsSL --retry 2 -o out.txt https://example.invalid/a",
        "--connect-timeout 10 --max-time 30 https://example.invalid/b",
    ],
    "wget": [
        "-q -O out.txt --tries=3 https://example.invalid/a",
        "-c --limit-rate=100k https://example.invalid/b",
    ],
    "ffprobe": [
        "-v error -show_streams -show_format -of json demo.mp4",
        "-select_streams v:0 -show_entries stream=codec_name,width,height demo.mp4",
    ],
}
HELD = {"curl", "wget", "ffprobe"}
BUILD = Path("build/large-cli").resolve()


def inspect(program, extended):
    name, *sub = program.split()
    binary = os.getenv(name.upper(), name)
    env = {
        **os.environ,
        "LC_ALL": "C",
        "COLUMNS": "110",
        "NO_COLOR": "1",
        "GH_NO_UPDATE_NOTIFIER": "1",
        "GH_NO_EXTENSION_UPDATE_NOTIFIER": "1",
    }

    def run(args):
        result = subprocess.run(
            [binary, *args],
            env=env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=15,
        )
        return result.stdout or result.stderr

    switches = {
        "git": ["-h"],
        "magick": ["-help"],
        "ffmpeg": ["-hide_banner", "-h", "long"],
        "ffprobe": ["-hide_banner", "-h", "long"],
        "curl": ["--help", "all"],
    }.get(name, ["--help"])
    version = run(
        ["-version" if name in ("ffmpeg", "ffprobe", "magick") else "--version"]
    ).splitlines()[0][:78]
    text = run(sub + switches)
    if extended:
        if program == "git diff":
            text = [run(["diff", "--no-index", "-h"]), text]
        elif program == "ffmpeg":
            text = [text, run(["-hide_banner", "-h", "encoder=libx264"])]
    return text, version


def audit(browser, program, examples, extended=False):
    text, version = inspect(program, extended)
    args = []
    failures = []
    for line in examples:
        full = program + " " + line
        try:
            from_help(text, program, [full])
        except ValueError as e:
            failures.append({"command": full, "reason": str(e)})
        else:
            args.append(full)
    spec = from_help(text, program, args, language="zh")
    stats = compare(program, spec["options"])
    path = BUILD / (program.replace(" ", "-") + ("-extended" if extended else "") + ".html")
    write_page(path, render_catalog(spec), [])
    page = browser.new_page(offline=True, viewport={"width": 1300, "height": 875})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on(
        "request",
        lambda r: errors.append(r.url[:120]) if r.url.startswith(("http:", "https:")) else None,
    )
    page.goto(path.as_uri())
    for i, example in enumerate(args):
        if i:
            page.locator("#tabs button").nth(i).click()
        actual = page.locator("#argv").text_content()
        if shlex.split(actual) != shlex.split(example):
            failures.append(dict(command=example, reason=actual))
    if program == "rg":
        page.locator("#tabs button").first.click()
        page.locator("#query").fill("--max-depth")
        page.locator('[data-flag="--max-depth"]').click()
        page.locator('[name="--max-depth"]').fill("8")
        assert "--max-depth=8" in shlex.split(page.locator("#argv").text_content())
        page.locator("#add-argument").click()
        page.locator("#inputs input").last.fill("more files")
        assert shlex.split(page.locator("#argv").text_content())[-1] == "more files"
        page.locator("#inputs .field button").last.click()
        assert "more files" not in page.locator("#argv").text_content()
        page.locator("#reset").click()
        page.locator("#query").fill("--hidden")
        page.evaluate("window.scrollTo(0,0)")
        page.screenshot(path=str(BUILD / "rg.png"))
        page.set_viewport_size({"width": 360, "height": 780})
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    assert not errors, errors[:3]
    page.close()
    return dict(
        version=version,
        held_out=program in HELD,
        catalog=len(spec["options"]),
        ambiguous=spec["inspection"]["ambiguous"],
        signatures=stats,
        examples=len(examples),
        round_trips=len(examples) - len(failures),
        failures=failures,
    )


def main():
    BUILD.mkdir(exist_ok=True, parents=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("CHROME"))
        data = dict(chromium=browser.version, mode="offline command editor", scopes={})
        for program, examples in CASES.items():
            item = audit(browser, program, examples)
            data["scopes"][program] = item
            print(
                program,
                item["catalog"],
                item["signatures"]["mismatches"],
                item["failures"],
                flush=True,
            )
        data["extended"] = {
            name: audit(browser, name, CASES[name], True) for name in ("git diff", "ffmpeg")
        }
        browser.close()
    (BUILD / "help-audit.json").write_text(json.dumps(data, indent=2) + "\n")
    for entry in (data["scopes"] | data["extended"]).values():
        assert not entry["failures"], entry["failures"]
    for program in ("rg", "docker run", "ruff check"):
        entry = data["scopes"][program]
        assert (
            not entry["signatures"]["mismatches"]
            and not entry["signatures"]["extra"]
            and not entry["failures"]
        )


if __name__ == "__main__":
    main()
