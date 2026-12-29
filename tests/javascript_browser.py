"""Build with the public CLI and test the actual offline JS, TS and npm pages."""

import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from browser import BUILD, EXAMPLES, download, layout
from playwright.sync_api import sync_playwright
from task_browser import build

from py2page.verify import downloads

SAMPLES = EXAMPLES / "javascript"


def check_preservation(path):
    before = hashlib.sha256(path.read_bytes()).hexdigest()
    # A build with the wrong acceptance criteria must not replace the good page.
    attempt = subprocess.run(
        [
            sys.executable,
            "-m",
            "py2page",
            "build",
            SAMPLES / "amounts.ts",
            "-e",
            "node amounts.ts shipments.json -o output.json",
            "-s",
            SAMPLES / "shipments.json",
            "--timeout",
            "90",
            "--verify",
            "--expect",
            "NOT A VALID OUTPUT",
            "-o",
            path,
        ],
        capture_output=True,
    )
    assert attempt.returncode and b"matches all expectations" in attempt.stderr, attempt.stderr
    assert hashlib.sha256(path.read_bytes()).hexdigest() == before


def markdown():
    path, spec = build(
        "markdown",
        "build",
        "-c",
        SAMPLES / "markdown.toml",
        "--timeout",
        "90",
        "--verify",
        "--expect-file",
        "notes.html",
        "--expect",
        "<h1>A morning by the sea</h1>",
    )
    assert spec["verification"]["status"] == "verified"
    assert spec["verification"]["requests"] == 0
    assert spec["engine"]["packages"][0]["name"] == "marked"
    assert spec["fields"][0]["inline"]
    check_preservation(path)
    return path


def edit(page, path):
    page.goto(path.as_uri())
    page.locator("#run").click()
    name, body = download(page)
    assert name == "notes.html" and b"<strong>at eight</strong>" in body
    assert page.locator("#canvas h1").text_content() == "A morning by the sea"
    layout(page, "markdown")
    page.locator("textarea.file-text").fill(
        '# Edited\n\n<script>document.title="bad"</script>\n\n'
        '<img src="https://invalid.example/" onerror="alert(1)">'
    )
    assert not page.locator("#save").is_visible()
    page.locator("#run").click()
    _, body = download(page)
    assert b"<script>" in body and b"<h1>Edited</h1>" in body
    assert page.locator("#canvas h1").text_content() == "Edited"
    assert not page.locator("#canvas script,#canvas img").count()
    assert page.title() != "bad"
    page.locator("#form input[type=file]").set_input_files(
        {"name": "day.md", "mimeType": "text/markdown", "buffer": "# 白桦".encode()}
    )
    page.locator('textarea[aria-label="day.md"]').wait_for()
    page.locator("#run").click()
    assert "<h1>白桦</h1>" in download(page)[1].decode()
    print("PASS npm markdown, verified download, inert preview and input replacement")


