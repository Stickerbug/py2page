"""Run all pinned cases, validate the evidence and export a public, log-free summary."""

import argparse
import json
import re
import shlex
import subprocess
import sys
from collections import Counter
from datetime import datetime, timezone
from importlib.metadata import version
from pathlib import Path

from packaging.utils import canonicalize_name
from run import HERE, SUITES, basic, downloads_for, load_suite
from starters import slug, starters

from py2page.diagnostics import classify

COMMON = {"fast_start": True, "timeout": 180}


def settings(suite):
    prefix = "npm-" if suite.startswith("npm") else ""
    return HERE / (prefix + "followups.json")


def jobs(suite, folder):
    rows, data = load_suite(suite)
    names = {r["package"] for r in rows}
    changes = json.loads(settings(suite).read_text(encoding="utf-8"))
    retry = {name: changes[name] for name in names & changes.keys()}
    easy = {r["package"] for r in rows if basic(r, data[r["package"]])}
    yield folder / f"{suite}.jsonl", names, []
    yield folder / f"{suite}-fu.jsonl", retry, ["--settings", settings(suite), *sorted(retry)]
    yield folder / f"{suite}-default.jsonl", easy, ["--defaults"]


def automatic_job(suite, folder):
    """Cover all first-run failures with exactly the same automatic retry policy."""
    primary, retries, _ = jobs(suite, folder)
    # Reuse a measured --adapt trial only when it had no other overrides.
    remaining = {
        name: {"adapt": True}
        for name, row in load(*primary).items()
        if row["stage"] != "pass" and retries[1].get(name) != {"adapt": True}
    }
    return folder / f"{suite}-automatic.jsonl", remaining, ["--adapt", *sorted(remaining)]


def trials(suite, folder, automatic):
    yield from jobs(suite, folder)
    if automatic:
        yield automatic_job(suite, folder)


def exercise(folder, resume, *, automatic=False):
    for suite in SUITES:
        for path, names, flags in trials(suite, folder, automatic):
            if not names:
                continue
            subprocess.run(
                [
                    sys.executable,
                    HERE / "run.py",
                    "--suite",
                    suite,
                    "--report",
                    path,
                    "--fast-start",
                    "--timeout",
                    str(COMMON["timeout"]),
                    *(["--resume"] if resume else []),
                    *flags,
                ],
                check=True,
            )


def load(path, names, flags):
    if not names:
        return {}
    lines = path.read_text(encoding="utf8").splitlines()
    rows = {r["name"]: r for r in map(json.loads, lines)}
    if rows.keys() != set(names) or len(rows) != len(lines):
        raise ValueError(f"Missing, unexpected or duplicate results in {path}")
    for name, row in rows.items():
        expected = names[name] if isinstance(names, dict) else {}
        if row.get("settings") != {**expected, **COMMON}:
            raise ValueError(f"Unexpected settings for {name} in {path}")
        if bool(row.get("defaults")) != ("--defaults" in flags):
            raise ValueError(f"Unexpected mode for {name} in {path}")
        if row["stage"] == "inspected" or "Not in the build cache" in row.get("error", ""):
            raise ValueError(f"Incomplete run for {name} in {path}")
    return rows


def failure(row):
    # Only publish a bounded vocabulary. Never insert thrown exceptions in the report.
    match = classify(row.get("error", ""))
    return match["code"] if match else row["stage"]


