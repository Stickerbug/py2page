"""Command-line interface. Configuration paths are relative to the TOML file."""

import argparse
import configparser
import json
import shlex
import sys
import tarfile
import webbrowser
import zipfile
from contextlib import ExitStack
from importlib.metadata import version
from importlib.resources import files
from pathlib import Path

from . import BRAND, recipes
from .assets import MODES
from .build import prepare, render_apps
from .collection import collect, read_config
from .diagnostics import classify
from .output import write_page
from .runtimes import RUNTIMES
from .verify import CHECK_KEYS, CommandError, add_checks, check_candidate, print_result, register
from .wasi_ports import WASI_PORTS

OFFLINE_TOOLS = (
    "jq",
    "esbuild",
    "ruff",
    "biome",
    "tailwindcss",
    "mmdc",
    "rg",
    "magick",
    "tesseract",
    "ffmpeg",
    "pandoc",
    "sqlite3",
    "sqlite",
    "git",
    *WASI_PORTS,
)
TOOLS = (
    *OFFLINE_TOOLS,
    "git-repo",
    "github",
    "gh",
    "api",
)


def output_options(cmd, *, delivery=True):
    group = cmd.add_mutually_exclusive_group()
    group.add_argument(
        "--mode", choices=MODES, help="Runtime delivery (default offline, compact for bundles)"
    )
    group.add_argument(
        "--offline",
        action="store_const",
        const="offline",
        dest="mode",
        help="Use the standard offline runtime",
    )
    group.add_argument(
        "--compact",
        action="store_const",
        const="compact",
        dest="mode",
        help="Compress the full offline runtime",
    )
    group.add_argument(
        "--lite",
        action="store_const",
        const="lite",
        dest="mode",
        help="Fetch verified Python files from jsDelivr in the browser",
    )
    cmd.add_argument(
        "--fast-start",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Include precompiled Python startup modules in offline pages (larger file)",
    )
    if not delivery:
        return
    cmd.add_argument("--zip", action="store_true", help="Also write a ZIP containing the HTML")
    cmd.add_argument("-o", "--output", type=Path, help="Output .html path (default NAME.html)")
    cmd.add_argument(
        "--open", action="store_true", dest="launch", help="Open the local file in your browser"
    )


