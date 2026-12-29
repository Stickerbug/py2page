"""Check user-selected destinations and credentialed CORS with synthetic local sites."""

import hashlib
import json
import os
import ssl
import subprocess
import sys
import tempfile
import threading
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from media_browser import BUILD, ROOT, WEB, open_page, rejected, run, tab
from playwright.sync_api import sync_playwright

APP = "https://portal.school.test"
MEDIA = "https://files.school.test"
PRESETS = BUILD / "media-presets.html"
PARTNER = BUILD / "media-partner.html"
VIDEO = WEB / "sample.mp4"


def build():
    common = [sys.executable, "-m", "py2page", "build", "--language", "zh"]
    subprocess.run(
        [*common, "-c", ROOT / "examples/media/presets.toml", "--zip", "-o", PRESETS], check=True
    )
    subprocess.run(
        [
            *common,
            "--package",
            "yt-dlp",
            "--compact",
            "--fast-start",
            "--media-session",
            "--media-origin",
            MEDIA,
            "--sign-in-path",
            "/account",
            "-o",
            PARTNER,
        ],
        check=True,
    )


def check_folder(browser):
    errors, requests = [], []
    p = open_page(browser, PRESETS, errors, requests, True)
    assert not p.locator("#save-folder").is_visible()
    p.evaluate("""() => {
        window.asked = [];
        window.showDirectoryPicker = async (options) => {
            asked.push(options.mode);
            throw new DOMException('Canceled', 'AbortError');
        };
    }""")
    example = (WEB / "bay-360.webm").read_bytes()
    assert run(p, "travel.webm").read_bytes() == example
    assert p.evaluate("asked") == []
    save = p.locator("#save-folder")
    note = p.locator("#folder-note")
    assert "Clips" in note.inner_text()
    p.screenshot(path=BUILD / "media-folder.png")
    save.click()
    assert "取消" in note.inner_text() and p.evaluate("asked") == ["readwrite"]
    p.evaluate("""() => {
        window.showDirectoryPicker = async () => { throw new DOMException('Denied', 'NotAllowedError') };
    }""")
    save.click()
    assert "无法写入" in note.inner_text()
    with p.expect_download() as download:
        p.locator("#save").click()
    assert download.value.path().read_bytes() == example
    p.evaluate("Object.defineProperty(window, 'showDirectoryPicker', {value: undefined})")
    assert run(p, "travel.webm").read_bytes() == example
    assert not save.is_visible() and "下载" in note.inner_text()
    assert not requests and not errors, errors
    p.close()

    # OPFS needs a non-opaque origin. Keep the browser offline, simulate a folder
    # selection, then use real directory handles, file creation, writes and reads.
    ctx = browser.new_context(offline=True, accept_downloads=True)
    ctx.route(APP + "/folders", lambda r: r.fulfill(path=PRESETS, content_type="text/html"))
    p = ctx.new_page()
    p.set_default_timeout(90000)
    p.on("pageerror", lambda e: errors.append(str(e)[:160]))
    p.goto(APP + "/folders")
    p.evaluate("""async () => {
        window.root = await navigator.storage.getDirectory();
        window.asked = 0;
        window.showDirectoryPicker = async () => { asked++; return root; };
        window.hash = async (path) => {
            const parts = path.split('/');
            let folder = root;
            while (parts.length > 1) folder = await folder.getDirectoryHandle(parts.shift());
            const file = await (await folder.getFileHandle(parts[0])).getFile();
            return Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',await file.arrayBuffer())));
        };
    }""")
    assert run(p, "travel.webm").read_bytes() == example
    save, note = p.locator("#save-folder"), p.locator("#folder-note")

    def store(expected):
        save.click()
        p.locator("#save-folder:enabled").wait_for()
        assert expected in note.inner_text(), note.inner_text()

    store("已保存")
    assert bytes(p.evaluate("hash('Clips/travel.webm')")) == hashlib.sha256(example).digest()
    store("跳过")
    assert p.evaluate("asked") == 1
    assert bytes(p.evaluate("hash('Clips/travel.webm')")) == hashlib.sha256(example).digest()
    tab(p, 1)
    full = run(p, "full.webm").read_bytes()
    store("已保存")
    store("full (1).webm")
    assert bytes(p.evaluate("hash('full (1).webm')")) == hashlib.sha256(full).digest()
    assert p.evaluate("asked") == 1
    for width in (390, 320):
        p.set_viewport_size(dict(width=width, height=844))
        assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
        if width == 390:
            p.screenshot(path=BUILD / "media-folder-mobile.png", full_page=True)
    p.set_viewport_size(dict(width=1366, height=910))
    p.locator("#forget-folder").click()
    assert p.locator("#forget-folder").is_hidden()
    store("已保存")
    assert p.evaluate("asked") == 2
    p.locator("#reset").click()
    assert not save.is_visible()
    # A picker that returns after a task change must never save a stale result.
    p.evaluate("""() => {
        window.showDirectoryPicker = () => new Promise(done => window.finishPick = done);
    }""")
    p.locator('[data-source="local"]').click()
    p.locator('[name="source"]').set_input_files(VIDEO)
    p.locator("#run").click()
    save.click()
    assert save.is_disabled()
    tab(p, 0)
    p.evaluate("finishPick(root)")
    assert not save.is_visible()
    assert not p.evaluate(
        "Array.fromAsync(root.keys()).then(ns => ns.some(n => n.endsWith('.mp4')))"
    )
    assert not errors, errors
    ctx.close()
    return dict(
        file_offline_requests=len(requests),
        picker="simulated cancel, denial and selection",
        writes="Chromium origin private file system",
        hash_match=True,
        skip_existing=True,
        numbered_copy=True,
        reuses_handle=True,
        disconnect_prompts_again=True,
        late_picker_result_ignored=True,
        mobile_widths=[390, 320],
    )


