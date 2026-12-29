"""Fast offline checks for command binding and task inference."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from py2page.analyze import analyze, infer_kind, make_fields
from py2page.build import prepare, render_apps
from py2page.cli import parser, plan
from py2page.tasks import organize

LOCK = {"pyodide-lock.json": b'{"info":{"python":"3.14.2"},"packages":{}}'}


def binding(source, *args):
    info = analyze(source.encode(), local=True)
    fields = make_fields(info, list(args), {}, {}, local=True)
    organize([dict(fields=fields)], {}, "en")
    return {f["key"]: f for f in fields}


class Tasks(unittest.TestCase):
    def test_query_members_and_real_files(self):
        for selector in ("_.grove[1].fruit", "$.items", "a[0].value + a[1].value", "get().caption"):
            self.assertEqual(infer_kind("arg", selector, {}, {}), "text")
        self.assertEqual(infer_kind("func", "json.loads", {}, {}), "text")
        self.assertEqual(infer_kind("func", "json.loads", {}, {"json.loads": ""}), "file")
        self.assertEqual(infer_kind("file", "set[2].json", {"file_role": "file"}, {}), "file")
        self.assertEqual(infer_kind("arg", "records.json", {}, {}), "file")

    def test_flags_module_and_implicit_file_switch(self):
        text = b"""
from absl import flags as f
from absl.flags import DEFINE_integer as count
f.DEFINE_string('filename', '', 'Input file', short_name='f')
f.DEFINE_boolean('silent', True, 'Quiet')
count('depth', 2, 'Levels')
f.DEFINE_enum('profile','light',['light','dark'], 'Style')
unrelated.DEFINE_string('other','','Do not use')
"""
        info = analyze(text, local=False)
        files = {"report.txt": "data"}
        fields = make_fields(info, [], files, {}, local=False, more_options=True)
        kinds = {f["key"]: f["kind"] for f in fields}
        self.assertEqual(
            kinds,
            {
                "--filename": "file",
                "--nosilent": "bool",
                "--depth": "number",
                "--profile": "select",
            },
        )
        self.assertEqual(fields[-1]["sample"], "report.txt")
        fields = make_fields(info, ["-f", "report.txt", "--silent=false"], files, {}, local=False)
        self.assertEqual(fields[0]["flag"], "-f")
        self.assertEqual(fields[1]["choices"], ["false", "true"])
        self.assertTrue(fields[1]["join"])
        self.assertFalse(analyze(b"flags.DEFINE_integer('foo',0,'x')", local=False).args)

    def test_click_file_defaults_and_getopt_positional_sources(self):
        info = analyze(
            b"""
import click,sys
@click.command()
@click.argument("source",type=click.File("r"))
@click.argument("target",type=click.File("w"),default=sys.stdout)
def main(source,target): pass
""",
            local=True,
        )
        self.assertFalse(info.args[-1]["required"])
        fields = make_fields(info, ["demo.txt"], {"demo.txt": "x"}, {}, local=True)
        self.assertEqual([f["kind"] for f in fields], ["file"])
        sample = b"""
import getopt,sys
options,rest=getopt.gnu_getopt(sys.argv[1:],"q")
src=rest[0]
"""
        info = analyze(sample, local=True)
        self.assertIn("src", [a["key"] for a in info.args])
        fields = make_fields(info, ["-q", "demo.txt"], {"demo.txt": "x"}, {}, local=True)
        self.assertEqual([f["kind"] for f in fields], ["bool", "file"])

    def test_positional_dispatch_table(self):
        source = """
def render():
    p.add_argument("infile")
    p.add_argument("--theme", choices=["light","dark"])
def browse():
    q.add_argument("--all",action="store_true")
def main():
    p.add_argument('action',choices=['render','list'])
    args,rest=p.parse_known_args()
    handlers={'render':render,'list':browse}
    return handlers[args.action](rest)
"""
        info = analyze(source.encode(), local=True)
        self.assertEqual(set(info.commands), {"render", "list"})
        fields = make_fields(
            info, ["render", "data.csv"], {"data.csv": "x"}, {}, local=True, more_options=True
        )
        self.assertEqual(
            [(f["key"], f["kind"]) for f in fields],
            [("$command", "literal"), ("--theme", "select"), ("infile", "file")],
        )
        self.assertNotIn("--all", str(fields))
        missing = source.replace("'list':browse", "'open':browse")
        self.assertFalse(analyze(missing.encode(), local=True).commands)

    def test_optparse_switch_and_file(self):
        fields = binding(
            """
