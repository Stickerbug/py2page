# Build an offline app from a few commands

[中文](complex.zh-CN.md) · [Download Git for local files](try/git.zip?raw=1) · [Test results](cli/complex.json)

Unzip the download and open **git.html**. Edit either version of the hiking plan and click **Compare files**. The patch shows old and new line numbers. Choose **Three-way merge** to add a common base, then choose how to handle conflicting lines. Downloading a result leaves the original files untouched.

![A local Git patch with line numbers and highlighted changes](cli/git.png)

## Bring your own examples

In the checkout, install with `python -m pip install .` on Python 3.11 or newer. These two commands are all the information needed to build the two tabs.

~~~sh
py2page build --compact -o review.html \
  -e "git diff --no-index -U3 -- before.txt after.txt" \
  -e "git merge-file -p --diff3 before.txt base.txt after.txt"
~~~

The names in an example are **virtual filenames**. Each tab keeps the same file selected for a matching name. The command above reads no local text files. Add a public sample for each input with `-s before.txt -s base.txt -s after.txt`, or run `py2page build --tool git --compact --open` for the built-in demo. Git pages can be built offline from the installed wheel.

The first token identifies the built-in engine. Use one engine per page. Use `check` in place of `build` for static inspection and add `--json` to see fields, conditions and output paths. There is no shell expansion. Unknown commands need a [supported source or binary](cli.md).

### Video, image and document tasks

Try these from the repository root. The first build of each media or document tool fetches the pinned engine. Subsequent builds use the verified cache. The examples embed public fixtures from this project. Remove `-s` to start with an empty upload area.

~~~sh
py2page build --compact -o clips.html -s src/py2page/web/scene.mp4 \
  -e "ffmpeg -ss 0.3 -i scene.mp4 -t 1 -vf scale=320:-2,fps=12 -c:v libx264 -crf 24 -preset veryfast -c:a aac -b:a 96k -movflags +faststart clip.mp4" \
  -e "ffmpeg -i scene.mp4 -ss 0.2 -t 1 -an -c:v libx264 -preset veryfast -crf 28 quiet.mp4" \
  -e "ffmpeg -i scene.mp4 -vn -t 1 -af volume=0.5 -ar 22050 -ac 1 audio.wav"

py2page build --compact -o pictures.html -s src/py2page/web/coast.png \
  -e "magick coast.png -resize 320x180^ -gravity center -extent 320x180 -strip cover.png" \
  -e "magick coast.png -flop -negate -gravity Center -extent 240x160 inverted.png"

py2page build --compact -o documents.html -s src/py2page/web/notes.md \
  -e "pandoc -f markdown -t html5 -s --toc --toc-depth=1 -N notes.md -o guide.html" \
  -e "pandoc notes.md --from=markdown --to=html -s --shift-heading-level-by=1 --output=levels.html"
~~~

[FFmpeg screenshot](cli/complex-ffmpeg-zh.png) · [ImageMagick screenshot](cli/complex-magick-zh.png) · [Mobile layout](cli/git-mobile-zh.png)

* **FFmpeg** preserves the position of `-ss` relative to `-i`. Width and frame rate become separate inputs for a single filter chain. Stream copy hides the corresponding encoding controls. Muting hides audio parameters. A duration and an end time in the same scope are rejected.
* **ImageMagick** applies operations in order. A matching `-resize WxH^` and `-extent WxH` share dimensions until you enable **Set canvas size separately** under More options.
* **Pandoc** keeps aliases and option order in the displayed command. The page translates them into the Pandoc options API. Disabling standalone HTML hides the table of contents and its depth. Disabling automatic wrapping hides the columns field for text.
* **Git** uses the upstream xdiff C library compiled to WebAssembly. The browser adapter supplies regular-file patch headers and blob IDs. A difference returns 1. Conflicts return their count capped at 127. Both produce downloadable results. Choosing a resolution hides marker settings. The preview is bounded and uses text nodes. The download retains the full output.

## What was checked

The [offline test](../tests/complex_browser.py) opened four Chinese HTML files through `file://` in Chromium 158 with networking disabled. It compared the argument vector displayed on each tab with the tokenized example, clicked through edits and saved the browser output. Git used the built-in demo. The other pages were built from repeated examples and an explicit sample. All **11 of 11** example argument vectors matched. All 11 results passed the checks below. No HTTP(S) request or uncaught page error was observed. This small development suite measures these tasks only.

| Page | HTML | Tasks | Native comparison |
| --- | ---: | ---: | --- |
| Git xdiff 2.56.1 | 0.32 MiB | 2 | Patch and conflict-marked merge matched Git 2.56.1 byte for byte, including exit status checks |
| ImageMagick 7.1.2-37 Q8 | 5.65 MiB | 3 | Dimensions matched ImageMagick 7.1.1-43 Q16. Mean absolute RGB differences were 0.15, 0 and 0.4532 on a 0–255 scale |
| Pandoc 3.14 | 15.56 MiB | 3 | Matched numbered headings, table, TOC depth, shifted headings and text lines. List markers used one space versus three in 3.1.11.1 |
| FFmpeg 9.0.2 | 11.81 MiB | 3 | Compared streams, codecs, dimensions, frame and sample rates and durations against FFmpeg 7.1.5. Also compared decoded WAV samples |

Additional cases exercise changed inputs, whitespace, identical files, invalid binary data, conflict choices, linked and independent canvas sizes, filter changes, resetting defaults and a 360 px dark layout. See the [report](cli/complex.json) for the commands, versions and hashes.

## Boundaries and redistribution

* Git supports a subset of `diff --no-index` and `merge-file` on UTF-8 text. Each input can contain up to 4 MiB and 100,000 lines. Use distinct, simple ASCII example names. The patch uses those names, regular mode 100644 and SHA-1 blob IDs. Actual uploads may have different names. Repository history, remotes, binary patches, permissions, environment-specific Git configuration and external drivers are outside this adapter.
* The other three engines take one local file up to 16 MiB. All outputs are limited to 16 MiB. Codec and container support varies. Complex filter graphs, shell pipelines, external references and arbitrary plugins are outside these profiles. See [file tools and redistribution](files.md#source-and-redistribution) before sharing an engine, especially GPL components.
* The Git page includes a source ZIP under **Components and licenses**. It contains Git's unmodified xdiff files, the adapter, build script and license texts. See the [rebuild guide](../tools/xdiff/README.md). The WebAssembly module has zero imports and a 128 MiB linear-memory limit. The rest of the browser can still consume additional memory.

## Reproduce

Install the [test extras and Chromium](../CONTRIBUTING.md). With Git installed, run `python tests/complex_browser.py git` for the small offline case. For all four install FFmpeg with ffprobe, ImageMagick 7 and Pandoc, then run `python tests/complex_browser.py`. Outputs go to `build/complex/`. Add `--reuse` to recheck the exact HTML files on disk. The suite invokes only its own fixed native reference commands.

