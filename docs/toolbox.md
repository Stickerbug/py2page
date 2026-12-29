# Share several tools in one offline HTML file

[简体中文](toolbox.zh-CN.md) · [Single-tool guide](projects.md) · [Sizes and delivery](delivery.md)

Give a teammate one file for converting subtitles, rendering Markdown and querying JSON. The first tool uses Python, the second JavaScript and the third WebAssembly. Switch in the top bar. Only the selected tool starts.

~~~sh
python -m pip install ".[js,verify]"
python -m playwright install chromium
py2page bundle --demo pysubs2 --demo marked --tool jq --verify --task all --zip -o toolkit.html
~~~

Use a checkout with Python 3.11+ and Node.js 20+. A cold build needs registry access. Send `toolkit.html` or its ZIP. Extract the ZIP before opening the HTML. The recipient needs only a browser.

![Running a tool from the combined offline page](cli/toolbox-en.png)

## Try a smaller file

[Download three text tools (847 KiB ZIP)](try/text-tools-en.zip?raw=1). Extract the file and open `text-tools-en.html`. Convert YAML and JSON in either direction, turn Markdown into HTML, or query JSON with jq. This collection uses JavaScript and WebAssembly. It needs a Python interpreter only on the build machine.

~~~sh
py2page bundle examples/javascript/convert/page.toml examples/javascript/markdown.toml \
  --tool jq --language en --compact --zip --verify --task all -o text-tools-en.html
~~~

The [measured file](cli/text-tools-en.json) is 1,188,397 bytes or 867,332 bytes in a ZIP. Six tasks matched the standalone downloads. Reproduce the comparison with `python tools/build_toolbox.py --text-only --language en`.

## Choose the tools

- Use `py2page demo --list csv` to search [tested starters](compatibility.md). Repeat `--demo NAME` for as many as you need. A starter includes its pinned command, settings and sample.
- Put your own scripts, `.wasm` commands or app TOMLs on the command line. Use TOML to specify inputs and examples for individual tools. Pass explicit files to control menu order. File arguments come first, followed by demos and then `--tool` entries.
- Use `--language zh` for the Chinese interface. Translate your custom labels in TOML. The menu supports up to 64 tools. The [folder rules](delivery.md#put-several-tools-in-one-file) apply to directories.
- If the **same** program does several things, [repeat `-e`](tasks.md) in a single build to create task tabs. Compatible tasks can share inputs. Switching tools reloads the document and clears the current session. Save any downloads first.

~~~sh
py2page bundle examples/tasks/table.toml examples/sql.toml --tool sqlite3 --tool rg --compact --json -o data.html
~~~

Find the IDs under `tools` in the JSON output. Opening `data.html#sqlite3` selects SQLite directly. With a mixed toolbox, the browser reads the menu and the selected tool's assets. The whole file is still present on disk. Identical embedded payloads are stored once. Different Python versions can coexist offline, with a separate runtime per version.

## One configuration for several programs

[Try five languages in one HTML](try/mixed-en.zip?raw=1) · [View the manifest](../examples/mixed.toml) · [Download evidence](cli/mixed-en.json)

Write an ordered `[tools.NAME]` table per program. For example, put the following in `examples/tools.toml` in a checkout. Run `py2page bundle examples/tools.toml --verify --task all -o data.html`. This example only needs Python and the verification extra.

~~~toml
[tools.captions]
package = "pysubs2==1.9.1"
example = "pysubs2 --shift 1s --to vtt coast.srt"
sample = "coast.srt"

[tools.query]
tool = "jq"
~~~

Each entry accepts a single source (`script`, `package`, `installed`, `npm`, `tool` or `wasm`) and the corresponding [app options](guide.md#configuration). Use `examples` for multiple tasks. Names become URL fragments, for example `data.html#query`. Use 1–64 characters, beginning with a lowercase ASCII letter or digit. The rest may include underscores and hyphens. Paths stay inside the manifest directory. Pass the file itself to `bundle`. A directory scan deliberately skips multi-tool manifests. Choose packaging options on the CLI. Use `--json` to inspect each tool’s compiler and warnings.

The full example compiles C, Rust and Go to WASI, then bundles a local TypeScript file and an npm package. On the build machine, install Node.js 20+, [Go and Rust with the WASI target](source.md), and [Zig 0.16.0](c.md). In the same virtual environment, run the following commands after installing Chromium.

~~~sh
python -m pip install ".[c,js,verify]"
py2page bundle examples/mixed.toml --language en --compact --verify --task all --zip -o mixed-en.html
~~~

The six tasks produced nine files. The wallpaper, chart, inventory and shipment results matched native C, Rust, Go and Node.js runs byte for byte. The two conversion downloads matched the standalone yamljs app. The comparison covers the sample inputs only.

![Wallpaper rendered locally by the C command in the five-language example](cli/mixed-en.png)

## Check downloads

~~~sh
py2page verify toolkit.html --tool npm-marked --expect "<h1>Offline</h1>"
py2page verify toolkit.html --all-tools --task all --json
~~~

`bundle --verify` checks the first task of each tool unless `--task all` is specified. It uses the installed catalog's expected exit code and filename for unmodified demo samples. Later checks of an arbitrary HTML file default to exit zero. For a diagnostic tool, supply its expected code, such as `--exit-code 1`. Add a content or digest assertion for each result you want to validate. Use trusted tools and public samples. Every recipient can inspect every component's code and data.

## Ten tools, measured

[The comparison script](../tools/build_toolbox.py) builds YAML ↔ JSON, subtitles, Excel, CSV, SQL, Markdown, a palette generator, jq, SQLite and ripgrep. It builds the tools individually and together with the same settings. For each language it runs 18 tasks in offline Chromium and compares exit codes, download paths and SHA-256 digests. The ZIP must contain exactly the tested HTML. Reproduce it with `python tools/build_toolbox.py --language en`. The files land under `build/toolboxes/`.

| Version | Separate HTML files | Single HTML | Single ZIP | Matching tasks |
| --- | ---: | ---: | ---: | ---: |
| [English](cli/toolbox-en.json) | 40,327,221 | 10,164,223 | 8,084,825 | 18/18 |
| [Chinese](cli/toolbox-zh.json) | 40,328,110 | 10,165,148 | 8,086,529 | 18/18 |

Sizes are in bytes. Both builds use Compact with precompiled Python startup modules. Combining tools that share a large runtime saves the most space. A single tool can still be smaller and faster to open on its own.

## Boundaries

Mixed toolboxes work with `--compact` (the default) or `--offline`. Lite is for Python collections that use one interpreter version. Remote repository clients, API clients, media pages and tools that use `--js-codegen` require separate pages. Browser storage, memory and downloads remain subject to browser policy. A separate worker clears execution state between sessions, but tools sharing a document are not a security boundary.
