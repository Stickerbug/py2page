"""Optional cross-project evaluation. Run from the checkout, with the 'matrix' extra."""

import argparse
import csv
import hashlib
import json
import os
import shlex
import subprocess
import sys
import tempfile
import time
from contextlib import nullcontext
from pathlib import Path

import audit
import cases
import challenge
import extra
import forward
import fresh
import frontier
import heldout
import node_cases
import npm_challenge
import npm_heldout
import outlook
import reserve
import unseen
from playwright.sync_api import sync_playwright

import py2page
from py2page.build import prepare, render_apps
from py2page.verify import observe

HERE = Path(__file__).parent


SUITES = {
    "study": cases.study,
    "extra": extra.extra,
    "heldout": heldout.heldout,
    "challenge": challenge.challenge,
    "npm": node_cases.node_cases,
    "npm_heldout": npm_heldout.npm_heldout,
    "npm_challenge": npm_challenge.npm_challenge,
    "fresh": fresh.fresh,
    "npm_fresh": fresh.npm_fresh,
    "audit": audit.audit,
    "npm_audit": audit.npm_audit,
    "unseen": unseen.unseen,
    "npm_unseen": unseen.npm_unseen,
    "forward": forward.forward,
    "npm_forward": forward.npm_forward,
    "frontier": frontier.frontier,
    "npm_frontier": frontier.npm_frontier,
    "outlook": outlook.outlook,
    "npm_outlook": outlook.npm_outlook,
    "reserve": reserve.reserve,
    "npm_reserve": reserve.npm_reserve,
}