def project(page, root):
    manifest = dict(name="demo", bin={"demo": "index.mjs"}, scripts={"preinstall": "exit 1"})
    (root / "package.json").write_text(json.dumps(manifest))
    (root / "helper.mjs").write_text("export const upper = x => x.toUpperCase();")
    (root / "ignored.js").write_text("throw Error('unreachable');")
    (root / "double.mjs").write_text("""
function twice(x) { return x * 2 }
export default 9
export { twice as 'module.exports' }
""")
    (root / "legacy.cjs").write_text("""
function load(m, key) { return m.require(key) }
module.exports = load(module, './double.mjs')
""")
    (root / "index.mjs").write_text("""
import { parseArgs } from 'node:util';
import { writeFile, rm, mkdir } from 'node:fs/promises';
import { existsSync } from 'node:fs';
import { AsyncLocalStorage, AsyncResource, executionAsyncId } from 'node:async_hooks';
import { EventEmitterAsyncResource } from 'node:events';
import { formatWithOptions, styleText } from 'node:util';
const state = new AsyncLocalStorage();
if (state.run('ok', () => state.getStore()) !== 'ok' || state.getStore() !== undefined)
    throw Error('lost local state');
const events = state.run('listener', () => new EventEmitterAsyncResource({name:'demo'}))
let fired = 0
events.on('ping', () => {
  fired++
  if (state.getStore() !== 'listener' || events.asyncId !== executionAsyncId())
    throw Error('lost emitter context')
})
events.emit('ping')
if(fired !== 1 || state.getStore() !== undefined) throw Error('leaked resource')
const bound = state.run('bound', () => AsyncResource.bind(() => state.getStore()))
if (bound() !== 'bound') throw Error('lost bound context')
if (formatWithOptions({}, 'x %s', 'ok') !== 'x ok' || styleText('blue','ok') !== 'ok')
    throw Error('invalid non-TTY formatting');
await mkdir("scratch");
await writeFile("scratch/remove.txt","no");
await rm("scratch",{recursive: true});
if (existsSync("scratch/remove.txt")) throw Error("directory not removed");
import { upper } from './helper.mjs';
import twice from './legacy.cjs';
import nine from './double.mjs';
if (twice(nine) !== 18) throw Error('incorrect import or CommonJS interop');
import { createInterface } from 'node:readline';
import { Readable } from 'node:stream';
const reader = new Readable({read() {
    this.push("Pi\\r");
    this.push("\\n\\nMaple\\nBirch");
    this.push(null);
}});
const rows = [];
for await (const row of createInterface({input: reader})) rows.push(row);
if (rows.join(',') !== 'Pi,,Maple,Birch') throw Error('lost line boundaries');
const {values} = parseArgs({options: {
    city: {type:'string', short:'c'}, shout:{type:'boolean'}
}});
import { toNamespacedPath } from 'node:path';
import { normalize } from 'node:path/win32';
import { stripVTControlCharacters } from 'node:util';
if (normalize('a/b') !== 'a\\\\b' || stripVTControlCharacters('\\x1b[33ma\\x1b[0m') !== 'a')
  throw Error('invalid platform or console encoding');
if (toNamespacedPath('a.txt') !== 'a.txt' || process.env.REPORT_UNIT !== "km") throw Error('invalid path or setting');
if (process.env.PRIVATE || !import.meta.main) throw Error('unexpected environment');
const text = values.shout ? upper(values.city) : values.city;
await writeFile('a.txt', text);
setTimeout(async () => {
    await writeFile('b.bin',new Uint8Array([0,34,255]));
    process.stderr.write('wrote two files');
},10);
""")
    path, spec = build(
        "js-project",
        "build",
        root,
        "--more-options",
        "--public-env",
        "REPORT_UNIT=km",
        "-e",
        "demo --city Kyoto",
    )
    assert "helper.mjs" in spec["sources"] and "ignored.js" not in spec["sources"]
    assert any(f.get("flag") == "--shout" for f in spec["fields"]), spec["fields"]
    page.goto(path.as_uri())
    page.locator("#advanced").evaluate("(d)=>d.open=true")
    page.locator('[name="--shout"]').check()
    page.locator("#run").click()
    page.locator("#run:enabled").wait_for()
    assert page.locator("#zip").is_visible(), page.locator("#log").text_content()
    assert downloads(page, ["a.txt", "b.bin"]) == {"a.txt": b"KYOTO", "b.bin": b"\0\x22\xff"}
    assert "wrote two files" in page.locator("#log").text_content()
    print("PASS ES modules, util.parseArgs, delayed writes, binary and ZIP")


