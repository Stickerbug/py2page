"""Opt-in offline comparison of example-driven multi-task pages with native CLIs."""

import argparse
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "build/complex"
WEB = ROOT / "src/py2page/web"
SAMPLES = {"magick": "coast.png", "ffmpeg": "scene.mp4", "pandoc": "notes.md"}
COMMANDS = {
    "git": [
        "git diff --no-index -U3 -- before.txt after.txt",
        "git merge-file -p --diff3 before.txt base.txt after.txt",
    ],
    "magick": [
        "magick coast.png -resize 320x180^ -gravity center -extent 320x180 -strip cover.png",
        "magick coast.png -flop -negate -gravity Center -extent 240x160 inverted.png",
        "magick coast.png -thumbnail 240x180 -background '#f4f6fc' -gravity center -extent 300x210 -quality 90 card.webp",
    ],
    "pandoc": [
        "pandoc -f markdown -t html5 -s --toc --toc-depth=1 -N notes.md -o guide.html",
        "pandoc notes.md --from=markdown --to=html -s --shift-heading-level-by=1 --output=levels.html",
        "pandoc notes.md -t plain --wrap=auto --columns=36 -o text.txt",
    ],
    "ffmpeg": [
        "ffmpeg -ss 0.3 -i scene.mp4 -t 1 -vf scale=320:-2,fps=12 -c:v libx264 -crf 24 -preset veryfast -c:a aac -b:a 96k -movflags +faststart clip.mp4",
        "ffmpeg -i scene.mp4 -ss 0.2 -t 1 -an -c:v libx264 -preset veryfast -crf 28 quiet.mp4",
        "ffmpeg -i scene.mp4 -vn -t 1 -af volume=0.5 -ar 22050 -ac 1 audio.wav",
    ],
}


def build(name):
    path = BUILD / (name + ".html")
    args = [sys.executable, "-m", "py2page", "build", "--compact", "--language", "zh", "-o", path]
    if name == "git":
        args.extend(["--tool", name])
    else:
        for cmd in COMMANDS[name]:
            args.extend(["-e", cmd])
        args.extend(["-s", WEB / SAMPLES[name]])
    subprocess.run(args, check=True, cwd=ROOT)
    return path


def digest(data):
    return hashlib.sha256(data).hexdigest()


def command(page):
    return shlex.split(page.locator("#command").text_content())


def download(page, auto=False):
    if not auto:
        page.locator("#run").click()
    page.wait_for_selector("#message:visible,#save:visible", timeout=150000)
    assert page.locator("#save").is_visible(), page.locator("#log").text_content()[:500]
    assert not page.locator("#message").is_visible()
    with page.expect_download() as event:
        page.locator("#save").click()
    data = event.value.path().read_bytes()
    print("download", event.value.suggested_filename, len(data), flush=True)
    return data


