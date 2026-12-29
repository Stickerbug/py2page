# Design notes

## Each working command describes one task

One CLI can expose dozens of options, while a person receiving a file might only need to choose a worksheet and a delimiter. A known working invocation gives the builder an ordered set of arguments, their initial values and the files involved. The [six browser workflows](verification.json) check the files produced by those specific tasks.

A command is split once into argument tokens. Each field describes how those tokens are rebuilt. A number can carry a unit, a flag can disappear, an output can be fixed, and a file can have a virtual path independent of the original filename. The form can reorder fields visually while execution retains the original token sequence. No shell is involved.

| Source | Responsibility |
| --- | --- |
| `cli.py` | Explicit TOML and command-line options, reporting and atomic HTML writes |
| `collection.py`, `toolbox.py`, `web/toolbox.js` | Assemble independent tools and share identical assets in a single [offline toolbox](toolbox.md) |
| `recipes.py` | List and export the installed example catalog without coupling the project analyzer to test data |
| `local.py`, `entrypoints.py`, `sample_tree.py` | Trace local imports, follow entry modules, map explicit sample trees to virtual paths |
| `packages.py`, `runtimes.py`, `resolver.py`, `sdist.py` | Check target ABI, search dependencies, read wheels and static source packages |
| `javascript.py`, `npm.py`, `js_sources.py` | Select bins, stage imports and registry dependencies, verify npm archives |
| `web/inspect.cjs`, `web/imports.cjs`, `web/link.cjs` | Parse declarations, trace imports and bundle reviewed code without running the target |
| `web/node-runtime.mjs`, `web/engine-javascript.js` | Provide an in-memory filesystem, streams and a subset of Node APIs in the browser |
| `verify.py`, `adapt.py` | Run trusted samples in Chromium, check downloads and retry bounded Python or JavaScript changes, retaining all output assertions |
| `analyze.py` | Static syntax inspection, limited constant folding, example tokens and field overrides |
| `declarations.py`, `tasks.py` | Parser metadata, task titles, visibility, input sharing and display order |
| `project.py`, `csource.py` | Discover local C, C++, Go and Rust entry points, read literal getopt declarations, help blocks and Go flags |
| `ctoolchain.py` | Locate Zig or the WASI SDK and construct a fixed compiler invocation for [C and C++](c.md) |
| `compiler.py`, `wasm_interface.py` | Build [trusted source](source.md), inspect import/export tables and hand the bytes to the shared WASI host |
| `arguments.py`, `helptext.py`, `inference.py` | Bind saved declarations or infer option arity from examples, keeping the original spelling and separators |
| `wasi.py`, `web/engine-wasi.js`, `web/wasi-files.js` | Plan [WASI tasks](inference.md), validate the guest interface in a worker, mount virtual files and capture changed bytes |
| `build.py` | Single and multi-task schemas, per-tool inputs, wheel pool, notices and rendering |
| `web/tasks.js` | Task navigation, drafts, option groups, search, conditions and exclusions |
| `assets.py` | Gzip, cached Zstandard frames and pinned Lite resource descriptions |
| `collection.py`, `output.py` | Tool discovery and protected HTML and ZIP writes |
| `web/compact.js`, `web/lite.js` | Optional compact decoder and integrity-checked loader |
| `web/ui.js`, `web/app.js` | Native form controls, validation, worker lifecycle, theme and language |
| `web/worker.js`, `web/run.py` | Pyodide boot, original command, captured streams, changed files and ZIP |
| `pdf_preview.py`, `web/pdf-worker.js` | Conditional PDF.js packaging and isolated, page-at-a-time rasterization |
| `web/preview.js` | Read-only subtitle, table, code, text and image previews |
| `media.py`, `web/media.js` | Browser media task schema, source selection and audio or video previews |
| `web/media_runtime.py`, `web/media-worker.js` | Restricted yt-dlp transport, format selection and packet copying |
| `web/media-net.js`, `web/media-disk.js` | Bounded HTTPS reads and direct writes to a user-selected file |

`check --json` exposes the same schema used by the page, without embedded binaries. The report contains argument values. Treat it as potentially sensitive.