raise AssertionError("untrusted")
media=optparse.OptionGroup(parser, 'Video')
media.add_option('--no-playlist', action='store_true',dest='noplaylist')
media.add_option('--load-info-json', dest='load_info_filename')
media.add_option('-f','--format')
""",
            "--no-playlist",
            "https://example.invalid/demo",
            "--load-info-json",
            "session.json",
            "--format",
            "best[height<=720]",
        )
        self.assertEqual(fields["--no-playlist"]["kind"], "bool")
        self.assertEqual(fields["--no-playlist"]["group"], "Video")
        self.assertEqual(fields["arg1"]["label"], "URL")
        self.assertFalse(fields["arg1"]["advanced"])
        self.assertEqual(fields["--load-info-json"]["kind"], "file")
        f = fields["--format"]
        self.assertEqual(f["prefix"] + f["value"] + f["suffix"], "best[height<=720]")

    def test_click_and_typer(self):
        fields = binding(
            """
import click
@click.command()
@click.argument("filename")
@click.option("--mode", type=click.Choice(["text", "csv"]))
@click.option("--trim", is_flag=True)
def main(filename,mode,trim): pass
""",
            "--mode",
            "csv",
            "--trim",
            "orders.csv",
        )
        self.assertEqual(fields["--mode"]["choices"], ["text", "csv"])
        self.assertEqual(fields["--trim"]["kind"], "bool")
        self.assertEqual(fields["filename"]["kind"], "file")
        fields = binding(
            """
import typer
@app.command()
def convert(path: Path, mode: Annotated[Literal["one","two"],typer.Option()]="two",
            count: int=typer.Option(2), fast: bool=False): pass
""",
            "--mode",
            "two",
            "--fast",
            "orders.csv",
            "--count",
            "3",
        )
        self.assertEqual([f["kind"] for f in fields.values()], ["select", "bool", "file", "number"])

    def test_fastcore_console_selects_one_decorated_command(self):
        source = b"""
from fastcore.script import *
from fastcore.basics import str_enum
Mode = str_enum("Mode", "full", "short")

@call_parse
def clean(fname: str=None, repair: bool_arg=True): pass

@call_parse(pos=['file'])
def publish(
    file: str=None,  # Notes to publish
    ModeName: Mode=Mode.full,  # Style of the document
    keep_ids: bool=True,
    toc: bool=False,
    count: Annotated[int, "Copies", {"choices": [1,2]}]=1,
    **kwargs
):
    raise RuntimeError("Never executed during inspection")
"""
        unknown = analyze(source, local=False)
        self.assertFalse(unknown.args)
        old = analyze(source, local=False, symbol="clean", modern_fastcore=False)
        self.assertFalse(old.args)
        clean = analyze(source, local=False, symbol="clean")
        self.assertEqual([d["flag"] for d in clean.args], ["--fname", "--repair"])
        self.assertFalse(clean.args[1]["boolean"])
        info = analyze(source, local=False, symbol="publish")
        args = info.args
        self.assertEqual(args[0]["help"], "Notes to publish")
        self.assertFalse(args[0]["required"])
        self.assertEqual(args[1]["aliases"], ["--modename", "-m"])
        self.assertEqual(args[1]["default"], "full")
        self.assertEqual(args[-1]["help"], "Copies")
        fields = make_fields(
            info, ["-m", "short", "--toc", "first.md"], {}, {}, local=False, more_options=True
        )
        items = {f["key"]: f for f in fields}
        self.assertEqual(items["-m"]["choices"], ["full", "short"])
        self.assertEqual(items["file"]["kind"], "file")
        self.assertTrue(items["--toc"]["value"])
        self.assertFalse(items["--no-keep-ids"]["value"])
        self.assertEqual(items["--count"]["choices"], ["1", "2"])
        self.assertNotIn("--fname", items)

    def test_fastcore_variadic_and_unrelated_decorator(self):
        info = analyze(
            b"from fastcore.script import call_parse as cli\n@cli\ndef add(*files: str, n: int=2, **kwargs): pass",
            local=True,
        )
        self.assertEqual([d["key"] for d in info.args], ["files", "n"])
        self.assertEqual(info.args[0]["nargs"], "*")
        self.assertEqual(info.args[1]["type"], "int")
        other = analyze(b"from other import call_parse\n@call_parse\ndef f(x): pass", local=True)
        self.assertEqual(other.args, [])

    def test_docopt_aliases_defaults_and_private_values(self):
        info = analyze(
            b'''
"""Format a count.
Usage:
  count [options] <number>
  count --list
Options:
  -l --lang=<lang>  Output language [default: en].
  -q --quiet        Quiet mode.
  --pass=<value>    Credentials.
  --list            Print languages.
