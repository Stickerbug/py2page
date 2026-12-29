"""Browse or export packaged example projects. The actual builder never consults this catalog."""

import json
import re
import tempfile
from importlib.resources import files
from pathlib import Path
from zipfile import ZipFile

from . import BRAND
from .analyze import safe_path
from .collection import read_config


def register(command, choice):
    choice.add_argument(
        "recipe", nargs="?", metavar="NAME", help="Build a bundled example by package name"
    )
    choice.add_argument(
        "--list",
        nargs="?",
        const="",
        metavar="QUERY",
        dest="search",
        help="Find examples by package or command. Listing works offline.",
    )
    command.add_argument(
        "--export",
        type=Path,
        metavar="NEW_DIR",
        help="Write a named example's editable project into a new folder without building",
    )
    command.add_argument(
        "--js-codegen",
        action="store_true",
        default=None,
        help="Allow dynamic JavaScript in an example that requires it. Trusted inputs only.",
    )


def find(rows, query):
    exact = [r for r in rows if query.casefold() == r["id"].casefold()]
    matches = exact or [r for r in rows if query.casefold() == r["package"].casefold()]
    if not matches:
        raise ValueError(f"No example named {query!r}. Try {BRAND} demo --list")
    if len(matches) > 1:
        raise ValueError("Choose an example ID: " + ", ".join(r["id"] for r in matches))
    return matches[0]


def show(rows, query, as_json):
    query = query.casefold().strip()
    results = [
        r for r in rows if any(query in r[key].casefold() for key in ("package", "id", "command"))
    ]
    if as_json:
        print(json.dumps(results, indent=2, ensure_ascii=False))
        return
    if not results:
        print(f"No matching examples. Try {BRAND} demo --list")
        return
    width = max(len(row["id"]) for row in results)
    print(f"{len(results)} examples · {BRAND} demo NAME · {BRAND} demo NAME --export NEW_DIR\n")
    for row in results:
        note = "  [requires --js-codegen]" if row.get("jsCodegen") else ""
        print(f"{row['id']:<{width}}  {row['command']}{note}")


def prepare(archive, row):
    """Read just one bounded project, ignoring unrelated entries in the packaged archive."""
    name = row["id"]
    if not re.fullmatch(r"(?:python|npm)-[\w.-]+", name):
        raise ValueError("Invalid example ID")
    project = {}
    total = 0
    for info in archive.infolist():
        if not info.filename.startswith(name + "/"):
            continue
        path = safe_path(info.filename[len(name) + 1 :])
        total += info.file_size
        if (
            path in project
            or total > 8 << 20
            or len(project) >= 512
            or not (path in {"page.toml", "README.txt"} or path.startswith("samples/"))
        ):
            raise ValueError("Invalid example archive")
        project[path] = archive.read(info)
    if "page.toml" not in project:
        raise ValueError("Missing example configuration")
    return project


def write(project, folder):
    if folder.exists() or folder.is_symlink():
        raise ValueError(f"Choose a new folder for the example. Already exists: {folder}")
    folder.mkdir(mode=0o700, parents=True)
    for name, content in project.items():
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as stream:
            stream.write(content)


def projects(names):
    """Yield ordinary demo configurations while their temporary sample paths are valid."""
    if not names:
        return
    with (
        files("py2page.examples").joinpath("starters.zip").open("rb") as raw,
        ZipFile(raw) as archive,
        tempfile.TemporaryDirectory() as tmp,
    ):
        rows = json.loads(archive.read("index.json"))
        seen = set()
        for name in names:
            row = find(rows, name)
            if row["id"] in seen:
                continue
            seen.add(row["id"])
            folder = Path(tmp) / row["id"]
            write(prepare(archive, row), folder)
            yield row["id"], read_config(folder / "page.toml"), row


def select(args, cli, stack):
    """Return ordinary build arguments, or print a listing/export and return None."""
    if not args.recipe and args.search is None:
        if args.export or args.js_codegen:
            raise ValueError("Use a named demo with --export or --js-codegen")
        args.exit_code = args.exit_code or 0
        return args
    if args.search is not None or args.export:
        if args.search is not None and args.export:
            raise ValueError("Choose --list or NAME --export")
        if (
            any(
                getattr(args, k) is not None and getattr(args, k) != []
                for k in (
                    "expect",
                    "expect_file",
                    "expect_sha256",
                    "task",
                    "input",
                    "stdin_file",
                    "exit_code",
                    "fast_start",
                    "mode",
                    "language",
                    "output",
                )
            )
            or args.zip
            or args.launch
            or args.js_codegen
            or args.verify
        ):
            raise ValueError("Build options cannot be used with --list or --export")
    with (
        files("py2page.examples").joinpath("starters.zip").open("rb") as raw,
        ZipFile(raw) as archive,
    ):
        rows = json.loads(archive.read("index.json"))
        if args.search is not None:
            show(rows, args.search, args.json)
            return
        row = find(rows, args.recipe)
        project = prepare(archive, row)
    if args.export:
        write(project, args.export)
        if args.json:
            print(json.dumps({**row, "folder": str(args.export)}))
        else:
            print(f"Exported {row['id']} to {args.export}")
            print(f"Review page.toml, then run {BRAND} build -c page.toml inside that folder.")
        return
    folder = Path(stack.enter_context(tempfile.TemporaryDirectory())) / row["id"]
    write(project, folder)
    config = folder / "page.toml"
    cfg = read_config(config)
    if cfg.get("js_codegen") and not args.js_codegen:
        raise ValueError(
            "This example needs --js-codegen. Only enable it for trusted code and inputs. "
            "Use --export NEW_DIR to inspect the example first."
        )
    if args.js_codegen and not cfg.get("js_codegen"):
        raise ValueError("This example does not need --js-codegen")
    output = cli.parse_args(["build", "-c", str(config)])
    for option in (
        "mode",
        "fast_start",
        "output",
        "launch",
        "zip",
        "json",
        "verify",
        "task",
        "language",
        "input",
        "stdin_file",
        "expect",
        "expect_sha256",
        "expect_file",
        "exit_code",
    ):
        if getattr(args, option) is not None:
            setattr(output, option, getattr(args, option))
    if output.verify and not (output.input or output.stdin_file):
        if args.exit_code is None:
            output.exit_code = row["exitCode"]
        if args.expect_file is None:
            output.expect_file = row["output"]
    return output
