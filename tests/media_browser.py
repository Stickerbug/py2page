"""Optional yt-dlp / media integration. Requires Chromium, ffprobe and the test extra."""

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import zipfile
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "src/py2page/web"
BUILD = ROOT / "build"
PUBLIC = {
    "https://raw.githubusercontent.com/web-platform-tests/wpt/master/media/white.mp4": "5723edef39d5649116ae76ea0fe3144a7d183658fbe218df567775b2db490bf7",
    "https://raw.githubusercontent.com/mdn/interactive-examples/main/live-examples/media/cc0-videos/flower.mp4": "0cd83d944a6ca7822b4a8306cecc60a36e859b041f6702c6a1ad9ead78924451",
}
ORIGIN = "https://media.example.invalid"


def build(links=False, *, session=False, download_url=None, sign_in_path=None):
    mode = "session" if session else "links" if links else "offline"
    args = ["--package", "yt-dlp"]
    if download_url:
        mode = "preset"
        args = ["--download-url", download_url]
    elif mode != "offline":
        args.append("--media-" + mode)
    if sign_in_path:
        args.extend(["--sign-in-path", sign_in_path])
    path = BUILD / f"media-{mode}.html"
    subprocess.run(
        [
            sys.executable,
            "-m",
            "py2page",
            "build",
            "--language",
            "zh",
            "--compact",
            "--fast-start",
            "--zip",
            "-o",
            path,
            *args,
        ],
        check=True,
    )
    with zipfile.ZipFile(path.with_suffix(".zip")) as z:
        assert z.read(path.name) == path.read_bytes()
    return path


def packets(path, track):
    raw = subprocess.check_output(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            track,
            "-show_packets",
            "-show_entries",
            "packet=data_hash",
            "-show_data_hash",
            "sha256",
            "-of",
            "json",
            path,
        ]
    )
    return [packet["data_hash"] for packet in json.loads(raw)["packets"]]


def run(page, name):
    started = time.monotonic()
    page.locator("#run").click()
    page.locator("#save:visible,#message:visible").first.wait_for()
    assert not page.locator("#message").is_visible(), page.locator("#message").text_content()
    with page.expect_download() as event:
        page.locator("#save").click()
    item = event.value
    assert item.suggested_filename == name, item.suggested_filename
    print(name, round(time.monotonic() - started, 2), "s", flush=True)
    return item.path()


def rejected(page, expected):
    page.locator("#run").click()
    page.locator("#message:visible,#save:visible").first.wait_for()
    message = page.locator("#message").text_content()
    assert expected in message, message
    assert not page.locator("#save").is_visible()
    print("Expected error", message, flush=True)


def tab(page, i):
    page.locator("#tabs button").nth(i).click()


def open_page(browser, path, errors, requests, offline):
    page = browser.new_page(
        offline=offline, accept_downloads=True, viewport={"width": 1366, "height": 875}
    )
    page.set_default_timeout(90000)
    page.on("pageerror", lambda e: errors.append(str(e)[:150]))
    page.on(
        "request", lambda r: requests.append(r) if r.url.startswith(("http:", "https:")) else None
    )
    page.goto(path.as_uri())
    page.evaluate("document.fonts.ready")
    return page