"""
from docopt import docopt
options=docopt(__doc__)
''',
            local=False,
        )
        self.assertEqual([a["key"] for a in info.args], ["number", "lang", "quiet", "list"])
        self.assertEqual(info.args[1]["aliases"], ["-l", "--lang"])
        self.assertEqual(info.args[1]["default"], "en")
        fields = make_fields(info, ["-q", "17"], {}, {}, local=False, more_options=True)
        kinds = {f["key"]: f["kind"] for f in fields}
        self.assertEqual(
            kinds, {"--lang": "text", "--list": "bool", "-q": "bool", "number": "number"}
        )

    def test_python_saved_help_adds_only_unambiguous_missing_flags(self):
        from py2page.usage import supplement_options

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "usage.txt"
            path.write_text(
                "Options:\n  --trim STRING  Trim characters\n  -c, --count INT  Copies\n  --token STR  Auth\n"
            )
            info = analyze(b"p.add_argument('--trim',action='store_true')", local=True)
            supplement_options(info, path)
            self.assertEqual([a["flag"] for a in info.args], ["--trim", "--count"])
            self.assertTrue(info.args[0]["boolean"])
            self.assertEqual(info.args[1]["type"], "int")
            path.write_text("   --fake  Enable\n   --fake PATH  Input\n")
            with self.assertRaisesRegex(ValueError, "unambiguous"):
                supplement_options(info, path)

    def test_directory_operand_wins_over_declared_file_hint(self):
        info = analyze(b"p.add_argument('path', type=Path)", local=False)
        samples = {"src/fruit.py": "x"}
        for operand in ("src/", "./src/", "src"):
            with self.subTest(operand):
                fields = make_fields(info, [operand], samples, {}, local=False)
                self.assertEqual([f["kind"] for f in fields], ["folder", "literal"])
                self.assertEqual(fields[0]["mount"], "src")
                self.assertEqual(fields[1]["value"], operand)
                self.assertEqual(fields[0]["tree"], list(samples))

    def test_conditions_and_conflicts(self):
        fields = binding(
            """
p.add_argument("--extract-audio", action="store_true")
p.add_argument("--audio-format")
""",
            "--extract-audio",
            "--audio-format",
            "wav",
        )
        self.assertEqual(fields["--audio-format"]["when"], {"--extract-audio": True})
        source = """
group = p.add_mutually_exclusive_group(required=True)
group.add_argument("--light",action="store_true")
group.add_argument("--dark",action="store_true")
"""
        both = binding(source)
        self.assertEqual(both["--light"]["exclusive"], both["--dark"]["exclusive"])
        self.assertTrue(both["--dark"]["mustChoose"])
        with self.assertRaisesRegex(ValueError, "exclusive"):
            binding(source, "--light", "--dark")

    def test_parent_parsers_aliases_and_chained_handlers(self):
        source = """
parser = argparse.ArgumentParser()
common = argparse.ArgumentParser(add_help=False)
common.add_argument('file')
group = common.add_argument_group('View')
group.add_argument('--view', choices=['wide', 'small'])
subs = parser.add_subparsers()
subs.add_parser('check', aliases=['scan'], parents=[common], help='Check a file').set_defaults(fn=check)
list_cmd = subs.add_parser('list', parents=[common], aliases=['ls'])
list_cmd.add_argument('--limit',type=int)
other = subs.add_parser('other')
other.add_argument('pattern')
"""
        for operation in ("check", "scan", "list", "ls"):
            fields = binding(source, operation, "input.csv", "--view", "wide")
            self.assertEqual(fields["$command"]["value"], operation)
            self.assertEqual(fields["file"]["kind"], "file")
            self.assertEqual(fields["--view"]["kind"], "select")
        self.assertEqual(
            binding(source, "ls", "a.csv", "--limit", "8")["--limit"]["kind"], "number"
        )
        self.assertEqual(binding(source, "other", "duck")["pattern"]["kind"], "text")
        self.assertEqual(analyze(source.encode(), local=True).commands["scan"], "Check a file")

    def test_task_specific_samples_and_overrides(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "main.py"
            p.write_text("""