def parser():
    cli = argparse.ArgumentParser(
        prog=BRAND,
        description="Turn Python, JavaScript, TypeScript, C, C++, Go, Rust and WASI commands into offline HTML.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            f"Try it\n  {BRAND} demo --open\n  {BRAND} demo --list csv\n  {BRAND} demo pysubs2\n\nYour script\n  {BRAND} build script.py --open\n"
            f"\nC, C++, Go or Rust source\n  {BRAND} build filter.c --compact\n  {BRAND} build filter.go --compact\n  {BRAND} check ./project --json\n"
            f'\nPublished commands\n  {BRAND} build --package xlsx2csv\n  {BRAND} build --npm marked -e "marked notes.md"'
            f"\n\nVerify a download\n  {BRAND} verify app.html --expect TEXT"
            f"\n\nSeveral tools in one file\n  {BRAND} bundle examples -o tools.html"
        ),
    )
    cli.add_argument("--version", action="version", version=f"{BRAND} {version('py2page')}")
    commands = cli.add_subparsers(required=True, dest="command")
    register(commands)
    studio = commands.add_parser(
        "commands", help="Build an offline command editor with a searchable option catalog"
    )
    studio.add_argument("script", nargs="?", type=Path)
    studio.add_argument(
        "--help-file",
        type=Path,
        action="append",
        help="Saved help text. Repeat for related options, first declaration wins",
    )
    studio.add_argument("--notice", type=Path, help="Embed the license for saved help text")
    studio.add_argument("--program", help="Exact program and subcommand, e.g. 'git diff'")
    studio.add_argument(
        "--package", help="Inspect declarations in a pure wheel without installing it"
    )
    studio.add_argument(
        "-e",
        "--example",
        action="append",
        default=[],
        help="Example command. Repeat for multiple tasks",
    )
    studio.add_argument("--language", choices=["en", "zh"], default="en")
    studio.add_argument("--json", action="store_true", help="Print the public option catalog")
    studio.add_argument("-o", "--output", type=Path)
    studio.add_argument("--zip", action="store_true")
    studio.add_argument("--open", dest="launch", action="store_true")
    native = commands.add_parser(
        "native", help="Run reviewed tasks through a local yt-dlp installation"
    )
    native.add_argument("tool", choices=["yt-dlp"])
    native.add_argument("--language", choices=["en", "zh"], default="en")
    native.add_argument(
        "--output-dir", type=Path, help="Folder for completed jobs (default ~/Downloads/py2page)"
    )
    native.add_argument(
        "--no-open",
        action="store_true",
        help="Print a private local link without opening a browser",
    )
    demo = commands.add_parser("demo", help="Build a sample app in the current directory")
    choice = demo.add_mutually_exclusive_group()
    choice.add_argument(
        "--tasks", action="store_true", help="Try sorting, filtering and summarizing CSV in one app"
    )
    choice.add_argument(
        "--convert",
        action="store_true",
        help="Try two-way YAML and JSON conversion (requires the js extra and Node 20+)",
    )
    recipes.register(demo, choice)
    demo.add_argument("--language", choices=["en", "zh"], help="Language of the demo page")
    demo.add_argument("--verify", action="store_true", help="Check the demo in offline Chromium")
    add_checks(demo.add_argument_group("Check the downloaded result"))
    demo.set_defaults(exit_code=None)
    demo.add_argument("--json", action="store_true", help="Print the app schema")
    output_options(demo)
    bundle = commands.add_parser("bundle", help="Combine several tools in one HTML file")
    bundle.add_argument(
        "inputs",
        type=Path,
        nargs="*",
        help="Scripts, WASI files, app TOMLs, [tools.NAME] manifests or folders of app configs",
    )
    bundle.add_argument(
        "--demo",
        action="append",
        metavar="NAME",
        help="Add a packaged example. Repeat for several commands. See demo --list.",
    )
    bundle.add_argument(
        "--tool",
        action="append",
        choices=OFFLINE_TOOLS,
        help="Add a built-in offline tool. Repeat for several tools.",
    )
    bundle.add_argument("--language", choices=["en", "zh"], help="Override the tool interfaces")
    bundle.add_argument(
        "--verify",
        action="store_true",
        help="Run each tool offline before writing. Use --task all to check every task.",
    )
    add_checks(bundle.add_argument_group("Check downloads from every tool"))
    bundle.set_defaults(all_tools=True, exit_code=None)
    bundle.add_argument("--json", action="store_true", help="Print tool schemas and output sizes")
    output_options(bundle)
    for key, description in [
        ("build", "Write a standalone HTML app"),
        ("check", "Inspect a command. Use --verify to test the result in offline Chromium"),
    ]:
        sub = commands.add_parser(key, help=description)
        sub.add_argument(
            "script",
            type=Path,
            nargs="?",
            help="Script, JS or TS command, .whl, .wasm, native source file, project directory or package manifest",
        )
        verification = sub.add_argument_group("Test a trusted app in an offline browser")
        verification.add_argument(
            "--verify",
            action="store_true",
            help="Run in offline Chromium and check downloads before delivering the page",
        )
        verification.add_argument(
            "--adapt",
            action="store_true",
            help="Verify a Python, JavaScript or WASI example and retry with compatible settings when indicated",
        )
        add_checks(verification)
        source = sub.add_argument_group("Project and source builds")
        source.add_argument(
            "--define",
            action="append",
            metavar="NAME[=VALUE]",
            help="C/C++ preprocessor definition (repeatable)",
        )
        source.add_argument(
            "--bin", metavar="NAME", help="Choose a Python or npm command or native binary"
        )
        source.add_argument(
            "--trust-build",
            action="store_true",
            help="Allow Cargo to run build scripts and macros for a reviewed project",
        )
        source.add_argument(
            "--offline-build",
            default=None,
            action="store_true",
            help="Use cached Go/Cargo dependencies only",
        )
        if key == "check":
            source.add_argument(
                "--compile",
                action="store_true",
                help="Compile the native or JavaScript entry and inspect the bundle without emitting HTML",
            )
        sub.add_argument("-c", "--config", type=Path, help="App configuration in TOML")
        sub.add_argument(
            "--tool",
            choices=TOOLS,
            help="Built-in browser tool for text, files, repositories or APIs",
        )
        sub.add_argument("--git-origin", help="Enable Git smart HTTP for one HTTPS origin")
        sub.add_argument(
            "--git-extension",
            action="store_true",
            default=None,
            help="Also package a Chromium Git client with optional single-site permission",
        )
        sub.add_argument(
            "--api-base", help="HTTPS origin for GitHub, gh or a declarative API client"
        )
        sub.add_argument(
            "--more-options",
            default=None,
            action="store_true",
            help="Expose more Python parameters or documented JavaScript and WASI switches",
        )
        sub.add_argument("--wasm", type=Path, help="Local WASI Preview 1 command (.wasm)")
        sub.add_argument(
            "--directory",
            metavar="PATH",
            help="Virtual Python or WASI input folder (a label, never a host directory). Also inferred from '.' or 'src/' in examples.",
        )
        sub.add_argument("--program", help="WASI command name (defaults to the file stem)")
        sub.add_argument(
            "--help-file",
            type=Path,
            help="Read option declarations from saved help for Python, JavaScript or WASI",
        )
        sub.add_argument("--notice", type=Path, help="Embed license text for a local WASI command")
        sub.add_argument("--package", help="PyPI requirement, e.g. pysubs2==1.9.1")
        sub.add_argument(
            "--npm",
            metavar="NAME[@VERSION]",
            help="Bundle a public JavaScript CLI with the offline browser runtime",
        )
        sub.add_argument(
            "--public-env",
            action="append",
            metavar="NAME=VALUE",
            help="Embed one public Python or JavaScript setting literally. Never use secrets.",
        )
        sub.add_argument(
            "--js-codegen",
            action=argparse.BooleanOptionalAction,
            default=None,
            help="Allow dynamic JS evaluation for a trusted CLI and trusted inputs only (off by default)",
        )
        sub.add_argument(
            "--local-imports",
            action=argparse.BooleanOptionalAction,
            default=None,
            help="Follow local .py imports next to a Python script (default on)",
        )
        sub.add_argument(
            "--auto-deps",
            action=argparse.BooleanOptionalAction,
            default=None,
            help="Use declared Python import hints and known providers for automatic retries (default on)",
        )
        sub.add_argument(
            "--helpers",
            action=argparse.BooleanOptionalAction,
            default=None,
            help="Run packaged Python child commands in nested browser workers (auto on subprocess imports)",
        )
        sub.add_argument(
            "--helper-tool",
            dest="helper_tools",
            action="append",
            choices=["jq", "git", "ruff", "tesseract"],
            help="Embed jq, Tesseract, Ruff or read-only Git queries for Python subprocess calls",
        )
        sub.add_argument(
            "--ocr-language",
            dest="ocr_languages",
            action="append",
            metavar="CODE",
            help="Embed a Tesseract language model, e.g. eng or chi_sim (repeat for mixed text)",
        )
        sub.add_argument(
            "--helper-wasm",
            action="append",
            type=Path,
            metavar="FILE.wasm",
            help="Make a local WASI Preview 1 command available by file stem inside Python",
        )
        sub.add_argument(
            "--serial-pool",
            action="store_true",
            default=None,
            help="Run independent multiprocessing.Pool jobs in one Python interpreter. Requires an example.",
        )
        sub.add_argument(
            "--serial-threads",
            action="store_true",
            default=None,
            help="Run independent Python thread tasks one at a time. Requires an example.",
        )
        sub.add_argument(
            "--python",
            choices=RUNTIMES,
            help="Browser Python version. By default match the project's requirements and distribution ABI.",
        )
        sub.add_argument(
            "--installed",
            metavar="COMMAND",
            help="Use a pure Python console command installed in this environment",
        )
        sub.add_argument(
            "--deps-as-of",
            metavar="YYYY-MM-DD",
            help="Use indirect PyPI dependencies published by this UTC day. Keeps direct requirements and runtime pins.",
        )
        sub.add_argument(
            "--task-only",
            action="store_true",
            default=None,
            help="Defer unsupported POSIX APIs and allow missing indirect dependencies for one example. Verify before sharing.",
        )
        sub.add_argument(
            "-e",
            "--example",
            action="append",
            help="Full example command. Repeat for task tabs. Built-in tools can omit --tool",
        )
        sub.add_argument(
            "-s",
            "--sample",
            action="append",
            type=Path,
            help="Embed a public sample file or folder",
        )
        sub.add_argument(
            "--include",
            action="append",
            type=Path,
            help="Add a sibling Python or JS/TS file, project resource, C/C++ source pattern or header directory",
        )
        sub.add_argument(
            "--wheel",
            dest="wheels",
            action="append",
            type=Path,
            metavar="FILE.whl",
            help="Add a local pure Python or matching Pyodide dependency wheel. Repeat for more.",
        )
        sub.add_argument(
            "--with",
            dest="dependencies",
            action="append",
            help="Additional PyPI requirement or npm dependency (NAME@VERSION or NAME@npm:PACKAGE@VERSION)",
        )
        sub.add_argument(
            "--stdin",
            action=argparse.BooleanOptionalAction,
            default=None,
            help="Show a standard input editor or hide it for a WASI generator",
        )
        sub.add_argument("--stdout", help="Filename for downloaded console output")
        sub.add_argument(
            "--onnx-runtime",
            action=argparse.BooleanOptionalAction,
            help="Bundle ONNX Runtime Web for numeric CPU inference in Python. Enables --task-only.",
        )
        sub.add_argument(
            "--notebook-kernel",
            action="store_true",
            default=None,
            help="Execute trusted Python notebook cells using IPython in this worker. Enables --task-only.",
        )
        sub.add_argument(
            "--pdf-preview",
            action=argparse.BooleanOptionalAction,
            help="Bundle an offline PDF viewer (automatic for PDF inputs and outputs)",
        )
        sub.add_argument(
            "--cjk-font",
            action=argparse.BooleanOptionalAction,
            help="Include a Chinese/Japanese fallback font for PDF text (automatic for Chinese pages and samples)",
        )
        sub.add_argument(
            "--merge-stderr",
            action="store_true",
            default=None,
            help="Combine Python or JavaScript console messages in write order, like 2>&1. Use with text output only.",
        )
        sub.add_argument(
            "--output-arg",
            action="append",
            metavar="KEY",
            help="Treat a filename field as a destination, e.g. --output-arg arg2 or --output-arg=-F",
        )
        sub.add_argument("--title")
        sub.add_argument("--description")
        sub.add_argument("--action", help="Run button label")
        sub.add_argument("--language", choices=["en", "zh"])
        access = sub.add_mutually_exclusive_group()
        access.add_argument(
            "--media-links",
            action="store_true",
            default=None,
            help="Enable public HTTPS media links in the standalone yt-dlp profile",
        )
        access.add_argument(
            "--media-session",
            action="store_true",
            default=None,
            help="Use one HTTPS media site with optional browser sign-in per run",
        )
        access.add_argument(
            "--media-extension",
            metavar="HTTPS_ORIGIN",
            help="Also build a Chromium extension for public media at one optional HTTPS site.",
        )
        sub.add_argument(
            "--media-origin",
            help="With --media-session, use this HTTPS origin instead of the app's own. Requires CORS.",
        )
        sub.add_argument(
            "--download-url",
            help="Embed a public HTTPS download address in the media app. No credentials, query or fragment.",
        )
        sub.add_argument(
            "--sign-in-path",
            help="Website sign-in path, e.g. /login. Requires --download-url or --media-session.",
        )
        sub.add_argument(
            "--timeout",
            type=int,
            help="Execution limit in seconds (Python 60, FFmpeg/Pandoc 120, other WASM 30)",
        )
        sub.add_argument(
            "--json", action="store_true", help="Print the app schema, excluding file contents"
        )
        output_options(sub, delivery=key == "build")
    return cli


