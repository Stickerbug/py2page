# Compile Go and Rust commands into offline pages

[中文](source.zh-CN.md) · [Try the chart](try/bars.zip?raw=1) · [Source starter](try/source-starter.zip?raw=1) · [Browser report](cli/source.json)

Open `bars.html`, choose a color, then click **Create SVG**. The chart below is the output of a [Rust command](../examples/commands/bars.rs) running in the browser. A single example gives the generator a CSV input, a title, a color and a downloadable file. The sample expects a header followed by up to ten simple `label,integer` rows.

![The generated page renders a weekly orders chart from a local CSV](cli/bars.png)

## Build an example

[Install py2page](../README.md#quick-start) with Python 3.11+ on the developer machine. Pick a language and unzip the [starter](try/source-starter.zip?raw=1). Run the corresponding command from its directory.

| Example | Development tools | Build |
| --- | --- | --- |
| QR code, Go module | Go 1.21+ | `py2page build -c qrcode.toml --language en --open` |
| TOML to JSON, multi-command Go module | Go 1.21+ | `py2page build -c tomljson.toml --language en --open` |
| CSV chart, standalone Rust file | Rust with `rustup target add wasm32-wasip1` | `py2page build -c bars.toml --language en --open` |

These examples have no third-party package downloads after the toolchain and py2page are installed. Change an example in the TOML and rebuild. Distribute the HTML alone. The recipient needs a modern browser. The compiler runs only during the build.

## Bring your own sources

Pass a file for a standalone script and a directory for a package. From a checkout, try these two independent commands.

~~~sh
py2page build examples/wasi/inventory.go -e "inventory input/" \
  -s examples/wasi/hello.sh --stdout summary.txt --compact --open

py2page build examples/commands/bars.rs \
  -e "bars week.csv --title 'Weekly orders' --color '#3659eb' --output chart.svg" \
  -s examples/commands/week.csv --compact --open
~~~

For a module with several executables, the first example can select the executable. From the starter folder, run the following command.

~~~sh
py2page build source/tomljson -e "tomljson store.toml" -s store.toml \
  --stdout result.json --notice notices/tomljson.txt --compact --open
~~~

- **Go** accepts `.go`, `go.mod` or a directory. A file builds on its own. A project searches the root package and `cmd/*`, then immediate child directories when no conventional entry is found. It recognizes simple literal calls to the standard `flag` package. The compiler targets `GOOS=wasip1 GOARCH=wasm` with cgo, workspace mode, VCS stamping and automatic toolchain switching disabled. Standard module resolution supports cached or vendored dependencies.
- **Standalone Rust** accepts a `.rs` file. It uses `rustc` in edition 2021 with the `wasm32-wasip1` target. For dependencies and other editions, pass a Cargo package.
- **Cargo** accepts a package directory or `Cargo.toml`. It reads `src/main.rs`, `src/bin`, `[[bin]]` and `default-run`. Choose a member's manifest for a virtual workspace. Cargo builds a release binary into the package's `target` directory for reuse. Existing lockfiles are respected with `--locked`. Cargo may create a lockfile when none exists.
- Select a target with `--bin NAME`. Use `--program NAME` to change the command name shown to the user. In a config file, set `script` to the source file or directory and optionally set `bin`. Relative paths resolve inside the config directory. Use `-e` several times for task tabs. Without examples, start with a stdin filter. See [form inference and field overrides](inference.md) for more options.

### Inspect first

~~~sh
py2page check ./my-project --json
py2page check ./my-project --compile
py2page build ./my-project -e "my-project data.csv" --compact --open
~~~

For a reviewed Cargo project append `--trust-build` to commands that compile. Cargo build scripts, configuration and procedural macros can execute host code with your account's permissions. Only the CLI can grant this option. Use a trusted [prebuilt WASI command](inference.md) if you cannot review a build.

`check` performs static discovery and form planning. It checks the executable name on PATH, reads the selected sources and reports possible OS dependencies. It does not run the compiler, application, help or example command. The JSON field `compiler.compiled` is false and `engine.sha256` is null at this stage. Static checks cover only selected entry files up to 2 MiB each and cannot prove portability.

`check --compile` also runs the compiler and inspects the module's import and export tables without writing HTML. Successful JSON includes the WASM digest, module size, target, and imported functions. Build failures exit with code 2 and `--json` prints an `error` string. The browser still validates and runs the module. Test downloads with real inputs.

`--offline-build` (TOML `offline_build = true`) restricts Go and Cargo dependency retrieval to local caches. Install the language tools and target first. It is separate from HTML delivery via `--offline` or `--compact`. It does not sandbox build scripts or disable their network access. Build commands have a 10-minute limit. The page’s `--timeout` applies to the browser job.

### Limits and redistribution

Only build trusted source. Review embedded resources, macros, environment values, example arguments, compiler diagnostics and third-party notices before sharing. Include the appropriate notices with `--notice FILE`. The starter contains the source needed for the examples and notices for the versions used in our tests.

Preview 1 provides a limited filesystem and streams. Network clients, arbitrary host binaries, native dependencies, interactive terminals and tools relying on subprocesses need other execution paths. Compiled modules must fit in 32 MiB. The named-file input limit is 16 MiB per file and 32 MiB total. Downloaded results share a 16 MiB budget. [Runtime details](cli.md) · [Folder input](workspace.md)

## Infer output paths from a working example

A compiled command can be passed as `py2page build converter.wasm` or `--wasm converter.wasm`. Use `--help-file` with saved help text to identify signatures like `INPUT... OUTPUT_FILE`. For a trusted program, `--adapt` tries an ambiguous file role and proves it by downloading the file from Chromium.

~~~sh
py2page build converter.wasm -s data.csv --adapt \
  -e "converter data.csv ledger.json" -e "converter data.csv summary.txt"
~~~

Both examples must produce their respective files. The same check works with Go, Rust and C/C++ sources. It cannot install a compiler or grant permission to run Cargo build scripts. Set `--output-arg arg2` for a known destination when working without Chromium.

## Reproduce

[Playwright](../tests/inference_browser.py) tested the Chinese compact pages over `file://` in offline Chromium. It compared the displayed arguments, exit status, suggested download name and file bytes against native builds. The [report](cli/source.json) records individual checks. A narrow viewport tested dark mode at 360 px. These are selected tasks on Linux with Go 1.27.5 and Rust 1.101.0. Real phones and other browsers were not tested.

| Sources | Example commands | Matching downloads | Extra input for parsing |
| --- | ---: | ---: | --- |
| go-qrcode `da1b6568686e` | 2 | 3 | Go flags in source |
| gojq 0.12.21 | 4 | 4 | Saved help |
| tomlv 1.6.0 | 2 | 2 | Go flags in source |
| esbuild 0.28.2 | 2 | 2 | Examples |
| yq 4.55.1 | 3 | 5 | Examples |
| go-toml 2.4.3, tomljson | 1 | 1 | Example and stdout name |
| ripgrep 15.2.0, Cargo | 3 | 3 | Saved help |
| bars.rs, local example | 1 | 2 | Example |

The first ripgrep comparison found that captured stdout advertised a terminal, adding file headings. Redirected streams now report non-terminal file metadata. The unchanged commands match. The yq test also checks an invalid expression and replacement input. The Rust test changes a title and color. Separately, **minify 2.25.0** failed during compilation because its dependencies expected unavailable filesystem and terminal APIs (`AtimeNsec` and `SYS_IOCTL`).

For a repeatable run, use the upstream versions in the table, the [older paired fixtures](inference.md#reproduce-the-comparison), and the [test environment](../CONTRIBUTING.md). For each name use `ROOT/source/NAME` for the unpacked project, `ROOT/bin/NAME` for its trusted native executable and `ROOT/notices/NAME.txt` for its notices. Save gojq and rg help in `ROOT/help/NAME.txt`. The chart uses this repository's `examples/commands/bars.rs` directly. Use the same source versions for both builds. Populate module and Cargo caches before running the offline builds. From the checkout run `python tests/inference_browser.py ROOT --source`. This opt-in test runs trusted executables and Cargo builds. To run just the chart, unpack the starter as ROOT and run the following after installing the Rust target.

~~~sh
mkdir -p ROOT/bin
rustc --edition=2021 -O examples/commands/bars.rs -o ROOT/bin/bars
python tests/inference_browser.py ROOT bars --source
~~~

Outputs go in `build/compiled/`. A subset run replaces its report. Published test fixtures in `docs/cli` stay unchanged.