def file_roles(page, folder):
    script = folder / "copy.mjs"
    script.write_text("""
import fs from 'node:fs';
import {escape} from 'node:querystring';
const [input, target] = process.argv.slice(2);
const read = await fs.promises.open(input, 'r');
const buffer = new Uint8Array(9);
const view = buffer.subarray(2,8);
const result = await read.read(view,1,4,1);
await read.close();
if (result.bytesRead !== 4 || result.buffer !== view || buffer.join() !== '0,0,0,98,99,100,101,0,0')
    throw Error('incorrect file view ' + buffer.join());
if (escape('A & B')!=='A%20%26%20B') throw Error('incorrect URL encoding');
const prev=fs.readFileSync(input);
fs.writeFileSync(input, prev);
fs.writeFileSync(target, view.subarray(1,5));
""")
    sample = folder / "left.dat"
    sample.write_bytes(b"abcdef")
    path, spec = build(
        "js-file-roles", "build", script, "-s", sample, "-e", "node copy.mjs left.dat right.dat"
    )
    assert [f["kind"] for f in spec["fields"]] == ["file", "output"], spec["fields"]
    page.goto(path.as_uri())
    page.locator("#run").click()
    assert download(page) == ("right.dat", b"bcde"), page.locator("#log").text_content()
    print("PASS Node positional input, output, in-place access and typed file view")


def multiple_commands(page):
    """Two independent launchers, one dependency graph and no cross-task input leaks."""
    path, spec = build(
        "convert",
        "build",
        "-c",
        SAMPLES / "convert" / "page.toml",
        "--verify",
        "--task",
        "all",
        "--expect",
        "days",
    )
    assert spec["engine"]["commands"] == ["yaml2json", "json2yaml"]
    assert spec["title"] == "YAML ↔ JSON"
    assert [t["title"] for t in spec["tasks"]] == ["YAML → JSON", "JSON → YAML"]
    assert spec["verification"]["requests"] == 0
    page.goto(path.as_uri())
    tabs = page.get_by_role("tab")
    page.locator(".file-text").fill("name: Kyoto\ndays: 12")
    page.locator("#run").click()
    name, data = download(page)
    assert name == "output.json" and json.loads(data) == {"name": "Kyoto", "days": 12}
    assert page.evaluate(
        "conserve || (bundle.assets.module instanceof Blob && bundle.assets.resources instanceof Blob)"
    )
    tabs.nth(1).click()
    assert json.loads(page.locator(".file-text").input_value())["days"] == 6
    page.locator("#run").click()
    name, data = download(page)
    assert name == "output.yaml" and b"days: 6" in data and b"Kyoto" in data
    tabs.first.click()
    assert "12" in page.locator(".file-text").input_value()
    print("PASS independent npm launchers, two formats, one bundle")


