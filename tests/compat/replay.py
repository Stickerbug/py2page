"""Build the generated starter projects as distributed and check untouched form downloads."""

import argparse
import json
import os
import shlex
import subprocess
import sys
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from playwright.sync_api import sync_playwright
from run import SUITES, execute, load_suite
from starters import project, slug


def replay(browser, row, case, release, archive, result):
    folder = slug(row) + "/"
    # Only write known fixture filenames. Never unpack an arbitrary ZIP.
    expected = project(row, case, release)
    if {
        n.removeprefix(folder) for n in archive.namelist() if n.startswith(folder)
    } != expected.keys():
        raise ValueError("Unexpected project layout")
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        for name, value in expected.items():
            data = archive.read(folder + name)
            if name == "page.toml" and data.decode() != value:
                raise ValueError("Starter settings differ from the reviewed configuration")
            path = root / name
            if not path.resolve().is_relative_to(root):
                raise ValueError("Invalid sample path")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        result["stage"] = "build"
        proc = subprocess.run(
            [sys.executable, "-m", "py2page", "build", "-c", "page.toml", "-o", "app.html"],
            cwd=root,
            capture_output=True,
            text=True,
            timeout=900,
        )
        if proc.returncode:
            raise ValueError(proc.stderr[-480:])
        html = root / "app.html"
        result["html"] = html.stat().st_size
        # Stdin must work as supplied, without injecting text at test time.
        execute(browser, html, replace(case, stdin=""), result)
        command = row.get("settings", {}).get("example", row["command"])
        run = row["first"] if row["status"] == "direct" else row["followup"]
        if result["argv"] != shlex.split(command) or result["rc"] != run["rc"]:
            result["stage"] = "argv"
            raise ValueError("Starter changed the recorded arguments or exit code")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--data", type=Path, default=Path("docs/cli/compatibility.json"))
    parser.add_argument("--suite", choices=SUITES, action="append")
    parser.add_argument("--package", action="append")
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    record = json.loads(args.data.read_text(encoding="utf8"))
    tasks = [
        row
        for row in record["tasks"]
        if row["status"] != "failed"
        and (not args.suite or row["suite"] in args.suite)
        and (not args.package or row["package"] in args.package)
    ]
    if not tasks:
        parser.error("No matching starters")
    cases = {s: load_suite(s)[1] for s in {r["suite"] for r in tasks}}
    args.report.parent.mkdir(parents=True, exist_ok=True)
    failed = 0
    with (
        sync_playwright() as pw,
        ZipFile(args.archive) as archive,
        args.report.open("w", encoding="utf8") as stream,
    ):
        browser = pw.chromium.launch(executable_path=os.environ.get("CHROMIUM"))
        for row in tasks:
            suite, name = row["suite"], row["package"]
            result = dict(suite=suite, name=name, stage="extract", browser=browser.version)
            try:
                replay(browser, row, cases[suite][name], record["version"], archive, result)
            except Exception as exc:
                result["error"] = str(exc)[:800]
                failed += 1
            print(json.dumps(result), file=stream, flush=True)
            print(name, result["stage"], result.get("error", "")[:140], flush=True)
        browser.close()
    print(f"Verified {len(tasks) - failed} / {len(tasks)} starters")
    return int(bool(failed))


if __name__ == "__main__":
    sys.exit(main())
