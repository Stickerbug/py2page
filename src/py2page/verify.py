"""Exercise a generated offline page through its public form and download controls."""

import hashlib
import io
import json
import os
import re
import tempfile
import zipfile
from contextlib import closing
from copy import copy
from pathlib import Path

from . import BRAND
from .output import MARKER


class CommandError(ValueError):
    """A guest failure. Keep bounded private context separate from the CLI message."""

    def __init__(self, message, diagnostics=None):
        super().__init__(message)
        self.diagnostics = (diagnostics or message)[-4096:]


def register(commands):
    check = commands.add_parser(
        "verify", help="Run a trusted generated HTML file in offline Chromium and check downloads"
    )
    check.add_argument("page", type=Path)
    group = check.add_mutually_exclusive_group()
    group.add_argument(
        "--tool",
        dest="selected_tool",
        metavar="ID",
        help="Select a toolbox entry by ID (default first)",
    )
    group.add_argument(
        "--all-tools",
        action="store_true",
        help="Verify each tool in a toolbox with the same expectations",
    )
    add_checks(check)
    check.add_argument("--json", action="store_true")


CHECK_KEYS = {
    "verify",
    "adapt",
    "task",
    "input",
    "stdin_file",
    "exit_code",
    "expect",
    "expect_file",
    "expect_sha256",
}


def task_number(text):
    if text == "all":
        return text
    number = int(text)
    if number < 1:
        raise ValueError("Choose a positive task number")
    return number


def exit_codes(text):
    """Accept a bounded list for linters with more than one expected status."""
    items = text.split(",")
    if len(items) > 16 or not all(re.fullmatch(r"-?\d{1,10}", v) for v in items):
        raise ValueError("Use one exit code or a comma-separated list of up to 16")
    return int(text) if len(items) == 1 else tuple(dict.fromkeys(map(int, items)))


def add_checks(check):
    check.add_argument(
        "--task",
        type=task_number,
        default=None,
        metavar="N|all",
        help="One-based task number or all tasks (default first, --adapt checks all examples)",
    )
    check.add_argument(
        "-i",
        "--input",
        type=Path,
        action="append",
        default=[],
        help="Replace single-file inputs in form order. Supply a folder or extra files for a batch slot.",
    )
    check.add_argument(
        "--stdin-file", type=Path, help="Read UTF-8 text into the standard input editor"
    )
    check.add_argument(
        "--exit-code",
        type=exit_codes,
        default=0,
        metavar="N[,N...]",
        help="Expected program exit code or a comma-separated list (default 0)",
    )
    check.add_argument("--expect-file", metavar="PATH", help="Require this exact output path")
    check.add_argument(
        "--expect",
        metavar="TEXT",
        action="append",
        default=[],
        help="Require text in the same downloaded file (repeatable)",
    )
    check.add_argument(
        "--expect-sha256",
        metavar="HEX",
        help="Compare the downloaded file byte-for-byte by SHA-256",
    )


def downloads(page, names):
    """Validate the actual downloads. Do not extract the ZIP on the host."""
    many = len(names) > 1 or page.locator("#zip").is_visible()
    with page.expect_download() as event:
        page.locator("#zip" if many else "#save").click()
    item = event.value
    path = item.path()
    if path.stat().st_size > 128 << 20:
        raise ValueError("Verification download exceeds 128 MiB")
    data = path.read_bytes()
    if not many:
        if item.suggested_filename != Path(names[0]).name:
            raise ValueError("Unexpected download filename")
        return {names[0]: data}
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        if (
            len(names) > 1024
            or len(set(names)) != len(names)
            or sorted(archive.namelist()) != sorted(names)
        ):
            raise ValueError("ZIP contents do not match the displayed outputs")
        if sum(i.file_size for i in archive.infolist()) > 128 << 20:
            raise ValueError("Verification ZIP exceeds 128 MiB unpacked")
        return {name: archive.read(name) for name in names}


def fill(page, inputs, stdin):
    if stdin is not None:
        box = page.locator('textarea[name="stdin"]')
        if not box.count():
            raise ValueError("No standard input editor on this task. Build with --stdin")
        box.fill(stdin)
    pickers = page.locator(
        "#form input[type=file]:not([webkitdirectory]):not([multiple]):not([name=stdinSource])"
    )
    n = 0
    batch = []
    directory = None
    count = pickers.count() if inputs else 0
    for path in inputs:
        if path.is_symlink() or not path.exists():
            raise ValueError(f"Expected a local input: {path}")
        if path.is_dir():
            if directory:
                raise ValueError("Choose one directory per task")
            directory = path.resolve()
        elif not path.is_file():
            raise ValueError(f"Expected a regular file: {path}")
        elif n >= count:
            batch.append(path.resolve())
        else:
            slot = pickers.nth(n)
            slot.set_input_files(path.resolve())
            # Selecting a new file clears the old label before reading, even for equal names.
            slot.locator("..").locator(
                '.drop[data-ready="true"], .drop .document, .drop > img'
            ).or_(page.locator("#message:visible")).first.wait_for()
            if page.locator("#message").is_visible():
                raise ValueError(page.locator("#message").text_content())
            slot.locator("..").get_by_text(path.name, exact=True).first.wait_for()
            n += 1
    if directory or batch:
        if directory and batch:
            raise ValueError("Use one directory or a group of files for a batch input")
        folder = page.locator(
            "#form input[webkitdirectory]" if directory else "#form input[name=files][multiple]"
        )
        if not folder.count():
            raise ValueError(
                "No folder control on this task" if directory else "Too many file inputs"
            )
        folder.set_input_files(directory or batch)
        page.locator('#form .folder-drop[data-ready="true"]').or_(
            page.locator("#message:visible")
        ).first.wait_for()
        if page.locator("#message").is_visible():
            raise ValueError(page.locator("#message").text_content())


