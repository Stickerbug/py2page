# More apps to try

[Back to the README](../README.md) · [Project recipes](projects.md)

Run the commands from a checkout. To try a prebuilt app, extract its ZIP and open the HTML. For the complete [offline gallery](automation.md#offline-gallery-zip), extract the whole archive and start at `index.html`.

## Convert a document, then read it offline

~~~sh
py2page build -c examples/documents/page.toml --compact --fast-start -o print.html
~~~

Open `print.html`, change a heading in the source and generate the PDF. Select **适合宽度** to read the enlarged page. The [Chinese sample](../examples/documents/walk.htm) includes its illustration and styles. The viewer draws one page at a time without opening the PDF as active content.

[![A PDF created locally from HTML and SVG in an offline browser](cli/print-zh.png)](../examples/documents/page.toml)

## Read printed text from a photo

~~~sh
py2page build --tool tesseract --compact --open
~~~

Drop in a PNG or JPEG and choose the document language and page layout. [Download a bilingual page](try/ocr-zh.zip?raw=1) or [build from a Python wrapper](files.md#turn-a-photo-into-searchable-text). The default English page starts with a receipt.

[![Offline OCR showing the receipt text](cli/ocr.png)](files.md)

## Browse working examples

Search [550 measured tasks](compatibility.md) and download editable examples from the offline report. The installed builder has the same library. Run `py2page demo --list`, `py2page demo pysubs2 --open` or `py2page demo marked --open`. JavaScript builds require the `js` extra and Node.js 20+ on the builder.

[Download YAML ↔ JSON](try/convert.zip?raw=1) · [Open the three-line configuration](../examples/javascript/convert/page.toml)

![A two-way converter built from the yamljs package](cli/convert.png)

[Try three offline tools in a single HTML](try/text-tools-en.zip?raw=1) with six tasks for YAML, JSON and Markdown. To share several tools together, run `py2page bundle --demo pysubs2 --demo marked --tool jq -o toolkit.html`. The [toolbox walkthrough](toolbox.md) compares ten standalone apps against one combined file.

## Draw a diagram, compile CSS or check code

[Try Mermaid](try/mermaid.zip?raw=1) or [build the three-tool workspace](web-tools.md). For a conversion with a native dependency, [XML to JSON](try/xml-zh.zip?raw=1) uses an [explicit WebAssembly parser](../examples/javascript/xml/page.toml).

~~~sh
py2page build --tool mmdc --compact --open
py2page build -c examples/javascript/xml/page.toml --compact --open
~~~

## Commit a change in your browser

[Download the workspace](try/repository.zip?raw=1), unzip it and open **workspace.html**. Select `README.md`, commit the change, then export a ZIP. Open it in the page again or extract it and run `git log`. **Export before closing** to keep your in-memory repository.

~~~sh
py2page build --tool git-repo --open
py2page build -e "gh repo view octocat/Hello-World" -e "gh issue list -R octocat/Hello-World -L 10"
~~~

[See the workspace](cli/repo.png) · [Try the GitHub API client](try/gh.zip?raw=1) · [Remote sync, permissions and tests](repository.md)

**[Edit multiple GitHub files](try/github.zip?raw=1)** in one HTML file. Open **github.html**, choose **octocat/Spoon-Knife** and load the three files. You can disconnect, edit and review changes. On a repository you control, publish one commit to a new branch using the GitHub API. [Screenshot](cli/github-sync.png) · [How synchronization works](github.md)

~~~sh
py2page build -e "gh repo clone octocat/Spoon-Knife" --open
~~~

This mode downloads a file snapshot. For the original Git history, use Smart HTTP with a compatible server or the experimental extension.

## Turn two Git commands into one app

[Unzip this demo](try/git.zip?raw=1) and open **git.html**. Edit a line, see the patch, or switch to a three-way merge. To make a page for your own files, supply just the two examples.

~~~sh
py2page build --compact -o review.html \
  -e "git diff --no-index before.txt after.txt" \
  -e "git merge-file -p --diff3 before.txt base.txt after.txt"
~~~

The page uses Git's xdiff library and runs without a checkout. [See the page](cli/git.png) · [Build FFmpeg, ImageMagick and Pandoc apps](complex.md) · [11 offline comparisons](cli/complex.json)

## Start with C or C++

[Download the wallpaper generator](try/horizon.zip?raw=1) and open **horizon.html**. Change the sky color and seed, then click **Create wallpaper**. [See the page](cli/horizon.png) · [Read the C program](../examples/commands/horizon.c)

~~~sh
python -m pip install ".[c]"
py2page build -c examples/commands/horizon.toml --open
~~~

Only the builder needs Zig or a WASI SDK. [Build from source](c.md) · [Try the eight project configs](try/c-starter.zip?raw=1) · [Offline comparisons](cli/c.json)

## Start with Go or Rust source

[Try the Rust chart offline](try/bars.zip?raw=1) (about 184 KiB). Open `bars.html`, pick a color and click **Create SVG**. [See the page](cli/bars.png) · [Read the source](../examples/commands/bars.rs)

With Go 1.21+ or Rust with the `wasm32-wasip1` target installed, unzip the [source starter](try/source-starter.zip?raw=1) and try the matching command.

~~~sh
py2page build -c qrcode.toml --language en --open
py2page build -c bars.toml --language en --open
~~~

For your own project, try `py2page build ./my-tool -e "my-tool input.csv" --compact`. Review Cargo projects before adding `--trust-build`. [How source compilation works](source.md) · [Offline comparisons](cli/source.json)

## Try a prebuilt tool

[Try SQLite offline](try/sqlite3.zip?raw=1) (0.60 MiB ZIP). Open `sqlite3.html`, change `DESC` to `ASC`, press **Ctrl+Enter** and download the reordered rows. [See the page](cli/sqlite3.png)

~~~sh
py2page build --tool sqlite3 --compact --open
py2page build --tool pandoc --compact --open
~~~

[Make your own file apps](files.md) with selected SQLite, Pandoc, FFmpeg and ImageMagick commands. Each task accepts one local file up to 16 MiB. The guide covers example commands, output checks and redistribution terms.

[Try ripgrep offline](try/ripgrep.zip?raw=1) (0.80 MiB ZIP). Unzip and open `ripgrep.html`. The example finds four TODOs. Drop a folder on the file box, enter a search term, then switch between matching lines, filenames and line counts. [How folder apps work](workspace.md)

[Download the jq demo](try/jq.zip?raw=1) (0.46 MiB ZIP), extract `jq.html` and open it. Query the sample, drop in your own JSON and download the result.

~~~sh
py2page build --tool rg --compact --open
py2page build --tool jq --compact --open
py2page build --tool esbuild --compact --open
py2page build --tool ruff --compact --open
~~~

Each page embeds one engine. Go, Rust and C projects with a WASI Preview 1 build can try `--wasm`. For other CLIs, `commands --help-file` builds an offline editor for terminal commands. [Examples, execution limits and measured fidelity](cli.md)

## Turn a WASI command into a form

[Download the QR starter](try/wasm-starter.zip?raw=1) (0.96 MiB). Unzip it and run this inside the extracted folder. The kit contains the upstream Go command compiled for WASI, its help and notices.

~~~sh
py2page build -c qrcode.toml --language en --open
~~~

Change the text or size, then download the PNG. The two commands in `qrcode.toml` supply the controls and tabs. [See how three yq commands become one file converter](inference.md) · [Offline test results](cli/inference.json)

## Try real media processing in the browser

Build the yt-dlp media app and open the HTML. Under **Video**, choose **Remove audio** and run the sample. The browser saves a silent WebM. The **Audio** tab saves its soundtrack separately. Neither task needs a local server, FFmpeg or an installed Python on the recipient's computer.

~~~sh
py2page build --package yt-dlp --compact --fast-start --open
~~~

[![The standalone media app with its six-second sample](media.png)](browser-media.md)

[Turn five commands into five tabs](browser-media.md#derive-tabs-from-examples) with `py2page build -c examples/media/presets.toml --open`. The page keeps separate quality presets, subtitle settings and filenames. Choose [Save to folder](browser-media.md#save-to-a-folder) after processing to keep several results together. A known option the browser cannot run appears under **Not applied**. [See the form](media-presets.png) · [Conversion checks](media-examples.json)

Have a website download link? Use [`--download-url`](browser-media.md#download-from-the-site) to put it in the HTML. Open the file and click **Download via site**. If needed, open the site from the app, sign in there, then return and download. No cookie file is needed. [Sign-in demo](media-sign-in.gif) · [14-second demo](media-transfer.gif) · [Mobile view](media-transfer-mobile.png) · [Simulated tests](media-transfer.json)

Add `--media-links` for a blank link field. Try **Use MDN example → Preview & process**. In-app processing needs CORS. Supported browsers can [save a direct MP4 or WebM to disk](media-save.png). The YouTube extractor is experimental. Only synthetic watch pages have been tested.

Choose **Formats → Local file** to [inspect saved formats](media-formats.png) from a video, a saved YouTube page or yt-dlp info JSON. Local videos and direct MP4 or WebM files can run without starting Python for the job. [Timing results](browser-media.md#local-mp4-export)

Hosting on your own HTTPS site? Use [`--media-session`](browser-media.md#use-an-existing-site-session) to let users authorize one run with their existing sign-in. Media lives on the same origin by default. For a separate media host you control, [pin its origin and configure CORS](browser-media.md#use-a-separate-media-site). [Offline simulation](media-session.gif)

For one public media site, [build a separate Chromium extension](media-extension.md) with `py2page build --media-extension https://files.school.test --compact`. Replace the fictional site with yours. This experimental option keeps the HTML offline. Browser grants were simulated in tests.

[Examples and limits](browser-media.md) · [Downloads checked](media.json) · [Large file test](media-large.json) · [Mobile](media-mobile.png)

The [command editor and desktop runner](video.md) are separate, optional modes.

## More Python examples

Click a screenshot to see its configuration. Run `py2page build -c examples/subtitles.toml --open` to try the subtitle converter.

<p>
  <a href="../examples/subtitles.toml"><img width="49%" src="subtitles.png" alt="pysubs2 converting SRT captions to WebVTT"></a>
  <a href="../examples/spreadsheet.toml"><img width="49%" src="spreadsheet.png" alt="xlsx2csv turning a workbook into a CSV table"></a>
</p>

| Try it from the repo root | Verified output |
| --- | --- |
| `py2page build examples/palette.py` | SVG identical to local Python |
| `py2page build -c examples/subtitles.toml` | Shifted WebVTT captions with pysubs2 1.9.1 |
| `py2page build -c examples/spreadsheet.toml` | One worksheet as CSV with xlsx2csv 0.8.8 |
| `py2page build -c examples/qr.toml` | [SVG QR code](qr.png) with segno 1.6.6 |
| `py2page build -c examples/sql.toml` | Reformatted SQL with sqlparse 0.6.1 |
| `py2page build -c examples/black.toml` | A formatted copy of a Python file with Black 26.12.0 |

[Browser test results](verification.json) cover these tasks on Linux Chromium with networking disabled and real downloads over `file://`. The default offline examples are about 8–9 MiB each. Startup takes several seconds and varies by device. [Narrow layouts](mobile.png) were tested in Chromium. Real phones, Safari and Firefox are unverified.

[Seven more package tests](commands.md) cover table export, ASCII art, Markdown, import sorting, encoding detection and transliteration. The [table exporter](../examples/tasks/exports.toml) gets its three tabs from three commands with no field overrides.