def offline_checks(browser, path, report):
    requests = []
    p = open_page(browser, path, report["errors"], requests, True)
    assert not p.locator('[data-source="link"]').count()
    assert "connect-src 'none'" in p.locator("meta[http-equiv]").get_attribute("content")
    start = time.monotonic()
    p.wait_for_function("()=>standby?.prepared")
    report["idle_warmup_s"] = round(time.monotonic() - start, 2)
    start = time.monotonic()
    best = run(p, "media.webm")
    report["warm_click_to_download_s"] = round(time.monotonic() - start, 2)
    assert best.read_bytes() == (WEB / "bay-720.webm").read_bytes()
    p.locator('[name="--format"]').select_option("best[height<=480]")
    assert run(p, "media.webm").read_bytes() == (WEB / "bay-360.webm").read_bytes()
    tab(p, 1)
    assert "M4A" in p.locator("#task-note").inner_text()
    audio = run(p, "audio.weba")
    tab(p, 0)
    sound = p.locator('[name="sound"]')
    sound.select_option("silent")
    silent = run(p, "silent.webm")
    sound.select_option("replace")
    p.locator('[name="soundFile"]').set_input_files(
        {"name": "sound.weba", "mimeType": "audio/webm", "buffer": audio.read_bytes()}
    )
    p.get_by_text("sound.weba", exact=True).first.wait_for()
    merged = run(p, "merged.webm")
    source_v = packets(WEB / "bay-360.webm", "v")
    source_a = packets(WEB / "bay-720.webm", "a")
    assert source_v and source_v == packets(silent, "v") == packets(merged, "v")
    assert source_a and source_a == packets(audio, "a") == packets(merged, "a")
    assert not packets(silent, "a") and not packets(audio, "v")
    report.update(video_packets_verified=len(source_v), audio_packets_verified=len(source_a))
    tab(p, 2)
    lang = p.locator('[name="--sub-langs"]')
    lang.select_option("zh-Hans")
    assert run(p, "media.zh-Hans.vtt").read_bytes() == (WEB / "bay.zh-Hans.vtt").read_bytes()
    lang.select_option("fr")
    rejected(p, "字幕")
    tab(p, 3)
    table = json.loads(run(p, "formats.json").read_text())
    assert [row["height"] for row in table] == [360, 720]
    p.locator('[data-source="local"]').click()
    p.locator('[name="source"]').set_input_files(WEB / "sample.mp4")
    p.get_by_text("sample.mp4", exact=True).first.wait_for()
    info = json.loads(run(p, "formats.json").read_text())[0]
    assert info["width"] == 480 and info["audio"] == "aac"
    tab(p, 1)
    m4a = run(p, "audio.m4a")
    assert packets(m4a, "a") == packets(WEB / "sample.mp4", "a")
    p.locator("#run").click()
    p.locator("#cancel").click()
    assert p.locator("#run").is_enabled() and not p.locator("#save").is_visible()
    p.locator("#reset").click()
    tab(p, 0)
    p.locator("#reset").click()
    for _ in range(7):
        p.locator('[data-source="local"]').click()
        p.locator('[name="source"]').set_input_files(WEB / "sample.mp4")
        p.locator("button[data-field=source]").get_by_text("sample.mp4").wait_for()
        p.locator('[name="sound"]').select_option("replace")
        p.locator('[name="soundFile"]').set_input_files(
            {"name": "sound.weba", "mimeType": "audio/webm", "buffer": audio.read_bytes()}
        )
        p.locator("button[data-field=soundFile]").get_by_text("sound.weba").wait_for()
        p.locator("#reset").click()
        p.wait_for_function("()=>document.querySelector('video')?.readyState>=2")
        assert p.locator("video").count() == 1
    tab(p, 3)
    p.locator('[data-source="local"]').click()
    saved_checks(p, report)
    assert not requests
    report.update(
        source_switch_cycles=7,
        offline_http_requests=0,
        cancelled=True,
        resolutions=[360, 720],
        local_mp4_audio="aac",
    )
    p.close()