def observe(browser, path, result, *, task=1, inputs=(), stdin=None, tool=None):
    """Collect evidence for both the CLI and the optional cross-project test suite."""
    with path.open("rb") as stream:
        if MARKER not in stream.read(256):
            raise ValueError(f"Expected an HTML file generated by {BRAND}")
    page = browser.new_page(accept_downloads=True, offline=True, service_workers="block")
    page.set_default_timeout(60000)
    external = []
    errors = []
    page.on(
        "request",
        lambda req: (
            external.append(req.resource_type) if req.url.startswith(("http:", "https:")) else None
        ),
    )
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    try:
        result["stage"] = "page"
        if tool is not None and not re.fullmatch(r"[a-zA-Z0-9._-]{1,250}", tool):
            raise ValueError("Choose a valid toolbox ID")
        url = path.resolve().as_uri()
        page.goto(url + ("#" + tool if tool else ""), timeout=60000)
        ids, active = page.evaluate("""() => {
            const picker = document.getElementById("tool-picker");
            const id = typeof spec !== "undefined" && spec.id;
            // A one-entry bundle has an ID but no switcher.
            if (!picker) return [id ? [id] : [], id];
            return [Array.from(picker.options, o => o.value), picker.value === id && id];
        }""")
        if ids:
            if active not in ids:
                raise ValueError("Invalid active toolbox entry")
            if len(ids) > 64 or len(ids) != len(set(ids)):
                raise ValueError("Invalid toolbox entries")
            result.update(tool=active, tools=ids)
        if tool is not None and (tool not in ids or result.get("tool") != tool):
            raise ValueError(f"Unknown tool {tool!r}. Available IDs: {', '.join(ids) or 'none'}")
        if not page.locator("#run").count():
            raise ValueError("Expected a generated offline app with a Run button")
        if page.evaluate("spec.mode === 'lite'"):
            raise ValueError("Verification requires an offline or compact build")
        timeout = page.evaluate("Math.min(600, Math.max(1, spec.timeout || 60))") * 1000 + 15000
        page.locator("#run:enabled").wait_for(timeout=timeout)
        tabs = page.locator("#tabs [role=tab]")
        result["task_count"] = max(1, tabs.count())
        if task != 1:
            if task < 1 or task > tabs.count():
                raise ValueError(f"Unknown task number {task}")
            if page.locator("#task-picker").is_visible():
                page.locator("#task-picker").select_option(str(task - 1))
            else:
                tabs.nth(task - 1).click()
        if errors:
            raise ValueError(errors[0])
        result["stage"] = "inputs"
        fill(page, inputs, stdin)
        if page.locator("#form :invalid").count():
            raise ValueError("Invalid form defaults or missing input")
        result["argv"] = page.evaluate("""() => {
          const args = invocation(true).config.argv;
          return spec.entry.kind === "module" ? ["python","-m",...args] : args
        }""")
        result["stage"] = "runtime"
        page.locator("#run").click()
        page.locator("#run:enabled").wait_for(timeout=timeout)
        log = page.locator("#log").text_content()
        state = page.evaluate(
            "currentResult && ({paths: currentResult.files.map(f=>f.name), rc: currentResult.rc})"
        )
        if external:
            result["stage"] = "network"
            raise ValueError("Page attempted an external request")
        if not state:
            raise CommandError(
                log[-1200:] or page.locator("#message").text_content() or "No result", log
            )
        result["rc"] = state["rc"]
        result["outputs"] = state["paths"]
        result["stage"] = "download"
        if not state["paths"]:
            raise ValueError("No downloadable result")
        data = downloads(page, state["paths"])
        if errors:
            result["stage"] = "page"
            raise ValueError(errors[0])
        if external:
            result["stage"] = "network"
            raise ValueError("Page attempted an external request")
        return data, log
    finally:
        result["requests"] = len(external)
        page.close()


