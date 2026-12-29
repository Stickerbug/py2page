"""Generate a real multi-example page and verify downloads in offline Chromium."""

import json
import os
import subprocess
import sys

from media_browser import BUILD, WEB, open_page, rejected, run, tab
from playwright.sync_api import sync_playwright

from py2page.catalog import make_catalog
from py2page.cli import parser, plan
from py2page.video import VERSION

SOURCE = "https://example.invalid/not-embedded"
EXAMPLES = [
    '-f "best[height<=540]" --cookies=not-embedded.txt -o "travel.%(ext)s"',
    "-f best -o full.%(ext)s",
    "--no-download --write-srt --srt-langs en --sub-format vtt -o notes.%(ext)s",
    "-F",
    "-x --audio-format mp3",
]


def audit_spellings():
    """Syntax probes only. Do not execute any of the generated argument lists."""
    cli = parser()
    package = f"yt-dlp=={VERSION}"
    options = make_catalog(cli.parse_args(["commands", "--package", package]))["options"]
    probes = [(o["flag"], alias, o["arity"]) for o in options for alias in o["aliases"]]
    for start in range(0, len(probes), 64):
        batch = probes[start : start + 64]
        args = ["check", "--package", package]
        for _, alias, arity in batch:
            args += ["-e", " ".join(["yt-dlp", alias, *(["EXAMPLE_VALUE"] * arity), SOURCE])]
        spec = plan(cli.parse_args(args))[-1]
        assert len(spec["tasks"]) == len(batch)
        for (flag, spelling, _), task in zip(batch, spec["tasks"], strict=True):
            (binding,) = task["bindings"]
            assert binding["flag"] == flag and binding["spelling"] == spelling
    print(f"Bound {len(probes)} spellings across {len(options)} declarations", flush=True)
    return len(probes)


def build():
    BUILD.mkdir(exist_ok=True)
    out = BUILD / "media-examples.html"
    args = [
        sys.executable,
        "-m",
        "py2page",
        "build",
        "--package",
        "yt-dlp",
        "--language",
        "zh",
        "--compact",
        "--fast-start",
        "--zip",
        "--json",
        "-o",
        out,
    ]
    for options in EXAMPLES:
        args += ["-e", f"yt-dlp {options} {SOURCE}"]
    result = subprocess.run(args, capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr
    spec = json.loads(result.stdout)
    assert "not-embedded" not in result.stdout and b"not-embedded" not in out.read_bytes()
    assert spec["media"]["declaredOptions"] == 250 and not spec["media"]["links"]
    assert len(spec["tasks"]) == len(EXAMPLES)
    assert spec["tasks"][2]["entry"]["target"] == "captions"
    return out, spec


def main():
    spellings = audit_spellings()
    path, spec = build()
    requests, errors = [], []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("CHROME") or None)
        p = open_page(browser, path, errors, requests, True)
        summary = p.locator(".bindings summary")
        assert "--cookies" in summary.inner_text()
        assert not p.locator("#mediaURL").count() and not p.locator("#download-via-site").count()
        summary.click()
        assert "--cookies" in p.locator(".bindings").inner_text()
        field = p.locator('[name="--output"]')
        quality = p.locator('[name="--format"]')
        assert field.input_value() == "travel" and "540" in quality.input_value()
        for width in [1366, 390, 320]:
            p.set_viewport_size(dict(width=width, height=875))
            assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
            p.screenshot(path=BUILD / f"examples-{width}.png", full_page=True)
        p.set_viewport_size(dict(width=1366, height=875))
        summary.click()
        field.fill("../bad")
        p.locator("#run").click()
        assert "文件名" in p.locator("#message").inner_text()
        field.fill("lesson")
        assert run(p, "lesson.webm").read_bytes() == (WEB / "bay-360.webm").read_bytes()
        p.wait_for_function("()=>document.querySelector('video')?.readyState>=2")
        p.locator("video").evaluate("v=>{v.currentTime=3;}")
        p.wait_for_timeout(1650)
        p.screenshot(path=BUILD / "examples-output.png", full_page=True)
        tab(p, 1)
        assert (
            not summary.count()
            and quality.input_value() == "best"
            and field.input_value() == "full"
        )
        assert run(p, "full.webm").read_bytes() == (WEB / "bay-720.webm").read_bytes()
        tab(p, 0)
        assert field.input_value() == "lesson" and "540" in quality.input_value()
        tab(p, 2)
        assert p.locator('[name="--sub-langs"]').input_value() == "en"
        sub_format = p.locator('[name="--sub-format"]')
        assert sub_format.input_value() == "vtt"
        assert run(p, "notes.en.vtt").read_bytes() == (WEB / "bay.en.vtt").read_bytes()
        sub_format.select_option("srt")
        rejected(p, "字幕")
        tab(p, 4)
        assert "--audio-format" in summary.inner_text()
        assert not requests and not errors
        report = dict(
            chromium=browser.version,
            offline=True,
            protocol="file:",
            live_sites=False,
            declarations=spec["media"]["declaredOptions"],
            spellings_parsed_only=spellings,
            tasks=len(EXAMPLES),
            examples_remain_private=True,
            independent_presets=True,
            missing_caption_format_rejected=True,
            verified_downloads={
                "lesson.webm": "360p",
                "full.webm": "720p",
                "notes.en.vtt": "English",
            },
            http_requests=len(requests),
            errors=errors,
        )
        browser.close()
    (BUILD / "media-examples.json").write_text(json.dumps(report, indent=2) + "\n")
    print(report)


if __name__ == "__main__":
    main()
