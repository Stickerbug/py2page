# Cross-project browser checks

The everyday test path is intentionally short. For a local change, start with `python -m unittest discover -s tests` and the affected [browser suite](../../CONTRIBUTING.md). The 450-command comparison is optional. It is useful for release checks and for finding recurring failures across parsers and runtimes.

## One case

From a checkout, with Python 3.11+ and Node.js 20+ for npm cases, run the following commands.

~~~sh
python -m pip install -e ".[matrix]"
python -m playwright install chromium
python tests/compat/run.py --suite study --fast-start --timeout 180 \
  --report build/sample.jsonl --keep build/apps pysubs2
~~~

`CHROMIUM` may point to a compatible browser. The default JavaScript linker runs with Node and a pinned esbuild-wasm distribution. To use a reviewed native esbuild 0.28.2 instead, set `PY2PAGE_ESBUILD` to its absolute path. Use the normal linker for CI. The large comparison used the native linker for throughput.

Examine the `stage` field in every JSONL record. The runner deliberately continues past individual failures. It does not fail the whole process on a failed CLI case. `--inspect` stops after static processing and cannot be exported as a real result. Keep private JSONL files outside the source tree or under `build/`. They can contain program output, sample data and paths.

## Evidence

- Each CSV fixes a package name, version, one example command and a source link. A companion case generator creates small synthetic inputs and checks actual downloaded content. Checks include JSON values, CSV rows, image headers, archive members, document text and diagnostic output.
- `run.py` executes the real local HTML through Playwright with a fresh, offline context. It checks the argument vector, return code, downloaded filename, bytes and a task-specific predicate. Several commands are expected to report findings with a nonzero code. Passing output can be useful without matching the byte sequence from another interpreter.
- Primary trials use the original command plus sample files or stdin. They use offline mode, a generous 180 second application limit and Python startup bytecode where applicable. Eligible `--defaults` cases omit the command and input-mode hint. Follow-ups use the separate `followups.json` or `npm-followups.json`. An automatic follow-up invokes the public `--adapt` CLI and then independently checks its output.
- A cold build needs access to public package registries. `PY2PAGE_CACHE` changes the cache path. `PY2PAGE_CACHE_ONLY=1` uses previously cached metadata and fails on a miss. Resolve missing downloads before exporting a comparison. Keep the cache private. Versions of indirect dependencies can change.

| Set | Python | npm | Purpose |
| --- | ---: | ---: | --- |
| `study` | 98 | 0 | Adapted local tasks from the earlier study. Two network workflows excluded |
| `extra` and `npm` | 50 | 40 | Additional projects and fixtures |
| `heldout` and `npm_heldout` | 52 | 30 | Former unseen tasks, now regression checks |
| `challenge` and `npm_challenge` | 30 | 20 | Larger workflows, plugins, compilers and native dependencies |
| `fresh` and `npm_fresh` | 20 | 10 | Prospective first results archived in [first-results.json](first-results.json), then used for development |
| `audit` and `npm_audit` | 30 | 20 | [Original results](audit-first.json) preserved before changes |
| `unseen` and `npm_unseen` | 10 | 10 | [First results](unseen-first.json) for a further group before development |
| `forward` and `npm_forward` | 15 | 15 | [Original results](forward-first.json) before follow-up work |
| `frontier` and `npm_frontier` | 25 | 25 | [First trials](frontier-first.json) including project trees and scientific tools |
| `outlook` and `npm_outlook` | 25 | 25 | [First trials](outlook-first.json) including compilers, test runners and notebook tools |
| `reserve` and `npm_reserve` | 10 | 10 | [First results](reserve-first.json) frozen before development. See native checks below |

## Checking fixtures against real executables

For stdout-only cases with an explicit `--json` option, the browser can name the download `output.json`. The verifier checks this filename as well as the ordinary console streams. A case with a named output still requires that exact path. The content assertion is unchanged.

