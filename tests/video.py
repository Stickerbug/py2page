"""Optional real yt-dlp integration. Run from the repo with test and native extras."""

import argparse
import hashlib
import json
import os
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

from py2page.catalog import make_catalog
from py2page.cli import parser
from py2page.native import arguments
from py2page.video import DEPENDENCIES, NATIVE_RULES, VERSION

BUILD = Path("build")
URL = "https://youtu.be/abcdefghijk?t=1&list=example"
# Compare static declarations with the trusted reference installation in a separate process.
REFERENCE = """
import json, optparse, sys
from importlib.metadata import version
from yt_dlp.options import create_parser
parser = create_parser()
options = [[o._short_opts + o._long_opts, group.title, o.nargs if o.takes_value() else 0]
           for group in parser.option_groups for o in group.option_list
           if o.help != optparse.SUPPRESS_HELP]
for args in json.load(sys.stdin):
    _, urls = parser.parse_args(args)
    assert urls == [args[-1]]
print(json.dumps([version('yt-dlp'), options]))
"""


def audit(python):
    spec = make_catalog(parser().parse_args(["commands", "--package", f"yt-dlp=={VERSION}"]))
    examples = {"--audio-quality": "192K", "--sub-langs": "en,zh-Hans", "--limit-rate": "1M"}
    probes = []
    for flag, rule in NATIVE_RULES.items():
        values = {p: True for p in DEPENDENCIES.get(flag, ())[:1]}
        values[flag] = (
            True
            if rule is None
            else rule[0]
            if isinstance(rule, tuple)
            else examples.get(flag, "2")
        )
        probes.append(arguments({"url": URL, "options": values}, "local", True))
    version, reference = json.loads(
        subprocess.check_output(
            [python, "-I", "-c", REFERENCE], input=json.dumps(probes), text=True
        )
    )
    assert version == VERSION
    static = [[o["aliases"], o["group"], o["arity"]] for o in spec["options"]]
    assert sorted(reference) == sorted(static)
    assert {o["flag"] for o in spec["options"] if o.get("native")} == set(NATIVE_RULES)
    return dict(
        version=version,
        public_options=len(reference),
        spellings=sum(len(a) for a, _, _ in reference),
        groups=len({g for _, g, _ in reference}),
        native_parse_probes=len(probes),
    )


def monitor(page, prefix):
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.on(
        "request",
        lambda r: (
            errors.append("unexpected request") if not r.url.startswith((prefix, "data:")) else None
        ),
    )
    page.set_default_timeout(30000)
    return errors


def offline(browser, page_path, groups):
    pg = browser.new_page(offline=True, viewport={"width": 1366, "height": 885})
    errors = monitor(pg, "file:")
    pg.goto(page_path.resolve().as_uri())
    pg.evaluate("document.fonts.ready")
    assert pg.locator("#groups summary").count() == groups
    assert pg.locator("#start").is_hidden()
    pg.screenshot(path=BUILD / "studio.png", full_page=True)

    def add(flag):
        pg.locator("#query").fill(flag)
        pg.locator(f'[data-flag="{flag}"]').click()

    def cmd():
        return shlex.split(pg.locator("#argv").text_content())

    add("--version")
    assert "VIDEO_URL" not in cmd()
    pg.locator("#reset").click()
    pg.locator("[name=url]").fill(URL)
    pg.locator("#tabs button").nth(1).click()
    assert cmd()[-1] == URL
    pg.locator('[name="--extract-audio"]').uncheck()
    assert "--audio-format" not in cmd() and pg.locator('[name="--audio-quality"]').is_disabled()
    pg.locator('[name="--extract-audio"]').check()
    pg.locator('[name="--audio-quality"]').select_option("128K")
    assert "128K" in cmd()
    add("--no-playlist")
    add("--yes-playlist")
    assert "--no-playlist" not in cmd() and "--yes-playlist" in cmd()
    flag = "--replace-in-metadata"
    add(flag)
    add(flag)
    values = ["title", "O'Brien", "Two words", "artist", "old", "new"]
    for i, value in enumerate(values):
        pg.locator(f'[name="{flag}"]').nth(i).fill(value)
    assert cmd()[-9:-1] == [flag, *values[:3], flag, *values[3:]]
    pg.locator("#shell").select_option("ps")
    assert "'O''Brien'" in pg.locator("#argv").text_content()
    add("--password")
    pg.locator('input[type="password"]').fill("test-value")
    assert "REDACTED" in cmd() and "test-value" not in pg.locator("#argv").text_content()
    for width in (320, 390):
        pg.set_viewport_size({"width": width, "height": 820})
        assert pg.evaluate("document.documentElement.scrollWidth <= innerWidth")
    pg.locator("#reset").click()
    pg.locator("#query").fill("audio")
    pg.evaluate("window.scrollTo(0,0)")
    pg.screenshot(path=BUILD / "studio-mobile.png", full_page=True)
    pg.close()
    assert not errors, errors


