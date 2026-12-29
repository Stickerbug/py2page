# Which commands work offline?

[**Download the searchable report**](try/compatibility.zip?raw=1) · [All starter projects](../examples/starters.zip?raw=1) · [Machine-readable results](cli/compatibility.json) · [中文](compatibility.zh-CN.md)

Open `compatibility.html` from the ZIP. Search by package name or command, expand a passing task and choose **Download example**. Each project has a `page.toml`, a build recipe and public sample inputs where needed. After [installing the builder](projects.md), run `py2page build -c page.toml -o app.html` in the extracted folder. The report works offline. A first build typically needs registry access.

The installed builder includes the same 403 examples. Run `py2page demo --list csv` to browse matches, `py2page demo pysubs2 --open` to try the subtitle converter, or `py2page demo pysubs2 --export captions` to get editable files. Normal builds do not consult the example library.

![Searchable report showing direct passes and the effect of follow-up changes](cli/compatibility.png)

## Results on 450 pinned tasks

In version 0.25, **334 of 450** commands passed as supplied. With `--adapt`, **357** passed without manual changes. **403** passed when including manual follow-ups. In the newest independent group, **17 of 30** passed as supplied and **18** with the same retry policy.

| First passing condition | Python | npm | Total |
| --- | ---: | ---: | ---: |
| Pinned command with sample inputs | 232 | 102 | **334** |
| Same command after automatic retries | 21 | 2 | **23** |
| Manual settings or dependencies | 6 | 15 | 21 |
| Revised example or invocation | 7 | 3 | 10 |
| Changed package version | 10 | 2 | 12 |
| Alternative WebAssembly engine | 1 | 2 | 3 |
| Did not pass | 28 | 19 | **47** |
| Tested | 305 | 145 | 450 |

Each row is counted once. All 116 first-pass failures had an automatic trial with the same inputs, requested version, command and acceptance checks. A successful retry takes priority over a manual workaround. The 46 other successes require a developer decision. Expand each result for the exact change and reproduction command.

Each pass required offline Chromium 158.0.8127.0 to load the page via `file://`, execute the expected argument vector, return an accepted exit code, and deliver a download with the expected name and content. Some diagnostic commands intentionally exit nonzero. No HTTP or HTTPS requests were observed for the passing pages. Browser tests used local data. Builds may fetch public packages. These are selected local workflows, many used during development. They do not estimate the fraction of all CLI projects that will run.

All twelve original priority tasks passed directly. They cover pysubs2, segno, xlsx2csv, sqlparse, Markdown, docx2txt, webvtt-py, ftfy, ExifRead, json5, chardet and toml-sort. Black, isort, autopep8, pyflakes, csvkit, markdown-it-py, markdown2, pdfminer.six, mammoth and pytest also passed directly. MkDocs and PDFPlumber needed automatic adjustments.

### Do the downloaded projects work?

All [403 starter projects](cli/replay.json) were rebuilt in new directories and run as delivered in offline Chromium. The test driver supplied no additional inputs. Each passed the argument, exit code, file and content checks. Of those, **375** also matched the earlier SHA-256 digest exactly. The other **28** passed their content checks with different bytes. Some output formats include timestamps, generated identifiers or document metadata. Replaying these examples checks distribution quality and does not add new independent trials.

## What if the builder only gets a package and sample?

For 153 simple tasks with just a file or standard input, we removed the example command and input-mode hint. **121 passed** with the expected arguments and output, including 81/103 Python and 40/50 npm tasks. This subset excludes complex option combinations. Use `--bin` to pick an entry point and `-e` to provide a known invocation for ambiguous cases.

## Independent evaluation

The last [15 Python](../tests/compat/forward.csv) and [15 npm](../tests/compat/npm_forward.csv) tasks had frozen inputs, commands and [acceptance checks](../tests/compat/forward.py). The generator was frozen before testing. The first run includes test-case errors as failures. Python passed 9/15 and npm 8/15. Examples include building a wheel with Flit, generating Parquet from CSV, rendering a JUnit report and editing a file in place. An automatic retry supplied a missing runtime dependency for pybadges. No per-project adjustments were used for this group.

| Earlier sample | First run | Current direct | With automatic retries | Including manual follow-ups |
| --- | ---: | ---: | ---: | ---: |
| [30 tasks](../tests/compat/first-results.json) | 14 | 18 | 22 | 26 |
| [50 tasks](../tests/compat/audit-first.json) | 30 | 33 | 34 | 41 |
| [20 tasks](../tests/compat/unseen-first.json) | 9 | 9 | 13 | 15 |
| Total | 53 | 60 | 69 | 82 |

These earlier examples became regression tests after their first run. The report preserves original evidence, including an incorrect expected status for pixelmatch. The older `heldout` and `challenge` sets are also regression tests. We reused 98 local tasks from the original study and excluded two online tasks. HTTPie was later exercised with an offline invocation. On a common 200-task Python subset, version 0.24 passed 119 directly and this build passed 166. Fixtures and timeouts were also refined, so the difference includes changes in the tests.

## Why an attempt can fail

- Native dependencies, external executables and interactive terminals remain limiting factors. Examples include CairoSVG, OCRmyPDF and sharp-cli. Ruff, esbuild and Rollup count separately as engine changes.
- Dynamic imports, native plugins and runtime code generation can limit npm compatibility. Fifteen passing examples require an explicit `--js-codegen` decision when using `demo`. Only enable it for trusted code and data. The builder never grants it automatically.
- Commands such as Grip can produce an HTML error page. The content check caught it. Other failures include a wheel whose compatibility tag differed from the Hatchling fixture and an unexpected output layout from cpy. These remain failed tests.
- Remote clients, full-screen terminals, long-running daemons and arbitrary host processes are outside this benchmark. An offline task from a package provides no evidence about its online services.

The [reproduction guide](../tests/compat/README.md) covers the release checks. Measured HTML sizes are for the recorded candidates. Generated examples preserve effective adjustments in their configurations. Indirect dependency resolution may change. See also the separate comparisons for [WASI commands](cli.md), [Go and Rust](source.md), [C and C++](c.md) and [mixed toolboxes](toolbox.md).
