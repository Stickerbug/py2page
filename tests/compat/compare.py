"""Compare identical commands in two public reports. Exit nonzero on coverage loss."""

import argparse
import hashlib
import json
from pathlib import Path


def cohort(path):
    raw = path.read_bytes()
    data = json.loads(raw)
    if not data.get("automatic") or not data["offline"] or data["protocol"] != "file:":
        raise ValueError("Use offline reports covering all automatic trials")
    records = {(row["suite"], row["package"]): row for row in data["tasks"]}
    if len(records) != len(data["tasks"]):
        raise ValueError("Duplicate task")
    return dict(
        version=data["version"], chromium=data["chromium"], sha256=hashlib.sha256(raw).hexdigest()
    ), records


def outcomes(row):
    passed = row["status"] != "failed"
    direct = row["first"]["stage"] == "pass"
    automatic = direct or (passed and row.get("settings") == {"adapt": True})
    return {"direct": direct, "withAutomatic": automatic, "withManual": passed}


def compare(previous, current):
    """Never improve the denominator by counting removals or changed examples."""
    before, old = cohort(previous)
    after, new = cohort(current)
    for key, row in old.items():
        if key not in new or any(
            new[key][k] != row[k] for k in ("version", "command", "files", "stdin")
        ):
            raise ValueError(f"Missing or changed example {key}")
    summary = dict(previous=before, current=after, common=len(old), additional=len(new) - len(old))
    for metric in ("direct", "withAutomatic", "withManual", "withoutExample"):

        def passed(tasks):
            if metric == "withoutExample":
                return {k for k in old if tasks[k].get("defaultStage") == "pass"}
            return {k for k in old if outcomes(tasks[k])[metric]}

        total = len(old)
        if metric == "withoutExample":
            if any(("defaultStage" in old[k]) != ("defaultStage" in new[k]) for k in old):
                raise ValueError("Different eligibility for trials without an example")
            total = sum("defaultStage" in row for row in old.values())
        first, second = passed(old), passed(new)
        summary[metric] = dict(
            tested=total,
            previous=len(first),
            current=len(second),
            gained=sorted("/".join(k) for k in second - first),
            lost=sorted("/".join(k) for k in first - second),
        )
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("previous", type=Path)
    parser.add_argument("current", type=Path)
    parser.add_argument("-o", "--output", type=Path)
    args = parser.parse_args()
    report = compare(args.previous, args.current)
    formatted = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.write_text(formatted, encoding="utf8")
    else:
        print(formatted, end="")
    raise SystemExit(int(any(v.get("lost") for v in report.values() if isinstance(v, dict))))