def evidence(row, pin, case, *, first=None):
    settings = row["settings"]
    command = settings.get("example", pin["command"])
    expected = settings.get("version", pin["version"])
    if row["version"] != expected or row.get("requestedVersion", pin["version"]) != pin["version"]:
        raise ValueError(f"Wrong pin for {pin['package']}")
    if row["stage"] != "pass":
        # Logs can include terminal escape codes, host paths and input data.
        return {"stage": row["stage"], "reason": failure(row)}
    if not (
        row.get("browser")
        and row.get("html", 0) > 0
        and row.get("requests") == 0
        and row.get("rc") in case.codes
        and row.get("argv") == shlex.split(command)
        and row.get("exact_argv") is True
        and row.get("bytes", 0) > 0
        and re.fullmatch("[0-9a-f]{64}", row.get("digest", ""))
        and any(n in row["outputs"] for n in downloads_for(case, row["argv"]))
    ):
        raise ValueError(f"Insufficient download evidence for {pin['package']}")
    if "npm" in settings:
        package, _, release = settings["npm"].rpartition("@")
        if release != expected or row.get("npm", {}).get(package) != expected:
            raise ValueError(f"Unexpected npm distribution for {pin['package']}")
    if "tool" in settings and row.get("engine") != expected:
        raise ValueError(f"The pinned engine version changed for {pin['package']}")
    out = dict(
        stage="pass", html=row["html"], rc=row["rc"], bytes=row["bytes"], sha256=row["digest"]
    )
    out["output"] = next(key for key in downloads_for(case, row["argv"]) if key in row["outputs"])
    if settings.get("adapt"):
        changes = row["adaptation"]["changes"]
        # A historical --adapt recipe may now pass on the first attempt.
        # Only accept that no-op when the primary trial already proved the same result.
        redundant = (
            changes == []
            and settings == {**COMMON, "adapt": True}
            and first is not None
            and all(first.get(key) == out[key] for key in ("stage", "output", "rc", "sha256"))
        )
        if (not redundant and not 1 <= len(changes) <= 4) or row["adaptation"]["attempts"] != len(
            changes
        ) + 1:
            raise ValueError(f"Invalid retry count for {pin['package']}")
        out["applied"] = [entry["flag"] for entry in changes]
        for flag in out["applied"]:
            if flag.startswith("--tool "):
                if row.get("replacement") != flag[7:] or row.get("engine") != expected:
                    raise ValueError("Engine does not match the requested release")
                out["replacement"] = flag[7:]
            if flag.startswith("--npm "):
                pkg, _, release = flag[6:].rpartition("@")
                if release != expected or row.get("npm", {}).get(pkg) != expected:
                    raise ValueError("Replacement does not match the requested release")
                out["replacement"] = pkg
    if loader := row.get("loader"):
        if not settings.get("js_codegen") or row.get("npm", {}).get(pin["package"]) != expected:
            raise ValueError("The published script loader needs a trusted, version-matched package")
        out["replacement"] = loader
    if row.get("omitted"):
        out["omitted"] = row["omitted"]
    if row.get("python_only"):
        out["sourceFallbacks"] = [
            f"{name}=={row['dependencies'][name]}" for name in row["python_only"]
        ]
    if row.get("python"):
        out["python"] = row["python"]
        out["pyodide"] = row["pyodide"]
    return out


def status(first, followup, overrides):
    if first["stage"] == "pass":
        return "direct"
    if not followup or followup["stage"] != "pass":
        return "failed"
    if followup.get("replacement") or overrides.keys() & {"tool", "npm"}:
        return "engine"
    if "version" in overrides:
        return "version"
    if overrides == {"adapt": True}:
        return "adapted"
    if "example" in overrides:
        return "command"
    return "configured"


def historical():
    """Keep original prospective outcomes immutable, even after fixture corrections."""
    sources = [
        json.loads((HERE / filename).read_text(encoding="utf-8"))
        for filename in (
            "first-results.json",
            "audit-first.json",
            "unseen-first.json",
            "forward-first.json",
            "frontier-first.json",
            "outlook-first.json",
            "reserve-first.json",
        )
    ]
    if len({s["chromium"] for s in sources}) != 1:
        raise ValueError("Expected one browser for the archived examples")
    index = {}
    for row in [r for s in sources for r in s["runs"]]:
        key = (row["suite"], row["package"], row["version"], row["command"])
        if key in index:
            raise ValueError("Duplicate archived trial")
        index[key] = row["result"]
    return sources[0]["chromium"], index


def command_line(record):
    """A builder invocation using the named public samples in the current directory."""
    if record["status"] == "failed":
        return
    opts = {} if record["status"] == "direct" else record["settings"]
    version = opts.get("version", record["version"])
    command = ["py2page", "build"]
    package = record["package"]
    if "tool" in opts:
        command += ["--tool", opts["tool"]]
    elif record["suite"].startswith("npm"):
        command += ["--npm", opts.get("npm", f"{package}@{version}")]
    else:
        command += ["--package", f"{package}=={version}", "--fast-start"]
    command += ["-e", opts.get("example", record["command"])]
    for sample in sorted({path.split("/", 1)[0] for path in record["files"]}):
        command += ["-s", sample]
    if opts.get("stdin", record["stdin"]):
        if record["stdin"]:
            command += ["-s", "standard-input.txt"]
        command.append("--stdin")
    else:
        command.append("--no-stdin")
    if "stdout" in opts:
        command += ["--stdout", opts["stdout"]]
    for key, field in opts.get("fields", {}).items():
        if field != {"kind": "output"}:
            raise ValueError(f"Unsupported field override for {key}")
        command += [f"--output-arg={key}"]
    for dep in opts.get("dependencies", []):
        command += ["--with", dep]
    for key, value in opts.get("public_env", {}).items():
        command += ["--public-env", f"{key}={value}"]
    if "python" in opts:
        command += ["--python", opts["python"]]
    if "deps_as_of" in opts:
        command += ["--deps-as-of", opts["deps_as_of"]]
    for key in (
        "helpers",
        "task_only",
        "serial_threads",
        "serial_pool",
        "js_codegen",
        "merge_stderr",
        "notebook_kernel",
        "onnx_runtime",
        "adapt",
    ):
        if opts.get(key):
            command.append("--" + key.replace("_", "-"))
    result = record["first"] if record["status"] == "direct" else record["followup"]
    if opts.get("adapt"):
        command += ["--exit-code", str(result["rc"])]
    command += ["--timeout", str(COMMON["timeout"])]
    return shlex.join(command)