def settings(args):
    if args.command == "demo":
        root = files("py2page.examples")
        if args.convert:
            config = root / "javascript" / "convert" / "page.toml"
        else:
            suffix = ".zh.toml" if args.language == "zh" else ".toml"
            config = (
                root / "tasks" / ("table" + suffix) if args.tasks else root / ("palette" + suffix)
            )
    else:
        config = args.config
    cfg = read_config(config) if config else {}
    for k, v in vars(args).items():
        if (
            v is not None
            and k not in CHECK_KEYS
            and k
            not in (
                "command",
                "config",
                "output",
                "json",
                "launch",
                "zip",
                "tasks",
                "convert",
                "trust_build",
                "output_arg",
                "compile",
            )
        ):
            if k == "example":
                cfg.pop("examples", None)
            cfg[k] = v
    for key in getattr(args, "output_arg", None) or ():
        fields = cfg.setdefault("fields", {})
        if not isinstance(fields, dict) or not key:
            raise ValueError("Expected a field name for --output-arg")
        field = fields.setdefault(key, {})
        if not isinstance(field, dict) or field.get("kind", "output") != "output":
            raise ValueError(f"Conflicting field settings for {key}")
        field["kind"] = "output"
    if cfg.get("script") and cfg["script"].suffix == ".wasm" and not cfg["script"].is_dir():
        if "wasm" in cfg:
            raise ValueError("Supply one WASI command")
        cfg["wasm"] = cfg.pop("script")
    return cfg


