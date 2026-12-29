"""No live service. Chromium handles synthetic Secure HttpOnly cookies on intercepted origins."""

import hashlib
import json
import os
from urllib.parse import urlsplit

from media_browser import BUILD, WEB, build, rejected, run, tab
from playwright.sync_api import sync_playwright

SITE = "https://school.example.invalid"
OTHER = "https://cdn.example.invalid"
COOKIE = "; Path=/lessons/; Secure; HttpOnly; SameSite=Strict"
VIDEO = WEB / "sample.mp4"


def verify(browser, hosted, public):
    seen, errors = [], []
    ctx = browser.new_context(offline=True, accept_downloads=True, service_workers="block")
    page = ctx.new_page()
    page.set_default_timeout(60000)
    page.on("pageerror", lambda e: errors.append(str(e)[:140]))

    def serve(route):
        req = route.request
        path = urlsplit(req.url).path
        if req.url in (SITE + "/app", SITE + "/public"):
            return route.fulfill(
                path=hosted if path == "/app" else public,
                content_type="text/html",
                headers={"Set-Cookie": "lesson=initial" + COOKIE},
            )
        headers = req.all_headers()
        if (
            not req.url.startswith(SITE + "/")
            or req.method != "GET"
            or req.post_data
            or "authorization" in headers
            or "referer" in headers
        ):
            errors.append("Unexpected destination, method or headers")
            return route.abort()
        cookie = headers.get("cookie")
        seen.append((path, cookie))
        if path == "/" and req.is_navigation_request():
            return route.fulfill(body="Account home", content_type="text/html")
        if cookie not in ("lesson=initial", "lesson=updated"):
            return route.fulfill(
                status=401, body="private", headers={"Set-Cookie": "unexpected=ignored" + COOKIE}
            )
        if path == "/lessons/page":
            return route.fulfill(
                body=(WEB / "sample.html").read_text().replace('src="/', 'src="/lessons/'),
                headers={"Set-Cookie": "lesson=updated" + COOKIE},
                content_type="text/html",
            )
        if path == "/lessons/sample.mp4":
            return route.fulfill(path=VIDEO, content_type="video/mp4")
        if path == "/lessons/sample.vtt":
            return route.fulfill(path=WEB / "sample.vtt", content_type="text/vtt")
        if path == "/lessons/other":
            return route.fulfill(
                body=f'<video src="{OTHER}/video.mp4"></video>', content_type="text/html"
            )
        if path == "/lessons/redirect":
            return route.fulfill(status=302, headers={"Location": OTHER + "/video.mp4"})
        if path == "/lessons/login":
            return route.fulfill(
                body='<form><input type="password"></form>', content_type="text/html"
            )
        if path == "/lessons/logout":
            return route.fulfill(status=401, headers={"Set-Cookie": "lesson=; Max-Age=0" + COOKIE})
        if path in ("/lessons/403", "/lessons/429"):
            return route.fulfill(status=int(path[-3:]), body="private error details")
        errors.append("Unexpected request path")
        return route.abort()

    ctx.route("https://**/*", serve)
    page.goto(hosted.as_uri())
    switch = page.locator('[data-source="link"]')
    consent = page.locator("#use-session")
    url = page.locator("#mediaURL")
    assert not switch.count() and not consent.count()
    page.goto(SITE + "/app")
    assert "connect-src 'self'" in page.locator("meta[http-equiv]").get_attribute("content")
    assert ctx.cookies()[0]["httpOnly"] and ctx.cookies()[0]["secure"]
    assert page.evaluate("document.cookie") == ""
    switch.click()
    url.fill("/lessons/page")
    assert not consent.is_checked() and not seen
    rejected(page, "401")
    assert seen == [("/lessons/page", None)] and len(ctx.cookies()) == 1
    login = page.locator("#site-sign-in")
    assert login.get_attribute("href") == SITE + "/"
    with ctx.expect_page(timeout=12000) as target:
        login.click()
    home = target.value
    home.get_by_text("Account home").wait_for()
    assert home.evaluate("window.opener === null")
    home.close()
    assert not consent.is_checked() and seen[-1] == ("/", None)
    assert "勾选" in page.locator("#canvas").inner_text()
    consent.check()
    assert not login.count()
    assert "下次默认匿名" in page.locator("#canvas").inner_text()
    for width in [1366, 390, 320]:
        page.set_viewport_size({"width": width, "height": 875})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.screenshot(path=BUILD / f"session-{width}.png", full_page=True)
    page.set_viewport_size({"width": 1366, "height": 875})
    assert run(page, "media.mp4").read_bytes() == VIDEO.read_bytes()
    assert seen[-2:] == [
        ("/lessons/page", "lesson=initial"),
        ("/lessons/sample.mp4", "lesson=updated"),
    ]
    assert not consent.is_checked()
    assert "lesson=updated" not in page.locator("body").inner_text()
    rejected(page, "401")
    assert seen[-1][1] is None

    consent.check()
    tab(page, 2)
    assert not consent.is_checked()
    consent.check()
    assert run(page, "media.en.vtt").read_bytes() == (WEB / "sample.vtt").read_bytes()
    assert seen[-1] == ("/lessons/sample.vtt", "lesson=updated")
    tab(page, 0)
    consent.check()
    url.fill(SITE + "/lessons/sample.mp4")
    assert not consent.is_checked()
    page.evaluate("""async()=>{
        const root=await navigator.storage.getDirectory();
        window.outfile=await root.getFileHandle("saved.mp4",{create:true});
        window.showSaveFilePicker=async()=>outfile;
    }""")
    consent.check()
    page.locator("#save-direct").click()
    page.locator("#canvas").get_by_text("已保存到磁盘").wait_for()
    saved = page.evaluate("""async()=>Array.from(new Uint8Array(
        await crypto.subtle.digest("SHA-256",await (await outfile.getFile()).arrayBuffer())))""")
    assert bytes(saved) == hashlib.sha256(VIDEO.read_bytes()).digest()
    assert not consent.is_checked() and seen[-1] == ("/lessons/sample.mp4", "lesson=updated")

    for path, reason in [
        ("other", "同源"),
        ("redirect", "跳转"),
        ("login", "登录"),
        ("403", "403"),
        ("429", "429"),
    ]:
        before = len(seen)
        url.fill("/lessons/" + path)
        consent.check()
        rejected(page, reason)
        assert len(seen) == before + 1 and not consent.is_checked()
        assert "private error details" not in page.locator("#log").text_content()
    before = len(seen)
    for outside in [
        OTHER + "/video.mp4",
        "//cdn.example.invalid/video.mp4",
        "http://school.example.invalid/open",
    ]:
        url.fill(outside)
        assert not page.locator("#save-direct").count()
        rejected(page, "本站" if outside.startswith("http:") else "同源")
    assert len(seen) == before
    url.fill("/lessons/logout")
    consent.check()
    rejected(page, "401")
    assert not ctx.cookies()
    url.fill("/lessons/sample.mp4")
    consent.check()
    rejected(page, "401")
    assert seen[-1][1] is None
    # This request opted in. Even a 401 may issue a replacement cookie.
    assert [item["name"] for item in ctx.cookies()] == ["unexpected"]
    ctx.clear_cookies()

    # Public-link builds must omit ambient cookies even on their own origin.
    page.goto(SITE + "/public")
    assert ctx.cookies()[0]["httpOnly"]
    switch.click()
    assert not consent.count()
    url.fill(SITE + "/lessons/sample.mp4")
    rejected(page, "不发送 Cookie")
    assert seen[-1] == ("/lessons/sample.mp4", None)
    assert [item["name"] for item in ctx.cookies()] == ["lesson"]
    assert not errors, errors
    ctx.close()
    return dict(
        chromium=browser.version,
        fixture="offline, intercepted HTTPS, synthetic cookies",
        real_sites=False,
        file_session_disabled=True,
        anonymous_by_default=True,
        site_link_grants_no_consent=True,
        anonymous_set_cookie_ignored=True,
        authorized_401_set_cookie_honored=True,
        cookie_rotated_between_requests=True,
        video_and_captions_match=True,
        direct_save_sha256_match=True,
        picker="simulated, private browser file",
        cross_origin_requests=0,
        redirect_followed=False,
        login_form_rejected=True,
        http_errors_checked=[401, 403, 429],
        expired_session_rejected=True,
        public_mode_omits_existing_cookie=True,
        one_run_consent=True,
        errors=errors,
    )


def main():
    BUILD.mkdir(exist_ok=True)
    hosted, public = build(session=True), build(True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("CHROME") or None)
        result = verify(browser, hosted, public)
        browser.close()
    (BUILD / "media-session.json").write_text(json.dumps(result, indent=2) + "\n")
    print(result)


if __name__ == "__main__":
    main()