Of the 20 requests in `reserve`, two repeat packages and versions already seen in `frontier` (Pyment and UnoCSS). Their inputs differ. Both passed directly. The [frozen record](reserve-first.json) preserves all 20 initial outcomes (7 direct, 8 including automatic adjustments). Only 18 are first encounters with the package (5 direct, 6 including automatic adjustments). The exporter compares normalized package names across suites within each ecosystem, retains the extra tasks with distinct starter IDs and excludes repeats from the unseen filter. Once measured, these 20 became regression cases. The previous inputs and assertions remain unchanged. Two npm tasks have explicit trusted-code settings. TS Standard also uses a TypeScript 5 compiler.

For `reserve` we checked each command on Linux **before** testing its HTML, including nonzero statuses for diagnostic and in-place commands. All 20 passed the same content predicates as the browser cases. [Reference records](../../docs/cli/reserve-native.json) include byte counts and hashes. Dates, temp paths and metadata can change these hashes. Only the absolute source URL inside the synthetic V8 profile is relocated to the native temporary directory.

This step runs real software with normal host privileges. Use a disposable, trusted environment. The application builder never invokes this test. Install the exact versions from the two reserve CSVs yourself in isolated environments and pass their bin directories in search order. The harness does not install or verify your local versions.

~~~sh
python tests/compat/native.py --bin /path/to/python-tools/bin \
  --bin /path/to/node-tools/node_modules/.bin --output build/native.json
~~~

The recorded run used Python 3.12, Node 24, Tesseract 5.5.0, coverage 7.13.4 and setuptools 80.9.0. We isolated `nbdev` with dependencies available before 2026-12-01, `ts-standard` with TypeScript 5.0.4, and Closure Compiler in a separate npm directory. Keep these directories first when multiple versions are installed. We used wheel-only installs and skipped npm install scripts. These choices only affect the host references.

The [additional trials](variants.py) document corrected fixtures, alternate commands and other versions. Their outputs do not override the scores of the pinned tasks.

## Optional full comparison

~~~sh
python tests/compat/report.py build/matrix --run --resume --automatic \
  --html build/compatibility.html --examples build/starters.zip
python tests/compat/viewer.py build/compatibility.html
python tests/compat/replay.py build/starters.zip --data build/matrix/summary.json \
  --package pysubs2 --report build/replayed.jsonl
~~~

`--automatic` adds a second measurement. It applies the public `--adapt` option to **every** first-pass failure, preserving the version, command and inputs. It reuses any trial whose sole adjustment was `--adapt`. If a listed automatic remedy succeeds without any changes, the original run must have already passed with the same output name, digest and exit code. It counts once as a direct pass. A successful automatic retry takes precedence over manual adjustments in the summary. A failed one remains visible alongside any manual retry. Rerun one such case by appending `--adapt` to the one-case command above. To check only the original and listed follow-ups, omit `--automatic`.

Only resume runs with the **same** source revision, settings and environment. Omit `--run` to recheck existing JSONL evidence, retaining `--automatic` when re-exporting a comparison that includes the uniform retries. The exporter rejects missing or duplicate cases, wrong settings, incomplete runs and false passes, including an unexpected argument vector or missing download digest. It publishes bounded failure categories instead of raw logs. Open `build/compatibility.html` directly. The download buttons contain individual editable projects.

The starter archive contains an index and a folder per passing task. `replay.py` calls the ordinary build CLI from a new directory per example and runs the resulting page **without** filling in any inputs, including stdin. Omit `--package` to test the full archive. Running it executes third-party code in the browser. Use only your reviewed archive and reports. The file is for a maintainer's release check.

After testing every starter, combine the private JSONL records with `python tests/compat/attest.py build/starters.zip build/replayed.jsonl --data build/matrix/summary.json -o build/replay.json`. It requires complete coverage with matching commands, outputs, exit codes, Chromium and no external requests. [Recorded starter results](../../docs/cli/replay.json) also show which output hashes changed.

For a new release keep the original independent results as historical evidence. A rerun of an old suite is a regression check. Register new unseen rows and their acceptance criteria before inspecting their results. Do not use task names, fixtures, the starter archive or recorded outputs as fixes in the generator. The catalog is used exclusively by `demo`.

After review, refresh `docs/cli/compatibility.json`, screenshots, the single-file report ZIP under `docs/try` and `examples/starters.zip` together. Verify that the bundled index matches the report, run the starter checks, and refresh the counts in both languages. Keep raw browser logs out of the release.