@contextmanager
def sites():
    """Two test subdomains on one loopback socket. Chromium enforces actual CORS."""
    seen = []

    class Server(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def reply(self, status, body=b"", mime="text/plain", **extra):
            self.send_response(status)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Content-Type", mime)
            for name, value in extra.items():
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            origin = "https://" + self.headers["Host"]
            if origin == APP and self.path == "/app":
                return self.reply(200, PARTNER.read_bytes(), "text/html")
            if self.path == "/favicon.ico":
                return self.reply(204)
            if origin != MEDIA:
                return self.reply(404)
            if self.path == "/account":
                return self.reply(
                    200,
                    b"Test sign-in",
                    **{"Set-Cookie": "demo=fixture; Path=/; Secure; HttpOnly; SameSite=Strict"},
                )
            signed = self.headers.get("Cookie") == "demo=fixture"
            marker = self.headers.get("X-Media-Session")
            seen.append((self.command, self.path, signed, marker))
            if self.headers.get("Origin") != APP or self.path == "/deny.mp4":
                return self.reply(403)
            cors = {
                "Access-Control-Allow-Origin": APP,
                "Access-Control-Allow-Credentials": "true",
                "Access-Control-Allow-Methods": "GET",
                "Access-Control-Allow-Headers": "X-Media-Session",
                "Vary": "Origin",
            }
            if self.path == "/header.mp4":
                cors.pop("Access-Control-Allow-Headers")
            if self.path == "/missing.mp4":
                cors.pop("Access-Control-Allow-Credentials")
            if self.command == "OPTIONS":
                return self.reply(204, **cors)
            if not signed or marker != "1":
                return self.reply(401, **cors)
            if self.path == "/sample.mp4":
                return self.reply(200, VIDEO.read_bytes(), "video/mp4", **cors)
            if self.path == "/lesson":
                return self.reply(200, (WEB / "sample.html").read_bytes(), "text/html", **cors)
            return self.reply(404)

        do_OPTIONS = do_GET

    with tempfile.TemporaryDirectory() as temp:
        cert, key = Path(temp) / "test.crt", Path(temp) / "test.key"
        subprocess.run(
            [
                "openssl",
                "req",
                "-x509",
                "-newkey",
                "rsa:2048",
                "-nodes",
                "-days",
                "1",
                "-subj",
                "/CN=portal.school.test",
                "-addext",
                "subjectAltName=DNS:portal.school.test,DNS:files.school.test",
                "-keyout",
                key,
                "-out",
                cert,
            ],
            check=True,
            capture_output=True,
        )
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls.load_cert_chain(cert, key)
        with ThreadingHTTPServer(("127.0.0.1", 0), Server) as server:
            server.socket = tls.wrap_socket(server.socket, server_side=True)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                yield server.server_port, seen
            finally:
                server.shutdown()
                thread.join()


def check_site(browser, seen):
    errors = []
    # CI may have a mandatory outbound proxy. These two reserved names are
    # mapped to the test runner's loopback socket, even behind that proxy.
    proxy = None
    if upstream := os.getenv("HTTPS_PROXY"):
        proxy = dict(
            server=upstream, bypass="files.school.test,portal.school.test,127.0.0.1,localhost"
        )
    ctx = browser.new_context(
        ignore_https_errors=True, service_workers="block", accept_downloads=True, proxy=proxy
    )
    page = ctx.new_page()
    page.set_default_timeout(90000)
    page.on("pageerror", lambda e: errors.append(str(e)[:120]))
    page.goto(PARTNER.as_uri())
    switch = page.locator('[data-source="link"]')
    assert not switch.count()
    page.goto(APP + "/app")
    assert f"connect-src {MEDIA};" in page.locator("meta[http-equiv]").get_attribute("content")
    switch.click()
    url, allow = page.locator("#mediaURL"), page.locator("#use-session")
    url.fill("/sample.mp4")
    assert "files.school.test" in page.locator("#session-note").inner_text()
    assert not allow.is_checked() and not seen
    rejected(page, "401")
    assert seen == [("GET", "/sample.mp4", False, None)], seen
    login = page.locator("#site-sign-in")
    assert login.get_attribute("href") == MEDIA + "/account"
    with ctx.expect_page() as event:
        login.click()
    account = event.value
    account.get_by_text("Test sign-in").wait_for()
    assert account.evaluate("document.cookie") == "" and ctx.cookies()[0]["httpOnly"]
    account.close()
    assert not allow.is_checked()
    rejected(page, "401")
    assert seen[-1] == ("GET", "/sample.mp4", False, None)
    url.fill("/lesson")
    allow.check()
    for width in (320, 390, 1366):
        page.set_viewport_size(dict(width=width, height=910))
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.screenshot(path=BUILD / "media-partner.png", full_page=True)
    before = len(seen)
    assert run(page, "media.mp4").read_bytes() == VIDEO.read_bytes()
    assert seen[before:] == [
        ("OPTIONS", "/lesson", False, None),
        ("GET", "/lesson", True, "1"),
        ("OPTIONS", "/sample.mp4", False, None),
        ("GET", "/sample.mp4", True, "1"),
    ], seen
    assert not allow.is_checked()
    rejected(page, "401")
    assert seen[-1] == ("GET", "/lesson", False, None)
    for path in ("/deny.mp4", "/missing.mp4", "/header.mp4"):
        url.fill(path)
        allow.check()
        before = len(seen)
        rejected(page, "跨域授权")
        assert seen[before:] == [("OPTIONS", path, False, None)], seen
        assert not allow.is_checked()
    before = len(seen)
    for outside in (APP + "/sample.mp4", "//elsewhere.test/sample.mp4"):
        url.fill(outside)
        allow.check()
        rejected(page, "files.school.test")
        assert not page.locator("#save-direct").count()
    assert len(seen) == before and not errors, (seen, errors)
    ctx.close()
    return dict(
        origins=[APP, MEDIA],
        fixture="loopback HTTPS, synthetic HttpOnly SameSite=Strict",
        real_sites=False,
        file_session_disabled=True,
        anonymous_by_default=True,
        one_run_consent=True,
        preflights_before_signed_page_and_video=True,
        signed_download_matches_source=True,
        refused_preflights=["denied", "missing Allow-Credentials", "missing Allow-Headers"],
        gets_after_refused_preflight=0,
        unconfigured_site_requests=0,
    )


def main():
    BUILD.mkdir(exist_ok=True)
    build()
    with sync_playwright() as pw, sites() as (port, seen):
        rules = f"MAP portal.school.test 127.0.0.1:{port}, MAP files.school.test 127.0.0.1:{port}, EXCLUDE 127.0.0.1, MAP * ~NOTFOUND"
        browser = pw.chromium.launch(
            executable_path=os.getenv("CHROME"),
            args=["--host-resolver-rules=" + rules],
        )
        report = dict(
            chromium=browser.version,
            session=check_site(browser, seen),
            folder=check_folder(browser),
        )
        browser.close()
    (BUILD / "media-permissions.json").write_text(json.dumps(report, indent=2) + "\n")
    print(report)


if __name__ == "__main__":
    main()