def codegen(page, root):
    script = root / "formula.js"
    (root / "units").mkdir()
    (root / "units" / "index.js").write_text("module.exports = require('./metric.json').distance")
    (root / "units" / "metric.json").write_text('{"distance": "km"}')
    script.write_text("""
const fs = require('node:fs')
const unit = require('./units')
fs.mkdirSync('cache/sub', {recursive:true})
fs.writeFileSync('cache/sub/work.txt', 'x')
fs.rmSync('cache', {recursive:true, force:true})
fs.rmSync('cache/missing', {force:true})
if(fs.existsSync('cache')) throw Error('failed to remove temporary files')
const {createHash} = require('node:crypto')
if (createHash('sha256').update('abc').digest('base64url') !== 'ungWv48Bz-pBQUDeXa4iI7ADYaOWF3qctBD_YfIAFa0')
    throw Error('bad digest encoding')
const { StringDecoder } = require('node:string_decoder')
const test = Buffer.from([251,255])
const decoder = new StringDecoder('base64url')
if(test.toString("base64url")!=="-_8" || decoder.write(test.subarray(0,1))+decoder.end(test.subarray(1))!=="-_8")
  throw Error('base64url failed')
const value = new Function('x', process.argv[2])(7)
const raw = Buffer.from(':'+value+'!')
fs.writeSync(1, raw, 1, 2)
fs.write(1, ' '+unit, err=>{if(err)throw err})
Promise.resolve().then(()=>process.exit(0)).catch((error)=>{
  console.log("should not survive exit",error)
  process.exit(1)
})
""")
    example = "formula.js 'return x * 6'"
    strict, _ = build("formula-strict", "build", script, "-e", example)
    page.goto(strict.as_uri())
    assert page.locator("#code-warning").count() == 0
    page.locator("#run").click()
    page.locator("#run:enabled").wait_for()
    assert "unsafe-eval" in page.locator("#log").text_content()
    assert not page.locator("#save").is_visible()
    allowed, spec = build(
        "formula",
        "build",
        script,
        "-e",
        example,
        "-e",
        "formula.js 'return x * 7'",
        "--js-codegen",
        "--verify",
        "--task",
        "all",
        "--expect",
        " km",
    )
    assert {"units/index.js", "units/metric.json"}.issubset(spec["sources"])
    reports = spec["verification"]["tasks"]
    assert [r["task"] for r in reports] == [1, 2]
    assert all(r["status"] == "verified" and not r["requests"] for r in reports)
    assert [r["files"][0]["sha256"] for r in reports] == [
        hashlib.sha256(data).hexdigest() for data in (b"42 km", b"49 km")
    ]
    page.goto(allowed.as_uri())
    assert page.locator("#code-warning").is_visible()
    assert "connect-src 'none'" in page.locator(
        'meta[http-equiv="Content-Security-Policy" i]'
    ).get_attribute("content")
    page.locator("#run").click()
    page.locator("#run:enabled").wait_for()
    assert downloads(page, ["output.txt"]) == {"output.txt": b"42 km"}
    print("PASS default code policy, opt-in formulas and descriptor output")


def executable_input(page, root):
    script = root / "runner.cjs"
    script.write_text("""
const path = require('node:path')
const fs = require("node:fs")
let target = path.resolve(process.argv[2])
if (Number.isFinite(Number(fs.readFileSync(target,"utf8")))) {
  fs.writeFileSync("input.factor", fs.readFileSync(target))
  target = path.resolve("input.factor")
  const Module = require("node:module")
  Module._extensions[".factor"] = (mod, file) =>
    mod._compile("module.exports=n=>n*" + Number(fs.readFileSync(file,"utf8")), file)
}
const op = require(target)
if (require(target) !== op) throw Error("missing module cache")
if (target.endsWith(".factor")) fs.unlinkSync(target)
console.log(op(5))
""")
    sample = root / "calc.cjs"
    sample.write_text("module.exports=n=>n*12")
    args = ["build", script, "-e", "runner.cjs calc.cjs", "-s", sample]
    strict, _ = build("require-strict", *args)
    page.goto(strict.as_uri())
    page.locator("#run").click()
    page.locator("#run:enabled").wait_for()
    assert "--js-codegen" in page.locator("#log").text_content(), page.locator(
        "#log"
    ).text_content()
    assert not page.locator("#save").is_visible()
    allowed, _ = build("require-opt-in", *args, "--js-codegen")
    page.goto(allowed.as_uri())
    page.locator("#run").click()
    assert download(page)[1].strip() == b"60"
    page.locator("input[type=file]").set_input_files(
        {"name": "new.cjs", "mimeType": "text/javascript", "buffer": b"module.exports=n=>n+1"}
    )
    page.get_by_text("new.cjs", exact=True).first.wait_for()
    page.locator("#run").click()
    assert download(page)[1].strip() == b"6"
    page.locator("input[type=file]").set_input_files(
        {"name": "custom.cjs", "mimeType": "text/plain", "buffer": b"8"}
    )
    page.get_by_text("custom.cjs", exact=True).first.wait_for()
    page.locator("#run").click()
    assert download(page)[1].strip() == b"40"
    print("PASS opt-in CommonJS inputs, compiler hooks and isolation between runs")


