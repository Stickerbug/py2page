# A runnable page from a few WASI commands

[中文](inference.zh-CN.md) · [QR starter](try/wasm-starter.zip?raw=1) · [Recorded downloads](cli/inference.json) · [WASI requirements](cli.md)

Three invocations of [yq](https://github.com/mikefarah/yq) produce a file picker, an editable query, three export tabs and a preview. Changing tabs keeps the file you selected. The browser runs the Go program. The page needs no service, credentials or installation.

![The generated page converts a local YAML list to a CSV preview](cli/yq-zh.png)

## Try it without a compiler

After [installing py2page](../README.md#quick-start), unzip the QR starter and run this in its directory.

~~~sh
py2page build -c qrcode.toml --language en --open
~~~

Click **Generate file** to save a code for `https://example.org`. The URL is encoded as text. Try changing it, then switch to **Invert black and white**. The two commands in the config determine the tabs. You can edit the commands and run the build again. The ZIP includes the compiled module, help, and notices.

## Start with an existing command

If you have Go or Rust source, [build directly from the project](source.md). The following route works when you have a precompiled module.

Use a WASI Preview 1 command with the same name as its `.wasm` file or pass `--program NAME`. For the following example use the five-command starter folder, or supply a compatible yq binary, license notices and [store.yaml](../examples/commands/store.yaml) at the paths shown.

~~~sh
py2page build --wasm bin/yq.wasm --compact --notice notices/yq.txt \
  -e "yq -o=json '.products' store.yaml" \
  -e "yq -o=csv '.products' store.yaml" \
  -e "yq -o=tsv '.products' store.yaml" \
  --sample store.yaml --open
~~~

- `-o=json` names the format. `-o result.json` normally names a file. Distinct formats become tabs, so the same choice never needs a second control. Without a format hint, stdout defaults to `output.txt`. Specify `--stdout result.csv` to override it.
- `.products` is editable. `store.yaml` names a virtual file. Drop a replacement on the page and the command still receives `store.yaml`. Only `--sample` adds the file’s bytes during the build. To supply two files, name them both in the example and optionally repeat `--sample`. Use [folder mode](workspace.md) separately.
- Use `py2page check -c yq.toml --json` to inspect the fields without running the binary. Examples alone can be ambiguous. `--brief value` might mean a switch followed by a positional argument. Use `--help-file` with saved text from the same version and subcommand for aliases, short clusters, numeric hints, choices and value counts. Unknown flags then fail the build. Review the declarations if the help is unconventional.
- Pass a single quoted command per example. No shell, pipes or redirection. Quote a query containing a pipe inside the example, e.g. `-e "gojq -r '.[] | .name' stock.json"`. A program reading standard input gets an editor. Force an extra editor alongside named files with `--stdin`.

## Correct one field

Save this as `query.toml` next to `store.yaml`. With `[[examples]]` you can specify a title and a stdout filename per task. Use either `example` or `examples`. Positional fields start at `arg1`. Option keys follow the spelling in the command. Repeated switches have suffixes such as `:2`. Inspect `check --json` before overriding a field.

~~~toml
wasm = "bin/yq.wasm"
notice = "notices/yq.txt"
sample = ["store.yaml"]
mode = "compact"

[[examples]]
name = "Inventory"
command = "yq -o=json '.products' store.yaml"
stdout = "inventory.json"

[fields.arg1]
label = "Which rows?"
kind = "text"

[fields."-o"]
kind = "literal"
~~~

Use `py2page build -c query.toml --open`. `literal` fixes a token in the command. Other supported adjustments include `kind = "file"`, `kind = "output"`, `choices`, `advanced`, `min`, `max` and `when`. Options absent from every example stay out of the form.

## What was tested

[Playwright](../tests/inference_browser.py) opened the compact Chinese pages over `file://` in offline Chromium. It compared the displayed argument array, exit status, suggested filename and **every downloaded byte** against the corresponding native build. It also exercised a dark layout at 360 px. The [report](cli/inference.json) records the browser version, commands, sizes, hashes and any page or HTTP(S) errors. These are development fixtures for particular tasks.

| Upstream program | Examples | Extra input to inference | Successful downloads |
| --- | ---: | --- | ---: |
| go-qrcode `da1b6568686e` | 2 | Saved help | 3 PNGs including edited size and Chinese text |
| gojq 0.12.21 | 4 | Saved help | 4 results including a two-file merge |
| tomlv 1.6.0 | 2 | None | 2 results, JSON and type information |
| esbuild 0.28.2 | 2 | None | 2 files, minified JS and CSS |
| yq 4.55.1 | 3 | None | 5 results including a new YAML file and two formats |

The invalid yq expression produced an error and hid the old download. The test excludes this expected error from the 16 successful downloads. A sixth candidate, **minify 2.25.0**, failed at compile time. Its atime dependency expected a different `Stat_t` and argp referenced unavailable terminal ioctl constants. There was no runnable WASI binary to test.

## Reproduce the comparison

Use an isolated directory containing `bin/NAME` (trusted native executable), `bin/NAME.wasm`, `notices/NAME.txt` and, for qrcode and gojq, `help/NAME.txt`. The five-command starter omits native executables. The following POSIX shell function shows the paired builds used with Go 1.27.5. Use an empty directory for this step and collect the project, dependency and Go notices in `notices/` before packaging.

~~~sh
export GOPATH="$PWD/gopath"
mkdir -p bin help notices
build_pair() {
  GOOS=wasip1 GOARCH=wasm go install -trimpath -ldflags='-s -w -buildid=' "$2" &&
  cp "$GOPATH/bin/wasip1_wasm/$1" "bin/$1.wasm" &&
  CGO_ENABLED=0 go install -trimpath -ldflags='-s -w -buildid=' "$2" &&
  cp "$GOPATH/bin/$1" "bin/$1"
}
build_pair qrcode github.com/skip2/go-qrcode/qrcode@v0.0.0-20200617195104-da1b6568686e
build_pair gojq github.com/itchyny/gojq/cmd/gojq@v0.12.21
build_pair tomlv github.com/BurntSushi/toml/cmd/tomlv@v1.6.0
build_pair esbuild github.com/evanw/esbuild/cmd/esbuild@v0.28.2
build_pair yq github.com/mikefarah/yq/v4@v4.55.1
bin/qrcode --help >help/qrcode.txt 2>&1
bin/gojq --help >help/gojq.txt 2>&1
~~~

From the checkout, [install the test dependencies](../CONTRIBUTING.md) and run `python tests/inference_browser.py /path/to/pairs`. Append program names to run a subset. It writes `build/inferred/report.json` and screenshots. Only this opt-in comparison runs trusted test binaries on the host. The builder reads the WASM and optional help as data.

## Limits

Use trusted modules and public examples. A local WASI command needs an exported `_start` and `memory` and supported `wasi_snapshot_preview1` imports. Static inspection cannot establish compatibility. Windows, Linux and macOS native binaries need a compatible build. OS processes, network clients, interactive terminals and long-lived daemons are outside this host. There is no automatic translation of arbitrary programs or full recovery of a CLI from its examples.

The module limit is 32 MiB. Named files are limited to 16 MiB each, 32 MiB in total. Text stdin accepts 1 MiB and result downloads share a 16 MiB budget. A fresh worker and filesystem isolate runs. Timeouts and byte limits cannot guarantee a hard ceiling on guest memory. Review licensing for everything embedded before redistribution.