def launch(path):
    """Opening a file is optional. Headless sessions can still use the output."""
    try:
        return webbrowser.open(path.resolve().as_uri())
    except (OSError, webbrowser.Error):
        return False


def require_verification(args):
    if not args.verify and (
        args.task is not None
        or args.input
        or args.stdin_file
        or args.exit_code
        or args.expect
        or args.expect_file
        or args.expect_sha256
    ):
        raise ValueError("Use --verify with browser test options")


def plan(args):
    if args.command == "bundle":
        require_verification(args)
        return collect(
            args.inputs,
            args.mode or "compact",
            fast_start=bool(args.fast_start),
            demos=args.demo or (),
            tools=args.tool or (),
            language=args.language,
        )
    from .pdf_preview import configure

    cfg = settings(args)
    preview = cfg.pop("pdf_preview", None)
    apps, paths, report = standalone(args, cfg)
    configure(apps[0].spec, report, preview)
    return apps, paths, report


def standalone(args, cfg):
    mode = cfg.pop("mode", "offline")
    require_verification(args)
    if args.command == "demo" and args.convert:
        from .javascript import javascript_app

        if cfg.get("fast_start"):
            raise ValueError("--fast-start is only needed for Python demos")
        cfg.pop("fast_start", None)
        return javascript_app(cfg, mode, compile_now=True)
    if args.command in ("check", "build"):
        from .javascript import is_javascript, javascript_app
        from .local import is_python_project
        from .project import is_source

        if cfg.get("npm") is not None or is_javascript(cfg.get("script")):
            return javascript_app(
                cfg, mode, compile_now=args.command == "build" or args.compile or args.verify
            )
        python_project = is_python_project(cfg.get("script"))
        if not python_project and is_source(cfg.get("script")):
            from .compiler import source_app

            # Probe ambiguous file roles before paying for any compiler or Cargo hook.
            preflight = None
            if args.adapt:
                from .adapt import detect_destination

                def preflight(spec):
                    detect_destination(args, spec, cfg)

            return source_app(
                cfg,
                mode,
                preflight=preflight,
                compile_now=args.command == "build" or args.compile or args.verify,
                trusted=args.trust_build,
            )
        if (
            getattr(args, "compile", False)
            or args.trust_build
            or cfg.keys() & {"offline_build", "define"}
        ):
            raise ValueError(
                "Source build options require a C, C++, Go or Rust source file or project"
            )
    # A command can identify its built-in engine without an extra --tool.
    if cfg.get("example") and not cfg.keys() & {
        "script",
        "package",
        "installed",
        "wasm",
        "tool",
        "program",
        "help_file",
        "download_url",
        "media_extension",
    }:
        examples = cfg["example"]
        if isinstance(examples, str):
            examples = [examples]
        if not isinstance(examples, list) or any(not isinstance(ex, str) for ex in examples):
            raise ValueError("Example commands must be strings")
        names = {parts[0] for ex in examples if (parts := shlex.split(ex))}
        if len(names) == 1 and names.issubset(TOOLS):
            cfg["tool"] = names.pop()
        elif names.intersection(TOOLS):
            raise ValueError("Use examples from one tool per page")
    if cfg.keys() & {"git_origin", "git_extension"}:
        cfg.setdefault("tool", "git-repo")
        if cfg["tool"] not in ("git", "git-repo"):
            raise ValueError("Use Git connection options with --tool git-repo")
    if cfg.keys() & {"api_base", "requests"}:
        cfg.setdefault("tool", "api")
        if cfg["tool"] not in ("api", "gh", "github"):
            raise ValueError("Use API options with --tool gh, github or api")
    if {"tool", "wasm", "program", "notice"} & cfg.keys() or (
        {"directory", "help_file"} & cfg.keys()
        and not ({"script", "package", "installed"} & cfg.keys())
    ):
        from .engines import prepare_tool

        app = prepare_tool(cfg, mode)
        protected = [
            *cfg.get("sample", []),
            *(cfg[k] for k in ("wasm", "help_file", "notice") if k in cfg),
        ]
        return [app], protected, app.spec
    if ("download_url" in cfg or "media_extension" in cfg) and not cfg.get("script"):
        cfg.setdefault("package", "yt-dlp")
    if not (cfg.get("script") or cfg.get("package") or cfg.get("installed")):
        raise ValueError(f"Provide a .py file or --package NAME. Try '{BRAND} demo --open' first.")
    if cfg.get("script") and not cfg["script"].exists():
        raise ValueError(f"Cannot find {cfg['script']}. Check the path or try '{BRAND} demo'.")
    if mode == "lite" and cfg.get("fast_start"):
        raise ValueError("Fast start requires --offline or --compact")
    from . import media

    links = cfg.pop("media_links", False)
    session = cfg.pop("media_session", False)
    if not isinstance(links, bool) or not isinstance(session, bool):
        raise ValueError("media_links and media_session must be booleans")
    if "download_url" in cfg:
        links = True
    extension = None
    if "media_extension" in cfg:
        if links or session:
            raise ValueError("--media-extension cannot be combined with other media access modes")
        extension = media.media_origin(cfg.pop("media_extension"))
    if links and session:
        raise ValueError("--media-session cannot be used with --media-links or --download-url")
    if "media_origin" in cfg and not session:
        raise ValueError("--media-origin requires --media-session")
    if "sign_in_path" in cfg and not (session or "download_url" in cfg):
        raise ValueError("--sign-in-path requires --download-url or --media-session")
    if media.matches(cfg, links or session or extension):
        if mode == "lite":
            raise ValueError("Use --compact or --offline with browser media")
        app = media.profile(cfg, links, session=session)
    elif links or session or extension:
        raise ValueError("Media access options require --package yt-dlp")
    else:
        app = prepare(cfg)
    app.spec["mode"] = mode
    # The optional site belongs to the extension only. Do not change the
    # standalone page's bytes, including its offline connection policy.
    report = app.spec
    if extension:
        report = dict(app.spec, extension={"origin": extension})
    return (
        [app],
        [
            *cfg.get("sample", []),
            *cfg.get("helper_wasm", []),
            *cfg.get("include", []),
            *cfg.get("wheels", []),
            *(cfg[k] for k in ("help_file",) if k in cfg),
        ],
        report,
    )


