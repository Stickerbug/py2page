"""Optional native references for the reserve tasks. Run only in a trusted test environment."""

import argparse
import hashlib
import json
import os
import shlex
import shutil
import subprocess
import tempfile
from pathlib import Path

from run import load_suite, samples


def reference(suite, row, case, bins):
    name = row["package"]
    words = shlex.split(row["command"])
    program = shutil.which(words[0], path=os.pathsep.join(map(str, bins)))
    if not program:
        raise ValueError(f"Install {name} {row['version']} in a directory passed with --bin")
    with tempfile.TemporaryDirectory() as td:
        root = Path(td) / "app"
        root.mkdir()
        home = Path(td) / "home"
        home.mkdir()
        samples(root, case)
        if name == "c8":
            # Coverage was captured inside /work. Use the equivalent absolute path on the host.
            profile = next((root / "coverage").glob("*.json"))
            text = profile.read_text(encoding="utf8").replace("file:///work", root.as_uri())
            profile.write_text(text, encoding="utf8")
        env = dict(
            PATH=os.pathsep.join([*map(str, bins), os.environ["PATH"]]),
            HOME=str(home),
            LC_ALL="C.UTF-8",
            CI="1",
            NO_COLOR="1",
            npm_config_offline="true",
            npm_config_update_notifier="false",
            npm_config_audit="false",
            UV_OFFLINE="1",
            PIP_NO_INDEX="1",
            PIP_DISABLE_PIP_VERSION_CHECK="1",
        )
        result = subprocess.run(
            [program, *words[1:]],
            cwd=root,
            env=env,
            capture_output=True,
            input=case.stdin.encode(),
            timeout=60,
            check=False,
        )
        data = (root / case.output).read_bytes() if case.output else result.stdout or result.stderr
        if (
            result.returncode not in case.codes
            or not data
            or not case.check(data, result.stderr.decode(errors="replace"))
        ):
            raise ValueError(
                f"Native content or exit mismatch for {name} (exit {result.returncode})"
            )
        return dict(
            suite=suite,
            package=name,
            version=row["version"],
            command=row["command"],
            rc=result.returncode,
            stage="pass",
            bytes=len(data),
            sha256=hashlib.sha256(data).hexdigest(),
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--bin",
        type=Path,
        required=True,
        action="append",
        help="Trusted CLI directory, in lookup order",
    )
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    records = []
    for group in ("reserve", "npm_reserve"):
        pins, cases = load_suite(group)
        for pin in pins:
            records.append(
                reference(group, pin, cases[pin["package"]], [p.resolve() for p in args.bin])
            )
            print("PASS", pin["package"], flush=True)
    args.output.write_text(json.dumps(records, indent=2) + "\n", encoding="utf8")
