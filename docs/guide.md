# From a command to an app

Use a checkout of this repository and Python 3.11+. Run `python -m pip install .` from the root. For development, use `python -m pip install -e ".[test]"`. The command is also available as `python -m py2page`.

For Python projects, npm, TypeScript, dependencies and browser verification, see [project recipes](projects.md). For multiple apps in one file, see [toolbox manifests](toolbox.md#one-configuration-for-several-programs). For native source, see [C and C++](c.md) or [Go and Rust](source.md). For a command you have already compiled, see [WASI command inference](inference.md).

## Your first run

For the [prebuilt example](try/palette.zip?raw=1), unzip the download and open `palette.html` in Chrome or Edge. You can disconnect before opening it. Change a swatch or type a six-digit color such as `#545DE8`, press **Create palette**, then **Download**. The browser saves `palette.svg`.

To build the same page after installation, choose an empty working directory and run

~~~sh
py2page demo --compact --fast-start --open
~~~

This uses the [script](../examples/palette.py) and [settings](../examples/palette.toml) included with the installed builder. A first build requires internet access. Leave out `--open` to just write the file. Use `py2page demo -o my-palette.html` for a different name. If the command is missing from your path, use `python -m py2page demo` with the interpreter you installed into. From the repository root, `uvx --from . py2page demo --compact --fast-start --open` also works.

The demo runs once on open. A regular build waits for a click unless the configuration sets `autorun = true`. Use `--open` with trusted apps only. An automated caller can add `--json` to get the page schema including `output`, `bytes` and, when requested, an `opened` flag. The flag indicates whether Python could launch a browser. Always check the output itself.

Try `py2page demo --list csv` to find more public examples and `py2page demo pysubs2 --export captions` to get an editable project. [See named demos](projects.md#try-a-published-project-by-name).

## Several tasks in one app

Run `py2page demo --tasks --open` for the built-in CSV example. Repeat `-e` on `build` or `check` to give one script or package several tasks. Read the [task guide](tasks.md) for examples, task naming, compatible inputs, shared files, field conditions and the JSON schema. Use [`bundle`](toolbox.md) to put different tools in one file, even when they use different languages.

## Browser media

For a runnable example with five tabs, try `py2page build -c examples/media/presets.toml --open`. See the [presets](../examples/media/presets.toml) and [how options map to controls](browser-media.md#derive-tabs-from-examples).

Run `py2page build --package yt-dlp --compact --fast-start --open` to extract audio, replace a soundtrack, save a video or inspect formats. The app includes its own sample. Use **Formats → Local file** to read a saved page or yt-dlp info JSON without fetching the listed media. Use `--media-links` for a link field or [`--download-url`](browser-media.md#download-from-the-site) to prefill a shareable website download address. In-app preview reads public HTTPS sources anonymously and needs CORS. Use [`--media-session`](browser-media.md#use-an-existing-site-session) for a hosted HTTPS app. Use [`--media-origin`](browser-media.md#use-a-separate-media-site) to target one cooperating HTTPS media host. After processing, supported browsers also offer [Save to folder](browser-media.md#save-to-a-folder). [See supported examples and browser limits](browser-media.md).

For a separate experimental Chromium extension, use `py2page build --media-extension https://files.school.test --compact -o video.html`. Supply your own public media origin. Extract `video-extension.zip` to install the extension. The companion HTML stays offline. See [installation and verification](media-extension.md).

## Commands that need a desktop

For large CLIs, use `py2page commands my_tool.py -e "python my_tool.py --size 10"` to build an offline command editor. This page contains no Python runtime. The separate `native` command supports a restricted yt-dlp adapter and opens a private local service. [Example, security boundaries and installation](video.md).

## Output options

A single app defaults to offline. Use `--compact` for a smaller offline page or `--lite` to fetch only the pinned runtime from jsDelivr. Add `--fast-start` to either offline mode to include precompiled Python startup modules. It costs space and can reduce time to the first download. See [timings and sizes](startup.md). Use `--zip` to create a sibling ZIP for sharing. Use `py2page bundle examples -o tools.html` to combine the included configurations. See [delivery options](delivery.md) for folder discovery, network access, size measurements and browser behavior.

### PDF previews

A declared PDF input or output, a PDF stdout name or the WeasyPrint layout library adds a small bundled viewer. No server or PDF plug-in is needed. For example, build the [illustrated Chinese document](../examples/documents/walk.htm) and switch between page and width views.

~~~sh
py2page build -c examples/documents/page.toml --compact --fast-start -o print.html
~~~

Use `--pdf-preview` when the output name is known only at run time or `--no-pdf-preview` to save space. The same setting is available per tool in a collection. A separate worker draws one page at a time. Download the original for encrypted documents, forms, annotations, files above 16 MiB and documents requiring unavailable fonts or decoders. The viewer never executes PDF actions. [Rendering limits and source](ports.md#previewing-pdfs).

## A script

~~~sh
py2page build examples/palette.py
~~~

The default output is `palette.html` in the current working directory. Open it from disk, change the style, run the tool and download the SVG. A later build can replace a page generated by py2page. Choose a new name with `-o output.html` if that path belongs to another file.

Local scripts get fields for simple `argparse.add_argument` calls with literal names. The builder detects `int`, `float`, `choices`, defaults, presence flags, several file argument names and uses of `input()` or `sys.stdin`. It never imports your script to collect metadata. For scripts using `sys.argv` directly, supply an example.

~~~sh
py2page build examples/palette.py --example "python palette.py --style Spectrum --color '#3864ed'" --action "Make palette"
~~~

Only arguments in this example become controls. The script still handles its own omitted defaults. Examples use POSIX-style quoting and include the command name. Use one invocation per example. Shell pipelines, variable expansion, redirection and command substitution are outside the format.

### Imports and data

- Single scripts support [PEP 723](https://peps.python.org/pep-0723/) metadata and include nearby Python modules reached through static imports. Use `--no-local-imports` to disable this. Pass a project directory to read `pyproject.toml`, `setup.cfg` or `requirements.txt` and include declared package data. Use `--include` for extra files. Check the source list before sharing.
- Use `--with "package==version"` to add an explicit dependency. For undeclared imports the builder can infer matching packages from the pinned Pyodide index. Disable this with `--no-auto-deps`. Python build hooks do not run.
- For file input, use a recognizable argument such as `input_file` or a working example like `tool.py report.csv -o clean.csv`. The path in the command is virtual. A filename in the example alone will never read the corresponding host file.
- Each `--sample` embeds the selected file in the page and preloads the corresponding input. It must match an argument by filename. A script with one inferred file input can take a sample without an example.
- Use `--stdin` for a text editor and `--stdout output.csv` to name a file created from console output.

## A published tool

~~~sh
py2page check --package xlsx2csv==0.8.8
py2page build --package xlsx2csv==0.8.8 --example "xlsx2csv --sheet 1 input.xlsx output.csv" -o export.html
~~~

Open `export.html` and choose a workbook. Change the sheet number, then run. The page displays the data and lets you download the CSV.

The PyPI project name and executable can differ. For example, `sqlparse` installs `sqlformat`. When there are several commands, use the executable name at the start of `--example`. The [resolver](../src/py2page/resolver.py) checks Pyodide builds, wheel metadata, browser-specific markers, version constraints and a limited subset of static source distributions. Its backtracking is bounded. Specify a compatible version with `--with` or use `--python` to try another supported browser interpreter. A successful resolution still needs an end-to-end test.

## Configuration

Use `py2page build -c app.toml`. CLI arguments replace corresponding TOML settings. Paths in a TOML file must stay under its directory. Explicit CLI paths are relative to the working directory.

~~~toml
package = "pysubs2==1.9.1"
example = "pysubs2 --shift 1s --to vtt coast.srt"
title = "Subtitle converter"
description = "Adjust subtitle timing and save a new file."
action = "Convert subtitles"
timeout = 60
language = "en"

[fields."--shift"]
label = "Delay"
step = 0.5
min = 0
max = 60

[fields."--to"]
label = "Output format"
choices = ["vtt", "srt"]
optionLabels = { vtt = "WebVTT", srt = "SubRip" }
~~~

Run `py2page check -c app.toml --json` for the full set of field keys. Most keys are the exact option in your example, the positional name from the parser or `arg1`, `arg2` and so on. If unsure, first run `check` without field overrides.

| Setting | Purpose |
| --- | --- |
| `example` or `examples` | One invocation or an array of commands. Each command may carry its own task name and stdout path |
| `mode` | Single-app output, one of `offline`, `compact` or `lite` |
| `media_links` | Enable website downloads and anonymous preview in the [standalone yt-dlp profile](browser-media.md). Defaults to `false` |
| `download_url` | Prefill a shareable HTTPS link with a plain path. Implies `media_links` and defaults to the yt-dlp profile. Everyone with the HTML can read the address |
| `sign_in_path` | Optional website [sign-in path](browser-media.md#sign-in-on-the-website) such as `/account/login`. Requires `download_url` or `media_session`. Defaults to `/` |
| `media_session` | Restrict links to a single HTTPS origin with per-run consent to use an existing session. Defaults to `false`. Mutually exclusive with `media_links` and `download_url` |
| `media_extension` | An [optional Chromium package](media-extension.md) for one HTTPS origin. Incompatible with other media access modes. The output HTML stays offline |
| `media_origin` | With `media_session = true`, select one [cooperating HTTPS media site](browser-media.md#use-a-separate-media-site) such as `https://files.school.test`. Defaults to the app origin |
| `pdf_preview` | Bundle the offline PDF viewer. By default the builder checks the declared inputs, outputs and runtime |
| `cjk_font` | Include a CJK fallback font when creating PDFs with WeasyPrint. The default depends on the language and sample |
| `fast_start` | Add startup bytecode to an offline app. Defaults to `false`. Override with `--fast-start` or `--no-fast-start` |
| `script`, `package`, `installed`, `npm`, `wasm` or `tool` | Choose one input. A script can also be a project directory or wheel |
| `bin`, `more_options` | Select one entry or expose additional inferred options |
| `python`, `auto_deps` | Select a browser Python minor version or turn off undeclared dependency inference |
| `wheels` | Local Python wheel paths. Repeat `--wheel FILE.whl` for each dependency on the command line |
| `local_imports` | For a single `.py` script, set to `false` to skip automatically following local modules |
| `task_only`, `serial_threads`, `helpers` | Explicit Python compatibility choices. Verify each command after enabling a fallback |
| `helper_tools`, `helper_wasm` | Allow listed packaged tools or compatible local WASI files as Python child commands |
| `public_env` | Table of public, literal environment settings for Python or JavaScript. Never include secrets |
| `directory` | Virtual path for a folder input |
| `js_codegen` | Allow dynamic JavaScript evaluation for **trusted** programs and inputs |
| `sample`, `include`, `dependencies` | String or array of strings, corresponding to `--sample`, `--include` and `--with` |
| `title`, `description`, `action` | Headline, short context and primary action |
| `language` | `en` or `zh` for the interface. Supply translated titles and labels separately |
| `stdin`, `stdout` | Enable a text input and choose a console download name |
| `merge_stderr` | Include diagnostic writes in the console download. For text-only Python and JavaScript tasks |
| `timeout` | Run limit from 1 to 600 seconds, including any remaining startup |
| `autorun` | Run once on open, default `false`. Enable only for reviewed commands with complete public inputs |
| `fields.KEY.kind` | `text`, `textarea`, `file`, `number`, `color`, `select`, `bool`, `output` or `literal` |
| `label`, `help`, `value` | Field text and initial value. A boolean represents the presence of a flag |
| `choices`, `optionLabels` | Menu values and optional display labels keyed by value |
| `min`, `max`, `step`, `unit` | Number bounds and suffix. A suffix such as `s` is restored in the command |
| `group`, `when` | Section name and a one-level mapping of other field keys to required values |
| `required`, `advanced`, `accept` | Require a value, move a field into More options, or restrict file extensions such as `".srt,.vtt"` |

Output paths and literals stay in the command as fixed arguments. To correct a missed destination, use `--output-arg arg2` or `--output-arg=-F` with the key shown by `check --json`. In TOML use `kind = "output"` in the corresponding field table. The UI groups inputs first and keeps the original argument order when executing. A replacement upload keeps the example's virtual path. For one input and one result with matching stems, the download uses the uploaded file's stem.

## Verify before sharing

~~~sh
python -m pip install ".[verify]"
python -m playwright install chromium
py2page build -c examples/subtitles.toml --verify --expect-file coast.vtt --expect "00:00:02.000" -o captions.html
py2page verify captions.html --input examples/coast.srt --expect-file coast.vtt
~~~

Use `--exit-code 1` for an expected finding or `--exit-code 0,1` to allow either outcome. A nonzero exit still requires a download. For programs that split their reports between streams, try `--merge-stderr --stdout report.txt` when building.

A browser test without content expectations checks execution and a download. Add an assertion that would catch a wrong answer. Use `--task all` for multiple tasks or `--task 2` to check the second task with a different expectation. The [project guide](projects.md#check-the-download) covers automated retries and diagnostics.

1. Use `check` to spot missing wheels and likely platform issues. A resolution error exits with status 2. Static warnings are advisory.
2. Open the HTML in Chrome or Edge with the network disconnected. Confirm the output against the original program on a sample you know well.
3. Replace the input, change a parameter and check the downloaded bytes again. Inspect **Command & logs** when a command reports diagnostics.
4. Review all sources, arguments, samples and third-party licenses before distribution. The bottom-right information button lists components and license text.

A cold build fetches the pinned Pyodide archive from npm, wheel metadata from PyPI and dependencies from PyPI or jsDelivr. The default cache is `~/.cache/py2page`. Override with `PY2PAGE_CACHE`. Metadata expires after 24 hours. Fetched releases are checked against published or pinned digests. Set `PY2PAGE_CACHE_ONLY=1` to fail on missing cache entries and allow cached metadata past its usual expiry. Building may require network access even when you have built another app before. Recipients of Offline and Compact builds need only the HTML. Lite recipients also need the public runtime to be reachable or cached.

### Current limits

For regular Python apps each file input accepts up to 16 MiB. The [media app](browser-media.md) handles large video files outside the Python heap. Regular app results are limited to 128 files and 32 MiB combined. The workspace scan has a 96 MiB and 512 file limit. The preview shows a bounded excerpt. Download the file for full content. Text editing assumes UTF-8. A directory argument can use the folder picker. Dynamic command registration, arbitrary nested dispatch and long-running interactive terminals may require a narrower example or a different execution environment. Basic argparse groups, optparse switches, explicit getopt declarations, Click decorators and Typer signatures are inspected statically. Check the bound arguments and downloaded files for each task.

Browsers or enterprise policies that block JavaScript, WebAssembly, Blob workers, downloads or `file://` may prevent execution. Open saved pages in a full browser. A static host can also serve them as HTML if its content security policy permits the required features.