def native(browser, launcher, folder):
    cmd = [*launcher, "--language", "zh", "--no-open", "--output-dir", folder]
    results = {}
    with subprocess.Popen(cmd, stdout=subprocess.PIPE, text=True) as proc:
        try:
            proc.stdout.readline()
            link = proc.stdout.readline().strip()
            assert link.startswith("http://127.0.0.1:")
            pg = browser.new_page(viewport={"width": 1366, "height": 880})
            errors = monitor(pg, link.split("#")[0])
            pg.goto(link)
            pg.get_by_role("button", name="使用样片").click()
            pg.mouse.move(0, 0)
            pg.screenshot(path=BUILD / "native.png", full_page=True)
            for index, filename in [
                (0, "media.mp4"),
                (1, "media.mp3"),
                (2, "media.en.vtt"),
                (3, None),
            ]:
                pg.locator("#tabs button").nth(index).click()
                pg.locator("#start").click()
                pg.wait_for_function("()=>!busy")
                assert pg.locator("#outcome").get_attribute("data-state") == "done", pg.locator(
                    "#logs"
                ).text_content()[-250:]
                if filename:
                    path = next(folder.rglob(filename))
                    assert filename in pg.locator("#saved").text_content()
                    if index == 2:
                        assert path.read_bytes() == Path("src/py2page/web/sample.vtt").read_bytes()
                        results[filename] = "matches the entire WebVTT fixture"
                        continue
                    meta = json.loads(
                        subprocess.check_output(
                            [
                                "ffprobe",
                                "-v",
                                "error",
                                "-show_format",
                                "-show_streams",
                                "-of",
                                "json",
                                path,
                            ]
                        )
                    )
                    codecs = [stream["codec_name"] for stream in meta["streams"]]
                    assert 1.9 < float(meta["format"]["duration"]) < 2.2
                    if index == 0:
                        assert path.read_bytes() == Path("src/py2page/web/sample.mp4").read_bytes()
                        assert codecs == ["h264", "aac"]
                        results["matched_sample_sha256"] = hashlib.sha256(
                            path.read_bytes()
                        ).hexdigest()
                    else:
                        assert codecs == ["mp3"]
                    results[filename] = dict(
                        codecs=codecs, seconds=float(meta["format"]["duration"])
                    )
                else:
                    assert "mp4" in pg.locator("#logs").text_content()
                    results["list_formats"] = "mp4"
            pg.locator("#start").click()
            pg.locator("#cancel").click()
            pg.locator("#outcome[data-state=cancelled]").wait_for()
            pg.locator("#scope").click()
            pg.locator("#query").fill("--exec")
            pg.locator('[data-flag="--exec"]').click()
            assert pg.locator("#start").is_disabled()
            pg.locator("#quit").click()
            pg.locator("#quit:disabled").wait_for()
            assert proc.wait(timeout=10) == 0
            pg.close()
            assert not errors, errors
            return dict(results, cancelled=True, blocked_exec=True, exit=0)
        finally:
            if proc.poll() is None:
                proc.kill()


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument(
        "--python", default=sys.executable, help="Interpreter with the native extra installed"
    )
    cli.add_argument("--launcher", type=Path, help="Also test a frozen executable")
    args = cli.parse_args()
    BUILD.mkdir(exist_ok=True)
    report = dict(catalog=audit(args.python), live_youtube_tested=False)
    html = BUILD / "yt-commands.html"
    subprocess.run(
        [
            sys.executable,
            "-m",
            "py2page",
            "commands",
            "--package",
            f"yt-dlp=={VERSION}",
            "--language",
            "zh",
            "--zip",
            "-o",
            html,
        ],
        check=True,
    )
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("CHROME") or None)
        offline(browser, html, report["catalog"]["groups"])
        report.update(
            chromium=browser.version,
            offline_html_bytes=html.stat().st_size,
            unexpected_browser_requests=0,
        )
        launchers = {"python": [args.python, "-I", "-m", "py2page", "native", "yt-dlp"]}
        if args.launcher:
            launchers["frozen"] = [str(args.launcher.resolve())]
        for name, cmd in launchers.items():
            with tempfile.TemporaryDirectory() as tmp:
                report[name] = native(browser, cmd, Path(tmp))
        browser.close()
    (BUILD / "video.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