def load_suite(suite):
    with (HERE / (suite + ".csv")).open(encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    cases = SUITES[suite]()
    if {r["package"] for r in rows} != cases.keys() or len(rows) != len(cases):
        raise ValueError("Case list and pins do not match")
    return rows, cases


def samples(folder, case):
    for name, value in case.inputs.items():
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(value.encode() if isinstance(value, str) else value)
    return sorted(folder.iterdir())


def downloads_for(case, argv):
    if case.output:
        return [case.output]
    # The builder gives stdout from --json a useful download extension.
    # Never accept an arbitrary output file as a console result.
    if "--json" in argv:
        return ["output.json", "output.txt", "diagnostics.txt"]
    return ["output.txt", "diagnostics.txt"]


def execute(browser, path, case, result):
    data, log = observe(browser, path, result, stdin=case.stdin or None)
    if result["rc"] not in case.codes:
        result["stage"] = "runtime"
        raise ValueError(f"Exit {result['rc']}: {log[-1200:]}")
    result["stage"] = "content"
    candidates = downloads_for(case, result["argv"])
    key = next((key for key in candidates if key in data), None)
    if not key:
        raise ValueError(f"Missing {candidates} in {list(data)[:8]}: {log[-500:]}")
    content = data[key]
    result["bytes"] = len(content)
    result["digest"] = hashlib.sha256(content).hexdigest()
    if not content or not case.check(content, log):
        raise ValueError(f"Unexpected {key}: {content[:260]!r}. Log: {log[-500:]}")
    result["stage"] = "pass"


def basic(row, case):
    argv = shlex.split(row["command"])
    return (
        len(argv) == 2 and len(case.inputs) == 1 and argv[1] in case.inputs and not case.stdin
    ) or (len(argv) == 1 and bool(case.stdin) and not case.inputs)


def automatic(cfg, case, html, *, npm=False):
    """Exercise public --adapt on the original, unmodified command and example files."""
    allowed = {"package", "example", "sample", "stdin", "timeout", "fast_start"}
    if npm:
        allowed.add("js_codegen")
    if set(cfg) - allowed or (case.stdin and case.inputs):
        raise ValueError("Automatic follow-up requires an unchanged command and embedded sample")
    options = [
        sys.executable,
        "-m",
        "py2page",
        "build",
        "-o",
        html,
        "--json",
        "--adapt",
        "--npm" if npm else "--package",
        cfg["package"].replace("==", "@") if npm else cfg["package"],
        "-e",
        cfg["example"],
        "--timeout",
        str(cfg.get("timeout", 180)),
        "--exit-code",
        ",".join(map(str, case.codes)),
    ]
    if cfg.get("fast_start") and not npm:
        options.append("--fast-start")
    if cfg.get("js_codegen"):
        options.append("--js-codegen")
    for path in cfg["sample"]:
        options.extend(["--sample", str(path)])
    with tempfile.TemporaryDirectory() as folder:
        if case.stdin:
            example = Path(folder) / "standard-input.txt"
            example.write_text(case.stdin, encoding="utf8")
            options.extend(["--stdin", "--sample", str(example)])
        attempt = subprocess.run(options, capture_output=True, text=True, timeout=1200)
    if not attempt.stdout:
        raise ValueError(attempt.stderr[-500:])
    spec = json.loads(attempt.stdout)
    if attempt.returncode:
        raise ValueError(spec.get("error", "Automatic retry failed"))
    return spec


def trial(
    row, case, browser, keep=None, *, settings=None, inspect=False, npm=False, defaults=False
):
    start = time.monotonic()
    name = row["package"]
    version = (settings or {}).get("version", row["version"])
    result = dict(name=name, version=version, stage="build")
    if version != row["version"]:
        result["requestedVersion"] = row["version"]
    try:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg = dict(
                package=f"{name}=={version}",
                example=row["command"],
                sample=samples(root, case),
                stdin=bool(case.stdin),
            )
            if defaults:
                del cfg["example"], cfg["stdin"]
                result["defaults"] = True
            if settings:
                cfg.update({k: v for k, v in settings.items() if k != "version"})
                result["settings"] = settings
            html = (keep or root) / (name.replace("/", "+") + ".html")
            app = None
            if cfg.pop("adapt", False):
                if inspect or defaults:
                    raise ValueError("Use --adapt only for an actual example run")
                spec = automatic(cfg, case, html, npm=npm)
                result["adaptation"] = spec["adaptation"]
                if spec.get("engine", {}).get("abi") != "javascript" and spec.get("engine"):
                    result["engine"] = spec["engine"]["version"]
                    result["replacement"] = spec["name"]
                elif npm:
                    result["engine"] = "javascript"
                    result["npm"] = {p["name"]: p["version"] for p in spec["engine"]["packages"]}
                else:
                    result.update(python=spec["python"], pyodide=spec["pyodide"])
            elif npm and "tool" not in cfg:
                from py2page.javascript import javascript_app

                cfg.pop("package")
                cfg.pop("fast_start", None)
                cfg.setdefault("npm", f"{name}@{version}")
                apps, _, _ = javascript_app(cfg, "offline", compile_now=True)
                app = apps[0]
                result["engine"] = "javascript"
                result["npm"] = {p["name"]: p["version"] for p in app.spec["engine"]["packages"]}
            elif tool := cfg.pop("tool", None):
                from py2page.engines import prepare_tool

                cfg.pop("package")
                cfg.pop("fast_start", None)
                app = prepare_tool(dict(cfg, tool=tool), "offline")
                result["engine"] = app.spec["engine"]["version"]
            else:
                app = prepare(cfg)
                result["python"] = app.spec["python"]
                result["pyodide"] = app.spec["pyodide"]
            if app:
                spec = app.spec
            if loader := spec.get("engine", {}).get("loader"):
                result["loader"] = loader
            result["omitted"] = spec.get("omitted", [])
            result["sources"] = [p["name"] for p in spec["packages"] if p.get("sourceSha256")]
            result["python_only"] = [p["name"] for p in spec["packages"] if p.get("pythonOnly")]
            result["dependencies"] = {p["name"]: p["version"] for p in spec["packages"]}
            result["fields"] = [f"{f['key']}={f['kind']}" for f in spec["fields"]]
            result["warnings"] = spec["warnings"]
            if inspect:
                result["stage"] = "inspected"
                return result
            if app:
                html.write_text(render_apps([app], "offline"), encoding="utf-8")
            result["html"] = html.stat().st_size
            result["stage"] = "page"
            execute(browser, html, case, result)
    except Exception as exc:
        result["error"] = str(exc)[:1800]
    if "argv" in result:
        result["exact_argv"] = result["argv"] == shlex.split(cfg.get("example", row["command"]))
        if not result["exact_argv"] and result["stage"] == "pass":
            result["stage"] = "argv"
            result["error"] = "Example argv changed"
    result["seconds"] = round(time.monotonic() - start, 2)
    return result


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("names", nargs="*")
    cli.add_argument(
        "--suite",
        choices=list(SUITES),
        default="study",
    )
    cli.add_argument("--report", type=Path, required=True)
    cli.add_argument("--keep", type=Path)
    cli.add_argument("--resume", action="store_true")
    cli.add_argument(
        "--inspect", action="store_true", help="Only inspect builds, never counted as passes"
    )
    cli.add_argument(
        "--defaults",
        action="store_true",
        help="Only single-file and stdin cases, with no example or input hints",
    )
    cli.add_argument(
        "--adapt", action="store_true", help="Use only the builder's automatic retry policy"
    )
    cli.add_argument("--task-only", action="store_true")
    cli.add_argument("--fast-start", action="store_true")
    cli.add_argument("--timeout", type=int)
    cli.add_argument(
        "--settings",
        type=Path,
        help="Recorded JSON adjustments by package, e.g. for follow-up checks",
    )
    args = cli.parse_args()
    if args.adapt and (args.settings or args.task_only or args.defaults or args.inspect):
        cli.error("--adapt requires an unchanged, executable example")
    rows, dataset = load_suite(args.suite)
    if set(args.names) - dataset.keys():
        cli.error(f"Unknown cases: {set(args.names) - dataset.keys()}")
    args.report.parent.mkdir(exist_ok=True, parents=True)
    if args.keep:
        args.keep = args.keep.resolve()
        args.keep.mkdir(exist_ok=True, parents=True)
    adjustments = json.loads(args.settings.read_text()) if args.settings else {}
    done = set()
    if args.resume and args.report.exists():
        done = {json.loads(s)["name"] for s in args.report.read_text().splitlines()}
    print(py2page.__file__, flush=True)
    with (
        nullcontext() if args.inspect else sync_playwright() as pw,
        args.report.open("a" if args.resume else "w", encoding="utf-8") as f,
    ):
        browser = (
            None
            if args.inspect
            else pw.chromium.launch(executable_path=os.environ.get("CHROMIUM"), timeout=60000)
        )
        for row in rows:
            name = row["package"]
            if (args.names and name not in args.names) or name in done:
                continue
            if args.defaults and not basic(row, dataset[name]):
                continue
            settings = dict(adjustments.get(name, {}))
            if args.adapt:
                settings["adapt"] = True
            if args.task_only:
                settings["task_only"] = True
            if args.fast_start:
                settings["fast_start"] = True
            if args.timeout:
                settings["timeout"] = args.timeout
            result = trial(
                row,
                dataset[name],
                browser,
                args.keep,
                settings=settings,
                inspect=args.inspect,
                npm=args.suite.startswith("npm"),
                defaults=args.defaults,
            )
            if browser:
                result["browser"] = browser.version
            f.write(json.dumps(result, ensure_ascii=False) + "\n")
            f.flush()
            print(
                result.get("seconds", "-"),
                name,
                result["stage"],
                result.get("error", "").splitlines()[-1][:155] if result.get("error") else "",
                flush=True,
            )
        if browser:
            browser.close()


if __name__ == "__main__":
    main()