def show_build(spec, args):
    print(f"Built {spec['output']} ({spec['bytes'] / 1048576:.2f} MiB, {spec['mode']})")
    if ext := spec.get("extension"):
        print(f"Extension {ext['archive']} · optional access to {ext['origin']}")
        print("Extract it, then choose Load unpacked in Chromium's extension developer mode.")
    if origin := spec.get("media", {}).get("origin"):
        print(f"Serve this HTML over HTTPS and enable credentialed CORS at {origin}.")
    elif spec.get("media", {}).get("session"):
        print("Serve the HTML on the same HTTPS origin as your media. Local files work offline.")
    elif spec.get("media", {}).get("links"):
        print("Preview requests are anonymous. Opening a site link uses normal browser navigation.")
    if spec.get("fast_start"):
        print("Fast start enabled (precompiled standard library modules).")
    if "tools" in spec:
        print(f"{len(spec['tools'])} tools: " + ", ".join(t["title"] for t in spec["tools"]))
    if "tasks" in spec:
        print("Tasks: " + ", ".join(t["title"] for t in spec["tasks"]))
    if "archive" in spec:
        print(f"ZIP: {spec['archive']} ({spec['archive_bytes'] / 1048576:.2f} MiB)")
    if spec["mode"] == "lite":
        print(
            "Lite loads verified Python files from cdn.jsdelivr.net. Internet access may be required."
        )
    if not spec.get("opened"):
        if args.launch:
            print("Could not start a browser here.", file=sys.stderr)
        print(f"Open {Path(spec['output']).resolve()} in Chrome or Edge.")
    if args.command == "demo":
        if args.language == "zh":
            if args.convert:
                print("修改示例内容后点“转换文件”，或切换方向将 JSON 转为 YAML。")
            elif args.tasks:
                print("选择排序、筛选或汇总，运行后下载 CSV。")
            else:
                print("选择基色，点“生成配色”，然后下载 SVG。")
        elif args.convert:
            print(
                "Edit the YAML, click Convert file, then switch to JSON → YAML to try the other direction."
            )
        elif args.tasks:
            print("Choose Sort, Filter or Summary. Click Run and download the CSV.")
        else:
            print("Pick a color, click Create palette, then download the SVG.")
        if spec["mode"] != "lite":
            print("Share just the HTML file. It runs offline.")


