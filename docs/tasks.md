# Build a page from several commands

An app can offer several tasks backed by one script or distribution. Give each task a working command. Start with the built-in example from any folder.

~~~sh
py2page demo --tasks --compact --open
~~~

Sort the sample orders by sales. Choose **Filter** to see the western region, or **Summary** to total sales per region. You can also drop in another CSV and type its column names. Switching tasks keeps the shared source and restores the settings you used on each tab. It clears results and cancels unfinished work. **Reset** restores the current task's example values and sample, including shared inputs.

[![The generated CSV tasks with a downloaded result](tasks.png)](../examples/tasks/table.toml)

## Copy a few commands

From a checkout, this makes the same three tasks with the script's default page title.

~~~sh
py2page build examples/tasks/table.py --sample examples/tasks/orders.csv \
  -e "table.py orders.csv -o sorted.csv sort --column Sales --order descending" \
  -e "table.py orders.csv -o selected.csv filter --column Region --equals West" \
  -e "table.py orders.csv -o totals.csv summary --group-by Region --column Sales" \
  -o orders.html
~~~

The [script](../examples/tasks/table.py) is a standalone argparse CLI. Subcommand names supply the tabs, their help supplies task descriptions and the declared choices supply the sort menu. A small list of common column options gets header suggestions for a single CSV or TSV. You can still enter a custom value.

The same syntax works with a package.

~~~sh
py2page build --package pysubs2==1.9.1 --sample examples/coast.srt \
  -e "pysubs2 --shift 1s --to vtt coast.srt" \
  -e "pysubs2 --shift-back 0.5s --to vtt coast.srt" \
  -e "pysubs2 --to ass coast.srt" \
  -o captions.html
~~~

A command uses POSIX quoting and includes the executable. Only an explicit `--sample` reads a matching example file from disk. Omit it for an empty upload area. Never put secrets, tokens or private addresses in example arguments. Anyone with the HTML can read them.

## One file, several export formats

~~~sh
py2page build --package tabulate==0.9.0 -s examples/tasks/orders.csv \
  -e "tabulate -1 -s, -f github -o orders.md orders.csv" \
  -e "tabulate -1 -s, -f html -o orders.html orders.csv" \
  -e "tabulate -1 -s, -f latex -o orders.tex orders.csv" \
  --compact --fast-start -o exports.html
~~~

[![Three output formats inferred from three commands](exports.png)](../examples/tasks/exports.toml)

The [Chinese example](../examples/tasks/exports.toml) changes the page copy and language. Neither version needs field declarations. Each tab pairs an output extension with the corresponding format. The header switch and separator stay editable. A Markdown pipe table has a table view and a source view. HTML output is shown as text. Inspect the downloaded HTML before opening it.

When every task has the same command, one common format flag with a distinct value, and one output path with a distinct extension, the builder can bind the format to the tab. The flags considered are `--format`, `--output-format`, `--to` and their recognized aliases. To keep an editable format field, give its argument key a field override. For a single example, the format stays editable.

## How the form is chosen

- Each command becomes one task. The first is initially selected. Five or fewer tasks use keyboard-accessible tabs when the labels fit. Larger sets and long titles use a menu.
- The builder reads static argparse and optparse declarations, including common option modules inside wheels. It also handles basic Click decorators and Typer signatures, including simple choices, switches and named commands. Dynamic registration and nested command trees can require manual corrections. The host never imports the target to inspect it.
- A console entry may forward its callable once within the same wheel. Literal getopt option strings, simple alias branches and explicit membership checks can reveal numeric switches, names and choices. Declared value options can carry an attached value like `-w80`. Open modes on argparse FileType and Click File, and explicit input or output metavariables, help distinguish paths. Dynamic declarations and clusters of short switches can still be ambiguous.
- Distinctive commands, switches, formats and short values help name tasks. A switch that defines a task such as `--list-formats` can be fixed in the command. Inputs appear first. The form keeps secondary controls in **More options**, with a search box for six or more advanced controls. The actual argument order stays unchanged.
- File slots match by virtual path and accepted extension. Other primary inputs can be shared when key, type and starting value match. Drafts stay in memory. Switching a whole tool via `bundle` still reloads the app.
- A positive switch such as `--extract-audio` can control `--audio-format`. Inactive fields disappear from the command. Explicit argparse exclusion groups are checked before the command runs. These heuristics cannot infer every dependency.
- Use **Command & logs** to inspect the invocation. Run the real task and check the download. A successful build does not establish that a package works in the browser.

## Optional corrections

Use `examples` in TOML to save the invocations. Each entry can be a string or a table with a command, an optional name and an optional filename for captured stdout.

~~~toml
package = "pysubs2==1.9.1"
examples = [
  {name = "Delay", command = "pysubs2 --shift 1s --to vtt clip.srt"},
  {name = "Advance", command = "pysubs2 --shift-back 1s --to vtt clip.srt"},
]

[fields."--to"]
label = "Save as"
choices = ["vtt", "ass", "srt"]
~~~

Overrides apply wherever a field appears. `group` supplies a section heading, `advanced` changes its placement, and `when = { "--feature" = true }` shows an option when that switch is on. For a menu, use its string value. Conditions support one level and all specified parents must match. Repeated options use keys such as `--tag` and `--tag:2`. For complex dependencies, split the jobs into separate examples.

Replace `build` with `check` and add `--json` for machine-readable inspection. Single-task output retains schema 1. Schema 2 contains a `tasks` array with titles, entries, fields and stdout paths. Top-level fields and entry describe the first task. Both schemas omit binary data. This output includes command values.

## Try a larger CLI

~~~sh
py2page build -c examples/tasks/video.toml --compact -o video.html
~~~

The [yt-dlp example](../examples/tasks/video.toml) contains three commands, a synthetic local metadata file and no field overrides. Try setting the maximum height to 480. Among the included formats, the result should be 640 × 360. Choose the next two tabs to inspect the candidate formats and export selected metadata. The structured preview is generated from JSON. **Raw** shows the original text.

This workflow uses an existing `.info.json`. It does not retrieve videos or call FFmpeg. Offline apps block direct network calls. Only use metadata files you trust, and check for private URLs before sharing examples.


## What we checked

In offline Chromium 158 on Linux, these four task pages ran from local files. We downloaded results and checked their contents. Width checks used desktop emulation. Testing on physical phones is still pending.

| Page | Checks |
| --- | --- |
| [tabulate 0.9.0](exports.png) | Checked Markdown, HTML and LaTeX results, table and source views, and the [mobile layout](exports-mobile.png). |
| [CSV toolkit](tasks.png) | Sorted 12 orders by numeric sales. Replaced the input, filtered West and grouped totals by region. The browser test also checks switching by keyboard and resetting shared input. |
| [pysubs2 1.9.1](tasks-zh.png) | Delayed by two seconds, advanced a replacement file by half a second, then exported its Chinese text as ASS. |
| [yt-dlp 2026.12.12](tasks-video.png) | Applied a 480p maximum, compared three format widths and checked the title and four fields of the JSON export. |

The [CI task test](../tests/task_browser.py) covers the CSV workflow and small local fixtures for isolation, conditional flags, long forms and exclusions. The package walkthroughs are additional release checks. See the [extra command tests](commands.md). A narrow viewport or successful example does not certify other devices or other commands.
