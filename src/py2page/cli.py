"""Command-line interface. Configuration paths are relative to the TOML file."""

import argparse
import configparser
import json
import sys
import tarfile
import tempfile
import tomllib
import webbrowser
import zipfile
from importlib.metadata import version
from importlib.resources import files
from pathlib import Path

from . import BRAND, STAMP
from .build import prepare, render


def output_options(cmd):
    cmd.add_argument("-o", "--output", type=Path, help="Output .html path (default NAME.html)")
    cmd.add_argument(
        "--open", action="store_true", dest="launch", help="Open the local file in your browser"
    )


def parser():
    cli = argparse.ArgumentParser(
        prog=BRAND,
        description="Turn a Python command into one offline HTML file.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            f"Try it\n  {BRAND} demo --open\n\nYour script\n  {BRAND} build script.py --open\n"
            f"\nA published command\n  {BRAND} build --package xlsx2csv"
        ),
    )
    cli.add_argument("--version", action="version", version=f"{BRAND} {version('py2page')}")
    commands = cli.add_subparsers(required=True, dest="command")
    demo = commands.add_parser("demo", help="Build the included color palette app")
    demo.add_argument("--json", action="store_true", help="Print the app schema")
    output_options(demo)
    for key, description in [
        ("build", "Write a standalone HTML app"),
        ("check", "Inspect the app and resolve dependencies without executing it"),
    ]:
        sub = commands.add_parser(key, help=description)
        sub.add_argument("script", type=Path, nargs="?", help="Python source file")
        sub.add_argument("-c", "--config", type=Path, help="App configuration in TOML")
        sub.add_argument("--package", help="PyPI requirement, e.g. pysubs2==1.9.1")
        sub.add_argument("-e", "--example", help="One example including the command name")
        sub.add_argument(
            "-s", "--sample", action="append", type=Path, help="Embed this public sample"
        )
        sub.add_argument(
            "--include", action="append", type=Path, help="Also bundle a sibling .py module"
        )
        sub.add_argument(
            "--with", dest="dependencies", action="append", help="Additional PyPI requirement"
        )
        sub.add_argument(
            "--stdin", action="store_true", default=None, help="Show a standard input editor"
        )
        sub.add_argument("--stdout", help="Filename for downloaded console output")
        sub.add_argument("--title")
        sub.add_argument("--description")
        sub.add_argument("--action", help="Run button label")
        sub.add_argument("--language", choices=["en", "zh"])
        sub.add_argument("--timeout", type=int, help="Execution limit in seconds (default 60)")
        sub.add_argument(
            "--json", action="store_true", help="Print the app schema, excluding file contents"
        )
        if key == "build":
            output_options(sub)
    return cli


def settings(args):
    cfg = {}
    config = files("py2page.examples") / "palette.toml" if args.command == "demo" else args.config
    if config:
        cfg = tomllib.loads(config.read_text("utf8"))
        root = config.resolve().parent

        def local(name):
            path = root / name
            if not path.resolve().is_relative_to(root):
                raise ValueError("Configuration file paths must stay inside the config directory")
            return path

        if cfg.get("script"):
            cfg["script"] = local(cfg["script"])
        for k in ("sample", "include", "dependencies"):
            if k in cfg and isinstance(cfg[k], str):
                cfg[k] = [cfg[k]]
            if k != "dependencies" and k in cfg:
                cfg[k] = [local(f) for f in cfg[k]]
    for k, v in vars(args).items():
        if v is not None and k not in ("command", "config", "output", "json", "launch"):
            cfg[k] = v
    return cfg


def launch(path):
    """Opening a file is optional. Headless sessions can still use the output."""
    try:
        return webbrowser.open(path.resolve().as_uri())
    except (OSError, webbrowser.Error):
        return False


def main(argv=None):
    cli = parser()
    argv = sys.argv[1:] if argv is None else argv
    if not argv:
        cli.print_help()
        return 0
    args = cli.parse_args(argv)
    try:
        cfg = settings(args)
        if not (cfg.get("script") or cfg.get("package")):
            raise ValueError(
                f"Provide a .py file or --package NAME. Try '{BRAND} demo --open' first."
            )
        if cfg.get("script") and not cfg["script"].is_file():
            raise ValueError(f"Cannot find {cfg['script']}. Check the path or try '{BRAND} demo'.")
        if not args.json and sys.stderr.isatty():
            print(
                "Preparing Python and dependencies… The first build needs internet access.",
                file=sys.stderr,
            )
        result = prepare(cfg)
        spec = result[0]
        if args.command != "check":
            out = args.output or Path(spec["name"] + ".html")
            if out.suffix.lower() != ".html" or out.is_symlink():
                raise ValueError("Choose a regular .html output path")
            if out.resolve() in {f.resolve() for f in cfg.get("sample", [])}:
                raise ValueError("The output path would overwrite the sample")
            if out.exists():
                with out.open("rb") as existing:
                    if STAMP.encode("ascii") not in existing.read(256):
                        raise ValueError(
                            f"Refusing to overwrite {out}. Use -o to choose another path."
                        )
            if not args.json and sys.stderr.isatty():
                print(f"Bundling {out}…", file=sys.stderr)
            page = render(*result)
            out.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(
                "w", dir=out.parent, encoding="utf8", delete=False
            ) as tmp:
                tmp.write(page)
            Path(tmp.name).replace(out)
            spec["output"] = str(out)
            spec["bytes"] = out.stat().st_size
            if args.launch:
                spec["opened"] = launch(out)
        if args.json:
            print(json.dumps(spec, indent=2, ensure_ascii=False))
        else:
            if args.command != "check":
                print(f"Built {out} ({spec['bytes'] / 1048576:.2f} MiB)")
                if not spec.get("opened"):
                    if args.launch:
                        print("Could not start a browser here.", file=sys.stderr)
                    print(f"Open {out.resolve()} in Chrome or Edge.")
                if args.command == "demo":
                    print("Pick a color, click Create palette, then download the SVG.")
                    print("Share just the HTML file. It runs offline.")
            else:
                print(
                    f"{spec['entry']['command']} · Python {spec['python']} · Pyodide {spec['pyodide']}"
                )
                for f in spec["fields"]:
                    print(f"  {f['key']}  {f['kind']}")
                for w in spec["packages"]:
                    print(f"  {w['name']}=={w['version']}")
                print("Static inspection only. Run the HTML to verify the result.")
            if spec["samples"]:
                print("Embedded samples: " + ", ".join(spec["samples"]))
            for warning in spec["warnings"]:
                print("Note: " + warning, file=sys.stderr)
        return 0
    except (
        ValueError,
        OSError,
        configparser.Error,
        zipfile.BadZipFile,
        tarfile.TarError,
        TypeError,
    ) as exc:
        if args.json:
            print(json.dumps({"error": str(exc)}))
        else:
            print(f"{BRAND}: {exc}", file=sys.stderr)
        return 2