def saved_checks(p, report):
    def select(name, text):
        p.locator('[name="source"]').set_input_files(
            {"name": name, "mimeType": "text/plain", "buffer": text.encode()}
        )
        p.locator("button[data-field=source]").get_by_text(name).wait_for()

    payload = {
        "streamingData": {
            "formats": [
                {
                    "itag": 18,
                    "url": "https://trap.invalid/secret",
                    "mimeType": "video/mp4",
                    "width": 480,
                    "height": 270,
                    "audioQuality": "low",
                }
            ],
            "adaptiveFormats": [
                {
                    "itag": 140,
                    "mimeType": "audio/mp4",
                    "contentLength": "20480",
                    "signatureCipher": "secret",
                }
            ],
        }
    }
    select(
        "watch.html",
        '<script>fetch("https://trap.invalid/");var ytInitialPlayerResponse = '
        + json.dumps(payload)
        + ";</script>",
    )
    rows = json.loads(run(p, "formats.json").read_text())
    assert [r["format_id"] for r in rows] == ["18", "140"] and "secret" not in str(rows)
    assert rows[1]["ext"] == "m4a" and rows[1]["filesize"] == 20480
    assert p.locator(".media-formats li").count() == 2
    assert "仅音频" in p.locator("#canvas").inner_text()
    p.set_viewport_size({"width": 320, "height": 850})
    assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
    assert p.evaluate(
        "document.querySelector('#canvas').scrollWidth<=document.querySelector('#canvas').clientWidth"
    )
    p.set_viewport_size({"width": 1366, "height": 875})
    select(
        "clip.info.json",
        json.dumps(
            {
                "formats": [
                    {
                        "format_id": "v1",
                        "ext": "webm",
                        "height": 720,
                        "acodec": "none",
                        "http_headers": {"Cookie": "secret"},
                    },
                    {"format_id": "<script>", "ext": "mp4"},
                ]
            }
        ),
    )
    rows = json.loads(run(p, "formats.json").read_text())
    assert len(rows) == 1 and rows[0]["kind"] == "video" and rows[0]["height"] == 720
    assert "secret" not in str(rows)
    select("bad.html", "<h1>Incomplete page</h1>")
    rejected(p, "格式信息")
    tab(p, 0)
    assert not p.locator("button[data-field=source]").get_by_text("bad.html").count()
    report["saved_metadata"] = dict(
        html=True, info_json=True, malformed_rejected=True, private_fields_omitted=True
    )


def watch_result(page):
    """Verify the browser's downloaded bytes without recording the source URL."""
    page.locator("#run").click()
    page.locator("#save:visible,#message:visible").first.wait_for(timeout=610000)
    if not page.locator("#save").is_visible():
        return None, {"verified": False, "message": page.locator("#message").inner_text()[:400]}
    with page.expect_download() as pending:
        page.locator("#save").click()
    item = pending.value
    assert item.suggested_filename in ("media.mp4", "media.webm")
    path = item.path()
    with path.open("rb") as f:
        head = f.read(12)
    assert len(head) == 12 and (head[4:8] == b"ftyp" or head.startswith(b"\x1aE\xdf\xa3"))
    # The UI only returns a file after reading a video track with the demuxer.
    return path, dict(
        verified=True, bytes=path.stat().st_size, container=Path(item.suggested_filename).suffix
    )


def check_live_watch(browser, key, report):
    # Separate context: no test routes, no cookies or login, no video ID in the log.
    requests = []
    page = open_page(browser, build(True), report["errors"], requests, False)
    page.locator('[data-source="link"]').click()
    page.locator("#mediaURL").fill("https://www.youtube.com/watch?v=" + key)
    assert not requests
    _, result = watch_result(page)
    assert requests
    assert all(
        req.method == "GET"
        and not {"cookie", "authorization", "referer"}.intersection(req.all_headers())
        for req in requests
    )
    result.update(requests=len(requests))
    report.update(youtube_live_tested=True, youtube_live=result)
    page.close()


