# Design notes

## One working command is the interface boundary

One CLI can expose dozens of options, while a person receiving a file might only need to choose a worksheet and a delimiter. A known working invocation gives the builder an ordered set of arguments, their initial values and the files involved. The [six browser workflows](verification.json) check the files produced by those specific tasks.

A command is split once into argument tokens. Each field describes how those tokens are rebuilt. A number can carry a unit, a flag can disappear, an output can be fixed, and a file can have a virtual path independent of the original filename. The form can reorder fields visually while execution retains the original token sequence. No shell is involved.

| Source | Responsibility |
| --- | --- |
| `cli.py` | Explicit TOML and command-line options, reporting and atomic HTML writes |
| `packages.py` | Verify runtime archive, resolve wheels, inspect console entry points and wheel paths |
| `analyze.py` | Static syntax inspection, limited constant folding, example tokens and field overrides |
| `build.py` | Schema version 1, explicit source and sample files, notices, compressed assets and HTML |
| `web/ui.js`, `web/app.js` | Native form controls, validation, worker lifecycle, theme and language |
| `web/worker.js`, `web/run.py` | Pyodide boot, original command, captured streams, changed files and ZIP |
| `web/preview.js` | Read-only subtitle, table, code, text and image previews |

`check --json` exposes the same schema used by the page, without embedded binaries. The report contains argument values. Treat it as potentially sensitive.

## Runtime choices

The builder uses [Pyodide](https://github.com/pyodide/pyodide) 314.0.8 with CPython 3.14.2, the standard library and an in-memory Emscripten filesystem. The [worker guide](https://github.com/pyodide/pyodide/blob/main/docs/usage/webworker.md) explains why Python runs off the UI thread. In the tested Chromium, starting a module-type Blob worker on a local page failed. A classic Blob worker with dynamic imports for both ES modules worked. The page intercepts runtime resource requests in that worker and serves embedded bytes. The index URL is a non-routable placeholder.

The page can prepare a fresh runtime while someone fills out the form. An unused warm worker expires after 90 seconds. Program installation and user input are deferred until a run. Finishing, cancelling or timing out destroys that interpreter, which avoids leaking module state, files and global settings between runs. This trades some startup latency for predictable behavior.

The runner captures stdout and stderr separately and compares file content before and after invocation. New or modified regular files take priority. Multiple results get a ZIP. When no files changed, stdout or diagnostics can still be downloaded. Non-zero exit codes remain visible and uncaught exceptions include a traceback in the log.

We kept the UI in plain HTML, CSS and JavaScript to limit the runtime payload and avoid requiring a new app definition from the CLI author. The successful path needs neither a frontend build toolchain nor server infrastructure.

## UI references applied

See the [first-run notes](first-run.md) for the README, offline demo and recording references.

- [IBM Carbon forms](https://github.com/carbon-design-system/carbon-website/blob/main/src/pages/patterns/forms-pattern/index.mdx) and [file uploader](https://github.com/carbon-design-system/carbon-website/blob/main/src/pages/components/file-uploader/usage.mdx) informed top-aligned labels, consistent control heights, file metadata, drag alternatives and one primary action.
- [GitHub Primer typography](https://github.com/primer/design/blob/main/content/foundations/typography.mdx) informed the small set of type sizes, relative units, aligned left edges and hierarchy through weight. Latin text uses an embedded Inter variable font. Other scripts fall back to local fonts.
- [GOV.UK layout](https://github.com/alphagov/govuk-design-system/blob/main/src/styles/layout/index.md) informed the capped page width, readable line length and single column at narrow widths. Larger screens reserve approximately 40% for controls and 60% for content.
- [Vercel Web Interface Guidelines](https://github.com/vercel-labs/web-interface-guidelines/blob/main/command.md) informed focus indicators, live status text, reduced motion, long strings and keyboard access to actions.

The repository screenshots come from offline browser sessions. The tests check overflow at 320, 390, 768 and 1280 CSS pixels. A narrow desktop viewport does not establish real-device support.

## Trust boundary

- The host reads syntax trees and wheel metadata. It does not install or run the target project's build hooks. Only explicit local files are bundled. Review configurations, including dependency names, before building.
- A pinned digest verifies the runtime. Wheel digests come from the pinned runtime index or from PyPI metadata over HTTPS. This detects corruption but does not make upstream code trustworthy. The cache is local to the builder. Keep it private.
- The page blocks direct network connections via CSP and uses a worker-local asset map. Program text is rendered as text, and SVG is shown through an image element. The application includes no telemetry.
- A worker is a responsiveness and state boundary. Python can still interact with browser APIs through JavaScript. Malicious code or archives may exhaust memory before limits apply. Treat generated pages, HTML/SVG downloads, scripts and spreadsheets as active content. Never run untrusted programs with private inputs. If hosting a page, use an isolated origin without credentials.
- No broad compatibility claims follow from static checks. Browser tests use specific package versions, commands and small fixtures.

## Next

Prioritize unseen example commands, compact opt-in Click and Typer metadata, and a lockfile replay mode for reproducible builds. Profile interpreter startup on laptops and real phones before adopting runtime reuse. A static hosting workflow can follow when those interfaces settle.
