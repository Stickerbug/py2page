# Local execution and file size

## JavaScript profiles in 0.25

The builder separates binary resources from JavaScript source. It stores compressed assets once and passes the indexed bytes to a fresh worker. The page can also reuse an immutable Blob containing the bundled module instead of reassembling it from source on each click. User data and interpreter state do not carry over.

In a development comparison, default offline HTML measured as follows. Values are bytes. These snapshots isolate a change to resource packing. They are not final release sizes.

| Command | Before | Separate assets |
| --- | ---: | ---: |
| marked | 468,006 | 461,733 |
| @shikijs/cli | 3,238,751 | 3,128,390 |
| TypeScript 5.9.3 | 5,727,875 | 4,428,382 |
| @rollup/wasm-node 5.2.1 | 2,002,097 | 1,882,648 |

A separate comparison measured the reusable module Blob. In offline Chromium 158.0.8127.0 on a shared Linux host, two pages were exercised alternately for eight runs each. Each click used a fresh worker, without standby. The numbers below are medians after discarding the first run, from button click to the Run button being enabled again. Saving files was outside this interval. Downloads were compared on every run.

| Command | Reassemble each time | Reuse Blob |
| --- | ---: | ---: |
| marked | 83 ms | 73 ms |
| TypeScript 5.9.3 | 1,112 ms | 963 ms |
| @shikijs/cli | 352 ms | 279 ms |
| SWC | 354 ms | 249 ms |

Use `python tools/measure_js.py before.html after.html --rounds 7` with trusted, deterministic pages and Playwright. The [harness](../tools/measure_js.py) includes one warm-up in addition to the requested rounds. Timing depends on inputs, browser, hardware and automation. This measures repeated use on an open page. It says little about cold startup or performance on a real phone. See [delivery sizes](delivery.md) for the current Python and converter examples.

## Python worker model introduced in 0.4

Each run gets a new worker, Python interpreter and filesystem. Once the first worker is ready, the page retains a compiled WebAssembly module when the browser supports cloning it, plus up to 32 MiB of expanded immutable runtime and package files. The cache lives in the current document. It never contains user uploads, Python state or results. There is no persistent cache of private inputs.

While the page is visible, the app can prepare **one** unused worker. It starts after open or a result, or on interaction. It initializes Python, installs bundled dependencies and loads the built-in runner. The target script and user inputs are sent at Run. Hiding the tab or waiting 60 seconds releases an unused worker. On devices reporting at most 2 GiB of memory or a data saving preference, background timers and the expanded cache are skipped. Interacting with the form can still start a worker. Lite waits for the verified runtime download.

## A small comparison

One offline Chromium 158.0.8127.0 session on a shared Linux cloud computer. The two versions used the same Pyodide 314.0.8 and Python 3.14.2. We used default offline HTML in separate browser contexts. For each file, we measured the initial result, two immediate repeats and one fully prepared run. Each download matched its [reference hash](verification.json). The test observed no HTTP(S) requests.

| Workload | Version | First result | Immediate repeat, mean of two | Background preparation before warm click | Warm click to result |
| --- | --- | ---: | ---: | ---: | ---: |
| Palette | 0.3 | 5.55 s | 5.31 s | 3.78 s | 0.26 s |
| Palette | 0.4 | 5.01 s | 3.42 s | 2.84 s | 0.17 s |
| Black | 0.3 | 5.79 s | 5.97 s | 3.69 s | 2.19 s |
| Black | 0.4 | 5.89 s | 4.97 s | 3.45 s | 1.67 s |

Palette runs on open, so its first result includes loading the page. Black starts on a click. Timing ends when Download becomes available. The actual download and hash check happen afterwards. A warm click comes after the worker reports readiness. Preparation still uses CPU and memory and may overlap with editing. An immediate repeat starts with another click after checking the previous output.

Immediate repeats in this sample took about 36% less time for Palette and 17% less for Black. First-run results were mixed. Black still imports and executes its own Python modules on every run. Small samples, shared machine load and browser implementation details limit these comparisons. There is no timing threshold in CI. Neither phone performance nor peak memory was measured.

## Reproduce

With each version installed in turn, build the same fixtures in a directory named `baseline` or `new`. Use the filenames below so the [measurement script](../tools/measure_runs.py) can choose the correct reference.

~~~sh
py2page demo -o new/demo.html
py2page build -c examples/black.toml -o new/black.html
~~~

After installing the test dependencies, run from the newer checkout.

~~~sh
python tools/measure_runs.py baseline/demo.html new/demo.html new/black.html baseline/black.html
~~~

The script uses Playwright offline, observes worker messages and the download button, and saves `build/performance.json`. See the [recorded measurements](performance.json). In that file, `prepare_ms` is remaining preparation after the click, `warm_ms` is work started before the click, and `execute_ms` covers task invocation and result collection. The built-in runner imports moved into preparation in 0.4. Compare end-to-end timings across versions.