def watch_checks(page, url, requests, report):
    """Run the upstream extractor with synthetic data. Never visit a live watch page."""
    key = "demo1234567"
    watch = f"https://www.youtube.com/watch?v={key}"
    media = "https://media-test.googlevideo.com/videoplayback?demo=1"
    mode = "ok"
    # Playwright can reflect Origin: null for file pages if this header is omitted.
    deny = {"Access-Control-Allow-Origin": "https://unrelated.invalid"}

    def serve(route):
        href = route.request.url
        headers = {"Access-Control-Allow-Origin": "*"}
        if href == media:
            return route.fulfill(
                body=(WEB / "sample.mp4").read_bytes(),
                content_type="video/mp4",
                headers=deny if mode == "deny_media" else headers,
            )
        if href != watch:
            return route.abort()
        item = {
            "itag": 18,
            "url": "https://other.invalid/clip.mp4" if mode == "cross" else media,
            "mimeType": 'video/mp4; codecs="avc1.42001E, mp4a.40.2"',
            "bitrate": 360000,
            "width": 480,
            "height": 270,
            "quality": "medium",
            "qualityLabel": "270p",
            "audioQuality": "AUDIO_QUALITY_MEDIUM",
            "approxDurationMs": "2000",
        }
        data = {
            "playabilityStatus": {"status": "OK"},
            "videoDetails": {
                "videoId": key,
                "title": "Bay",
                "lengthSeconds": "2",
                "author": "Sample",
                "isLiveContent": False,
            },
            "streamingData": {"formats": [item]},
        }
        body = (
            "<!doctype html><title>Example</title><script>var ytInitialPlayerResponse = "
            + json.dumps(data)
            + ';var ytInitialData = {"contents":{"demo":1}};</script>'
        )
        return route.fulfill(
            body=body, content_type="text/html", headers=deny if mode == "deny_page" else headers
        )

    page.route("https://**/*", serve)
    try:
        first = len(requests)
        url.fill(f"https://youtu.be/{key}?list=discard&index=5")
        assert not page.locator("#save-direct, #download-via-site").count()
        assert "实验" in page.locator("#canvas").inner_text()
        path, result = watch_result(page)
        assert result["verified"] and path.read_bytes() == (WEB / "sample.mp4").read_bytes()
        assert [r.url for r in requests[first:]] == [watch, media]
        tab(page, 3)
        formats = json.loads(run(page, "formats.json").read_text())
        assert formats[0]["height"] == 270 and formats[0]["format_id"] == "18"
        assert all("url" not in f for f in formats)
        tab(page, 0)
        for mode, message in [
            ("deny_page", "无法读取 YouTube 页面"),
            ("deny_media", "无法访问视频文件"),
            ("cross", "同源"),
        ]:
            path, result = watch_result(page)
            assert path is None and not result["verified"] and message in result["message"]
            if mode == "deny_page":
                page.locator("#open-formats").click()
                assert page.locator('[name="source"]').get_attribute("accept").endswith(".json")
                tab(page, 0)
                page.locator('[data-source="link"]').click()
                assert url.input_value() == f"https://youtu.be/{key}?list=discard&index=5"
        assert [r.url for r in requests[first:]] == [
            watch,
            media,
            watch,
            watch,
            watch,
            media,
            watch,
        ]
        report["youtube_fixture"] = dict(
            source="synthetic HTML and video, network intercepted",
            format_id="18",
            file_match=True,
            cors_denials_checked=True,
            unrelated_host_blocked=True,
        )
    finally:
        page.unroute("https://**/*", serve)