def collect(folder, *, automatic=False):
    tasks = []
    original_browser, archived = historical()
    browsers = set()
    packages = {}
    for suite in SUITES:
        rows, data = load_suite(suite)
        primary, retries, defaults = (load(*job) for job in jobs(suite, folder))
        extra = load(*automatic_job(suite, folder)) if automatic else {}
        for batch in (primary, retries, defaults, extra):
            browsers.update(r.get("browser") for r in batch.values())
        for pin in rows:
            name = pin["package"]
            case = data[name]
            first = evidence(primary[name], pin, case)
            record = dict(
                suite=suite, **pin, first=first, files=sorted(case.inputs), stdin=bool(case.stdin)
            )
            changes = {}
            if name in retries:
                retry = retries[name]
                changes = {k: v for k, v in retry["settings"].items() if k not in COMMON}
                followup = evidence(retry, pin, case, first=first)
                if followup.get("applied") != []:
                    record.update(settings=changes, followup=followup)
            family = "npm" if suite.startswith("npm") else "python"
            identity = (family, name.lower() if family == "npm" else canonicalize_name(name))
            if identity in packages:
                record["repeatOf"] = packages[identity]
            else:
                packages[identity] = suite
            if suite in ("cold", "npm_cold"):
                if changes:
                    raise ValueError("Independent cases cannot have manual follow-ups")
                record["independent"] = "repeatOf" not in record
            if automatic and first["stage"] != "pass":
                attempt = (
                    record["followup"]
                    if changes == {"adapt": True}
                    else evidence(extra[name], pin, case)
                )
                if attempt["stage"] == "pass":
                    changes = {"adapt": True}
                    record.update(settings=changes, followup=attempt)
                else:
                    record["automaticFailure"] = attempt
            if name in defaults:
                record["defaultStage"] = evidence(defaults[name], pin, case)["stage"]
            record["status"] = status(first, record.get("followup"), changes)
            if suite.removeprefix("npm_") in (
                "fresh",
                "audit",
                "unseen",
                "forward",
                "frontier",
                "outlook",
                "reserve",
            ):
                record["firstSeen"] = archived.pop((suite, name, pin["version"], pin["command"]))
            if build := command_line(record):
                record["build"] = build
                record["starterId"] = slug(record)
            tasks.append(record)
    if archived:
        raise ValueError("Archived trials no longer match the intended commands")
    if not all(browsers) or len(browsers) != 1:
        raise ValueError(f"Use one Chromium build for the entire run: {browsers}")
    return dict(
        schema=2,
        archivedBrowser=original_browser,
        version=version("py2page"),
        date=datetime.now(timezone.utc).date().isoformat(),
        chromium=browsers.pop(),
        offline=True,
        protocol="file:",
        automatic=automatic,
        settings=COMMON,
        counts=dict(Counter(r["status"] for r in tasks)),
        distinctPackages=len(packages),
        defaults=dict(
            tested=sum("defaultStage" in r for r in tasks),
            passed=sum(r.get("defaultStage") == "pass" for r in tasks),
        ),
        tasks=tasks,
    )


def export(report, output, html, examples=None):
    output.parent.mkdir(exist_ok=True, parents=True)
    raw = json.dumps(report, ensure_ascii=False, separators=(",", ":"))
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
    kits = starters(report, examples) if examples or html else {}
    if html:
        html.parent.mkdir(exist_ok=True, parents=True)
        template = (HERE / "report.tpl").read_text(encoding="utf8")
        page = template.replace("__STARTERS__", json.dumps(kits, separators=(",", ":")))
        html.write_text(page.replace("__REPORT__", raw.replace("<", "\\u003c")), encoding="utf8")
    print(report["chromium"], len(report["tasks"]), report["counts"], report["defaults"])
    for suite in SUITES:
        items = [r for r in report["tasks"] if r["suite"] == suite]
        print(
            suite,
            dict(Counter(r["status"] for r in items)),
            "defaults",
            sum(r.get("defaultStage") == "pass" for r in items),
            sum("defaultStage" in r for r in items),
        )


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path, help="Folder for private JSONL evidence")
    cli.add_argument("--run", action="store_true", help="Run the full matrix before exporting")
    cli.add_argument(
        "--resume", action="store_true", help="Skip completed entries from the same revision"
    )
    cli.add_argument("--automatic", action="store_true", help="Also try --adapt on all failures")
    cli.add_argument("--output", type=Path)
    cli.add_argument("--html", type=Path)
    cli.add_argument(
        "--examples", type=Path, help="Also write a ZIP of all working starter projects"
    )
    args = cli.parse_args()
    if args.run:
        exercise(args.folder, args.resume, automatic=args.automatic)
    export(
        collect(args.folder, automatic=args.automatic),
        args.output or args.folder / "summary.json",
        args.html,
        args.examples,
    )


if __name__ == "__main__":
    main()
