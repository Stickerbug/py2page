# Contributing

Use a virtual environment with Python 3.11 or later. From the repository root, run the following commands.

~~~sh
python -m pip install -e ".[test]"
python -m unittest discover -s tests
python -m playwright install chromium
python tests/browser.py
~~~

Set `CHROME` to a compatible executable if Chromium is already installed. Building the examples requires access to the package registries. The browser then opens the generated files offline. Downloads, a local Python comparison, changed inputs, cancellation, error handling and layout checks are part of the six workflows. See `build/verification.json` and `build/*.png`.

For a UI change, check a text or table tool and an image tool. Try the keyboard, dark mode and a narrow window. Keep labels short and controls usable even when the filename is long. Never interpolate input files or program output into markup.

For an inference bug, provide a small public script or a pinned package, one command, the expected result and a synthetic input. Try to fix the shared field model first. Use the example TOML files for task-specific copy and constraints. Keep regressions focused so the browser suite stays small.

Exclude caches and generated HTML from commits. Do not attach secrets, confidential documents or pages containing private examples to an issue. When changing the runtime, review its Python version, digest, notices, package tags and offline loading behavior together.

## Refresh the README demo

Install the test dependencies and Chromium as described above. Install FFmpeg separately and make sure the `ffmpeg` executable is on your path. From the repo root, run

~~~sh
python tools/record_demo.py
~~~

The recorder runs only the reviewed palette example on the host for comparison. It rebuilds the HTML, drives the actual controls offline, verifies the downloaded SVG and writes `docs/demo.gif`, `docs/demo.png` and `docs/try/palette.zip`. This one public sample is the only prebuilt app kept in the repository. The recording step is optional for normal development and CI. See [first-run notes](docs/first-run.md) for presentation references and verification details.

Readers should be able to try the example without an account or a hosted app. Keep source and configuration links relative. Check the ZIP in a fresh directory, verify that it contains just `palette.html`, and test the wheel's `py2page demo` command outside the checkout.
