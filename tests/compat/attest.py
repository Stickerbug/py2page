"""Summarize successful independent project rebuilds. Never export runtime logs."""

import argparse
import hashlib
import json
import shlex
from collections import Counter
from pathlib import Path
from zipfile import ZipFile

from starters import index, slug


def summarize(archive, data, logs):
    report = json.loads(data.read_text(encoding="utf8"))
    with ZipFile(archive) as z:
        if z.testzip() or json.loads(z.read("index.json")) != index(report):
            raise ValueError("Mismatched starter library")
    pending = {
        (r["suite"], r["package"]): r for r in report["tasks"] if r["status"] != "failed"
    }
    tasks = {}
    for log in logs:
        for line in log.read_text(encoding="utf8").splitlines():
            r = json.loads(line)
            name = r["name"]
            case = pending.pop((r["suite"], name), None)
            if not case:
                raise ValueError(f"Duplicate or unknown result for {name}")
            expected = case["first"] if case["status"] == "direct" else case["followup"]
            command = case.get("settings", {}).get("example", case["command"])
            if (
                r["stage"] != "pass"
                or r.get("error")
                or r["requests"]
                or r["browser"] != report["chromium"]
                or r["rc"] != expected["rc"]
                or r["argv"] != shlex.split(command)
                or expected["output"] not in r["outputs"]
                or r["bytes"] <= 0
                or len(bytes.fromhex(r["digest"])) != 32
            ):
                raise ValueError(f"Incomplete replay for {name}")
            tasks[slug(case)] = {
                "bytes": r["bytes"],
                "sha256": r["digest"],
                "sameBytes": r["digest"] == expected["sha256"],
                "html": r["html"],
            }
    if pending:
        raise ValueError(f"{len(pending)} untested starter projects")
    return dict(
        version=report["version"],
        chromium=report["chromium"],
        requests=0,
        archiveSha256=hashlib.sha256(archive.read_bytes()).hexdigest(),
        passed=len(tasks),
        counts=dict(Counter(n.split("-", 1)[0] for n in tasks)),
        byteMatches=sum(t["sameBytes"] for t in tasks.values()),
        downloads=dict(sorted(tasks.items())),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("logs", type=Path, nargs="+")
    parser.add_argument("--data", type=Path, default=Path("docs/cli/compatibility.json"))
    parser.add_argument("-o", "--output", required=True, type=Path)
    args = parser.parse_args()
    result = summarize(args.archive, args.data, args.logs)
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf8")
    print(f"Checked {result['passed']} starter projects, {result['byteMatches']} byte matches")