def candidate(args):
    apps, samples, spec = plan(args)
    page = None
    if getattr(args, "verify", False):
        if spec["mode"] == "lite" or spec.get("browserApp"):
            raise ValueError("Use --verify with an offline file or text app")
        if getattr(args, "adapt", False):
            from .adapt import detect_destination

            detect_destination(args, spec, settings(args))
        page = render_apps(apps, spec["mode"])
        if args.command == "bundle" and not (args.input or args.stdin_file):
            # Use only checks from the installed example index. Never trust exit
            # codes or expected filenames read from a page being tested.
            args.demo_checks = spec.get("sampleChecks", {})
        try:
            spec["verification"] = check_candidate(args, page)
        except CommandError as error:
            if getattr(args, "adapt", False):
                from .adapt import browser_dependency, declared_extra, declared_module

                engine = spec.get("engine", {})
                if engine.get("abi") == "javascript":
                    error.browser_root = (engine.get("package"), engine.get("version"))
                    error.launcher_dependency = engine.get("launcherDependency")
                    error.native_peer = engine.get("nativePeer")
                    error.module_pin = declared_module(error.diagnostics, engine["packages"])
                    if not error.module_pin:
                        error.module_pin = browser_dependency(error.diagnostics, engine["packages"])
                        error.wasm_adapter = bool(error.module_pin)
                    raise
                if engine:
                    raise
                error.python = spec.get("python")
                error.omitted = spec.get("omitted", [])
                root = apps[0].wheels.get(spec["name"])
                if root and not (root.builtin and root.filename.endswith(".zip")):
                    from .optional import declared_provider, previous_provider, release_cutoff

                    error.extra = declared_extra(
                        error.diagnostics, root.name, root.metadata().get_all("Provides-Extra", [])
                    )
                    error.provider = declared_provider(
                        error.diagnostics,
                        root,
                        apps[0].wheels,
                        error.python,
                        error.extra,
                        samples=apps[0].samples,
                    )
                    if not error.extra and not error.provider:
                        current = settings(args)
                        error.provider = previous_provider(
                            error.diagnostics, root, apps[0].wheels, error.python, current
                        )
                        if not error.provider:
                            error.cutoff = release_cutoff(
                                error.diagnostics, root, apps[0].wheels, error.python, current
                            )
            raise
        samples = [*samples, *args.input, *([args.stdin_file] if args.stdin_file else [])]
    return apps, samples, spec, page