sub = parser.add_subparsers()
left = sub.add_parser("count", help="Count words")
left.add_argument("file")
left.add_argument("--mode", type=int)
right = sub.add_parser("list")
right.add_argument("file")
right.add_argument("--mode", choices=["one","all"])
""")
            samples = [Path(tmp) / name for name in ("first.csv", "other.csv")]
            for f in samples:
                f.write_text("some data")
            cfg = dict(
                script=p,
                examples=[
                    "main.py count first.csv --mode 2",
                    {"command": "main.py list other.csv --mode one", "name": "List files"},
                ],
                sample=samples,
            )
            spec = prepare(cfg, core=LOCK).spec
            a, b = spec["tasks"]
            self.assertEqual([a["title"], b["title"]], ["Count", "List files"])
            self.assertEqual(a["description"], "Count words")
            self.assertEqual(a["fields"][-1]["kind"], "number")
            self.assertEqual(b["fields"][-1]["kind"], "select")
            self.assertNotIn("share", a["fields"][1])
            for cfg2 in (
                dict(fields={"--bogus": {}}),
                dict(examples=["main.py count first.csv", "main.py count first.csv"]),
                dict(examples=["main.py", "main.py ; echo x"]),
            ):
                with self.assertRaises(ValueError):
                    prepare({**cfg, **cfg2}, core=LOCK)

    @patch("py2page.build.runtime", return_value=LOCK)
    def test_cli_repetition_one_payload(self, fetch):
        script = Path(__file__).resolve().parents[1] / "examples/tasks/table.py"
        apps, _, spec = plan(
            parser().parse_args(
                [
                    "check",
                    str(script),
                    "-e",
                    "table.py rows.csv -o sorted.csv sort --column Sales --order descending",
                    "-e",
                    "python table.py rows.csv -o selected.csv filter --column Region --equals West",
                ]
            )
        )
        self.assertEqual(fetch.call_count, 1)
        self.assertEqual(len(apps), 1)
        a, b = spec["tasks"]
        self.assertEqual(a["fields"][0]["share"], b["fields"][0]["share"])
        self.assertEqual([a["title"], b["title"]], ["Sort", "Filter"])
        self.assertEqual(a["fields"][2]["kind"], "literal")
        page = render_apps(apps, "offline")
        payload = json.loads(page.split('id="bundle">', 1)[1].split("</script>", 1)[0])
        self.assertNotIn("catalog", payload)
        self.assertEqual(list(payload["sources"]), ["table.py"])
        self.assertEqual(spec["schema"], 2)

    def test_getopt_numeric_switch_and_attached_value(self):
        source = """
import getopt
raise RuntimeError("must not execute")
formats = list(sorted({"pdf":1, "csv":2}.keys()))
opts, files = getopt.gnu_getopt(args, "1f:s:", ["header","format=","sep="])
for key, value in opts:
    if key in ("-1","--header"): header = True
    elif key in ("-f","--format"):
        if value not in formats:
            raise ValueError()
    elif key in ("-s","--sep"): sep = value
"""
        fields = binding(source, "-1", "-fcsv", "-s,", "data.txt")
        self.assertEqual(fields["-1"]["kind"], "bool")
        self.assertEqual(fields["-f"]["choices"], ["csv", "pdf"])
        self.assertEqual(fields["-s"]["suggest"], "separator")
        self.assertTrue(fields["-s"]["attached"])
        self.assertEqual(fields["arg1"]["kind"], "file")
        self.assertEqual(binding("", "-1")["arg1"]["kind"], "number")
        self.assertEqual(binding("", "--", "-1")["arg1"]["kind"], "number")

    def test_file_direction_and_text(self):
        source = """
parser.add_option("-f", "--file", dest="filename", metavar="OUTPUT_FILE")
parser.add_option("-o", "--output-format")
parser.add_option("-w", "--width", type="int")
"""
        fields = binding(source, "hello", "-f", "out.html", "-o", "html", "-w80")
        self.assertEqual([f["kind"] for f in fields.values()], ["text", "output", "text", "number"])
        self.assertEqual(fields["-w"]["value"], "80")
        for source in (
            "p.add_argument('report', type=argparse.FileType('wb'))",
            "@click.argument('report',type=click.File(mode='w'))\ndef export(report): pass",
        ):
            self.assertEqual(binding(source, "report.txt")["report"]["kind"], "output")

    def test_format_and_output_stay_together(self):
        with tempfile.TemporaryDirectory() as tmp:
            script = Path(tmp) / "convert.py"
            script.write_text("p.add_argument('-f','--format')")
            cfg = dict(
                script=script,
                examples=[
                    "convert.py -f github -o result.md data.csv",
                    "convert.py -f html -o result.html data.csv",
                ],
            )
            tasks = prepare(cfg, core=LOCK).spec["tasks"]
            self.assertEqual([t["title"] for t in tasks], ["Markdown", "HTML"])
            self.assertTrue(all(t["fields"][0]["fixed"] for t in tasks))
            cfg["fields"] = {"-f": {"label": "Override format"}}
            custom = prepare(cfg, core=LOCK).spec["tasks"]
            self.assertFalse(any(t["fields"][0].get("fixed") for t in custom))

    def test_repeated_flags_preserve_order(self):
        fields = binding("", "--tag", "red", "--tag=blue", "--", "-odd.csv")
        self.assertEqual(list(fields), ["--tag", "--tag:2", "--", "arg1"])
        self.assertEqual(fields["--tag:2"]["flag"], "--tag")
        self.assertTrue(fields["--tag:2"]["join"])
