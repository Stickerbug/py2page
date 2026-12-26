# py2page

**Turn a Python CLI into one offline HTML file.** Anyone can double-click it and run your tool in a browser. No Python install, server or file uploads.

**[Download demo](docs/try/palette.zip?raw=1)** · [Quick start](#quick-start) · [palette.py](examples/palette.py) · [中文](README.zh-CN.md)

<p>
<picture>
  <source media="(prefers-reduced-motion: reduce)" srcset="docs/demo.png">
  <img src="docs/demo.gif" width="960" alt="The generated page runs palette.py offline. Changing orange to blue redraws the landscape and the user downloads palette.svg.">
</picture>
</p>

Unzip the 6.2 MiB demo and open **palette.html** in Chrome or Edge. Pick a color, click **Create palette**, then **Download**. [Offline recording](tools/record_demo.py) with waits shortened. [Still image](docs/demo.png).

## Quick start

With [uv](https://docs.astral.sh/uv/) and Git, try the demo from any empty folder.

~~~sh
uvx --from git+https://github.com/Stickerbug/py2page py2page demo --open
~~~

Or install from the repository root in a Python 3.11+ virtual environment.

~~~sh
python -m pip install .
py2page demo --open
~~~

The first build downloads Python for the browser. After that, **share just the HTML**. If a browser doesn't open, double-click `palette.html` in the current directory.

### Start with a script

~~~sh
py2page build examples/palette.py --open
~~~

Run this from the repository root after installation, or replace `examples/palette.py` with your own script. py2page reads ordinary `argparse` calls to create the form. [This script](examples/palette.py) uses only the standard library. The [demo configuration](examples/palette.toml) adds custom labels and runs the first example on open.

### Start with a command you already use

~~~sh
py2page build --package pysubs2==1.9.1 --example "pysubs2 --shift 1s --to vtt coast.srt" --sample examples/coast.srt --open
~~~

`coast.srt` becomes a replaceable file. `--shift 1s` becomes a number in seconds. `--to vtt` becomes a format menu. Omit `--sample` to start with an empty file picker.

## Examples

Click a screenshot to see its configuration. Run `py2page build -c examples/subtitles.toml --open` to try the subtitle converter.

<p>
  <a href="examples/subtitles.toml"><img width="49%" src="docs/subtitles.png" alt="pysubs2 converting SRT captions to WebVTT"></a>
  <a href="examples/spreadsheet.toml"><img width="49%" src="docs/spreadsheet.png" alt="xlsx2csv turning a workbook into a CSV table"></a>
</p>

| Try it from the repo root | Verified output |
| --- | --- |
| `py2page build examples/palette.py` | SVG identical to local Python |
| `py2page build -c examples/subtitles.toml` | Shifted WebVTT captions with pysubs2 1.9.1 |
| `py2page build -c examples/spreadsheet.toml` | One worksheet as CSV with xlsx2csv 0.8.8 |
| `py2page build -c examples/qr.toml` | [SVG QR code](docs/qr.png) with segno 1.6.6 |
| `py2page build -c examples/sql.toml` | Reformatted SQL with sqlparse 0.6.1 |
| `py2page build -c examples/black.toml` | A formatted copy of a Python file with Black 26.12.0 |

[Browser test results](docs/verification.json) cover these tasks on Linux Chromium with networking disabled and real downloads over `file://`. The examples are about 8–9 MiB each. Startup takes several seconds and varies by device. [Narrow layouts](docs/mobile.png) were tested in Chromium. Real phones, Safari and Firefox are unverified.

## Will my tool work?

Run `py2page check examples/palette.py` to inspect the entry point and dependencies without running the script. Add `--json` for automation. Confirm the output by running your own example in the browser.

- Small file and text tools using the standard library, pure Python wheels or compatible [Pyodide](https://pyodide.org/) packages are good candidates.
- For Click, Typer and custom parsers, supply `--example`. Use `--include helper.py` for a sibling module and `--with package==version` for extra dependencies.
- External executables, process pools, desktop windows, network services and native libraries without WebAssembly builds are outside this version.

**Share only public inputs.** Source, command arguments and explicit samples are embedded. Review the code and its licenses before distributing an app. Open HTML only from authors you trust.

[Guide and limits](docs/guide.md) · [Design](docs/design.md) · [Contributing](CONTRIBUTING.md) · [MIT license](LICENSE) · [Third-party notices](docs/notices.md)