def file_discovery(page, root):
    folder = root / "content"
    (folder / "draft").mkdir(parents=True)
    (folder / "posts").mkdir()
    for name in ["one.md", "logo.svg", "draft/next.md", "posts/pear.html", "posts/more.md"]:
        (folder / name).write_text("content", "utf-8")
    script = root / "list-pages.mjs"
    script.write_text(
        """import fs from 'node:fs';
import { glob } from 'node:fs/promises';
import { matchesGlob } from 'node:path';
import { createRequire } from 'node:module';
import { MessageChannel } from 'node:worker_threads';
const local = createRequire(import.meta.url);
if (local('node:querystring').parse('run=3').run !== '3') throw Error('missing lazy builtin');
const cwd = process.argv[2].split('=')[1];
const patterns = ['**/*.md', '**/*.html'];
const opts = {cwd, exclude: ['draft/**']};
const other = await new Promise((ok, fail) => {
    fs.glob('**/*.md', {cwd}, (err, result) => err ? fail(err) : ok(result.sort()))
});
const full = [];
for await (const n of glob('**/*.md', {cwd, withFileTypes: true})) full.push(n.name);
const channel = new MessageChannel();
const ping = await new Promise(done => {
   channel.port2.once('message', done);
   channel.port1.postMessage(17);
});
channel.port1.close();
channel.port2.close();
console.log(JSON.stringify({
   pages: fs.globSync(patterns, opts).sort(),
   other,
   full: full.sort(),
   braced: fs.globSync('posts/*.{md,html}', {cwd}).sort(),
   match: matchesGlob('posts/pear.html', '**/[pP]e?r.html'),
   ping,
   builtin: [local.resolve('fs'), local.resolve.paths('node:fs'), import.meta.resolve('node:path')],
   sibling: import.meta.resolve('./labels.json') === new URL('labels.json', import.meta.url).href,
   local: local.resolve.paths('./file')[0] === import.meta.dirname
}));
""",
        "utf-8",
    )
    expected = dict(
        pages=["one.md", "posts/more.md", "posts/pear.html"],
        other=["draft/next.md", "one.md", "posts/more.md"],
        full=["more.md", "next.md", "one.md"],
        braced=["posts/more.md", "posts/pear.html"],
        match=True,
        ping=17,
        builtin=["fs", None, "node:path"],
        sibling=True,
        local=True,
    )
    # Only this self-authored fixture runs on the host. The user's program never does.
    version = subprocess.check_output(["node", "-p", "process.versions.node"], text=True)
    if tuple(map(int, version.split(".")[:2])) >= (22, 17):
        native = subprocess.check_output(["node", script, "--input=content"], cwd=root, timeout=10)
        assert json.loads(native) == expected, native
    path, spec = build(
        "file-discovery", "build", script, "-s", folder, "-e", "node list-pages.mjs --input=content"
    )
    assert spec["workspace"]
    page.goto(path.as_uri())
    assert page.evaluate("invocation(true).config.argv") == ["list-pages.mjs", "--input=content"]
    page.locator("#run").click()
    page.locator("#run:enabled").wait_for()
    assert page.locator("#save").is_visible(), page.locator("#log").text_content()
    output = json.loads(download(page)[1])
    assert output == expected, output
    print("PASS Node glob API, module locations, message ports and --input=folder")


def dynamic_dependencies(root):
    project = root / "dynamic"
    project.mkdir()
    (project / "package.json").write_text(
        json.dumps(dict(name="convert", bin="cli.mjs", dependencies={"yamljs": "0.3.0"}))
    )
    (project / "cli.mjs").write_text("""
import { createRequire } from 'node:module';
const request = process.argv[2];
const fromHere = createRequire(import.meta.url);
const yaml = fromHere(request);
const other = await import(request);
if (yaml !== other.default || import.meta.resolve(request).indexOf('node_modules/') < 0)
    throw Error('unexpected module');
console.log(yaml.parse('name: Robin').name);
""")
    _, result = build(
        "dynamic-retry", "build", project, "-e", "convert yamljs", "--adapt", "--expect", "Robin"
    )
    assert result["adaptation"]["attempts"] == 2
    assert result["adaptation"]["changes"][0]["flag"] == "--with yamljs@0.3.0"
    assert not result["engine"]["jsCodegen"]
    assert result["verification"]["requests"] == 0
    print("PASS --adapt exposes declared modules without enabling code evaluation")