## Runtime choices

The default Python profile uses [Pyodide](https://github.com/pyodide/pyodide) 314.0.8 with CPython 3.14.2, the standard library and an in-memory Emscripten filesystem. The [worker guide](https://github.com/pyodide/pyodide/blob/main/docs/usage/webworker.md) explains why Python runs off the UI thread. In the tested Chromium, starting a module-type Blob worker on a local page failed. A classic Blob worker with dynamic imports for both ES modules worked. The page intercepts runtime resource requests in that worker and serves embedded bytes. The index URL is a non-routable placeholder.

[Other browser interpreters](../src/py2page/runtimes.py) are available for packages with older Python constraints. The JavaScript profile uses Node.js only to build an offline browser bundle. On each click it gives a fresh worker a virtual filesystem, a limited process API and immutable bundled modules. Package install scripts stay disabled. A literal argument to `createRequire` can resolve a browser built-in even when a separate ES module wraps the loader. The linker follows bounded, static path expressions to the CSS and JS that a published CLI reads as data. Only named public files under the staged root are eligible. See [runtime boundaries](projects.md).

The [media app](browser-media.md#how-it-works) can finish a direct file job inside its worker without sending a Python runtime. It separates the initial browser read, synchronous extraction from the captured page, and the final bounded fetch. The same-origin and public media checks apply to the selected URL. There is no fallback to a server.

A page can share compiled WebAssembly and immutable assets across fresh workers. Preparation installs dependencies in a new interpreter and loads the runner. The user's files and program entry point wait until Run. A standby worker expires after 60 seconds or on hiding the tab. Completion, cancellation and timeout terminate the active worker. Read the [timing notes](performance.md) for the cache, limits and measurements.

On request, the builder includes [checked bytecode for frequently imported standard library modules](startup.md). The interpreter, worker lifetime and network policy stay the same. No user program is run to generate the cache.

The runner captures stdout and stderr separately, including writes to Python's original output streams. It compares file contents before and after invocation. New or modified regular files take priority. Multiple results get a ZIP. When no files changed, stdout or diagnostics can still be downloaded. Non-zero exit codes remain visible and uncaught exceptions include a traceback in the log.

We kept the UI in plain HTML, CSS and JavaScript to limit the runtime payload and avoid requiring a new app definition from the CLI author. The successful path needs neither a frontend build toolchain nor server infrastructure.

## UI references applied

See the [first-run notes](first-run.md) for the README, offline demo and recording references.

- [IBM Carbon forms](https://github.com/carbon-design-system/carbon-website/blob/main/src/pages/patterns/forms-pattern/index.mdx) and [file uploader](https://github.com/carbon-design-system/carbon-website/blob/main/src/pages/components/file-uploader/usage.mdx) informed top-aligned labels, consistent control heights, file metadata, drag alternatives and one primary action.
- [GitHub Primer typography](https://github.com/primer/design/blob/main/content/foundations/typography.mdx) informed the small set of type sizes, relative units, aligned left edges and hierarchy through weight. Latin text uses an embedded Inter variable font. Other scripts fall back to local fonts.
- [GOV.UK layout](https://github.com/alphagov/govuk-design-system/blob/main/src/styles/layout/index.md) informed the capped page width, readable line length and single column at narrow widths. Larger screens reserve approximately 40% for controls and 60% for content.
- [Vercel Web Interface Guidelines](https://github.com/vercel-labs/web-interface-guidelines/blob/main/command.md) informed focus indicators, live status text, reduced motion, long strings and keyboard access to actions.

The repository screenshots come from offline browser sessions. The tests check overflow at 320, 390, 768 and 1280 CSS pixels. A narrow desktop viewport does not establish real-device support.

## Trust boundary

- The Python and JavaScript paths inspect syntax and package metadata. They do not invoke package build hooks or npm lifecycle scripts. A local entry can pull in reachable modules and package data. Review these files and any explicit sample folder. Compiled source builds may invoke a local toolchain and require separate trust decisions. Bundling a folder opts in to [directory discovery](delivery.md#put-several-tools-in-one-file). Review configurations, including dependency names, before building.
- A pinned digest verifies the runtime. Wheel digests come from the pinned runtime index or from PyPI metadata over HTTPS. This detects corruption but does not make upstream code trustworthy. The cache is local to the builder. Keep it private.
- Offline and Compact block direct connections via CSP by default. The [browser media profile](browser-media.md) offers two link modes for the ordinary page and a separate optional extension.
  - With `--media-links`, the policy permits HTTPS. The pinned adapter reads public resources without credentials. A generic HTML5 page may reference a different HTTPS origin for the selected video or subtitle. A fresh MessageChannel pauses that job until the user approves a single resource on the displayed origin. The worker retains the URL and checks it again before the final read. Cancel terminates the worker. Each response must still allow CORS.
  - The separate **Download via site** link opens only the validated address entered by the user or explicitly embedded at build time. It never takes a URL from an extractor. Normal top-level navigation rules govern cookies and redirects, and the app has no access to the response or its download status.
  - Sign-in opens the source site's home page in a separate tab with no opener or referrer. The builder accepts an optional plain path on a fixed origin. Editing the source to another origin drops that path. There is no credential import, session detection or automatic retry.
  - A recognized single YouTube URL permits a normalized watch request and, for the selected video, a Google Video playback URL only. See [the transport rules](browser-media.md#what-can-the-page-access).
  - With `--media-session`, the worker and direct save share one fixed HTTPS origin and require HTTPS hosting. The CSP defaults to `'self'`. With `--media-origin`, that single origin replaces `'self'`. All media reads omit credentials by default. One-run consent enables `same-origin` for the app origin, or `include` with CORS and a non-safelisted `X-Media-Session` marker for a configured peer. The browser requires a successful preflight or a valid cached grant for a credentialed cross-origin GET. Trusted hosting and server-side authorization remain essential.
  - With [`--media-extension`](media-extension.md), only a copy of the pinned profile receives a site origin. The companion archive uses a Manifest V3 toolbar event to open its own page. Its CSP allows static local scripts, a static local worker and WASM compilation. The normal Blob worker and embedded modules remain in the separate HTML. No code from a website is imported. The UI requests a single optional host permission from a user action, listens for removal and rechecks access before work. Media fetches omit credentials. The worker checks every selected video or subtitle against the same fixed origin as the UI.
  - For media results the optional directory handle stays in main-page memory. Only the save action can acquire or use it. Reset, disconnect and page exit drop the reference. A task change aborts unfinished work. The task specification contains relative path segments and a collision policy. No filesystem handle is passed to Python or kept in persistent storage.
- Lite permits five fixed paths until all five responses pass integrity checks, then adds an offline policy before creating the worker. The worker resolves assets locally in all modes.
- Program text is rendered as text, and SVG is shown through an image element. The application includes no telemetry.
- A worker is a responsiveness and state boundary. Python can still interact with browser APIs through JavaScript. Malicious code or archives may exhaust memory before limits apply. Treat generated pages, HTML/SVG downloads, scripts and spreadsheets as active content. Never run untrusted programs with private inputs. Use an isolated, credential-free origin for ordinary apps. Treat the optional hosted session app as trusted first-party code with access to the hosting site and the configured media origin.
- No broad compatibility claims follow from static checks. Browser tests use specific package versions, commands and small fixtures.

## File processing engines

[Single-file apps](files.md) share the form, task model, downloads and worker lifecycle with the other tools. `filetools.py` translates supported examples into ordered fields and keeps virtual paths separate from explicit samples. Each page bundles one pinned runtime. FFmpeg uses its single-thread CLI. ImageMagick applies operations in order through its wasm32 image API. Pandoc accepts a conversion options object through a WASI host. SQLite uses the database API and a read-only deserialized snapshot. The browser reuses an immutable compiled module where supported. Each job owns a new instance, memory and filesystem. The app projects document previews onto a small set of text elements and keeps the original output bytes for download.

## Next

Prioritize unseen command families, nested subcommands and a lockfile replay mode for reproducible builds. Profile interpreter startup on laptops and real phones before adopting runtime reuse. A static hosting workflow can follow when those interfaces settle.
