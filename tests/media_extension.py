"""Test the actual MV3 archive as an offline web fixture. Mock ONLY site grants.
No installation, real site, real account or real browser profile is required.
"""

import json
import os
import subprocess
import sys
import zipfile
from urllib.parse import urlsplit

from media_browser import BUILD, WEB, open_page, rejected, run, tab
from playwright.sync_api import sync_playwright

APP = "https://tool.school.test"
SITE = "https://files.school.test"
OUTPUT = BUILD / "media-addon.html"
ZIP = BUILD / "media-addon-extension.zip"

PERMISSIONS = """
(() => {
 const state = window.grant = { asked: [], removed: [], allowed: false, approve: false };
 function exact({ origins }) {
    if (origins.length !== 1 || origins[0] !== "https://files.school.test/*") throw Error("Site scope");
 }
 const api = {
   async contains(spec) { exact(spec); return state.allowed; },
   async request(spec) {
     exact(spec);
     if (!navigator.userActivation.isActive) throw Error("Gesture required");
     state.asked.push(spec);
     if (state.defer) await new Promise(done => state.resume = done);
     if (!state.approve) return false;
     state.allowed = true;
     state.added(spec);
     return true;
   },
   async remove(spec) {
     exact(spec);
     state.removed.push(spec);
     state.allowed = false;
     state.lost(spec);
     return true;
   },
   onAdded: { addListener(f) { state.added=f } },
   onRemoved: { addListener(f) { state.lost=f } }
 };
 Object.defineProperty(window.chrome ??= {}, "permissions", {value:api});
})();
"""


def build():
    result = subprocess.check_output(
        [
            sys.executable,
            "-m",
            "py2page",
            "build",
            "--media-extension",
            SITE,
            "--compact",
            "--fast-start",
            "--language",
            "zh",
            "--zip",
            "--json",
            "-o",
            OUTPUT,
        ],
        text=True,
    )
    ext = json.loads(result)["extension"]
    assert ext["archive"] == str(ZIP) and ext["bytes"] == ZIP.stat().st_size
    assert ext["origin"] == SITE


def check_package():
    with zipfile.ZipFile(ZIP) as z:
        assert z.testzip() is None
        files = {path: z.read(path) for path in z.namelist()}
    manifest = json.loads(files["manifest.json"])
    assert manifest["manifest_version"] == 3
    assert manifest["optional_host_permissions"] == [SITE + "/*"]
    for key in (
        "permissions",
        "host_permissions",
        "content_scripts",
        "web_accessible_resources",
        "externally_connectable",
    ):
        assert key not in manifest
    assert manifest["background"] == {"service_worker": "launch.js"}
    assert b"onClicked" in files["launch.js"]
    csp = manifest["content_security_policy"]["extension_pages"]
    assert "script-src 'self' 'wasm-unsafe-eval';" in csp and f"connect-src {SITE};" in csp
    assert (
        b'<script src="app.js">' in files["index.html"] and b"<script>" not in files["index.html"]
    )
    assert b"__MEDIA_" not in files["worker.js"]
    assert b"connect-src 'none'" in OUTPUT.read_bytes() and SITE.encode() not in OUTPUT.read_bytes()
    assert b"chrome.permissions" not in OUTPUT.read_bytes()
    return files, csp