def main(argv=None):
    cli = parser()
    argv = sys.argv[1:] if argv is None else argv
    if not argv:
        cli.print_help()
        return 0
    args = cli.parse_args(argv)
    stack = ExitStack()
    try:
        if args.command == "demo":
            args = recipes.select(args, cli, stack)
            if args is None:
                return 0
        if args.command == "verify":
            from .verify import verify

            return verify(args)
        if args.command == "native":
            from .native import serve

            return serve(args.language, args.output_dir, not args.no_open)
        if args.command == "commands":
            from .catalog import make_catalog, render_catalog

            spec = make_catalog(args)
            out = args.output or Path(spec["title"] + "-commands.html")
            spec.update(
                write_page(
                    out,
                    render_catalog(spec),
                    [p for p in (args.script, args.notice, *(args.help_file or [])) if p],
                    with_zip=args.zip,
                )
            )
            if args.launch:
                spec["opened"] = launch(out)
            if args.json:
                print(json.dumps(spec, indent=2, ensure_ascii=False))
            else:
                print(
                    f"Built {out} · {len(spec['options'])} options for the first task. Copy commands only."
                )
            return 0
        interactive = not args.json and sys.stderr.isatty()
        if interactive:
            print(
                "Preparing the application and its dependencies…",
                file=sys.stderr,
            )
        if getattr(args, "adapt", False):
            from .adapt import adapted

            apps, samples, spec, page = adapted(args, settings(args), candidate)
        else:
            apps, samples, spec, page = candidate(args)
        if args.command != "check":
            out = args.output or Path(spec["name"] + ".html")
            if interactive:
                print(f"Bundling {out} ({spec['mode']})…", file=sys.stderr)
            page = page or render_apps(apps, spec["mode"])
            files = None
            if ext := spec.get("extension"):
                from .extension import package_extension

                if spec.get("browserApp") == "repository":
                    from .browserapps import git_extension

                    files = git_extension(apps[0])
                else:
                    files = package_extension(apps[0], ext["origin"])
            result = write_page(out, page, samples, with_zip=args.zip, extension=files)
            if files:
                spec["extension"].update(result.pop("extension"))
            spec.update(result)
            if args.launch:
                spec["opened"] = launch(out)
        if args.json:
            print(json.dumps(spec, indent=2, ensure_ascii=False))
        else:
            if compiler := spec.get("compiler"):
                status = "compiled" if compiler["compiled"] else "static inspection"
                print(
                    f"{compiler['language']} · {compiler['binary']} → {compiler['target']} · {status}"
                )
            if args.command != "check":
                show_build(spec, args)
            else:
                if "browserApp" in spec:
                    print(spec["title"] + " · " + (spec["origin"] or "offline"))
                elif "engine" in spec:
                    source = (
                        "files or folder"
                        if spec.get("workspace")
                        else "file"
                        if spec.get("fileTool")
                        else "stdin"
                        if any(f["kind"] == "stdin" for f in spec["fields"])
                        else "arguments"
                    )
                    engine = spec["engine"]
                    label = "JavaScript" if engine.get("abi") == "javascript" else "WebAssembly"
                    print(f"{spec['name']} · {label} {engine['version']} · {source}")
                else:
                    print(
                        f"{spec['entry']['command']} · Python {spec['python']} · Pyodide {spec['pyodide']}"
                    )
                for task in spec.get("tasks", [spec]):
                    if "tasks" in spec:
                        print(task["title"])
                    for f in task["fields"]:
                        print(f"  {f['key']}  {f['kind']}")
                for w in spec["packages"]:
                    print(f"  {w['name']}=={w['version']}")
                for lib in spec.get("libraries", ()):
                    print(f"  {lib['file']} · {lib['name']} {lib['version']}")
                if not spec.get("verification"):
                    if compiler and compiler["compiled"]:
                        print("Build checked. Add --verify to test a download.")
                    elif compiler:
                        print("Static inspection only. Add --compile to check the build.")
                    else:
                        print("Static inspection only. Add --verify to test a download.")
            if spec.get("verification"):
                print_result(spec["verification"])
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
        message = str(exc)
        diagnostic = classify(message)
        if getattr(args, "json", False):
            record = {"error": message}
            if diagnostic:
                record["diagnostic"] = diagnostic
            print(json.dumps(record))
        else:
            print(f"{BRAND}: {message}", file=sys.stderr)
            if diagnostic:
                print("Hint: " + diagnostic["hint"], file=sys.stderr)
        return 2
    finally:
        stack.close()
