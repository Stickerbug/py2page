# py2page

**Turn a command-line tool into one HTML file.** Share it with someone who has a browser. They can double-click the file, change inputs and download the result offline. No Python install or server required.

~~~sh
py2page build my_tool.py
~~~

**[Try YAML ↔ JSON · 283 KiB ZIP](docs/try/convert.zip?raw=1)** · [Draw a diagram](docs/try/mermaid.zip?raw=1) · [Try the Python demo](docs/try/palette.zip?raw=1) · [Tested commands](docs/compatibility.md) · [简体中文](README.zh-CN.md)

<picture>
  <source media="(prefers-reduced-motion: reduce)" srcset="docs/demo.png">
  <img src="docs/demo.gif" width="960" alt="The generated form runs palette.py offline. A blue swatch changes the landscape, then Download saves the SVG.">
</picture>

Unzip a demo and open the HTML in Chrome or Edge. The [recording](tools/record_demo.py) shows [palette.py](examples/palette.py) running in offline Chromium with waits shortened.

## Quick start

In a checkout with Python 3.11 or newer, install the builder and create the demo.

~~~sh
python -m pip install .
py2page demo --compact --fast-start --open
~~~

The first build fetches the browser runtime. Send **just `palette.html`**. To start from a [script that reads YAML](examples/restock.py), try `py2page build examples/restock.py -s examples/commands/store.yaml`. Change the stock threshold and download `restock.csv`.

Find a [tested starter](docs/compatibility.md) with `py2page demo --list csv`. Run `py2page demo pysubs2 --open` for a subtitle converter, or `py2page demo pysubs2 --export captions` to get the editable configuration and sample.

## Already have a command?

Use a working invocation as the starting form. The file becomes replaceable, `1s` becomes a number in seconds and `vtt` becomes a format menu.

~~~sh
py2page build --package pysubs2==1.9.1 \
  -e "pysubs2 --shift 1s --to vtt coast.srt" \
  -s examples/coast.srt -o captions.html
~~~

Repeat `-e` to add tasks to the same page. Use `--more-options` to offer extra settings or `--compact` for a smaller offline file. [Try three CSV tasks](docs/tasks.md) with `py2page demo --tasks --open`.

<p>
  <a href="examples/subtitles.toml"><img width="49%" src="docs/subtitles.png" alt="Shift and convert SRT captions"></a>
  <a href="examples/spreadsheet.toml"><img width="49%" src="docs/spreadsheet.png" alt="Choose a worksheet and download CSV"></a>
</p>

## Pick a starting point

| Start with | Build from the checkout |
| --- | --- |
| [A project with modules, assets and folders](examples/folder-report) | `py2page build -c examples/folder-report/page.toml` |
| [A PyPI tool](examples/spreadsheet.toml) | `py2page build -c examples/spreadsheet.toml` |
| [JavaScript, TypeScript or npm](docs/projects.md#javascript-typescript-and-npm) | `py2page demo --convert --compact` |
| [WASI](docs/inference.md), [Go or Rust](docs/source.md), [C or C++](docs/c.md) | `py2page build examples/wasi/inventory.go -e "inventory input/"` |
| [Mermaid, Tailwind CSS or Biome](docs/web-tools.md) | `py2page build --tool mmdc --compact` |
| [Several tools in one file](docs/toolbox.md) | `py2page bundle --demo pysubs2 --demo marked --tool jq -o toolkit.html` |

JavaScript builds need `python -m pip install ".[js]"` and Node.js 20+ on the builder. Compiled languages require a compatible toolchain. [Git](docs/repository.md), [GitHub](docs/github.md) and [media](docs/browser-media.md) have dedicated browser workflows with their own limits.

[Try one HTML with five languages (1.49 MiB ZIP)](docs/try/mixed-en.zip?raw=1) · [See the single configuration](examples/mixed.toml). Draw a landscape with C, plot a CSV with Rust, inventory a folder with Go, total shipments with TypeScript or convert YAML with JavaScript.

## Test the result

`check` inspects the project. Add `--verify` to run a trusted example in offline Chromium and check the actual download.

~~~sh
python -m pip install ".[verify]"
python -m playwright install chromium
py2page build -c examples/subtitles.toml --verify --expect-file coast.vtt --expect "00:00:02.000"
~~~

`--adapt` runs a Python or JavaScript example and can retry common dependency, runtime and output-path problems. [See which commands passed directly](docs/compatibility.md), which required changes and which failed. A pass covers that task, version and input only.

Use public sample data. The page contains the program, arguments, bundled dependencies and samples. Review redistribution rights and run HTML only from authors you trust. Native executables, desktop interfaces and network services often need a different approach.

[Recipes](docs/projects.md) · [Guide](docs/guide.md) · [Gallery](docs/gallery.md) · [CI and agents](docs/automation.md) · [Design](docs/design.md) · [Contributing](CONTRIBUTING.md) · [MIT](LICENSE) · [Notices](docs/notices.md)
