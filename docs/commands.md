# More real commands in 0.5

These are individual tasks verified offline with Chromium 158 on Linux. Each command used a pinned wheel, the generated form and a real download. The builder used `--compact --fast-start` for all seven. The [script](../tests/commands.py) contains the fixtures and assertions. The [report](commands.json) records actual arguments, filenames and hashes. None of these examples overrides field types or labels.

| Distribution | Example command | Download check |
| --- | --- | --- |
| tabulate 0.9.0 | `tabulate -1 -s, -f github -o orders.md orders.csv` | 12 orders and a header as Markdown. Switched to HTML and LaTeX and checked each file. |
| pyfiglet 1.0.2 | `pyfiglet hello -f small -w80` | Changed the input to `Hi`, then checked every byte of the ASCII art. |
| Markdown 3.7 | `markdown_py -f result.html -o html -x tables sample.md` | Converted a Markdown table. An HTML element in the output remained inert in the preview. |
| isort 5.13.2 | `isort --profile black imports.py` | Detected the in-place edit and downloaded the sorted imports. |
| chardet 5.2.0 | `chardetect --minimal ascii.txt` | Returned `ascii` for a short ASCII fixture. |
| Unidecode 1.3.8 | `unidecode -e utf-8 letters.txt` | Converted `München São Paulo` to `Munchen Sao Paulo`. |
| pypinyin 0.53.0 | `pypinyin -s NORMAL 北京` | Downloaded `bei jing`, changed the style to `FIRST_LETTER` and input to `上海`, then checked `s h`. |

## What the first attempts exposed

Five projects guided the parser changes. For example, tabulate's `-1` is a header switch. Its `-s,` attaches a comma to a short option. The Markdown CLI uses `-f` for an output filename and `-o` for an output format. Command metadata helped with all four. See the [three-tab example](tasks.md#one-file-several-export-formats) and [narrow layout](exports-mobile.png).

The last two commands were set aside before tuning the parser. **One of two passed on the first attempt.** Unidecode worked. pypinyin printed to the worker console, leaving no downloadable file. The target restored `sys.__stdout__` after temporarily suppressing logs. The runner now captures writes to those original streams too. Static analysis also follows a direct re-export of a console callable into a module in the same package, which made its style choices visible. Both now pass as regression cases. They are no longer unseen examples.

These checks establish the specified outputs for these versions. They give no general success rate for package conversion. In particular, the encoding fixture only checks a small ASCII case, and the import sorter uses a single file and no subprocesses.

## Run locally

~~~sh
python -m pip install -e ".[test]"
python -m playwright install chromium
python tests/commands.py
~~~

The build step may contact the package registries. Each browser task runs from a local `file://` page with networking disabled. The suite fails on page errors or observed HTTP(S) requests. For a shorter manual check, build just the [export example](../examples/tasks/exports.toml).

~~~sh
py2page build -c examples/tasks/exports.toml --compact --fast-start --open
~~~