def destination_probe(root):
    source = root / "layout.cjs"
    source.write_text("""
const fs = require('node:fs')
const os = require('node:os')
const cp = require('node:child_process')
if (cp.execFileSync("getconf", ["LONG_BIT"], {encoding:"utf8"}) !== "32\\n" ||
    cp.execFileSync("uname", ["-m"]).toString().trim() !== process.arch ||
    cp.spawnSync('unknown').error.code !== "ENOENT" ||
    cp.spawnSync('pwd',[],{shell:true}).status !== null || os.constants.signals.SIGINT !== 2)
    throw Error('Unexpected system probe')
const {values,positionals} = require("node:util").parseArgs({
  options: { file: { type: "string", short: "F" } }, allowPositionals: true
})
const name = values.file
const data = fs.readFileSync(positionals[0],"utf8")
fs.writeFileSync(name, data.toUpperCase())
process.reallyExit(0)
""")
    sample = root / "layout.css"
    sample.write_text("section {color:red}")
    _, result = build(
        "destination-adapt",
        "build",
        source,
        "-s",
        sample,
        "-e",
        "node layout.cjs layout.css -F other.css",
        "--adapt",
        "--expect",
        "COLOR:RED",
    )
    assert result["adaptation"]["changes"][0]["flag"] == "--output-arg=-F"
    assert [f["path"] for f in result["verification"]["files"]] == ["other.css"]
    assert result["verification"]["requests"] == 0
    print("PASS missing output operand proven by download, no host command access")


def typescript(page):
    path, spec = build(
        "amounts",
        "build",
        SAMPLES / "amounts.ts",
        "-e",
        "node amounts.ts shipments.json -o totals.json",
        "-s",
        SAMPLES / "shipments.json",
    )
    assert spec["compiler"]["language"] == "TypeScript"
    page.goto(path.as_uri())
    page.locator("#run").click()
    name, data = download(page)
    assert name == "totals.json" and json.loads(data)[0] == dict(region="Lima", crates=12)
    assert page.locator("#canvas table tr").count() == 4
    page.locator(".file-text").fill('[{"region": "Lima", "crates":"x"}]')
    page.locator("#run").click()
    page.locator("#message:visible").wait_for()
    assert "whole number" in page.locator("#message").inner_text()
    assert page.locator("#save").is_hidden()
    page.locator("#reset").click()
    page.locator("#run").click()
    assert download(page)[1] == data
    print("PASS TypeScript, totals, malformed input and repeatability")


if __name__ == "__main__":
    BUILD.mkdir(exist_ok=True)
    path = markdown()
    with tempfile.TemporaryDirectory() as temp, sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.environ.get("CHROMIUM"), timeout=60000)
        page = browser.new_page(accept_downloads=True, offline=True, service_workers="block")
        page.set_default_timeout(60000)
        external, errors = [], []
        page.on(
            "request",
            lambda req: (
                external.append(req.url) if req.url.startswith(("http:", "https:")) else None
            ),
        )
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        edit(page, path)
        typescript(page)
        project(page, Path(temp))
        codegen(page, Path(temp))
        executable_input(page, Path(temp))
        multiple_commands(page)
        file_roles(page, Path(temp))
        file_discovery(page, Path(temp))
        dynamic_dependencies(Path(temp))
        destination_probe(Path(temp))
        assert not errors and not external, (errors, external)
        browser.close()