def verify(browser):
    files, csp = check_package()
    errors, seen = [], []
    ctx = browser.new_context(
        offline=True, accept_downloads=True, viewport=dict(width=1366, height=920)
    )
    ctx.add_init_script(PERMISSIONS)
    ctx.add_cookies(
        [
            dict(
                name="fixture",
                value="private",
                url=SITE,
                secure=True,
                httpOnly=True,
                sameSite="Strict",
            )
        ]
    )
    p = ctx.new_page()
    p.on("pageerror", lambda err: errors.append(str(err)[:160]))
    p.on(
        "console",
        lambda m: errors.append(m.text[:160]) if "Content Security Policy" in m.text else None,
    )
    p.set_default_timeout(150000)

    def serve(route):
        r = route.request
        path = urlsplit(r.url).path
        if r.url.startswith(APP + "/") and path[1:] in files:
            mime = "text/html" if path.endswith(".html") else "text/javascript"
            return route.fulfill(
                body=files[path[1:]], content_type=mime, headers={"Content-Security-Policy": csp}
            )
        if not r.url.startswith(SITE + "/"):
            errors.append(r.url[:80])
            return route.abort()
        seen.append(path)
        headers = r.all_headers()
        if any(h in headers for h in ("authorization", "cookie", "referer", "x-media-session")):
            errors.append("unexpected credentials")
            return route.abort()
        cors = {"Access-Control-Allow-Origin": APP}
        if path == "/lesson":
            page = (
                (WEB / "sample.html")
                .read_text()
                .replace("sample.mp4", "bay-720.webm")
                .replace("video/mp4", "video/webm")
            )
            return route.fulfill(body=page, content_type="text/html", headers=cors)
        if path == "/bay-720.webm":
            return route.fulfill(path=WEB / "bay-720.webm", content_type="video/webm", headers=cors)
        if path == "/external":
            return route.fulfill(
                body='<video src="https://elsewhere.test/bad.mp4"></video>',
                content_type="text/html",
                headers=cors,
            )
        if path in ("/sample.mp4", "/sample.vtt"):
            return route.fulfill(
                path=WEB / path[1:],
                content_type="video/mp4" if path.endswith("mp4") else "text/vtt",
                headers=cors,
            )
        if path == "/private":
            return route.fulfill(status=401, headers=cors, body="private")
        errors.append(path)
        return route.abort()

    ctx.route("**/*", serve)
    p.goto(APP + "/index.html")
    p.evaluate("document.fonts.ready")
    url = p.locator("#mediaURL")
    revoke = p.locator("#revoke-site")
    assert not p.locator("#use-session").count() and not revoke.is_visible()
    for bad in [
        "https://elsewhere.test/clip.mp4",
        "//other.school.test/private",
        "http://files.school.test/a.mp4",
    ]:
        url.fill(bad)
        rejected(p, "files.school.test")
    url.fill("/lesson")
    assert not seen and p.evaluate("grant.asked.length") == 0
    for width in (320, 390, 1366):
        p.set_viewport_size(dict(width=width, height=920))
        assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
        if width >= 390:
            p.screenshot(path=BUILD / f"media-extension-{width}.png", full_page=True)
    rejected(p, "未获得站点授权")
    assert not seen and p.evaluate("grant.asked.length") == 1, (seen, errors)
    p.evaluate("grant.approve=true")
    assert run(p, "media.webm").read_bytes() == (WEB / "bay-720.webm").read_bytes()
    assert seen == ["/lesson", "/bay-720.webm"], seen
    assert revoke.is_visible()
    p.locator("video").evaluate("""async video => {
        if (video.readyState < 1)
            await new Promise(resolve => video.addEventListener("loadedmetadata",resolve,{once:true}));
        await new Promise(resolve => {
            video.addEventListener("seeked",resolve,{once:true});
            video.currentTime=3;
        });
    }""")
    p.screenshot(path=BUILD / "media-extension-granted.png", full_page=True)
    tab(p, 2)
    assert run(p, "media.en.vtt").read_bytes() == (WEB / "sample.vtt").read_bytes()
    assert seen[-2:] == ["/lesson", "/sample.vtt"] and p.evaluate("grant.asked.length") == 2
    tab(p, 0)
    url.fill("/private")
    rejected(p, "需要登录")
    url.fill("/external")
    before = len(seen)
    rejected(p, "files.school.test")
    assert seen[before:] == ["/external"]
    url.fill("/sample.mp4")
    assert run(p, "media.mp4").read_bytes() == (WEB / "sample.mp4").read_bytes()
    revoke.click()
    revoke.wait_for(state="hidden")
    assert p.evaluate("grant.removed.length") == 1
    before = len(seen)
    p.evaluate("grant.approve=false")
    rejected(p, "未获得站点授权")
    assert len(seen) == before and p.evaluate("grant.asked.length") == 3
    # If consent arrives after cancellation, the old job never resumes.
    p.evaluate("grant.approve=grant.defer=true")
    p.locator("#run").click()
    assert p.evaluate("typeof grant.resume==='function'")
    p.locator("#cancel").click()
    p.evaluate("grant.resume()")
    revoke.wait_for()
    assert len(seen) == before and not p.locator("#save").is_visible()
    assert not errors, errors
    ctx.close()
    return dict(
        chromium=browser.version,
        real_sites=False,
        installed=False,
        host_permission="simulated Chrome API",
        page="actual packaged files, offline HTTPS fixture with manifest CSP and CORS",
        optional_host=SITE,
        requests=seen,
        credentials_sent=False,
        deny_and_revoke_blocked=True,
        canceled_before_grant=True,
        video_and_caption_bytes_match=True,
        layout_widths=[320, 390, 1366],
    )


def main():
    BUILD.mkdir(exist_ok=True)
    build()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("CHROME"))
        report = verify(browser)
        errors, requests = [], []
        p = open_page(browser, OUTPUT, errors, requests, True)
        p.set_default_timeout(150000)
        assert not p.locator('[data-source="link"]').count()
        assert run(p, "media.webm").read_bytes() == (WEB / "bay-720.webm").read_bytes()
        assert not errors and not requests
        report["standalone_file_offline"] = True
        browser.close()
    (BUILD / "media-extension.json").write_text(json.dumps(report, indent=2) + "\n")
    print(report)


if __name__ == "__main__":
    main()
