# From a script or package to an offline app

[中文](projects.zh-CN.md) · [Field reference](guide.md#configuration) · [Tested commands and starter projects](compatibility.md)

Start in a checkout with Python 3.11+. Install on the **builder's machine** with `python -m pip install .`. A first build downloads dependencies. Your recipient can open the resulting HTML directly in a current Chrome or Edge. Share only programs you have reviewed and have permission to distribute.

## Try a published project by name

~~~sh
py2page demo --list csv
py2page demo pysubs2 --compact --open
py2page demo pysubs2 --export captions
py2page build -c captions/page.toml --verify --expect WEBVTT
~~~

The installed builder includes 403 public [starter projects](compatibility.md). Listing and exporting work offline. Choose a new folder for `--export`. Use `--list --json` to get the example IDs, tested versions, commands, output paths and exit codes. If a name exists in both ecosystems, choose its full ID, such as `npm-json5` or `python-json5`. Preconfigured versions or engines can differ from a package's latest release. Read the exported configuration before adapting it. A named demo uses the same build code as your own configuration. Regular builds never look up test cases.

`demo NAME --verify` checks the sample's recorded exit code and output path. Add a content assertion to verify the result. Supplying replacement data uses the regular exit-code default of zero. JavaScript examples that require dynamic evaluation need the explicit `--js-codegen` flag. Review them and the inputs first.

## Python

| Input | Example |
| --- | --- |
| One script | `py2page build examples/restock.py -s examples/commands/store.yaml` |
| A folder with source code | `py2page build -c examples/folder-report/page.toml` |
| A module | `py2page build examples/folder-report -e "python -m folder_report sales" -s examples/folder-report/sales` |
| A published command | `py2page build --package xlsx2csv==0.8.8 -s examples/inventory.xlsx` |
| A command in your current Python environment | `py2page build --installed sqlformat -e "sqlformat -k upper query.sql" -s examples/query.sql` |
| A pure Python wheel | `py2page build ./mytool-1.0-py3-none-any.whl --bin mytool` |

For a script, the builder reads the AST and [PEP 723](https://peps.python.org/pep-0723/) metadata. It follows static imports under the script's directory, including a helper imported by another helper. Review `localImports` and `sources` in `py2page check script.py --json`. Use `--no-local-imports` if only the entry and explicitly supplied files should travel. Add `--include data/rates.json` for a resource, or pass a project directory for manifest-based discovery. For a project it looks at `[project.scripts]` and `[project.dependencies]`, conventional modules and entry files, setuptools package data, `setup.cfg`, and ordinary requirements in `requirements.txt` if dependencies are absent. Simple Poetry script declarations also work. It follows static imports in the project and its source root, usually `src/`. Dynamic discovery and build backends may need manual help.

A local source checkout can be a Git working tree. The builder reads the files present on disk, including uncommitted changes. It does not clone repositories. Inspect `py2page check ... --json` for `entry`, `sources`, `packages` and `warnings` before sharing. The installed-command option reads a pure distribution's file records. It excludes editable installs and native libraries. Dependencies are resolved for the browser separately.

### Use the command you already know

~~~sh
py2page build --package pysubs2==1.9.1 \
  -e "pysubs2 --shift 1s --to vtt coast.srt" \
  -s examples/coast.srt --compact -o captions.html
~~~

One `-e` supplies one task. The program receives ordered arguments. The example never runs in a shell. A file path in the command refers to the virtual workspace. Only `-s` embeds a real input file or folder. A replacement upload keeps the path the program expects. To supply standard input, use `--stdin -s sample.txt`. Console text can be saved with `--stdout result.txt`. Use one invocation per example, without shell redirection, pipes or environment assignments.

Literal declarations in argparse, Click, Typer, optparse, getopt and several other parser patterns help infer labels, types, restrictions and groups. A working example also works for many custom parsers. Repeat `-e` for tabs, use `--more-options` to expose additional discoverable settings, or set `[fields."--flag"]` in TOML. See [tasks and groups](tasks.md). Use `--bin` if a package exposes multiple unrelated programs. Dynamic parser definitions can escape static inspection.

### Folders and side files

The [folder report](../examples/folder-report) reads an importable helper and a JSON resource. Two tasks share a CSV folder. The generated form preserves nested filenames and keeps the command's folder argument stable when users select a different directory.

![The CSV folder report with a virtual tree and tabular output](cli/folder-report.png)

Name each public input with `--sample`. A folder path in a command such as `input/` or `.` can identify a folder field. `--directory` sets the virtual folder name explicitly. Extra files needed by a program, such as images referenced by a document, can travel beside its main input. Check the mounted paths with the sample. Hidden, linked or sensitive files can cause a build to stop. Use a small, purpose-made folder.

### Dependencies and compatibility

The browser target is CPython in Pyodide, normally 3.14.2. The builder can select an older compatible runtime based on the project's Python requirements, a published wheel ABI and certain removed standard-library modules. `--python 3.13` selects a specific interpreter. Available minors are 3.11 through 3.14. Offline [toolboxes](toolbox.md) can carry multiple Python versions, each with a separate interpreter. Lite collections require one version.

- `--with "name==version"` adds an explicit dependency. Matching imports such as `yaml` and `PIL` can be inferred from the pinned Pyodide package index. Use `--no-auto-deps` to require explicit dependencies.
- The resolver handles pure wheels, selected browser-native wheels and small source archives with statically readable metadata. It does not invoke setup scripts. Some packages have a Python fallback for an optional accelerator. Review all fallback and omission warnings.
- `--task-only` permits missing indirect dependencies and limited shims for a specific task. `--serial-threads` runs independent threaded work sequentially. These choices can affect semantics. Avoid them for synchronization, interactive programs and general services.
- `--helpers` enables packaged child commands in nested workers on browsers with WebAssembly JS Promise Integration. `--helper-tool jq` adds a jq runtime. `--helper-wasm name.wasm` exposes a local WASI command by stem. These flags do not expose host executables, shells or the host PATH.
- `--public-env KEY=VALUE` embeds a literal public setting in the page. Never put tokens, credentials or private URLs here.

## JavaScript, TypeScript and npm

Install `python -m pip install ".[js]"` and Node.js 20+ on the builder. Start with `py2page demo --convert --compact` or [download the generated page](try/convert.zip?raw=1).

~~~sh
py2page build --npm yamljs@0.3.0 \
  -e "yaml2json city.yml" -e "json2yaml city.json" \
  -s examples/javascript/convert/city.yml -s examples/javascript/convert/city.json \
  --compact -o convert.html
~~~

![An offline converter generated from two npm commands](cli/convert.png)

Two executables from one package can share a page. Here their names supply the tab labels, title and output extensions. The [configuration](../examples/javascript/convert/page.toml) contains just the package, examples and sample paths.

~~~sh
py2page build examples/javascript/amounts.ts \
  -e "node amounts.ts shipments.json -o totals.json" \
  -s examples/javascript/shipments.json
py2page build -c examples/javascript/transpile/page.toml
~~~

Use a local entry, a project with a `package.json` bin field or `--npm name@version`. Choose `--bin` where needed. The builder stages local literal imports and public npm tarballs in a temporary directory. It verifies registry integrity, inspects declarations and bundles with esbuild. It does not call `npm install` or run package lifecycle hooks. `--with name@version` supplies an extra or peer dependency. It also makes the named module available to a loader that computes its name at runtime, without fetching code in the browser. The transpiler example uses `--with @swc/core@npm:@swc/wasm@1.16.32` for a compatible WebAssembly implementation.

Generated pages use a fresh worker and a subset of Node APIs for files, paths, streams and process state. This includes common glob patterns, message ports and a few virtual system queries such as `getconf LONG_BIT`. A worker reports its own 32-bit target and cannot launch a host process. Node.js is absent from the resulting HTML. Dynamic module resolution, native addons, spawning tools, network clients and interactive terminals have limits. A package may expect executable configuration or generate JavaScript from its input. `--js-codegen` explicitly permits dynamic evaluation in the page. Use it only when both program **and inputs** are trusted. It enables features like compiling CommonJS inputs and using a transpiler's registered file extensions. Network access remains disabled for these offline pages.

## Check the download

~~~sh
python -m pip install ".[verify]"
python -m playwright install chromium
py2page build -c examples/subtitles.toml --verify \
  --expect-file coast.vtt --expect "00:00:02.000" -o captions.html
py2page verify captions.html --input examples/coast.srt --expect "WEBVTT" --json
py2page build -c examples/helpers/yq.zh.toml --adapt --expect Chestnut -o query.html
~~~

`check` is a static assessment. `--verify` opens a trusted candidate over `file://` in offline Chromium, runs the form and downloads the result **before replacing the output file**. It checks the exit code and download, plus the assertions you supply. Combine `--expect-file`, repeated `--expect` and `--expect-sha256` to check one matching file. Use `--exit-code 1` for a diagnostic command that is expected to return 1. Use `--input` in form order and `--stdin-file` for replacement text. `--task` accepts a one-based index or `all`. Without it, verify checks the first task.

`--adapt` verifies an offline Python or JavaScript example. It checks all tasks by default and makes at most three additional attempts. Inspect `adaptation.changes` from `--json` and verify a second input.

- Python can retry a declared extra, a legacy dependency, an older supported interpreter for a known missing API, an embedded helper, serial threads or task-only execution. An explicit `--python` selection takes priority.
- A dynamic npm import can trigger `--with` only for a directly declared dependency with an exact version from the integrity-checked tree. No retry turns on `--js-codegen`. Log messages cannot supply a package name to install, a command to execute or a download URL.
- For a single task with an example and one missing file argument, a supplied input or a named expected result can suggest a destination. The builder keeps this change only if the exact file is downloaded and all your assertions still pass. To declare it directly, use `--output-arg arg2`, `--output-arg=-F` or `kind = "output"` in the corresponding field table.

For example, put `.card { margin-left: 4px; }` in `card.css`. The following command identifies the destination by testing the download.

~~~sh
py2page build --npm rtlcss@4.6.0 -e "rtlcss card.css flipped.css" \
  -s card.css --adapt --expect-file flipped.css --expect margin-right -o flip.html
~~~

### Understand a failed check

The builder returns exit code 2 on a failed check. Add `--json` to keep the original `error` and, for a recognized failure, a short `diagnostic.code` and `diagnostic.hint`. For example, `package` can indicate that no browser distribution satisfies the version pin. A `content` error means the download did not satisfy the assertion. Review the actual output. A successfully built page can still produce the wrong result.

## Send several tools together

~~~sh
py2page bundle --demo pysubs2 --demo marked --tool jq --compact --verify --task all -o tools.html
py2page verify tools.html --tool npm-marked --expect "<h1>Offline</h1>"
~~~

See [toolboxes](toolbox.md) for combining example commands, local configurations and compiled tools, with per-tool checks and measured sizes.

## Choosing what to share

- `--compact` reduces the size of the offline page. `--fast-start` adds bytecode for supported Python startup paths. `--zip` adds a conventional archive with just the HTML.
- `--lite` fetches a verified public Python runtime at use time. It needs network access on first use. JavaScript tools use the offline modes.
- Browser memory and filesystem limits apply. Files, arguments, code, sample data and public settings are readable in the HTML. Workers and a content security policy help contain mistakes but do not make untrusted programs safe to run.

Read the [measured compatibility and limitations](compatibility.md) and the [distribution notes](notices.md) before sharing.
