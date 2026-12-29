# The first minute

A reader should be able to see a real result, try it without installing anything, and find the script that produced it. A developer should also be able to reproduce the result from an installed wheel in an empty directory.

## What informed the README

These are observations about presentation, not measurements of what drives stars or installs. Each repository passed GitHub's `stars:>10000` search filter at review time.

| Reference | What the reader sees | Decision here |
| --- | --- | --- |
| [Gooey](https://github.com/chriskiehl/Gooey/blob/master/README.md) | A concise description of a command-line program becoming a GUI | Name the input, output and offline behavior in the first line. |
| [Gradio](https://github.com/gradio-app/gradio/blob/main/README.md) | An interface in motion near the top and a small runnable Python example | Lead with a working app and link its ordinary Python source. |
| [Streamlit](https://github.com/streamlit/streamlit/blob/develop/README.md) | Different use cases illustrated with links to their source | Link two real outputs to their build configurations. |
| [Textual](https://github.com/Textualize/textual/blob/main/README.md) | A demo bundled with the install | Ship the example in the wheel so `py2page demo --compact --open` works from an empty folder. |
| [marimo](https://github.com/marimo-team/marimo/blob/main/README.md) | A tutorial command and short, focused demonstrations | Show one input change and its visible effect. |
| [VHS](https://github.com/charmbracelet/vhs/blob/main/README.md) | The tool's output, with a [recording recipe](https://github.com/charmbracelet/vhs/blob/main/examples/neofetch/neofetch.tape) | Keep the recording reproducible and let the final frame settle. |
| [uv](https://github.com/astral-sh/uv/blob/main/README.md) | A visual immediately supporting the lead claim with benchmark conditions | Disclose cuts and identify the exact tested browser tasks. |

The [marimo slider clip](https://github.com/marimo-team/marimo/blob/main/docs/_static/readme-ui.gif) takes about four seconds, the [reactive example](https://github.com/marimo-team/marimo/blob/main/docs/_static/reactive.gif) about nine. Both keep the region of interest fixed. The palette clip keeps settings and output in the frame together and shows the initial result before the cursor moves. The swatches and landscape come from the same six computed colors. A static frame is supplied for readers who prefer reduced motion.

## Keeping it honest

- [The recorder](../tools/record_demo.py) builds the packaged demo with `--compact --fast-start --zip`, opens the resulting HTML in offline Chromium and waits for an actual SVG. It clicks a second swatch, requests a new palette, downloads the file and checks the bytes against a separate run of [the example](../examples/palette.py) with local Python.
- The GIF is cropped to the two panels. The command caption, pointer and download confirmation are recording annotations. Startup and waiting time are shortened. The recording is a walkthrough, not a speed measurement.
- The ZIP contains that single tested HTML file with the runtime embedded. The [demo downloads](try) include working Python and JavaScript examples. The installed wheel carries the demo sources and configurations.
- On each refresh, check both README languages, the raw download link, the reduced-motion still and the source links. Review a narrow viewport as well as desktop. [Refresh instructions](../CONTRIBUTING.md).
