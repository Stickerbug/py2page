"""Explanatory reruns only. Never imported by the compatibility score or the builder."""

import argparse
import json
import os
import re
from dataclasses import replace
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

from challenge import archive
from outlook import AVA
from playwright.sync_api import sync_playwright
from run import load_suite, trial


def versioned_wheel(inputs):
    name, data = next(iter(inputs.items()))
    with ZipFile(BytesIO(data)) as z:
        parts = {p: z.read(p) for p in z.namelist()}
    key = "flower-1.2.dist-info/WHEEL"
    parts[key] = parts[key].replace(b"Root-Is-", b"Generator: sample (1.0)\nRoot-Is-")
    return {name: archive(parts)}


def dependency_tree(s, *_):
    package = next(r for r in json.loads(s) if r["package"]["key"] == "pipdeptree")
    return package["package"]["installed_version"] == "3.1.1" and any(
        d["key"] == "packaging" for d in package["dependencies"]
    )


def variants():
    yield (
        "npm",
        "typescript",
        "Compare all bytes with tsc 7.1.2 for Linux x64, including the strict directive.",
        {"adapt": True},
        {"expect": lambda s, data, logs: data == b'"use strict";\nconst answer = 42;\n'},
    )
    yield (
        "audit",
        "hatchling",
        "Use the wheel tag produced for this project's Python range.",
        {},
        {
            "output": "dist/orchard-1.4.2-py2.py3-none-any.whl",
        },
    )
    yield (
        "forward",
        "wheel-inspect",
        "Include the missing Generator field in WHEEL.",
        {},
        {
            "inputs": versioned_wheel(load_suite("forward")[1]["wheel-inspect"].inputs),
        },
    )
    yield (
        "challenge",
        "html5print",
        "Check the indented text node on its own line.",
        {},
        {
            "expect": lambda s, *_: bool(
                re.search(r"<body>\n {8}<p>\n {12}Harbor\n {8}</p>\n {4}</body>", s)
            ),
        },
    )
    yield (
        "outlook",
        "deadcode",
        "Check DC02, the function name, and the diagnostic wording emitted by this version.",
        {},
        {"expect": ("basket.py:1:0", "DC02", "never_harvest", "is never used")},
    )
    yield (
        "npm_outlook",
        "depcheck",
        "Require the unused dependency report and the CLI's original negative exit status.",
        {},
        {"codes": (-1,)},
    )
    yield (
        "npm_outlook",
        "minify",
        "Accept either order for independent CSS declarations with exact lengths.",
        {"adapt": True},
        {
            "expect": lambda s, *_: bool(
                re.fullmatch(
                    r"\.grove\{(?:padding:13px;margin:21px|margin:21px;padding:13px);?\}",
                    s.strip(),
                )
            ),
        },
    )
    yield (
        "npm_outlook",
        "ava",
        "Use the ESM default export from CommonJS with the pinned AVA version.",
        {"js_codegen": True},
        {"inputs": {"fruit.test.cjs": AVA.replace("require('ava')", "require('ava').default")}},
    )
    compiler = {"dependencies": ["typescript@5.9.3", "svelte@5.45.0"]}
    yield (
        "npm_frontier",
        "svelte-check",
        "Supply peers and check the actual diagnostic and location.",
        compiler,
        {
            "expect": ('ERROR "Grove.svelte" 2:1 "Block was left open', "block_unclosed"),
        },
    )
    yield (
        "npm_frontier",
        "svelte-check",
        "Close the same block and require a clean check.",
        compiler,
        {
            "inputs": {"Grove.svelte": "<h2>Oranges</h2>\n{#if true}<p>closed</p>{/if}\n"},
            "expect": lambda s, *_: "COMPLETED" in s and not re.search(r"\b(?:WARNING|ERROR)\b", s),
            "codes": (0,),
        },
    )
    yield (
        "frontier",
        "pipdeptree",
        "Use the earlier Python CLI and its JSON spelling.",
        {"version": "3.1.1", "example": "pipdeptree --packages pipdeptree --json"},
        {"expect": dependency_tree},
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("packages", nargs="*")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    results = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.environ.get("CHROMIUM"))
        for suite, name, note, settings, changes in variants():
            if args.packages and name not in args.packages:
                continue
            pins, cases = load_suite(suite)
            row = next(pin for pin in pins if pin["package"] == name)
            case = replace(cases[name], **changes)
            result = trial(
                row,
                case,
                browser,
                settings=dict(settings, fast_start=True, timeout=180),
                npm=suite.startswith("npm"),
            )
            print(name, result["stage"], result.get("error", "")[:450], flush=True)
            results.append(
                dict(
                    suite=suite,
                    package=name,
                    change=note,
                    command=settings.get("example", row["command"]),
                    version=result["version"],
                    settings=settings,
                    chromium=browser.version,
                    **{
                        k: result[k]
                        for k in ("stage", "rc", "argv", "requests", "digest", "bytes")
                        if k in result
                    },
                )
            )
        browser.close()
    if not results or any(item["stage"] != "pass" for item in results):
        raise SystemExit(1)
    if args.output:
        args.output.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