def link_checks(browser, path, report, live):
    requests = []
    p = open_page(browser, path, report["errors"], requests, not live)
    assert p.locator("#mediaURL").is_visible()
    p.locator('[data-source="sample"]').click()
    p.wait_for_function("()=>document.querySelector('video')?.readyState>=2")
    p.wait_for_timeout(2400)
    p.screenshot(path=BUILD / "media.png", full_page=True)
    for width in [320, 390]:
        p.set_viewport_size({"width": width, "height": 850})
        assert p.evaluate("document.documentElement.scrollWidth <= innerWidth")
    p.screenshot(path=BUILD / "media-mobile.png", full_page=True)
    p.set_viewport_size({"width": 1366, "height": 875})
    p.locator('[data-source="link"]').click()

    def fixture(route):
        key = route.request.url.removeprefix(ORIGIN)
        headers = {"Access-Control-Allow-Origin": "*"}
        if key == "/busy":
            if sum(r.url == ORIGIN + key for r in requests) == 1:
                return route.fulfill(status=503, headers=headers, body="busy")
            key = "/sample.mp4"
        if key == "/cross":
            return route.fulfill(
                body='<video src="https://other.invalid/clip.mp4"></video>',
                content_type="text/html",
                headers=headers,
            )
        if key == "/blocked":
            return route.fulfill(
                body="unavailable",
                headers={"Access-Control-Allow-Origin": "https://unrelated.invalid"},
            )
        if key == "/index.html":
            return route.fulfill(
                body=(WEB / "sample.html").read_bytes(), content_type="text/html", headers=headers
            )
        if key == "/sample.mp4":
            return route.fulfill(
                body=(WEB / "sample.mp4").read_bytes(), content_type="video/mp4", headers=headers
            )
        return route.fulfill(status=404, body="missing", headers=headers)

    p.route(ORIGIN + "/**", fixture)
    url = p.locator("#mediaURL")
    url.fill(ORIGIN + "/index.html")
    assert not requests
    assert run(p, "media.mp4").read_bytes() == (WEB / "sample.mp4").read_bytes()
    assert [r.url for r in requests] == [ORIGIN + "/index.html", ORIGIN + "/sample.mp4"]
    url.fill(ORIGIN + "/busy")
    assert run(p, "media.mp4").read_bytes() == (WEB / "sample.mp4").read_bytes()
    assert sum(r.url == ORIGIN + "/busy" for r in requests) == 2
    report["transient_503_recovered"] = True
    url.fill(ORIGIN + "/cross")
    p.locator("#run").click()
    p.locator("#allow-origin").wait_for()
    assert p.locator(".destination").inner_text() == "https://other.invalid"
    p.locator("#cancel").click()
    assert not p.locator("#allow-origin").count() and p.locator("#run").is_enabled()
    url.fill(ORIGIN + "/blocked")
    rejected(p, "跨域")
    url.fill(ORIGIN + "/missing")
    rejected(p, "404")
    url.fill("https://127.0.0.1/video.mp4")
    rejected(p, "公开")
    assert all(r.url.startswith(ORIGIN + "/") for r in requests)
    report.update(
        html5_source="controlled",
        disallowed_origin_blocked=True,
        denied_cors_blocked=True,
        public_downloads={},
    )
    watch_checks(p, url, requests, report)
    if live:
        for address, digest in PUBLIC.items():
            if "mdn/" in address:
                p.get_by_role("button", name="填入 MDN 示例").click()
                assert url.input_value() == address
            else:
                url.fill(address)
            count = len(requests)
            result = run(p, "media.mp4").read_bytes()
            assert hashlib.sha256(result).hexdigest() == digest
            assert [r.url for r in requests[count:]] in ([address], [address, address])
            report["public_downloads"][address] = dict(bytes=len(result), sha256=digest)
    for r in requests:
        assert r.method == "GET" and not r.post_data
        assert not {"cookie", "authorization", "referer"}.intersection(r.all_headers())
    p.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="Also check two public video fixtures")
    parser.add_argument("--only", choices=["links", "offline"])
    parser.add_argument(
        "--watch-id", help="Only test one live public YouTube video you have permission to download"
    )
    args = parser.parse_args()
    if args.watch_id is not None and (
        args.only or args.live or not re.fullmatch(r"[a-zA-Z0-9_-]{11}", args.watch_id)
    ):
        parser.error("Use --watch-id=VIDEO_ID alone with a single 11-character ID.")
    report = {"errors": [], "youtube_live_tested": False}
    BUILD.mkdir(exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("CHROME") or None)
        report["chromium"] = browser.version
        if args.watch_id:
            check_live_watch(browser, args.watch_id, report)
        else:
            if args.only != "offline":
                link_checks(browser, build(True), report, args.live)
            if args.only != "links":
                offline_checks(browser, build(False), report)
        browser.close()
    assert not report["errors"], report["errors"]
    mode = "watch" if args.watch_id else args.only
    dest = BUILD / ("media" + ("-" + mode if mode else "") + ".json")
    dest.write_text(json.dumps(report, indent=2) + "\n")
    print(report)
    if args.watch_id and not report["youtube_live"]["verified"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