def validate(data, args):
    """Require all checks to hold on the same downloaded file."""
    if args.expect_file and args.expect_file not in data:
        raise ValueError("Expected file missing. Received " + ", ".join(data)[:300])
    if args.expect_sha256 is not None and not re.fullmatch(r"[a-fA-F0-9]{64}", args.expect_sha256):
        raise ValueError("Expected a SHA-256 digest with 64 hex digits")
    if any(not item for item in args.expect):
        raise ValueError("Use non-empty --expect text")
    records = []
    for name, content in data.items():
        digest = hashlib.sha256(content).hexdigest()
        matched = (
            (not args.expect_file or name == args.expect_file)
            and (not args.expect_sha256 or args.expect_sha256.lower() == digest)
            and all(value.encode() in content for value in args.expect)
        )
        records.append(dict(path=name, bytes=len(content), sha256=digest, matched=matched))
    if not any(r["matched"] for r in records):
        raise ValueError("No downloaded file matches all expectations")
    return records


def inspect_downloads(args, page):
    try:
        from playwright.sync_api import Error, sync_playwright
    except ImportError as exc:
        raise ValueError(
            f"Install '{BRAND}[verify]' and run python -m playwright install chromium"
        ) from exc
    text = args.stdin_file.read_text("utf-8") if args.stdin_file else None
    try:
        with (
            sync_playwright() as pw,
            closing(
                pw.chromium.launch(executable_path=os.environ.get("CHROMIUM"), timeout=60000)
            ) as browser,
        ):
            tool = getattr(args, "selected_tool", None)
            first, ids = verify_tasks(args, browser, page, text, tool)
            if not getattr(args, "all_tools", False) or not ids:
                return first
            records = [first]
            for name in ids[1:]:
                try:
                    item, available = verify_tasks(args, browser, page, text, name)
                except (ValueError, Error) as exc:
                    raise ValueError(f"Tool {name}: {exc}") from exc
                if available != ids:
                    raise ValueError("Inconsistent toolbox during verification")
                records.append(item)
            return aggregate(browser, records, tools=records)
    except Error as exc:
        raise ValueError(f"Chromium verification failed: {str(exc)[:600]}") from exc


def aggregate(browser, records, **info):
    return dict(
        status=min(
            (x["status"] for x in records), key=("executed", "downloaded", "verified").index
        ),
        chromium=browser.version,
        offline=True,
        requests=sum(x["requests"] for x in records),
        **info,
    )


def verify_tasks(args, browser, page, text, tool):
    if args.task != "all":
        item, _, ids = verify_one(args, browser, page, args.task or 1, text, tool)
        return item, ids
    # Open each task from the public file URL with a clean input and worker.
    records = []
    total = 1
    ids = []
    while len(records) < total:
        task = len(records) + 1
        try:
            item, count, tools = verify_one(args, browser, page, task, text, tool)
        except CommandError as exc:
            raise CommandError(f"Task {task}: {exc}", exc.diagnostics) from exc
        except ValueError as exc:
            raise ValueError(f"Task {task}: {exc}") from exc
        if task == 1:
            total, ids = count, tools
            if total > 64:
                raise ValueError("At most 64 tasks can be verified together")
        elif total != count or ids != tools:
            raise ValueError("Inconsistent task list during verification")
        records.append(item)
    summary = aggregate(browser, records, tasks=records, task="all")
    if ids:
        summary["tool"] = records[0]["tool"]
    return summary, ids


def verify_one(args, browser, page, number, stdin, tool):
    report = {}
    data, logs = observe(
        browser, page, report, task=number, inputs=args.input, stdin=stdin, tool=tool
    )
    check = getattr(args, "demo_checks", {}).get(report.get("tool"), {})
    expected = args.exit_code if args.exit_code is not None else check.get("exitCode", 0)
    accepted = expected if isinstance(expected, tuple) else (expected,)
    if report["rc"] not in accepted:
        label = " or ".join(map(str, accepted))
        raise CommandError(f"Expected exit {label}, got {report['rc']}: {logs[-600:]}", logs)
    if check and not args.expect_file:
        args = copy(args)
        args.expect_file = check["output"]
    records = validate(data, args)
    status = (
        "verified"
        if args.expect or args.expect_sha256
        else "downloaded"
        if args.expect_file
        else "executed"
    )
    # Avoid dumping user input or program logs into CI output on success.
    result = dict(
        status=status,
        chromium=browser.version,
        offline=True,
        requests=report["requests"],
        task=number,
        exit_code=report["rc"],
        files=records,
    )
    if report.get("tool"):
        result["tool"] = report["tool"]
    return result, report["task_count"], report.get("tools", [])


def check_candidate(args, html):
    """Exercise the exact candidate before replacing a previously working page."""
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "index.html"
        path.write_bytes(html.encode("utf-8"))
        return inspect_downloads(args, path)


def print_result(result):
    if "tools" in result:
        for item in result["tools"]:
            print(f"{item['tool']} · ", end="")
            print_result(item)
        return
    if result.get("task") == "all":
        for item in result["tasks"]:
            print(f"Task {item['task']} · ", end="")
            print_result(item)
        return
    print(
        f"{result['status'].capitalize()} offline · Chromium {result['chromium']} · exit {result['exit_code']}"
    )
    for item in result["files"]:
        print(f"  {item['path']} · {item['bytes']} bytes · SHA-256 {item['sha256']}")


def verify(args):
    result = inspect_downloads(args, args.page)
    if args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        print_result(result)
    return 0
