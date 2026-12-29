# Browser libraries and corresponding source

An HTML page for a plain Python script includes no extra graphics stack. On the default Pyodide 314.0.8 target, **the resolved dependencies decide what travels**. You do not need to install the compilers below to build an app.

| When the command needs… | What runs locally | Boundary |
| --- | --- | --- |
| tsc | [Microsoft's WASI compiler](#typescript) | One-shot offline compilation, including project folders |
| nb-clean / csvtotable | [Rust and Go commands compiled for WASI](#offline-commands) | Local files, no Git filters or servers |
| WeasyPrint | Its original Python HTML/CSS renderer and a PangoFT2 text stack | In-memory fonts. No host fonts or remote images. Verify page breaks and writing systems. |
| cairocffi, including CairoSVG | Cairo 1.18.6 with pixman and PNG support | Built-in vector font only. Prefer paths for artwork with lettering. |
| Compiled Python modules | A matching upstream browser wheel or an exact [prebuilt port](../src/py2page/ports.py) | An import can work even when a specific command needs threads, a device or an external program. |
| Brotli in a JS command | A separate [Brotli 1.2.1 build](../tools/build_brotli.py) for Node-compatible compression | Selected at link time. Independent of the Python extension. |

Use `py2page check --package weasyprint==70.0 --json` to inspect the resolved packages, libraries and warnings. Supply a representative HTML sample if the document contains non-Latin text. Chinese interfaces and UTF-8 samples containing Han or kana within the first 48 KiB select Droid Sans Fallback in addition to DejaVu Sans regular and bold. Force it with `--cjk-font`, omit with `--no-cjk-font`, or use the Boolean `cjk_font` in TOML. The choice applies at build time. Test actual glyphs, including any characters added later. Coverage is incomplete, particularly for Korean and emoji.

## Previewing PDFs

[PDF.js 6.5.438](https://www.npmjs.com/package/pdfjs-dist/v/6.5.438) runs separately from the CLI. It receives a copy of the selected file. A short-lived worker loads the unmodified, pinned parser and display modules over Blob URLs, uses `OffscreenCanvas` and returns a raster. A one-page preview shuts down immediately after drawing. Switching files or resetting the app stops the previous viewer. Multiple PDF tools share one viewer payload.

Only explicit PDF file fields, a PDF console-output path or the layout dependency enable it automatically. Use `--pdf-preview` to opt in and `--no-pdf-preview` to opt out. The [sample app](../examples/documents/page.toml) adds about 0.67 MiB for the viewer. These assets stay out of ordinary apps. The viewer skips files above 16 MiB, allows 15 seconds per page and limits the longest rendered side to 1,920 pixels. No PDF actions, interactive forms or annotation layers are run. No remote fonts, color profiles or optional codecs are fetched. Unsupported documents may show incomplete text or images. Download remains independent of rendering, including after a password prompt or parse error.

To refresh the existing assets, download `pdfjs-dist-6.5.438.tgz` from the [registry](https://registry.npmjs.org/pdfjs-dist/-/pdfjs-dist-6.5.438.tgz), install the checkout in editable mode and run `python tools/vendor_pdfjs.py pdfjs-dist-6.5.438.tgz`. The [vendor script](../tools/vendor_pdfjs.py) checks the archive's SHA-512 and each module's SHA-256. Test both [PDF input](../tests/javascript_browser.py) and [paginated output](../tests/project_browser.py) before changing the version.

### Documents with embedded data

- An `.ipynb` input or output includes a small text viewer for v4 notebooks up to 2 MiB. Compare the input and cleaned output, or switch to the raw JSON preview. The viewer shows up to 32 cells and four plain outputs per cell. It never executes notebook code. [Try the Chinese example](try/clean-zh.zip?raw=1).
- An HTML preview rebuilds a subset of the first 64,000 bytes using text nodes. A single empty table can also display a JSON matrix from a single unambiguous `application/json` data block. Headers and rows must be scalar values in a rectangular grid. The preview caps this view at 100 rows and 30 columns. [Try a CSV conversion](try/books-zh.zip?raw=1), then download the HTML to use search and sorting. The downloaded program output may contain active code. Only open trusted reports.

## What is pinned

- The Python ports match **both** the source archive hash advertised for a non-yanked release and the exact target ABI. The builder verifies the decoded wheel's hash as well. The page manifest records `browserPort`, `sourceSha256` and `sha256`. There is no compiler fallback on the user's machine.
- C and C++ extensions include Brotli, google-re2, inflate64, libsass, pybcj, pyinstrument, pyppmd, skia-pathops, turbohtml and zopfli. The pyppmd port raises `NotImplementedError` before starting the native PPMd decoder threads. Use the default LZMA2 method for 7z files. Measurements from pyinstrument describe browser execution.
- Rust ports include aihist, fast5ever, mdhtml, deptry, libcst, pipdeptree, pyproject-fmt, regress and watchfiles. Use one-shot commands. A host file watcher is unavailable. A dependency tree describes packages in the virtual environment.
- `--task-only` can also compare two small platform wheels of one indirect dependency. Both must declare pure Python and agree on the files and metadata after ignoring the platform tag and RECORD. Native binaries are excluded. Inspect `comparedSha256` and the warnings, then test the chosen task.
- The layout module combines PangoFT2 1.56.3, GLib 2.84.4, FriBidi 1.0.16, fontconfig, FreeType, HarfBuzz, Expat, PCRE2 and zlib. The [exact inputs](../tools/layout/sources.json), [patch](../tools/layout/wasm.patch) and [export list](../tools/layout/exports.txt) document synchronous font loading and typed WebAssembly callbacks. [The guest bindings](../src/py2page/web/layout.py) map six library names to a single dynamic module so that all callers see the same GLib type registry.
- DejaVu Sans 2.37 is from Debian `fonts-dejavu-core` 2.37-8. [DroidSansFallbackFull.ttf](https://deb.debian.org/debian/pool/main/f/fonts-android/fonts-android_8.1.0r7.orig.tar.gz) is from the Android fonts 8.1.0r7 source archive, SHA-256 `5cb12904eb8fefd17fd820f7ca2ca175a6136269a5d65ca92bf334d7feb9cea0`. Font files are unmodified, compressed using Zstandard level 18. [Hashes](../src/py2page/libraries.py) refer to the uncompressed files.

## Rebuilding and modifying a port

Use an isolated Linux build machine. Upstream build tools, Meson configuration, Rust build scripts and proc macros may run native code. Keep the maintainer build separate from the normal packaging CLI. Install Python 3.12 with `zstandard`, Zig 0.16.0, GCC, pkg-config, patch, Meson 1.10.1, Ninja 1.13 and gperf 3.1. Store the requested archives under their listed filenames in `sources/`. These recipes check input hashes before extraction.

~~~sh
python tools/build_cairo.py --sources
python tools/build_ports.py --sources
cat tools/layout/sources.json
mkdir -p src/py2page/vendor src/py2page/licenses
python tools/build_layout.py /path/to/zig sources
python tools/build_cairo.py /path/to/zig sources
python tools/build_ports.py /path/to/zig sources pybcj inflate64 pyppmd
~~~

For google-re2 the [binding recipe](../tools/build_re2.py) selects Abseil's standalone stack handling and routes diagnostics to stderr. Download the listed Abseil, RE2 and pybind11 inputs, then add `google_re2` to the build command. For all ten C and C++ extensions, obtain the remaining source distributions on the list, then omit the three names from the last command. For the separate JavaScript Brotli module use `python tools/build_brotli.py /path/to/zig sources/brotli-1.2.1.tar.gz`. The C toolchain uses Emscripten 5.0.3 headers and Pyodide's unmodified cross-build environment for CPython 3.14.2.

For PyO3 use x86-64 Linux Rust 1.101.0 with `rust-lld` and Cargo. Run `python tools/build_rust_port.py sources --sources` for the target standard library and distribution hashes. Fetch the corresponding sdists from PyPI, then run the same command again for the locked crate list. For deptry, save the pinned Ruff source tree as `ruff-e4c7f357777a2fdd34dbe6a98b1b7d3e7488f675.tar.gz`. Place each `.crate` in the same directory and run `python tools/build_rust_port.py sources`. Cargo uses a temporary local source directory in offline mode. Check the license files included in each wheel, including the [purl](../src/py2page/licenses/purl.txt), [quote-use](../src/py2page/licenses/quote-use.txt) and [Ruff](../src/py2page/licenses/ruff-crates.txt) workspace notices.

The notebook and Markdown commands use two sets of exact wheels. Use `--only mdhtml` to rebuild both versions, or `--only mdhtml-0.2.5` to select one. For aihist 0.1.14 also install the `patch` command. Its [offline patch](../tools/ports/aihist-0.1.14.patch) removes the native HTTP client and thread executor, keeps data URLs and filesystem reads, and returns an error on HTTP(S). The 0.3.1 build needs no patch. Both sets rebuilt with identical wheel and compressed asset digests in this environment.

The full-page `md2html` check used mdhtml 0.2.5 and `md2html notes.md --out report.html --hl off --toc`. Version 0.1.55 still needs fastpylight for a styled page. Only its `--hl off --fragment` path was verified. The nbdev cleaning task does not use the optional syntax highlighter or the Pagefind executable.

To use changes, work in an editable checkout. Make a copy of the upstream archive or apply your patch after verification in the recipe. Update any changed input hashes explicitly. Update the digest of the rebuilt, uncompressed module in `libraries.py` or the uncompressed wheel in `ports.py`, then rebuild the page. You can also pass an ABI-matched replacement dependency using `--wheel path/to/file.whl`. Keep your source edits with the binaries. Test the actual browser download, including unsupported inputs. The helper scripts do not sign or publish builds.

## Offline commands

Both commands work with the installed wheel, including on a build machine without Internet access.

~~~sh
py2page build --tool nb-clean --compact --more-options -o clean.html
py2page build --tool csvtotable --compact -o table.html
~~~

- **nb-clean 6.0.0** runs `clean` and `check` on uploaded notebook copies. With `--more-options`, try preserving cell output on a second run. The [filesystem patch](../tools/commands/nb-clean.patch) skips host permission checks and symlink resolution. Git filter installation needs a real repository.
- **csvtotable 3.2.0** builds a searchable, sortable HTML table. `--serve` needs a listening socket and is unavailable. Downloaded reports can contain JavaScript. Only open reports whose input and options you trust.
- A matching pinned `--package` example with `--adapt` can retry using the [same release compiled here](../src/py2page/wasi_ports.py). Each retry must pass the browser checks. These commands do not start Pyodide. Unrelated apps include neither command.

### Rebuild these two commands

Use the [maintainer recipe](../tools/build_wasi_ports.py) in an isolated Linux environment with Rust 1.101.0 (`wasm32-wasip1` and the standard library copyright inventory), Go 1.27.5, esbuild 0.28.2, `patch` and the builder dependencies.

1. Create a `sources` directory. Run `python tools/build_wasi_ports.py sources --sources` and save each indicated archive by filename. Run it a second time for the transitive Rust and frontend inputs. Verify each listed SHA-256 or npm SHA-512 value. The CLI archives provide Cargo.lock, bun.lock and go.sum.
2. In a separate unpacking of the verified csvtotable Go source, run `go mod download` to fill GOMODCACHE. Use the same cache when building. Gather [the WASI license texts](workspace.md) in `wasi-licenses` with the filenames in [wasi_licenses](../tools/vendor_rg.py).
3. In the checkout, run `python tools/build_wasi_ports.py sources --wasi-licenses wasi-licenses`. The build uses offline Cargo and Go resolution, bundles the table frontend and stores each module, its [saved help](../tools/commands) and notices separately. Use `--only nb-clean` or `--only csvtotable` to select one.
4. Compare the uncompressed digests with the registry. To update a release, capture `nb-clean clean --help` or `csvtotable --help` from the new build, review its licenses and patch, refresh the hashes, and run `python tests/project_browser.py`. The offline tests search the downloaded table and check notebook contents after toggling a switch.

### TypeScript

`--tool tsc` downloads the [experimental 7.1.2 compiler](https://www.npmjs.com/package/@typescript/typescript-wasip1-wasm/v/7.1.2) on demand. The [registry](../src/py2page/wasi_ports.py) pins the npm archive, WebAssembly module, compiler notices and option sheet separately. A generated page runs without Node.js, the network or access to the builder. Its working folder contains copies of selected files. For the [two-task example](../tools/build_gallery.py), the compact page is about 13 MiB. Other tools do not embed the compiler.

To refresh the [reviewed option sheet](../tools/commands/tsc.help), capture `tsc --all > all.txt` from the English Linux x64 release and use the [same source revision](https://github.com/microsoft/TypeScript/tree/715a8bf8d11b6ffac48be74167ea8caefa09e7a7). The [source archive](https://codeload.github.com/microsoft/TypeScript/tar.gz/715a8bf8d11b6ffac48be74167ea8caefa09e7a7) has SHA-256 `b99296e570919e70675a3bfbf3379fa0a69399c99ff89841e58342eeda6de5e4`. Run `python tools/typescript_options.py all.txt path/to/tsc/internal/tsoptions/declarations_generated.go`. Both inputs are checked. This step normalizes flags, joins type information and omits options for long-running services or external processes. The shipped compiler is unmodified.

## Before redistributing

The builder's MIT license covers its own code. Review [distribution notes](notices.md), upstream licenses, bundled notices and the specific packages included in your app. [Cairo 1.18.6 source](https://deb.debian.org/debian/pool/main/c/cairo/cairo_1.18.6.orig.tar.xz) uses the MPL 1.1 option. The dynamic text module includes LGPL components, as do selected 7z extensions. Changes dated 2026-12-29 are recorded with the sources and notices. Recipients may modify or replace those libraries and reverse engineer for debugging such modifications. No warranty is provided.

The [corresponding source archives](../tools/upstream) for GLib, FriBidi, Pango, pybcj, inflate64 and pyppmd are included in the source checkout. Their changes are in the build scripts and `tools/layout/wasm.patch`. These archives are excluded from the wheel and generated pages. Copy them to `sources/` alongside the other pinned inputs to rebuild.

Supply the matching source and rebuild materials with distributions that require them. From the exact source checkout and archive directory, run the following command and provide the resulting file beside the distribution.

~~~sh
python tools/port_sources.py sources -o port-sources.zip
~~~

The archive covers the layout, Cairo and three Python archive extensions above. It includes their upstream code, headers, build scripts, patches and `sha256.json`. It excludes compiler binaries, unrelated Python packages, fonts and project data. Preserve any other source and license obligations separately, including those of your command and its dependencies.
