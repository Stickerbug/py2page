# First results in 0.5

For an offline page people will open frequently, try the following command.

~~~sh
py2page demo --compact --fast-start --open
~~~

The standard library in Pyodide 314.0.8 arrives as Python source. Importing modules during initialization means compiling much of that source on each new worker. Fast start adds checked bytecode for **126 modules** used to initialize a blank page and the runner. It retains the original sources. Nothing in a target script or wheel is compiled or executed on the build host.

The switch is opt-in. A single page can set `fast_start = true` in TOML. The flags `--fast-start` and `--no-fast-start` override that choice. For a bundle, choose the flag once for the whole collection. Lite requires the original CDN bytes and rejects fast start. No new browser dependency, persistent storage, or network request is involved.

## Measurements

Three fresh launches per row on a shared Linux computer running Chromium 158.0.8127.0, Python 3.14.2 in Pyodide 314.0.8. Time starts at navigation to the local file and ends when the first result is downloadable. The palette runs on open. Black gets a Run click immediately after the DOM is ready. Chromium launches with a new profile each time. Process launch and the actual download are excluded. The operating system's file cache was not flushed.

| App | Version and flags | HTML | Median | Observed range |
| --- | --- | ---: | ---: | ---: |
| Palette | 0.4 default | 8.25 MiB | 5.19 s | 3.90–6.63 s |
| Palette | 0.5 default | 8.25 MiB | 5.40 s | 4.58–6.10 s |
| Palette | 0.5 `--fast-start` | 9.83 MiB | 2.06 s | 2.03–2.64 s |
| Palette | 0.5 `--compact` | 5.90 MiB | 4.86 s | 4.85–5.20 s |
| Palette | 0.5 `--compact --fast-start` | 6.98 MiB | 2.57 s | 2.19–3.53 s |
| Black | 0.5 default | 8.99 MiB | 8.11 s | 7.38–8.76 s |
| Black | 0.5 `--fast-start` | 10.57 MiB | 4.02 s | 3.70–6.01 s |

All 21 downloads matched the [reference hashes](verification.json). The browser was offline and observed no HTTP or HTTPS requests. See the [raw numbers](startup.json). Use `page_ms` for the comparison above. For a manual-run tool, `elapsed_ms` measures just the time after the click.

The two default versions have overlapping ranges. Only the optional cache produced a clear improvement here. Compared with the same 0.5 mode, the Compact palette took about 47% less time with fast start, adding 1.09 MiB. The added cache expands to about 3 MiB inside the worker. The builder also carries about 0.93 MiB of compressed bytecode. These figures describe archive sizes. We did not measure peak memory, phones, other engines or network transfer times. A few trials on shared hardware cannot predict the speed of other tools. Third-party imports and task execution still cost time.

Each run still has a clean worker, interpreter and filesystem. See [repeat runs and background preparation](performance.md) for the earlier 0.4 comparison.

## Reproduce

Install the [test extra and Chromium](../CONTRIBUTING.md). From the 0.5 source root, run

~~~sh
mkdir -p new fast
py2page demo -o new/demo.html
py2page demo --compact -o new/compact.html
py2page build -c examples/black.toml -o new/black.html
py2page demo --fast-start -o fast/demo.html
py2page demo --compact --fast-start -o fast/compact.html
py2page build -c examples/black.toml --fast-start -o fast/black.html
python tools/measure_runs.py --cold 3 fast/demo.html new/demo.html \
  new/compact.html fast/compact.html fast/black.html new/black.html -o build/startup.json
~~~

For the historical row, build `baseline/demo.html` with 0.4 using `py2page demo` and insert it before `fast/demo.html` in the timing command. The script reverses order every other round. Building and measuring are separate. Run the comparison without other browser suites in progress.

## Rebuilding the cache

The cache belongs to this specific interpreter and standard library. [The generator](../tools/build_startup.py) starts a blank page offline with no wheels, samples or target program. It lists imported standard library source modules, compiles them with the target CPython, stores checked-hash bytecode with fixed ZIP timestamps and compresses the archive using Zstandard. A normal build checks SHA-256 for the pinned runtime, the original standard library and the expanded cache. Python's zip importer can check each compiled module against the included source.

Run `python tools/build_startup.py` to regenerate in memory and compare. During a runtime upgrade, review the Python library path and bytecode format, then run `python tools/build_startup.py --write` and update the two hashes in [assets.py](../src/py2page/assets.py). Verify a second clean rebuild and the offline browser suites before shipping. See [licenses](notices.md).
