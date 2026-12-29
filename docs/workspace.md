# Search and process a folder offline

[中文](workspace.zh-CN.md) · [Download ripgrep](try/ripgrep.zip?raw=1) · [Browser checks](cli/workspace.json) · [Other command-line tools](cli.md)

Extract the ZIP and double-click **ripgrep.html** in a recent Chrome or Edge. The first search finds four TODOs across three files. Drop a source folder on the file box, search for a function name and try `*.py` under **File pattern**. Switch views to list paths or count matching lines per file. Click **Search** after changing a filter or view. The selection stays in the page until you clear it, reset the form or close the tab.

![Local folder search with matching lines grouped by path](cli/ripgrep.png)

## Build it

Run from a checkout with Python 3.11+ in a virtual environment.

~~~sh
python -m pip install .
py2page build --tool rg --compact --open
~~~

The wheel includes [ripgrep 15.2.0](https://github.com/BurntSushi/ripgrep/tree/15.2.0) compiled to WebAssembly. This command needs no Rust install, npm, Python runtime download or network after installation. Share just `rg.html`. Use `--language zh` for Chinese.

To focus the page on your own searches, repeat `-e`. Supply a small, public sample if desired.

~~~sh
py2page build --tool rg --compact --sample examples/wasi/greet.go \
  -e 'rg -in main src/' -e 'rg -l main src/' -o find.html
~~~

Here `src/` names the folder inside the app. The builder reads only the named sample. New selections replace the samples. User examples open ready to edit. Only the built-in example runs on open. Omit `-e` for the three preset views and grouped preview.

- The builder reads the matching release's help and binds aliases, short flag clusters and option values to controls. Positional patterns become explicit `-e` values, so `rg .` searches for the regex `.` in the selected tree. The default preset starts with literal matching enabled.
- Each run uses `--no-heading --color=never --no-mmap --threads=1`. The app shows the final argument list under **Command & logs**. A search with no matches (exit 1) has its own empty state. A malformed regex produces an error.
- The grouped preview shows up to 150 lines within the first 64,000 bytes. Literal highlights use exact spelling. Download preserves the original stdout bytes, including path prefixes. Use the raw view for unusual output.
- This build uses the Rust regex engine. PCRE2, child processes, compressed-file helpers, memory mapping and parallel workers are unavailable. The builder rejects known incompatible flags. A parsed option or a working example does not establish compatibility for every combination. Ignore rules depend on the files the browser supplied. Host settings and global ignore files are absent.

## Bring a WASI command

The same browser filesystem works for other WASI Preview 1 commands. To package the stock Go formatter, run the following on a machine with Go installed.

~~~sh
GOOS=wasip1 GOARCH=wasm go build -trimpath -ldflags='-s -w' -o gofmt.wasm cmd/gofmt
gofmt -h > gofmt.txt 2>&1
py2page build --wasm gofmt.wasm --help-file gofmt.txt \
  -e "gofmt -s -w src/" --notice "$(go env GOROOT)/LICENSE" \
  --sample examples/wasi/greet.go --sample examples/wasi/second.go \
  --compact --open
~~~

Select a folder, run with `-w` checked, and download the changed copies. Files are compared by content after execution. Unchanged inputs are omitted. Each run starts from the original selection.

| Example argument | Generated input | Guest receives |
| --- | --- | --- |
| `.` | Files or folder | A temporary root with the selected files |
| `src/` | Files or folder | The same tree under `src/` |
| `@files` | Files or folder | One argument per file, e.g. `./a/main.sh`, `./b/main.sh` |
| No folder argument | Text editor | UTF-8 stdin |

Use `--directory src` to mark a bare positional folder in a local `--wasm` command. If the specified argument is absent, the builder appends it. Add `--stdin` to also show a text editor. Use one folder argument per example and the same input mode across tasks. Repeat `--sample` for public, non-hidden files with different basenames. The builder never recursively reads a project for this input.

[The inventory example](../examples/wasi/inventory.go) demonstrates binary files, nested output, a JSON manifest, stderr and stdout in one run.

~~~sh
GOOS=wasip1 GOARCH=wasm go build -trimpath -ldflags='-s -w' -o inventory.wasm examples/wasi/inventory.go
py2page build --wasm inventory.wasm -e "inventory input/" \
  --notice "$(go env GOROOT)/LICENSE" --stdout summary.txt --compact --open
~~~

## Files and limits

The worker gets a temporary, preopened `/` and an empty environment. Browser-selected files are read in batches of 16. The app does not receive write access to the original directory. Changes and new files become downloads. Deletions are counted, stderr goes to the log and nonempty stdout becomes a file. Multiple outputs also get a ZIP preserving subfolders. Individual downloads use just the basename. No shell runs. The page blocks network connections.

- Up to 1,024 selected files totaling 32 MiB. Each embedded sample may be up to 16 MiB. Guest paths allow at most 32 components, 255 bytes per component and 1,024 UTF-8 bytes total. Empty directories, permissions, symlinks and original timestamps are not reproduced.
- Up to 1,024 generated or changed files. The combined download payload before ZIP compression is capped at 16 MiB. Captured stdout and stderr together have a 16 MiB budget. The virtual filesystem also limits cumulative growth to 32 MiB. Archive names that conflict after Unicode normalization or case folding can fail.
- Text editor input is limited to 1 MiB. Commands must export `_start` and `memory`. Unsupported imports and system calls can fail. The default WASI timeout is 30 seconds. Use `--timeout` for larger jobs. Stop terminates the worker. A subsequent run can reuse the compiled module.
- Only package binaries and samples you trust and may redistribute. A worker cannot guarantee protection from memory exhaustion. Browser folder APIs vary. Choose multiple files if a folder picker is unavailable. This version targets Chromium.

## Measured coverage

[Playwright checks](../tests/workspace_browser.py) opened the actual compact pages via `file://` in offline Chromium 158.0.8127.0. They recorded no HTTP(S) requests or uncaught page errors. [The report](cli/workspace.json) includes arguments, output hashes and reference versions.

| Task | Observed result |
| --- | --- |
| ripgrep 15.2.0 | Ten native comparisons of stdout and exit status, including repeats, Unicode, ignore rules, globs, a regex and a no-match case |
| Search ripgrep's own `crates/` tree | One of those ten checks. 136 files selected, 417 lines from 33 files, 32,462 bytes identical to native output |
| gofmt 1.27.5 and shfmt 3.12.0 | Each returned two byte-identical changed files in a ZIP, omitted one unchanged input and preserved duplicate basenames in distinct directories |
| inventory | Verified a binary copy, an empty file with a Unicode name, JSON, text, logs and rejection of duplicate paths |

The suite also exercises custom flags, reset, invalid regex recovery, individual downloads and a 360-pixel dark layout. Run `python tests/workspace_browser.py` with native `rg` installed and the [browser prerequisites](cli.md#reproduce). Set `RG_SOURCE` to an extracted 15.2.0 source tree for the self-search. Pass `build/wasi` as the optional argument for all three Go cases using the [toolchain layout](cli.md). For a separate load check run `python tools/measure_folder.py rg.html`. It times five searches over 1,024 synthetic files and checks every download against known bytes, excluding initial folder selection and download time.

### Large-folder timing

On one shared Linux runner, the [recorded comparison](cli/folder-timing.json) alternated two builds on the same 1,024 files (27,358,208 bytes) in offline Chromium. The earlier implementation read each file sequentially and compared bytes with a callback. The delivered build batches reads, uses a byte loop and reuses the file list while editing. The median time from clicking Search to the result becoming available was 8,791 ms before and 2,998 ms after. Both builds produced all five expected downloads. The range was wide (1,442–18,911 ms). A separate attempt with concurrent browser sessions hit the 30-second timeout on the earlier build. These figures describe this workload and machine only.

## Release inputs

The wheel ships compressed help, notices and WASM. [The search profile](../src/py2page/ripgrep.py) checks the decompressed SHA-256 digests. The [packaging script](../tools/vendor_rg.py) is for maintainers.

1. Use the [15.2.0 source tarball](https://codeload.github.com/BurntSushi/ripgrep/tar.gz/refs/tags/15.2.0) with SHA-256 `7605249d3eb0d5f170e3414498e3344e26b1e7a147aec518b57090b80036a562`. Use Rust 1.101.0 with the `wasm32-wasip1` target and the checked-in Cargo lockfile. Fetch the locked crates before the offline build.
2. Remap absolute build paths with rustc's `--remap-path-prefix`. We used aliases `registry`, `ripgrep` and `rust` for the vendored crates, source and toolchain. Use `CARGO_PROFILE_RELEASE_LTO=fat CARGO_PROFILE_RELEASE_CODEGEN_UNITS=1 CARGO_PROFILE_RELEASE_OPT_LEVEL=s CARGO_PROFILE_RELEASE_STRIP=true cargo build --locked --offline --release --target wasm32-wasip1 --bin rg`.
3. Save matching native `rg --help`. Gather the [wasi-libc notices](https://github.com/WebAssembly/wasi-libc) listed in the script, replacing directory separators with underscores. With the build toolchain, its copyright inventory and the locked Cargo sources available, run `python tools/vendor_rg.py SOURCE WASI_LICENSE_DIR HELP_FILE`. Review licenses and digest changes before updating the profile.
4. The [WASI shim](cli.md#runtime-provenance) has a host-side correction for UTF-8 argument sizes. ZIP support uses the MIT-licensed [fflate 0.8.2](https://registry.npmjs.org/fflate/-/fflate-0.8.2.tgz) archive with SHA-256 `61fd5061e2fc8e5e3e3129f7f2fec7bd78a313e1bf4becbf1cc1cc9998d141dc`. Re-export only `zipSync` from `esm/browser.js` and bundle with esbuild 0.28.2 using `--bundle --minify --format=iife --global-name=archiveTools`. The builder checks the resulting local digest.