def native(args, folder, raw=None, git=False):
    env = {**os.environ, "LC_ALL": "C", "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull}
    res = subprocess.run(args, input=raw, cwd=folder, capture_output=True, timeout=90, env=env)
    assert res.returncode == 0 or (git and res.returncode == 1), (args, res.stderr[-500:])
    return (res.stdout, res.returncode) if git else res.stdout


def verify_git(page, folder, data, args):
    expected, status = native(args, folder, git=True)
    assert expected == data, (expected[:490], data[:490])
    assert page.evaluate("currentResult.rc") == status
    return {"byte_identical": True, "exit": status}


def verify_magick(page, folder, data, args):
    native(args, folder)
    reference = (folder / args[-1]).read_bytes()

    def pixels(body):
        size = native(["magick", "identify", "-format", "%wx%h", "-"], folder, body).decode()
        raw = native(["magick", "-", "-depth", "8", "rgb:-"], folder, body)
        return size, raw

    size, pix = pixels(data)
    other, expected = pixels(reference)
    assert size == other and len(pix) == len(expected) > 0
    error = sum(abs(a - b) for a, b in zip(pix, expected, strict=True)) / len(pix)
    # The browser engine is Q8 and the native reference may be Q16.
    assert error < (5 if args[-1].endswith(".webp") else 1.5), error
    return {"size": size, "mean_abs_rgb_error_0_to_255": round(error, 4)}


def verify_pandoc(page, folder, data, args):
    native(args, folder)
    name = (
        next(x.split("=")[1] for x in args if x.startswith("--output="))
        if any(x.startswith("--output=") for x in args)
        else args[args.index("-o") + 1]
    )
    reference = (folder / name).read_bytes()
    if name.endswith(".txt"):
        # Different Pandoc releases use one or three spaces after a list marker.
        def normalize(text):
            return re.sub(rb"(?m)^- {1,3}(?=\w)", b"- ", text)

        assert normalize(data) == normalize(reference), (data, reference)
        return {
            "byte_identical": data == reference,
            "line_and_list_content_identical": True,
            "browser_bullet_spaces": len(re.search(rb"(?m)^-( +)A map", data)[1]),
            "native_bullet_spaces": len(re.search(rb"(?m)^-( +)A map", reference)[1]),
        }
    for html in (data, reference):
        assert b"Lighthouse" in html and b"<table" in html
        if "--toc" in args:
            assert b'id="TOC"' in html and b'data-number="1"' in html, html[-1900:]
            toc = html.split(b'id="TOC"', 1)[1].split(b"</nav>", 1)[0]
            assert b"weekend" in toc and b"The route" not in toc, toc
        else:
            assert b"<h2" in html and b"<h3" in html and b"<h1" not in html, html[-1200:]
    return {
        "html": "numbered headings and depth-one TOC"
        if "--toc" in args
        else "shifted heading levels",
        "table": True,
    }


def verify_ffmpeg(page, folder, data, args):
    native(["ffmpeg", "-loglevel", "error", "-y", *args[1:]], folder)
    output = folder / ("browser-" + args[-1])
    output.write_bytes(data)

    def probe(p):
        info = json.loads(
            native(
                ["ffprobe", "-v", "error", "-show_format", "-show_streams", "-of", "json", p],
                folder,
            )
        )
        summary = [
            {
                k: s[k]
                for k in (
                    "codec_name",
                    "width",
                    "height",
                    "channels",
                    "sample_rate",
                    "r_frame_rate",
                )
                if k in s
            }
            for s in info["streams"]
        ]
        return summary, float(info["format"]["duration"])

    streams, duration = probe(output)
    expected, other = probe(folder / args[-1])
    assert streams == expected and abs(duration - other) < 0.12, (
        streams,
        expected,
        duration,
        other,
    )
    if args[-1].endswith(".wav"):

        def pcm(path):
            return native(["ffmpeg", "-v", "error", "-i", path, "-f", "s16le", "-"], folder)

        import array

        x, y = (array.array("h", pcm(p)) for p in (output, folder / args[-1]))
        assert len(x) == len(y) and max(x) > 200
        assert sum(abs(a - b) for a, b in zip(x, y, strict=True)) / len(x) < 2
    return {"streams": streams, "seconds": round(duration, 3)}


CHECKS = {
    "git": verify_git,
    "ffmpeg": verify_ffmpeg,
    "magick": verify_magick,
    "pandoc": verify_pandoc,
}


def interactions(page, name, folder):
    def field(key):
        return page.locator(f'[name="{key}"]')

    if name == "git":
        field("favor").select_option("ours")
        expect(field("style")).to_be_hidden()
        assert "--ours" in command(page) and "--diff3" not in command(page)
        verify_git(page, folder, download(page), command(page))
        field("favor").select_option("manual")
        field("style").select_option("zdiff3")
        verify_git(page, folder, download(page), command(page))
        page.locator("#tabs button").first.click()
        field("-U").fill("0")
        field("space").select_option("all")
        for i, data in enumerate((b"first line\nhello  world\n", b"first line\nhelloworld\n")):
            f = folder / ("before.txt" if not i else "after.txt")
            f.write_bytes(data)
            field(f"input{i}").set_input_files(f)
        assert not download(page)
        expect(page.locator("#canvas")).to_contain_text("没有差异")
        field("space").select_option("normal")
        verify_git(page, folder, download(page), command(page))
        page.locator("#advanced summary").first.click()
        # Flags in collapsed sections are still ordinary controls.
        page.locator("#extra details").evaluate_all("nodes=>nodes.forEach(n=>n.open=true)")
        field("--full-index").check()
        field("--diff-algorithm").select_option("histogram")
        verify_git(page, folder, download(page), command(page))
        field("input0").set_input_files(
            {"name": "invalid.txt", "mimeType": "text/plain", "buffer": b"bad\x00txt"}
        )
        page.locator("#run").click()
        expect(page.locator("#message")).to_be_visible()
        expect(page.locator("#save")).to_be_hidden()
        page.locator("#about").click()
        with page.expect_download() as event:
            page.locator('#dialog a[download="xdiff-source.zip"]').click()
        with zipfile.ZipFile(event.value.path()) as z:
            assert z.testzip() is None and "xdiff/xdiffi.c" in z.namelist()
        page.locator("#close").click()
        return [
            "ours and zdiff3 match Git",
            "replace two inputs",
            "ignore whitespace",
            "zero context",
            "histogram and full index",
            "reject binary input",
            "offline source ZIP",
        ]
    if name == "ffmpeg":
        page.locator("#tabs button").first.click()
        page.locator("#advanced summary").first.click()
        page.locator("#extra details").evaluate_all("nodes=>nodes.forEach(n=>n.open=true)")
        field("-c:v").select_option("copy")
        for key in ("-vf", "-vf.fps", "-crf", "-preset"):
            expect(field(key)).to_be_hidden()
            assert key not in command(page)
        field("-an").check()
        expect(field("-c:a")).to_be_hidden()
        assert "-c:a" not in command(page) and "-b:a" not in command(page)
        field("-an").uncheck()
        field("-c:a").select_option("copy")
        assert "-b:a" not in command(page)
        field("-c:v").select_option("libx264")
        field("-vf").fill("256")
        field("-vf.fps").fill("15")
        assert "scale=256:-2,fps=15" in command(page)
        verify_ffmpeg(page, folder, download(page), command(page))
        return ["stream copy hides filters and bitrate", "edit filter chain and verify new stream"]
    if name == "pandoc":
        field("--wrap").select_option("none")
        expect(field("--columns")).to_be_hidden()
        assert not any(x.startswith("--columns") for x in command(page))
        page.locator("#tabs button").first.click()
        field("--toc").uncheck()
        expect(field("--toc-depth")).to_be_hidden()
        field("--toc").check()
        field("--standalone").uncheck()
        expect(field("--toc")).to_be_hidden()
        assert not any(x.startswith("--toc") for x in command(page))
        data = download(page)
        assert b'id="TOC"' not in data and b"<table" in data
        return ["wrap and columns", "standalone and TOC depth", "fragment without TOC"]
    page.locator("#tabs button").first.click()
    field("-resize").fill("360")
    assert "360x180^" in command(page) and "360x180" in command(page)
    verify_magick(page, folder, download(page), command(page))
    page.locator("#advanced summary").first.click()
    field("custom-canvas").check()
    field("-extent").fill("280")
    assert "280x180" in command(page) and "360x180^" in command(page)
    verify_magick(page, folder, download(page), command(page))
    return ["edit linked dimensions and verify pixels", "override canvas and verify pixels"]


def restore_git(folder):
    from py2page.gittools import demo_files

    for key, content in demo_files(True).items():
        (folder / key).write_bytes(content.encode())
    return folder


def check(browser, name, folder, path):
    if name == "git":
        restore_git(folder)
    else:
        shutil.copy(WEB / SAMPLES[name], folder)
    page = browser.new_page(
        offline=True, accept_downloads=True, viewport={"width": 1366, "height": 810}
    )
    page.set_default_timeout(30000)
    issues = []
    page.on("pageerror", lambda e: issues.append(str(e)[:180]))
    page.on(
        "request",
        lambda r: issues.append(r.url[:128]) if r.url.startswith(("http:", "https:")) else None,
    )
    page.goto(path.as_uri(), timeout=120000)
    tabs = page.locator("#tabs button")
    expect(tabs).to_have_count(len(COMMANDS[name]))
    titles = tabs.all_text_contents()
    assert len(set(titles)) == len(titles)
    version = (
        native([name, "-version" if name in {"magick", "ffmpeg"} else "--version"], folder)
        .decode()
        .splitlines()[0]
    )
    results = []
    for index, cmd in enumerate(COMMANDS[name]):
        if index:
            tabs.nth(index).click()
            expect(page.locator("#save")).to_be_hidden()
        args = command(page)
        print(name, index, args, flush=True)
        assert shlex.split(cmd) == args, (cmd, args)
        data = download(page, auto=name == "git" and index == 0)
        if not index:
            if name == "ffmpeg":
                page.wait_for_function("document.querySelector('#canvas video')?.readyState >= 2")
                page.locator("#canvas video").evaluate("v=>v.currentTime=0.4")
                page.wait_for_function("""() => {
                    const video = document.querySelector('#canvas video');
                    return video.currentTime > 0 && !video.seeking && video.readyState >= 2;
                }""")
                # Let Chromium fade out its buffering indicator before the README capture.
                page.wait_for_timeout(1200)
            page.mouse.move(0, 0)
            page.evaluate("window.scrollTo(0,0)")
            page.screenshot(path=BUILD / (name + ".png"))
        result = CHECKS[name](page, folder, data, args)
        results.append(
            {
                "example": cmd,
                "tab": titles[index],
                "exact_argv": True,
                "bytes": len(data),
                "sha256": digest(data),
                "verified": result,
            }
        )
    extra = interactions(page, name, folder)
    page.locator("#reset").click()
    assert command(page) == shlex.split(COMMANDS[name][0])
    page.set_viewport_size({"width": 360, "height": 810})
    if not page.evaluate('document.documentElement.classList.contains("dark")'):
        page.locator("#theme").click()
    assert page.evaluate('document.documentElement.classList.contains("dark")')
    if name == "git":
        assert download(page) == native(COMMANDS[name][0].split(), restore_git(folder), git=True)[0]
    page.evaluate("window.scrollTo(0,0)")
    page.screenshot(path=BUILD / (name + "-mobile.png"))
    assert page.evaluate("document.body.scrollWidth <= innerWidth")
    engine = page.evaluate("spec.engine.label")
    page.close()
    assert not issues, issues
    return dict(
        engine=engine,
        native=version,
        bytes=path.stat().st_size,
        sha256=digest(path.read_bytes()),
        cases=results,
        additional=extra,
        issues=issues,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reuse", action="store_true")
    parser.add_argument("tools", nargs="*")
    args = parser.parse_args()
    BUILD.mkdir(parents=True, exist_ok=True)
    tools = args.tools or list(COMMANDS)
    failed = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("CHROME"))
        report = {
            "chromium": browser.version,
            "offline": True,
            "protocol": "file:",
            "viewports": ["1366x810 light", "360x810 dark"],
            "tools": {},
        }
        for name in tools:
            try:
                path = BUILD / (name + ".html") if args.reuse else build(name)
                with tempfile.TemporaryDirectory() as tmp:
                    info = check(browser, name, Path(tmp), path)
                    report["tools"][name] = info
                    (BUILD / (name + ".json")).write_text(
                        json.dumps(info, indent=2, ensure_ascii=False) + "\n"
                    )
                    print("ok", name, flush=True)
            except Exception:
                import traceback

                traceback.print_exc()
                failed.append(name)
        browser.close()
    if failed:
        raise SystemExit("Failed: " + ", ".join(failed))
    if not args.tools:
        (BUILD / "report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
