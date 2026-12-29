# Turn a file command into a small local app

[中文](files.zh-CN.md) · [Download SQLite](try/sqlite3.zip?raw=1) · [Offline checks](cli/files.json) · [Other runtimes](cli.md)

Unzip the download and double-click **sqlite3.html**. The page opens with an example query ordered by total and its result. Change `DESC` to `ASC`, press **Ctrl+Enter** (or **⌘+Enter**) and save the CSV. Try dropping a standalone SQLite database on the file box. Run the schema query, then pick a table to show up to 100 rows.

![The SQLite example showing the SQL editor, table picker and downloadable rows](cli/sqlite3.png)

## Make a page

Install from the repository with `python -m pip install .` in a Python 3.11+ virtual environment. Pick one command.

~~~sh
py2page build --tool sqlite3 --compact --open
py2page build --tool pandoc --compact --open
py2page build --tool ffmpeg --compact --open
py2page build --tool magick --compact --open
~~~

The first build downloads a pinned engine from the npm registry and checks SHA-256. Node.js and the native executable are unnecessary. Both `--compact` and the default `--offline` produce one HTML file. Open it directly in a recent Chromium browser. Each file carries one engine and a small example. See the redistribution notes below before sharing.

| Page | Compact HTML | Built-in tasks | Implementation |
| --- | ---: | --- | --- |
| [SQLite](cli/sqlite3.png) | 0.82 MiB | Query rows, inspect schema, export CSV or JSON | SQLite WASM 3.55.0-build1, read-only API |
| [Tesseract](cli/ocr-zh.png) | 6.16 MiB | Read text, inspect word positions, make a searchable PDF | Tesseract 5.1 via `tesseract.js-core` 6.1.2, English and simplified Chinese, PDF viewer |
| [ImageMagick](cli/magick-zh.png) | 5.65 MiB | Resize to WebP, convert to grayscale, rotate, compare with original | ImageMagick 7.1.2-37 Q8 via `@imagemagick/magick-wasm` 0.0.47 |
| [FFmpeg](cli/ffmpeg-zh.png) | 11.82 MiB | Capture a frame, extract audio, cut a clip, compress video | FFmpeg 9.0.2 via `@ffmpeg/core` 0.13.0, single-thread CLI |
| [Pandoc](cli/pandoc-zh.png) | 15.58 MiB | Markdown to Word, Word to Markdown, Markdown to HTML | Pandoc 3.14 via `pandoc-wasm` 1.2.0, conversion API |

Sizes refer to the [Chinese test pages](cli/files.json). See the [narrow dark layout](cli/magick-mobile.png). The app footer identifies the underlying tool. About lists the wrapper version, archive hash and licenses.

## Turn a photo into searchable text

[Download the bilingual example](try/ocr-zh.zip?raw=1) or build one locally. Select **View image** to compare with the original. Change the page layout to **Single line** for a label. Choosing **Searchable PDF** keeps the image and embeds a text layer.

~~~sh
py2page build --tool tesseract --compact --open
py2page build --tool tesseract --compact --pdf-preview \
  -e "tesseract invite.png text -l chi_sim+eng --psm 6" \
  -s examples/documents/ocr/invite.png -o scan.html

py2page build --package pytesseract==0.3.13 --compact --adapt \
  -e "pytesseract -l chi_sim+eng note.png" \
  -s examples/documents/ocr/note.png -o python-scan.html
~~~

The first page has the English engine and model only (3.48 MiB). The second infers two models from the example. Add `--pdf-preview` if you need to read PDF downloads in the page itself. The last command runs the actual Python package, including Pillow and a bundled Tesseract subprocess. It needs the `verify` extra and Chromium on the builder for `--adapt`, and recent Chromium with WebAssembly JSPI on the recipient's device. If you already know the dependency, replace `--adapt` with `--helper-tool tesseract`.

