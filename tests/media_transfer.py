"""Top-level browser downloads and consent for anonymous CDN reads. Offline fixtures only."""

import hashlib
import json
import os
from urllib.parse import urlsplit

from media_browser import BUILD, WEB, build, rejected, tab
from playwright.sync_api import sync_playwright

SITE = "https://courses.example.invalid"
CDN = "https://files.cdn.invalid"
CLIP = WEB / "bay-720.webm"


def verify(browser, path):
    context = browser.new_context(offline=True, accept_downloads=True, service_workers="block")
    requests, errors = [], []
    clip = CLIP.read_bytes()

    def serve(route):
        r = route.request
        h = r.all_headers()
        # A second user click on the site's own page can send that same page
        # as referrer. Neither file navigation nor worker reads send one.
        if (
            r.method != "GET"
            or h.get("authorization")
            or (
                h.get("referer")
                and not (
                    r.url == SITE + "/strict"
                    and h["referer"] == r.url
                    and h.get("cookie") == "course=demo"
                )
            )
        ):
            errors.append("Unexpected method, referrer or credential header")
            return route.abort()
        key = urlsplit(r.url).path
        cookie = h.get("cookie")
        nav = r.is_navigation_request()
        requests.append((key, nav, cookie))
        if r.url == SITE + "/account/sign-in" and nav:
            return route.fulfill(
                content_type="text/html",
                body='<a href="/done" rel="noreferrer">Confirm demo sign-in</a>',
            )
        if r.url == SITE + "/done" and nav:
            return route.fulfill(
                content_type="text/html",
                body="Demo signed in",
                headers={"Set-Cookie": "course=demo; Path=/; Secure; HttpOnly; SameSite=Lax"},
            )
        if r.url == SITE + "/download" or r.url == SITE + "/strict":
            if not nav:
                # An unrelated origin makes the denial explicit with Playwright routing.
                return route.fulfill(status=401, headers={"Access-Control-Allow-Origin": SITE})
            if key == "/strict" and cookie is None:
                return route.fulfill(
                    content_type="text/html", body='<a href="/strict">Download on site</a>'
                )
            if cookie == "course=demo":
                # No CORS headers. The site controls the content and filename.
                return route.fulfill(
                    body=clip,
                    content_type="video/webm",
                    headers={"Content-Disposition": 'attachment; filename="sunset.webm"'},
                )
            return route.fulfill(status=401)
        if r.url in (SITE + "/lesson", SITE + "/denied"):
            name = "film" if key == "/lesson" else "blocked"
            body = f'<video src="{CDN}/{name}.webm?test=redacted" type="video/webm"></video>'
            return route.fulfill(
                body=body, content_type="text/html", headers={"Access-Control-Allow-Origin": "*"}
            )
        if r.url.startswith(CDN + "/"):
            allow = "*" if key == "/film.webm" else SITE
            return route.fulfill(
                body=clip, content_type="video/webm", headers={"Access-Control-Allow-Origin": allow}
            )
        errors.append("Unexpected destination")
        return route.abort()

    context.route("https://**/*", serve)
    context.on("page", lambda page: page.on("pageerror", lambda e: errors.append(str(e)[:100])))
    page = context.new_page()
    page.set_default_timeout(60000)
    url = page.locator("#mediaURL")
    site = page.locator("#download-via-site")
    allow = page.locator("#allow-origin")
    login = page.locator("#site-sign-in")

    def session(scope):
        context.clear_cookies()
        context.add_cookies(
            [
                dict(
                    name="course",
                    value="demo",
                    url=SITE,
                    secure=True,
                    httpOnly=True,
                    sameSite=scope,
                ),
                dict(
                    name="cdn", value="dummy", url=CDN, secure=True, httpOnly=True, sameSite="None"
                ),
            ]
        )

    def download(tab, button, filename):
        with tab.expect_download(timeout=10000) as event:
            button.click()
        d = event.value
        assert d.suggested_filename == filename and d.path().read_bytes() == clip
        print("PASS", filename, flush=True)

    session("Lax")
    page.goto(path.as_uri())
    assert url.input_value() == SITE + "/download"
    assert login.get_attribute("href") == SITE + "/account/sign-in"
    # No network call. A browser Request drops the forbidden header at construction.
    assert page.evaluate("""() => !new Request('https://courses.example.invalid/', {
        headers: {Cookie: 'test=synthetic'}
    }).headers.has('Cookie')""")
    for width in [1366, 390, 320]:
        page.set_viewport_size(dict(width=width, height=875))
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        assert site.is_visible() and site.bounding_box()["y"] < 750
        page.screenshot(path=BUILD / f"transfer-{width}.png", full_page=True)
    assert not requests
    download(page, site, "sunset.webm")
    assert requests == [("/download", True, "course=demo")]
    assert page.url == path.as_uri() and page.locator("#save").is_hidden()
    page.set_viewport_size(dict(width=1366, height=875))
    rejected(page, "跨域")
    assert requests[-1] == ("/download", False, None)
    assert site.get_attribute("href") == SITE + "/download"
    download(page, site, "sunset.webm")
    assert requests[-1] == ("/download", True, "course=demo")

    # A cross-site navigation does not carry a Strict cookie. Only a separate
    # user click on the simulated site's own page initiates that download.
    session("Strict")
    url.fill(SITE + "/strict")
    with context.expect_page(timeout=12000) as event:
        site.click()
    other = event.value
    other.wait_for_load_state()
    assert other.url == SITE + "/strict" and other.evaluate("window.opener===null")
    assert requests[-1] == ("/strict", True, None)
    download(other, other.locator("a"), "sunset.webm")
    assert requests[-1] == ("/strict", True, "course=demo")
    other.close()

    # The user starts signed out. A real click on the fictional site's own
    # page completes sign-in. No session gets copied back into the app.
    context.clear_cookies()
    url.fill(SITE + "/download")
    start = len(requests)
    with context.expect_page(timeout=12000) as signup:
        login.click()
    other = signup.value
    other.wait_for_load_state()
    assert other.url == SITE + "/account/sign-in" and other.evaluate("window.opener===null")
    assert not context.cookies()
    other.get_by_role("link").click()
    other.get_by_text("Demo signed in").wait_for()
    assert other.evaluate("document.cookie") == ""
    assert context.cookies()[0]["httpOnly"]
    other.close()
    assert "在网站完成登录" in page.locator("#canvas").inner_text()
    assert requests[start:] == [("/account/sign-in", True, None), ("/done", True, None)]
    assert "course=demo" not in page.locator("body").inner_text()
    download(page, site, "sunset.webm")
    assert requests[-1] == ("/download", True, "course=demo")
    url.fill(CDN + "/private.webm?example=redacted")
    assert login.get_attribute("href") == CDN + "/"
    assert len(requests) == start + 3

    # Even a cookie eligible for cross-site requests must be absent on CDN reads.
    session("Lax")
    url.fill(SITE + "/lesson")
    start = len(requests)
    for attempt in ["cancel", "allow", "denied"]:
        if attempt == "denied":
            url.fill(SITE + "/denied")
        before = len(requests)
        page.locator("#run").click()
        allow.wait_for()
        assert len(requests) == before + 1 and requests[-1][1:] == (False, None)
        assert page.locator(".destination").inner_text() == CDN
        assert "redacted" not in page.locator("#canvas").inner_text()
        if attempt == "cancel":
            page.screenshot(path=BUILD / "transfer-permission.png", full_page=True)
            page.locator(".origin-actions .secondary").click()
            assert not allow.count() and len(requests) == before + 1
            continue
        allow.click()
        page.locator("#save:visible,#message:visible").first.wait_for()
        if attempt == "allow":
            download(page, page.locator("#save"), "media.webm")
        else:
            assert "跨域" in page.locator("#message").inner_text()
            assert "redacted" not in page.locator("#log").inner_text()
            assert site.get_attribute("href") == SITE + "/denied"
            assert page.locator("#save").is_hidden()
    assert [x[0] for x in requests[start:]] == [
        "/lesson",
        "/lesson",
        "/film.webm",
        "/denied",
        "/blocked.webm",
    ]
    assert all(not nav and not cookie for _, nav, cookie in requests[start:])

    url.fill(SITE + "/video.mp4")
    page.locator('[name="sound"]').select_option("silent")
    assert not site.count()
    tab(page, 1)
    assert not site.count()
    tab(page, 0)
    page.locator('[name="sound"]').select_option("original")
    assert site.is_visible()
    before = len(requests)
    for address in [
        "https://user:pw@other.invalid/a",
        "http://example.invalid",
        "https://127.0.0.1/test",
        "https://example.invalid:9000/",
        "data:text/html,hello",
    ]:
        url.fill(address)
        assert not site.count() and not login.count()
    assert len(requests) == before and not errors, errors
    context.close()
    return dict(
        chromium=browser.version,
        offline=True,
        protocol="file:",
        live_sites=False,
        fixture="intercepted HTTPS with synthetic cookies",
        bytes=len(clip),
        sha256=hashlib.sha256(clip).hexdigest(),
        prefilled_one_click_download=True,
        forbidden_cookie_header_dropped=True,
        signed_out_to_website_login_and_download=True,
        manual_confirmation_required=True,
        sign_in_path_is_origin_scoped=True,
        requests_before_click=0,
        navigation_attachment_without_cors=True,
        lax_cookie_on_navigation=True,
        strict_cookie_absent_on_navigation=True,
        strict_after_site_click=True,
        file_navigation_referrer_and_opener_absent=True,
        anonymous_preview_denied=True,
        approved_cdn_matches=True,
        cdn_fetches_anonymous=True,
        cancelled_before_cdn_contact=True,
        denied_cdn_stays_blocked=True,
        errors=errors,
    )


def main():
    BUILD.mkdir(exist_ok=True)
    path = build(download_url=SITE + "/download", sign_in_path="/account/sign-in")
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("CHROME"))
        report = verify(browser, path)
        browser.close()
    (BUILD / "media-transfer.json").write_text(json.dumps(report, indent=2) + "\n")
    print(report)


if __name__ == "__main__":
    main()
