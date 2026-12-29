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
| A pure Python or matching Pyodide wheel | `py2page build ./mytool-1.0-py3-none-any.whl --bin mytool` |

For a script, the builder reads the AST and [PEP 723](https://peps.python.org/pep-0723/) metadata. It follows static imports under the script's directory, including a helper imported by another helper. Review `localImports` and `sources` in `py2page check script.py --json`. Use `--no-local-imports` if only the entry and explicitly supplied files should travel. Add `--include data/rates.json` for a resource, or pass a project directory for manifest-based discovery. For a project it looks at `[project.scripts]` and `[project.dependencies]`, conventional modules and entry files, setuptools package data, `setup.cfg`, and ordinary requirements in `requirements.txt` if dependencies are absent. Simple Poetry script declarations also work. It follows static imports in the project and its source root, usually `src/`. Dynamic discovery and build backends may need manual help.

A local source checkout can be a Git working tree. The builder reads the files present on disk, including uncommitted changes. It does not clone repositories. Inspect `py2page check ... --json` for `entry`, `sources`, `packages` and `warnings` before sharing. The installed-command option reads a pure distribution's file records. It excludes editable installs and native libraries. Dependencies are resolved for the browser separately.

### Use the command you already know

~~~sh
py2page build --package pysubs2==1.9.1 \
  -e "pysubs2 --shift 1s --to vtt coast.srt" \
  -s examples/coast.srt --compact -o captions.html
~~~

One `-e` supplies one task. The program receives ordered arguments. The example never runs in a shell. A file path in the command refers to the virtual workspace. Only `-s` embeds a real input file or folder. A replacement upload keeps the path the program expects. To supply standard input, use `--stdin -s sample.txt`. Console text can be saved with `--stdout result.txt`. Use one invocation per example, without shell redirection, pipes or environment assignments.

Literal declarations in argparse, Click, Typer, optparse, getopt, docopt, fastcore 2 `@call_parse` and several other parser patterns help infer labels, types, restrictions and groups. A working example also works for many custom parsers. Repeat `-e` for tabs, use `--more-options` to expose additional discoverable settings, or set `[fields."--flag"]` in TOML. See [tasks and groups](tasks.md). Use `--bin` if a package exposes multiple unrelated programs. Dynamic parser definitions can escape static inspection.

For example, `md2html chapter.md --out report.html --hl off --toc` with `--package mdhtml==0.2.5 --more-options` reads the mode choices and exposes `--fragment` and `--no-auto-ids` in advanced settings. The page uses the selected console entry. Dynamically delegated parameters can still require an example. For a document with code blocks, keep highlighting off unless the highlighter is available.

A package can hide its parser behind a console launcher. py2page follows a small number of calls and imports inside the distribution, including lazy imports, without loading those modules into the builder. For example, `py2page build --package num2words==0.5.14 -e "num2words 42" --more-options --compact` makes the number editable and adds a language setting. Change it to `fr` and the downloaded text reads `quarante-deux`.

For options registered dynamically, add `--help-file usage.txt --more-options` to a build. Use a public UTF-8 help sheet for the selected command. On Python this fills in missing, unambiguous flags and preserves declarations in source. Help descriptions may appear in the page. Avoid including credentials or machine-specific details. One sheet covers one Python entry. Run a real example with `--verify` to check the result.

### Folders and side files

The [folder report](../examples/folder-report) reads an importable helper and a JSON resource. Two tasks share a CSV folder. The generated form preserves nested filenames and keeps the command's folder argument stable when users select a different directory.

![The CSV folder report with a virtual tree and tabular output](cli/folder-report.png)

Name each public input with `--sample`. A folder path in a command such as `input/` or `.` can identify a folder field. `--directory` sets the virtual folder name explicitly. Extra files needed by a program, such as images referenced by a document, can travel beside its main input. Check the mounted paths with the sample. Hidden, linked or sensitive files can cause a build to stop. Use a small, purpose-made folder.

### Dependencies and compatibility

The browser target is CPython in Pyodide, normally 3.14.2. The builder can select an older compatible runtime based on the project's Python requirements, a published wheel ABI and certain removed standard-library modules. `--python 3.13` selects a specific interpreter. Available minors are 3.11 through 3.14. Offline [toolboxes](toolbox.md) can carry multiple Python versions, each with a separate interpreter. Lite collections require one version.

- `--with "name==version"` adds an explicit dependency. Matching imports such as `yaml` and `PIL` can be inferred from the pinned Pyodide package index. Use `--no-auto-deps` to require explicit dependencies.
- `--wheel dist/helper-1.0-py3-none-any.whl` supplies a local dependency. Repeat it for more wheels, or set `wheels` in TOML. The builder reads wheel metadata without importing the code, pins each supplied version and checks the shared Python ABI. Browser extensions must target a supported Emscripten platform. Desktop wheels cannot supply native code for the browser.
- The resolver handles pure wheels, selected browser-native wheels and small source archives with statically readable metadata. It does not invoke setup scripts. Some packages have a Python fallback for an optional accelerator. Review all fallback and omission warnings.
- `--task-only` permits missing indirect dependencies and limited shims for a specific task. `--serial-threads` runs independent threaded work sequentially. These choices can affect semantics. Avoid them for synchronization, interactive programs and general services.
- `--helpers` enables packaged child commands in nested workers on browsers with WebAssembly JS Promise Integration. `--helper-tool jq` adds a jq runtime. `--helper-wasm name.wasm` exposes a local WASI command by stem. These flags do not expose host executables, shells or the host PATH.
- `--helper-tool tesseract` supplies an [offline OCR engine](files.md#turn-a-photo-into-searchable-text) for Python subprocesses. Specify languages with `ocr_languages = ["chi_sim", "eng"]` or repeated `--ocr-language`.
- `--helper-tool git` bundles read-only Dulwich queries for Python commands, including selected `rev-parse`, `ls-files`, `symbolic-ref` and `hash-object` arguments. They see only the virtual workspace. For an interactive repository, use the [Git workspace](repository.md).
- `--public-env KEY=VALUE` embeds a literal public setting in the page. Never put tokens, credentials or private URLs here.
- `--serial-pool` is for independent pool tasks only. `--helper-tool ruff` exposes selected Ruff formatting and checking operations.
- WeasyPrint, CairoSVG, Sass and several compiled dependencies can run offline with [pinned browser libraries](ports.md). Verify the rendered text. Use `--cjk-font` for Chinese and Japanese PDF inputs that will be added after building.

### Preview a PDF without leaving the page

Use `py2page build -c examples/documents/page.toml --compact --fast-start` for a printable field notebook. Edit the embedded [HTML and SVG](../examples/documents/walk.htm), run the conversion and choose **Fit width** to inspect text. The [offline viewer](ports.md#previewing-pdfs) is automatic for declared PDF files. Force it with `--pdf-preview` or save space with `--no-pdf-preview`. The original download remains available when the document cannot be rendered.

### Notebooks and local inference

- For an existing nbdev workflow try `py2page build --package nbdev==3.3.38 -e "nbdev-clean --fname demo.ipynb --clear-all" -s examples/documents/demo.ipynb --adapt --expect-file demo.ipynb`. The verified example uses task-only mode and the dependency cutoff 2026-11-30. It cleans a notebook in place without executing its cells.
- To export a notebook, use `py2page build --package nbconvert==7.18.0 -e "jupyter-nbconvert --to markdown demo.ipynb" -s demo.ipynb --adapt`. This export uses the packaged Jupyter templates and leaves the cells unevaluated.
- To **run** trusted Python cells, add `--notebook-kernel` to an nbclient build. For example, `py2page build --package nbclient==0.11.0 -e "jupyter-execute --inplace demo.ipynb" -s demo.ipynb --notebook-kernel --verify`. Each run starts a disposable IPython session, shared across cells. No external kernels, sockets or interactive widgets. Automatic retries never enable notebook execution.
- `--onnx-runtime` embeds Microsoft's pinned ONNX Runtime Web when a Python command needs local numeric CPU inference. A verified `--adapt` retry can select it. Bring compatible model files. The builder does not download models or call an inference API. Test input types, shapes and predictions before sharing.

Both optional runtimes need WebAssembly JS Promise Integration (JSPI). ONNX also needs SIMD. Check the browser you plan to use. For generated pages, open About to inspect libraries, versions and hashes.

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

### Compile TypeScript in a local page

~~~sh
py2page build --tool tsc -s examples/javascript/order.ts --compact --verify --expect-file order.js
~~~

This shortcut fetches the [official experimental compiler](ports.md#typescript) once at build time. Choose a target, compile and download JavaScript. Add `-e "tsc --declaration --sourceMap order.ts"` for declarations and a source map. For a folder containing `tsconfig.json` and source files, try `-e "tsc -p proj/" -s proj` instead of the single sample. Only embed files you intend to share.

A pinned `--npm typescript@7.1.2 -e "tsc --target es2022 order.ts" -s examples/javascript/order.ts --adapt` build can also select this compiler after the native launcher fails. Diagnostics are downloadable, and TypeScript may emit files even when it finds errors. Watch mode, external plugins and server processes are outside this workflow.

### Packages that read a project file implicitly

~~~sh
py2page build --npm npm@12.2.3 -e "npm pkg get name version --json" \
  -s examples/javascript/manifest/package.json --compact --open
~~~

Replace `version` with `license` and run again. A lone `package.json`, `tsconfig.json` or `jsconfig.json` sample can be an editable project file when the command has no filename argument. The field suggestions reflect the uploaded JSON. Use `--stdin` if the tool expects piped text. This example reads metadata offline. The worker provides a subset of Node APIs and npm can print an engine warning. It cannot install or publish packages.

For a command that reads a named folder plus sibling sources, pass both as samples. For example, `c8 report --reporter=text --temp-directory=coverage` needs the coverage directory and the relevant sources. When replacing them, choose the containing project folder to keep the relative paths.

### Local scripts

~~~sh
py2page build examples/javascript/amounts.ts \
  -e "node amounts.ts shipments.json -o totals.json" \
  -s examples/javascript/shipments.json
py2page build -c examples/javascript/transpile/page.toml
~~~

Use a local entry, a project with a `package.json` bin field or `--npm name@version`. Choose `--bin` where needed. The builder stages local literal imports and public npm tarballs in a temporary directory. It verifies registry integrity, inspects declarations and bundles with esbuild. It does not call `npm install` or run package lifecycle hooks. `--with name@version` supplies an extra or peer dependency. It also makes the named module available to a loader that computes its name at runtime, without fetching code in the browser. The transpiler example uses `--with @swc/core@npm:@swc/wasm@1.16.32` for a compatible WebAssembly implementation.

Generated pages use a fresh worker and a subset of Node APIs for files, paths, streams and process state. This includes common glob patterns, message ports and a few virtual system queries such as `getconf LONG_BIT`. A worker reports its own 32-bit target and cannot launch a host process. Node.js is absent from the resulting HTML. Dynamic module resolution, native addons, spawning tools, network clients and interactive terminals have limits. A package may expect executable configuration or generate JavaScript from its input. `--js-codegen` explicitly permits dynamic evaluation in the page. Use it only when both program **and inputs** are trusted. It enables features like compiling CommonJS inputs and using a transpiler's registered file extensions. Network access remains disabled for these offline pages.

For example, [XML to JSON](../examples/javascript/xml/page.toml) uses an explicit browser adapter for an otherwise native parser. It handles the parser events needed by this command and rejects DTDs, external entities and truncated XML. Try [the offline page](try/xml-zh.zip?raw=1) or build it yourself.

~~~sh
py2page build -c examples/javascript/xml/page.toml --compact \
  --verify --expect-file inventory.json --expect 青柠
~~~

If the **input itself** is a trusted TypeScript script, a page can run it with the official `tsx/cjs/api` loader. For example, save `const distance: number = 12; console.log(distance * 3)` in `trip.ts` and run this command.

~~~sh
py2page build --npm tsx@4.23.16 -e "tsx trip.ts" -s trip.ts --js-codegen --compact
~~~

This uses the package's CommonJS loader with the matching browser build of esbuild. It supports file execution, script arguments and relative imports from supplied files. It does not provide the Node ESM loader, REPL or watch mode. The selected API appears in `engine.loader` under `--json`. An explicit `--with` or `--no-auto-deps` takes priority over compiler selection. To **package a known TypeScript program** one time, use `py2page build trip.ts` without enabling executable input.

With `--js-codegen`, trusted programs can use `child_process.fork`, `spawn("node", [script])` and `worker_threads.Worker` for statically linked scripts. Files are copied at startup and changes merge on exit. Concurrent edits to the same file can fail. Send pipe input synchronously before the first microtask. Workers accept structured messages, `workerData` and task-local broadcasts. They support one level of nesting, two workers at a time and 16 starts per run. No worker source strings, shells, shared host state or system commands. VM wrappers share the worker’s JavaScript environment. The HTTP adapter handles in-process events only.

## Check the download

~~~sh
python -m pip install ".[verify]"
python -m playwright install chromium
py2page build -c examples/subtitles.toml --verify \
  --expect-file coast.vtt --expect "00:00:02.000" -o captions.html
py2page verify captions.html --input examples/coast.srt --expect "WEBVTT" --json
py2page build -c examples/helpers/yq.zh.toml --adapt --expect Chestnut -o query.html
~~~

`check` is a static assessment. `--verify` opens a trusted candidate over `file://` in offline Chromium, runs the form and downloads the result **before replacing the output file**. It checks the exit code and download, plus the assertions you supply. Combine `--expect-file`, repeated `--expect` and `--expect-sha256` to check one matching file. Use `--exit-code 1` for a diagnostic command that is expected to return 1. A linter that can legitimately return either code can use `--exit-code 0,1`. Still check the expected finding. If a command splits a text report between stdout and stderr, use `--merge-stderr` on a Python or JavaScript build. Leave streams separate for binary or structured data. Use `--input` in form order and `--stdin-file` for replacement text. `--task` accepts a one-based index or `all`. Without it, verify checks the first task.

`--adapt` verifies an offline Python, JavaScript or WASI example. WASI and source builds can infer destinations, and the usual build trust checks still apply. It checks all tasks by default and makes at most four additional attempts. Inspect `adaptation.changes` from `--json` and verify a second input.

- Python can retry a declared extra, a legacy dependency, an older supported interpreter for a known missing API, an embedded helper, serial threads or task-only execution. An explicit `--python` selection takes priority.
- If an imported function or class disappeared, `--adapt` can retry with the indirect PyPI dependencies available on the main package's upload day. It checks the failing import, package metadata and an earlier wheel first. The report records `--deps-as-of YYYY-MM-DD`. The cutoff uses UTC and applies to each uploaded file. Explicit requirements, local wheels and Pyodide runtime pins stay in effect. Review old dependencies before redistribution. Use `--no-auto-deps` to disable this inference.
- A dependency explicitly excluded on Emscripten can still be needed by a shared launcher. For a version range, the retry verifies the package's declaration and the exact top-level import in the failing file. For example, `bokeh json chart.py` imports a server module while opening a local chart. The JSON export runs with Tornado's own Python fallback. This does not enable a server.
- When a dependency no longer contains an imported submodule, `--adapt` checks the error against the application's top-level imports and the installed wheel. It can inspect one pure wheel in each of the previous two minor release lines, within the same major version. The chosen wheel must contain the module and satisfy dependency constraints. Explicit pins and `--no-auto-deps` take precedence.
- For a failed native `node-expat` 2.4.1 binding, automatic verification can try the basic Expat event adapter. It rejects DTDs and does not implement external entities or pause/resume.
- npm retries use a declared dependency, or a single missing CLI dependency when the published launcher imports it literally, exits on failure and declares a precise development range. The builder resolves an exact version and verifies the archive. Log text cannot provide an arbitrary install command, package name or download URL. Retries leave `--js-codegen` off unless explicitly requested.
- The [WASI commands](ports.md#offline-commands) run locally with `py2page build --tool nb-clean --compact` or `py2page build --tool csvtotable --compact`. With `--adapt`, a matching package example can select the same release compiled from Rust or Go. These builds handle notebook cleanup and CSV to interactive HTML.
- An unavailable native module may have a matching browser distribution, including esbuild, Rollup and SWC. A supported Ruff, Biome, Mermaid or Tailwind command can use its version-matched browser engine. Read the applied flags and the [engine limits](web-tools.md). A browser adapter supports selected operations.
- With one missing file argument, a supplied input or a named expected result can suggest a destination. For multiple tasks, every example must leave that same field unfilled. The builder checks each expected path separately, and keeps the change only if every download and assertion passes. Selecting just one tab skips shared field inference. To declare it directly, use `--output-arg arg2`, `--output-arg=-F` or `kind = "output"` in the corresponding field table.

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
