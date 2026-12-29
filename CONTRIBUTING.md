# Contributing

Install `python -m pip install -e ".[test]"` in a Python 3.11+ environment. Start with `python -m unittest discover -s tests`. If a change affects browser behavior, install Chromium with `python -m playwright install chromium` and run the focused test below. The large [compatibility comparison](tests/compat/README.md) is optional.

| Area changed | Focused test |
| --- | --- |
| Local Python projects, CLI discovery, retries and folder inputs | `python tests/project_browser.py` |
| Python child commands and bundled helpers | `python tests/helper_browser.py` |
| JavaScript, TypeScript, npm or worker APIs | `python tests/javascript_browser.py` with Node.js 20+ |
| Preview, CLI examples, file changes, cancellation | `python tests/browser.py` |
| Compact, Lite, notices, cache and multi-tool delivery | `python tests/delivery.py` |
| Task grouping, visibility and drafts | `python tests/task_browser.py` |

Use `ruff check src tests tools` for Python lint. Keep framework and packaging logic independent from the example library. A regression test should explain the failing category and check the downloaded result. Keep any adapted input and version changes visible. See [the architecture](docs/design.md) and [the starter projects](docs/compatibility.md).

For file commands, run `python -m unittest discover -s tests -p test_complex.py`. Check that switching tasks and hiding controls preserve argument order. [Compare browser downloads with native tools](docs/complex.md#reproduce) for any operation you change. Keep usage examples local and deterministic.

For source builds, run `python -m unittest discover -s tests -p test_source.py` for SDK-free coverage. The [source comparison](docs/source.md#reproduce) compiles reviewed fixtures only. Keep `check` static by default. A config file cannot authorize Cargo or supply arbitrary compiler switches. For [C and C++](docs/c.md#reproduce), test discovery without an SDK in `tests/test_csource.py`. Keep compatibility headers opt-in and document unsupported operations.

For changes to WASI inference, the local suite uses an inert eight-byte header. Run [the optional native comparison](docs/inference.md#reproduce-the-comparison) to validate real downloads against paired executables. Keep program fixtures in tests and examples. Inference rules must apply across commands.

Use a virtual environment with Python 3.11 or later. From the repository root, run the following commands.

~~~sh
python -m pip install -e ".[test]"
python -m unittest discover -s tests
python -m playwright install chromium
python tests/browser.py
python tests/delivery.py
python tests/task_browser.py
~~~

Set `CHROME` and `CHROMIUM` to a compatible executable if Chromium is already installed. Building the examples requires access to the package registries. The browser then opens the generated files offline. Downloads, a local Python comparison, changed inputs, cancellation, error handling and layout checks are part of the six workflows. See `build/verification.json` and `build/*.png`.

The delivery suite verifies a Compact ZIP and all six downloads in a bundle against the [reference results](docs/verification.json). It intercepts Lite requests with the pinned archive bytes, checks a same-length modification is rejected, then retries and runs with a new input without more requests. See `build/delivery.json`. For a runtime update, also try `py2page demo --lite --open` against jsDelivr. Verify the five requested paths, then disconnect and run again in the same tab.

The task suite builds the CSV demo with fast start and verifies its downloads, keyboard navigation, file sharing, separate task settings, clean Python state, option visibility and exclusion groups. For changes to startup behavior see the [cold-start comparison and cache rebuild](docs/startup.md) and [repeat timings](docs/performance.md).

Run `python tests/commands.py` to check seven more packages when changing argument discovery or output capture. It generates `build/commands.json` and checks the actual files. These checks are optional to keep everyday CI small.

For the [file apps](docs/files.md), `python tests/file_browser.py sqlite3` checks the small database example using Python's sqlite3 as a reference. Install ImageMagick 7 (`magick`), FFmpeg, ffprobe and Pandoc to run all four with `python tests/file_browser.py`. Add `--reuse` to retest HTML already in `build/files/`. The script records downloads, hashes and browser errors in `build/files/report.json`.

For the [standalone media app](docs/browser-media.md), install ffprobe and run `python tests/media_browser.py`. The test checks saved packet hashes and browser request limits with local and intercepted sources. Pass `--live` to explicitly include two public test clips. The separate `--watch-id=VIDEO_ID` opt-in checks a public YouTube video you have permission to download. It records a failed read separately from synthetic fixtures. See [media timings](docs/browser-media.md#local-mp4-export) for the offline benchmark. Run `python tests/media_large.py` with FFmpeg and ffprobe to check local editing above 32 MiB and the streaming save path, including cancellation with an existing destination. Add `--stress` to exercise a file above 512 MiB. Allow 2 GiB of temporary space for this option. The test supplies a real browser-private file instead of interacting with an OS dialog. Use `python tools/build_media_sample.py` only when changing the sample itself.

Run `python tests/media_examples.py` after changing media example binding. It checks the public option spellings, builds a five-task offline HTML page, switches between independent presets and compares the downloaded files with the original fixtures.

Run `python tests/media_transfer.py` for website downloads and cross-origin media. It opens a prefilled HTML file in offline Chromium, serves fictional HTTPS origins, checks a manual sign-in using a synthetic HttpOnly cookie, covers Lax and Strict navigation, checks the downloaded bytes and verifies that cancellation prevents a CDN request. No live site or personal profile is required.

Run `python tests/media_session.py` for changes to media access. After building, an offline Chromium context intercepts all HTTPS requests to a fictional course site. The browser manages synthetic Secure, HttpOnly cookies. The test verifies cookie updates, anonymous access, sign-in expiry, origin and redirect checks, videos, captions and saving to a private browser file. Never supply account data or real cookie files. The [report](docs/media-session.json) contains outcomes only.

Run `python tests/media_permissions.py` with Chromium and OpenSSL to test folder saves and signed cross-origin reads. The picker is simulated. Real browser-private handles store files for hash comparison. Two reserved test domains resolve to one temporary loopback TLS server. The isolated browser context accepts the fixture certificate and enforces CORS. See the [permission checks](docs/media-permissions.json).

Run `python tests/media_extension.py` to exercise the actual MV3 package files, simulated site permission lifecycle, downloaded bytes and the offline companion HTML. The automated fixture grants CORS. Follow the [installed check](docs/media-extension.md#verification) separately on a machine that permits developer extensions before claiming installed browser support.

For the [optional local runner](docs/video.md), install `.[test,native]`, Chromium, FFmpeg and ffprobe. Run `python tests/video.py` from the project root. It compares the catalog with a trusted installation, opens an offline editor and exercises the four presets against local fixtures. Keep network-facing integrations out of the ordinary unit tests.

For a UI change, check a text or table tool and an image tool. Try the keyboard, dark mode and a narrow window. Keep labels short and controls usable even when the filename is long. Never interpolate input files or program output into markup.

For an inference bug, provide a small public script or a pinned package, one command, the expected result and a synthetic input. Try to fix the shared field model first. Use the example TOML files for task-specific copy and constraints. Keep regressions focused so the browser suite stays small.

Exclude caches and generated HTML from commits. Do not attach secrets, confidential documents or pages containing private examples to an issue. When changing the runtime, review its Python version, digest, notices, package tags and offline loading behavior together.

## Check the repository and HTTP clients

Run `python tests/repository_browser.py`, `python tests/api_browser.py` and `python tests/github_browser.py` with Chromium and a Git installation that includes `git http-backend`. These use disposable loopback servers. No GitHub account or credentials are required. Compare the exported object IDs and files with native Git. Keep the simulated extension permission check separate from any browser test with real host permission. See [scope and limits](docs/repository.md) and [GitHub snapshot semantics](docs/github.md). Keep live remote writes out of the test suite.

## Refresh the README demo

Install the test dependencies and Chromium as described above. Install FFmpeg separately and make sure the `ffmpeg` executable is on your path. From the repo root, run

~~~sh
python tools/record_demo.py
~~~

The recorder uses `py2page demo --compact --fast-start --zip`. It runs only the reviewed palette example on the host for comparison. It rebuilds the HTML, drives the actual controls offline, verifies the downloaded SVG and writes `docs/demo.gif`, `docs/demo.png` and `docs/try/palette.zip`. The recording step is optional for normal development and CI. See [first-run notes](docs/first-run.md) for presentation references and verification details.

Readers should be able to try the example without an account or a hosted app. Keep source and configuration links relative. Check the ZIP in a fresh directory, verify that it contains just `palette.html`, and test the wheel's `py2page demo` command outside the checkout.