Choose up to four [pinned languages](../src/py2page/ocr.py) with `-l` or repeated `--ocr-language`. The builder verifies the models from [tessdata_fast 4.1.0](https://github.com/tesseract-ocr/tessdata_fast/tree/4.1.0) via jsDelivr. They stay embedded offline. Language order affects spacing and recognition. The tests cover English and simplified Chinese. Check your own samples before sharing.

## Start with your own commands

Repeat `-e` to build tabs. These examples use POSIX shell quoting.

~~~sh
py2page build --tool magick --compact \
  -e "magick in.png -resize 320x200 -strip -quality 80 out.webp" \
  -e "magick in.png -rotate -90 turned.jpg" -o photos.html

py2page build --tool ffmpeg --compact \
  -e "ffmpeg -i in.mp4 -vn -b:a 128k track.mp3" -o audio.html

py2page build --tool pandoc --compact \
  -e "pandoc -f markdown -t html --toc -s in.md -o out.html" -o document.html

py2page build --tool sqlite3 --compact \
  -e "sqlite3 -json demo.db 'SELECT count(*) AS count FROM orders'" -o orders.html
~~~

The command names a file **inside** the page. An example mentioning `demo.db` never reads that path from the build machine. The recipient selects a file and clicks Run. To embed a public example, add `--sample ./demo.db`. Anyone with the HTML can recover embedded samples. Use simple filenames without directory components, URLs or patterns. Specify the output in the command. SQL uses the selected export format. Only the built-in demos run automatically.

The [command parser](../src/py2page/filetools.py) maps supported options to number fields, choices, switches and file slots. It preserves FFmpeg seek position relative to `-i`. Other options can be rejected at build time. A valid combination still depends on the actual input and codecs. For additional languages and tasks, see [WASI and the command editor](cli.md).

[Build task tabs with linked settings](complex.md) from FFmpeg, ImageMagick or Pandoc examples. For two or three text files, [try the Git app](try/git.zip?raw=1).

## Execution boundaries

- **One input and one result per run**, each up to 16 MiB. Decompression and decoding can require much more memory. Start with short clips and small documents. A fresh worker runs each job. Where supported the page reuses a compiled module without retaining the previous worker's filesystem. Cancel terminates the worker. Timeouts are 120 seconds for FFmpeg and Pandoc, 30 seconds for the others. Override with `--timeout` (1–600 seconds).
- **SQLite** needs a self-contained SQLite 3 snapshot. Export or back up a live database first. The page cannot read sidecar WAL files, encrypted databases or shell dot commands. Use one read-only `SELECT`, `WITH`, `VALUES` or `EXPLAIN` statement. The menu lists up to 50 tables. Give duplicate columns distinct aliases for JSON. BLOBs use hex and 64-bit integers are written as decimal digits. A consumer parsing JSON into JavaScript numbers can lose precision.
- **Tesseract** reads a PNG or JPEG up to 16 megapixels and 16,384 pixels on either side. It supports LSTM, page layouts 3–11 and 13, and the output modes `txt`, `tsv`, `makebox`, `hocr` and `pdf`. Orientation detection, TIFF, PDF input and arbitrary Tesseract configuration files are unavailable.
- **ImageMagick** reads the first frame of PNG, JPEG or WebP. Put the input first. The adapter applies resize, thumbnail, quality, colorspace, rotation, mirroring and metadata operations in order using the ImageMagick API. The build uses 8-bit channels. Encoded data and color rounding may differ across builds.
- **FFmpeg** uses local media, a restricted demuxer list and selected encoder settings. No network URLs, playlists, devices, arbitrary filter graphs or multi-input mixing. A stream copy starts near a keyframe. Browser playback depends on codec support even when conversion succeeds.
- **Pandoc** edits UTF-8 Markdown and related text inputs of up to 400,000 bytes inline. For DOCX up to 1 MiB it attempts a text preview by converting the result back to HTML. Preview elements are reconstructed without links, images, styles or scripts. **Downloaded HTML can still contain active content.** Inspect untrusted output as text. No PDF engine, external filters or additional resource files.

## Reproduce the checks

Install `.[test]` and Chromium as in [CONTRIBUTING](../CONTRIBUTING.md). Run `python tests/file_browser.py sqlite3 tesseract` for the two CI cases. For all five, install native ImageMagick 7 (`magick`), FFmpeg with ffprobe and Pandoc, then run `python tests/file_browser.py`. The optional `--reuse` switch tests the existing pages in `build/files/`. The report includes HTML hashes, browser version, downloaded filenames, sizes and hashes. Generated document metadata may vary.

[26 offline downloads](cli/files.json) cover repeated runs and edits across 13 built-in tasks. The browser opens `file://` with networking disabled and records HTTP(S) requests and page errors. The tests check a 360 px dark layout and a 1366 px desktop, replaced files, invalid inputs and cancellation followed by a successful encode. The OCR tests check text, word coordinates, character boxes, hOCR and searchable PDF extraction. Text downloads for the receipt, Chinese line and invitation also matched native Tesseract with the same models. SQLite rows were compared with Python's sqlite3. Image rotation matched native RGB bytes exactly. Pandoc tests read Word XML, convert the download back with native Pandoc and round-trip it in the page. A 640 × 360 FFmpeg frame had a mean absolute difference of 0.748 per channel on a 0–255 scale against native FFmpeg. Other checks inspect WAV samples, duration, streams and dimensions. This measures these tasks and inputs only.

## Source and redistribution

[Engine versions and archive hashes](../src/py2page/engines.py) and [loader code](../src/py2page/web) are part of the builder. The engine binaries are unchanged. The adapters connect the embedded module to each loader and the virtual filesystem. Generated pages include third-party notices in About. The builder's MIT license applies to its own code. Engine and dependency terms apply separately.

- [SQLite WASM](https://sqlite.org/wasm/) ships with its own notices.
- [Pandoc 3.14](https://github.com/jgm/pandoc/tree/3.14) and its [WASM wrapper](https://github.com/pandoc/pandoc-wasm/tree/57d2ccb781ab3d691a98225d2f327ab13d9df0a3) use an embedded WASI host.
- The [FFmpeg build recipe](https://github.com/ffmpegwasm/ffmpeg.wasm/blob/v0.13.0/Dockerfile) includes GPL components and multiple codec libraries.
- The [ImageMagick WASM package](https://github.com/dlemstra/magick-wasm/tree/b59a18831e1a3120cbc6934820d2f65a3d55f532) supplies a LICENSE and a NOTICE for its bundled delegates, including LGPL components. Both are available in About.

Before redistributing pages containing GPL or LGPL components, review all relevant licenses, preserve the notices and provide the required corresponding source including build scripts and modifications under the applicable terms. The HTML and upstream links alone do not constitute a corresponding-source distribution.
