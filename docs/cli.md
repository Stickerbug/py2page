# Beyond Python

[中文](cli.zh-CN.md) · [Try jq offline](try/jq.zip?raw=1) · [Command checks](cli/help-audit.json) · [Runtime checks](cli/parity.json) · [WASI checks](cli/wasi.json) · [Folder search and batch processing](workspace.md)

[Run SQLite, Pandoc, FFmpeg or ImageMagick offline](files.md) with selected file commands, embedded samples and task-specific previews.

For a JavaScript or TypeScript file, a package with a bin command or a published npm CLI, start with the [JavaScript guide](projects.md#javascript-typescript-and-npm). [See tested versions and sample inputs](compatibility.md).

Choose the kind of page you need.

| What you have | Command | What opens |
| --- | --- | --- |
| Python source or a supported wheel | `py2page build script.py` | An app running Python locally |
| A small Git repository | `py2page build --tool git-repo` | [Offline staging, commits, history and branches](repository.md) |
| Selected files from a GitHub branch | `py2page build --tool github` | [Edit files and publish one commit](github.md) |
| A GitHub repository or JSON API | `py2page build --tool gh` | [A REST client with explicit remote writes](repository.md) |
| Two or three local text files | `py2page build --tool git --compact` | [Git patch or three-way merge](complex.md) |
| A SQLite database | `py2page build --tool sqlite3 --compact` | [A read-only query and export app](files.md) |
| A supported text engine | `py2page build --tool jq --compact` | An app with one embedded engine |
| A folder you want to search | `py2page build --tool rg --compact` | An app running ripgrep in memory |
| A WASI Preview 1 binary | `py2page build --wasm filter.wasm` | [A runnable form with text, files or a folder](inference.md) |
| Plain-text help in any language runtime | `py2page commands --program rg --help-file rg.txt` | An editor for copying commands to a terminal |

## Local apps

~~~sh
python -m pip install .
py2page build --tool jq -e "jq -r '.[] | .name'" --sample people.json
py2page build --tool esbuild -e "esbuild --loader=ts --minify" --compact
py2page build --tool ruff --compact --open
~~~

Supply a public UTF-8 file for `people.json`, or omit `--sample`. Omit `-e` for built-in tasks and sample data. Only the built-in examples run automatically on open. Repeat `-e` to create tabs. Use `--language zh` for Chinese controls and `--stdout filename` to name the result. The shell in these examples uses POSIX quoting. The generated page passes an argument array directly to its worker. No shell receives the input.

![A single esbuild page with TypeScript input, task tabs and a downloadable JavaScript result](cli/esbuild.png)

The wheel includes ripgrep. For jq, esbuild and Ruff, the builder fetches pinned npm archives once and verifies SHA-256 on both download and cache reads. No npm installation or package lifecycle scripts are needed. Offline and compact modes use the same engine. Compact uses Zstandard and Base85, with a slower first build. There is no Python runtime inside these pages.

| Engine and tested reference | Interface | Compact HTML | Comparisons |
| --- | --- | ---: | ---: |
| jq 1.8.2 | Community `jq-wasm` 3.0.0-jq-1.8.2, raw CLI call | 0.64 MiB | 9 byte comparisons |
| esbuild 0.28.2 | Official Go CLI, single stdin transform | 3.61 MiB | 6 byte comparisons |
| Ruff 0.17.8 | Official Rust Workspace API, format and check | 3.54 MiB | 4 byte comparisons, 1 diagnostic comparison |
| gofmt, Go 1.27.5 | Local WASI command | 1.47 MiB | 2 byte comparisons |
| shfmt 3.12.0 | Local WASI command | 1.76 MiB | 2 byte comparisons |

Counts include repeat runs and edits. One jq case built a separate page with `--arg` and a custom sample. The sizes describe the default compact demos. Playwright opened `file://` in offline Chromium 158.0.8127.0, captured downloads and checked for HTTP(S) requests. No such requests were observed. The suite also checks file replacement, invalid input, cancellation, narrow screens and the return code for findings. These checks cover selected tasks only.

- jq accepts one final filter, with options before it. Parenthesize filters starting with a minus sign. The builder removes two `trim()` calls from the pinned JS wrapper so raw output preserves leading spaces and the final newline. The compiled jq binary is unchanged.
- esbuild takes JS, TS, JSX, TSX, CSS, JSON or text via stdin. Output is displayed as data. There is no project tree, dependency resolution, watch or serve mode.
- Ruff loads a fresh isolated workspace. Its check output is a compact diagnostic schema sorted by position. The comparison covers code, message, start and end location, and exit status. It excludes native JSON fields such as suggested fixes. No project configuration discovery or file rewriting.
- `py2page check --tool ruff --json` shows the supported controls. Options without an implementation are rejected at build time. An accepted combination can still produce a runtime error.

For ripgrep and multi-file Go programs, see [folder apps, tests and release inputs](workspace.md).

## Bring a WASI command

For example, from the repository root with a recent Go toolchain installed, build the stock Go formatter and capture its public help separately.

~~~sh
GOOS=wasip1 GOARCH=wasm go build -trimpath -ldflags='-s -w' -o gofmt.wasm cmd/gofmt
gofmt -h > gofmt.txt 2>&1
py2page build --wasm gofmt.wasm --help-file gofmt.txt -e "gofmt -s" \
  --sample examples/wasi/greet.go --stdout formatted.go \
  --notice "$(go env GOROOT)/LICENSE" --compact --open
~~~

The generated page reads text, applies the chosen arguments and offers the raw stdout bytes for download. `--program` overrides the filename stem. With no declarations, py2page infers common options from the examples. Supply `--help-file` to check spellings and value counts against the parsed declarations. [Examples with files, queries and export formats](inference.md). The generator exposes options in the examples and leaves other flags out. There is no project-specific JS or special branch for either Go formatter.

`--wasm` accepts a core module up to 32 MiB with a Preview 1 command entry point. Build-time inspection checks the file header and digest. The worker checks imports and exports with the browser's WebAssembly APIs. It supplies only functions from `wasi_snapshot_preview1` and requires `_start` and exported `memory`. The command receives an empty environment and one preopened in-memory root. No host paths are mounted. The host implements a subset of WASI. Unsupported calls may fail even when a module loads. Native executables, browser glue from arbitrary packages, WASI components, interactive terminals, servers and local shell pipelines require other hosts.

The source editor accepts UTF-8 text up to 1 MiB and normalizes line endings. The result handoff caps stdout at 16 MiB. The default timeout for a local module is 30 seconds, or 120 seconds for modules of at least 12 MiB. Stop terminates the worker. Each run gets a fresh instance. A compiled module may be reused when the browser supports it. These limits cannot prevent all memory exhaustion during execution. Only distribute trusted binaries and public help, samples and notices. Review redistribution terms and supply complete notices with `--notice`.

## Measure command fidelity separately

~~~sh
rg --help > rg.txt
py2page commands --program rg --help-file rg.txt \
  -e "rg -in --hidden -g '*.py' 'Hello World' src" \
  -e "rg -C3 --color=never --json -- 'a-b' ." --open
~~~

Use a command you trust when saving help. py2page reads the text without launching the target. Choose one specific subcommand such as `--program "docker run"`. You can search, add options and append positional arguments even without examples. Review sensitive values manually. Recognized sensitive switches are redacted, but arbitrary positionals, descriptions and defaults can still contain private data.

Repeat `--help-file` for relevant additional documentation. Earlier declarations take precedence. Conflicts appear in About and under `inspection.ambiguous` in `--json`. A small public file of corrected signatures can precede a longer help file.

~~~sh
ffmpeg -hide_banner -h long > common.txt 2>&1
ffmpeg -hide_banner -h encoder=libx264 > encoder.txt 2>&1
py2page commands --program ffmpeg --help-file common.txt --help-file encoder.txt \
  -e "ffmpeg -i demo.mp4 -c:v libx264 -crf 23 output.mp4"
~~~

[Initial run](cli/first-pass.json) and [latest run](cli/help-audit.json) cover 18 scopes and 37 example commands. The version for the jq help test is 1.7. The separate execution suite used 1.8.2. In the latest report, replace the two entries in `scopes` with the corresponding `extended` entries to count supplemental help once.

| Evidence used | Exact argv round trips | Matching sampled option signatures |
| --- | ---: | ---: |
| First run | 33/37 | 347/361 |
| One help text per scope after fixing Wget column detection | 34/37 | 348/361 |
| Additional Git diff and libx264 help | 37/37 | 359/361 |

The full public declarations in `rg --help` (104), `docker run --help` (99) and `ruff check --help` (41) were transcribed manually. All matched with no extra option records. The other 15 scopes use samples. Each signature checks alias grouping and the number of required or optional values. The browser test compares the displayed command, parsed with `shlex.split`, with the original argv. It also adds a searched parameter and edits positional inputs in the ripgrep page. No copied command runs during this test.

Git's short help inside a repository omits several diff options. Supplementing it with `git diff --no-index -h` provided the missing declarations. FFmpeg long help omits encoder-specific `-crf` and misrepresents `-hide_banner` as a value-taking option. `-threads` is absent from the selected texts. The latter two remain mismatches. The parser was initially held back from curl, Wget and ffprobe. Wget exposed a seven-column indentation issue and became a regression case. The final score is a development-set measurement. It does not measure all defaults, conflicts, path semantics, flag ordering rules or execution support.

## Reproduce

- Run `python -m unittest discover -s tests` for local tests. Browser scripts need `python -m pip install '.[test]'` and `python -m playwright install chromium`. Set `CHROME` to use a local Chromium executable.
- `python tests/engines.py` compares against the three installed reference binaries. Set `JQ`, `ESBUILD` and `RUFF` to point to matching versions. The jq Linux x86-64 binary was checked against its upstream release digest.
- `python tests/large_cli.py` runs only the version and help commands listed in the test. Install those tools first. For Git, run inside a checkout. Set `PRETTIER` or `ESBUILD` for nonstandard executable locations. The checked-in fixtures are specific to the versions in the report.
- `python tests/wasi_browser.py build/wasi` expects the Go SDK in `build/wasi/go`, `gofmt.wasm` built as above, and native and WASI builds of `mvdan.cc/sh/v3/cmd/shfmt@v3.12.0` in `build/wasi/gopath/bin` and its `wasip1_wasm` subfolder. Set `GOPATH` to the absolute path of that gopath directory and use `go install`, then `GOOS=wasip1 GOARCH=wasm go install -trimpath -ldflags='-s -w'` with that package. Place combined Go, shfmt and dependency licenses in `build/wasi/shfmt-notices.txt`. Standalone app users need none of those tools.

## Runtime provenance

Pinned module URLs and archive digests live in [engines.py](../src/py2page/engines.py). The UI lists embedded notices. [browser_wasi_shim](https://github.com/bjorn3/browser_wasi_shim) 0.4.2 uses the MIT option. The npm archive SHA-256 is `9c0281520d0e99f027ec7c1c79b4036c0f8168ed9bf98aba19db4737a1333782`. The local host bundle re-exports `WASI, OpenFile, File, ConsoleStdout, PreopenDirectory, Directory` from its `dist/index.js` using esbuild 0.28.2 with `--bundle --minify --format=esm`. Its digest is checked in [wasi.py](../src/py2page/wasi.py). No host directory is mounted.

