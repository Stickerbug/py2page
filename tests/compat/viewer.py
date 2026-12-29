"""Optional smoke test of the standalone, bilingual report."""

import argparse
import os
import tomllib
from pathlib import Path
from zipfile import ZipFile

from playwright.sync_api import sync_playwright


def verify(browser, path, width, locale, scheme, save):
    page = browser.new_page(
        offline=True,
        viewport={"width": width, "height": 873},
        locale=locale,
        color_scheme=scheme,
        service_workers="block",
    )
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.on(
        "request",
        lambda req: (
            errors.append(req.url[:70]) if req.url.startswith(("http:", "https:")) else None
        ),
    )
    page.goto(path.as_uri())
    page.set_default_timeout(4000)
    assert page.locator("details").count() == 40, errors
    if save:
        save.mkdir(exist_ok=True, parents=True)
        page.screenshot(path=save / f"report-{width}.png")
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    totals = page.evaluate("""() => {
      const tasks = data.tasks;
      const count = test => tasks.filter(test).length;
      return {
        size: tasks.length,
        direct: count(r=>r.first.stage==="pass"),
        automatic: count(r=>r.first.stage==="pass" ||
          (r.settings?.adapt && Object.keys(r.settings).length===1 && r.followup?.stage==="pass")),
        ready: count(r=>r.status!=="failed"),
        trusted: count(r=>r.status!=="failed" && r.settings?.js_codegen),
        earlier: count(r=>r.firstSeen),
        initial: count(r=>r.firstSeen?.stage==="pass"),
        new: count(r=>r.independent),
      }
    }""")
    assert totals["direct"] <= totals["automatic"] <= totals["ready"] < totals["size"]
    for mode in ("direct", "automatic", "ready"):
        button = page.locator(f'#summary [data-mode="{mode}"]')
        if mode == "automatic" and not page.evaluate("data.automatic"):
            continue
        assert button.locator("b").text_content() == f"{totals[mode]} / {totals['size']}"
        button.click()
        assert page.locator("#filter").input_value() == mode
        assert page.locator("#found").text_content().startswith(str(totals[mode]) + " ")
    page.locator("#filter").select_option("dynamic")
    assert page.locator("#found").text_content().startswith(str(totals["trusted"]) + " ")
    page.locator("summary").first.click()
    page.locator(".notice").first.wait_for()
    assert "--js-codegen" in page.locator(".command").first.text_content()
    page.locator("#clear").click()
    assert page.locator("#clear").is_hidden() and page.locator("#query").evaluate(
        "el=>el===document.activeElement"
    )
    page.locator("#more").click()
    assert page.locator("details").count() == 80
    page.locator("#query").fill("pysubs2")
    assert page.locator("details").count() == 1
    page.locator("summary").click()
    page.locator(".body pre").first.wait_for()
    assert "pysubs2" in page.locator(".body pre").last.text_content()
    assert "py2page build" in page.locator(".body").text_content()
    # Exercise both clipboard responses without touching the tester's clipboard.
    page.evaluate("""() => Object.defineProperty(navigator, "clipboard", {
        value: { writeText: async text => { window.copied = text; } }
    })""")
    copy = page.locator(".command button").first
    copy.click()
    assert page.evaluate("window.copied").endswith(" --open")
    page.evaluate("() => {navigator.clipboard.writeText = async () => {throw Error('denied')}}")
    copy.click()
    assert page.evaluate("getSelection().toString()") == page.evaluate("window.copied")
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    with page.expect_download() as download:
        page.locator(".starter button").click()
    assert download.value.suggested_filename == "python-pysubs2.zip"
    with ZipFile(download.value.path()) as archive:
        cfg = tomllib.loads(archive.read("python-pysubs2/page.toml").decode())
        assert cfg["package"].startswith("pysubs2==")
        assert b"-->" in archive.read("python-pysubs2/" + cfg["sample"][0])
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    # A repeated package keeps the original demo ID and gets a separate
    # download for each later command. Validate the actual files, not just counts.
    repeated = page.evaluate("""() => data.tasks.filter(row=>row.repeatOf && row.build)""")
    for task in repeated:
        assert not task.get("independent")
        page.locator("#query").fill(task["package"])
        item = page.locator(f'details[data-key="{task["suite"]}/{task["package"]}"]')
        item.locator("summary").click()
        with page.expect_download() as download:
            item.locator(".starter button").click()
        starter = task["starterId"]
        assert download.value.suggested_filename == starter + ".zip"
        with ZipFile(download.value.path()) as archive:
            cfg = tomllib.loads(archive.read(starter + "/page.toml").decode())
            assert cfg["example"] == task.get("settings", {}).get("example", task["command"])
    if repeated:
        page.locator("#query").fill("pysubs2")
        page.locator("summary").click()
    page.locator("#lang").click()
    assert page.locator("html").get_attribute("lang") != locale
    page.get_by_text("py2page demo python-pysubs2", exact=False).wait_for()
    page.locator("#family").select_option("npm")
    assert page.locator("#empty").is_visible()
    page.locator("#query").fill("")
    page.locator("#filter").select_option("failed")
    assert page.locator("details").count()
    page.locator("#filter").select_option("")
    page.locator("#sample").select_option("fail")
    assert page.locator("details").count()
    page.locator("#early").click()
    for code in ("earlier", "new"):
        if code == "new":
            page.locator("#audit").click()
        count = totals[code]
        assert count > 0
        for _ in range((count - 1) // 40):
            page.locator("#more").click()
        assert page.locator("details").count() == count
        assert page.locator("#more").is_hidden()
        if code == "earlier":
            assert f"{totals['initial']} / {count}" in page.locator("#comparison").text_content()
    if page.evaluate("data.automatic"):
        page.locator("#filter").select_option("failed")
        page.locator("summary").first.click()
        page.locator(".body").first.wait_for()
        assert "--adapt " in page.locator(".body").first.text_content()
        assert "--settings" not in page.locator(".body").first.text_content()
        page.locator("#filter").select_option("")
    page.locator("#key button").first.click()
    assert page.locator("#filter").input_value() == "direct"
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth"), errors
    assert not errors, errors
    page.close()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("html", type=Path)
    p.add_argument("--save", type=Path)
    args = p.parse_args()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.environ.get("CHROMIUM"))
        for dims in [(1250, "en", "light"), (390, "zh-CN", "dark"), (320, "en", "light")]:
            verify(browser, args.html.resolve(), *dims, args.save)
            print("PASS", *dims)
        browser.close()
