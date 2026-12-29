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


def nested_tasks(page, root):
    """No host process. Parent and child run the actual staged scripts offline."""
    folder = root / "jobs"
    folder.mkdir()
    main = folder / "job.mjs"
    main.write_text("""
import { fork } from 'node:child_process'
import fs from 'node:fs'
const mode=process.argv[3]
const helper=fork(new URL('./sub.mjs',import.meta.url), [mode])
helper.on("message", msg => {
  if(msg.ready && mode==="kill") return helper.kill()
  if(msg.ready && mode==="wait") return
  console.log("Reply", msg.value, msg.pid)
})
helper.on("exit",(code,signal)=>{
  if(signal) console.log("Stopped",signal)
  else console.log("Child status",code)
})
helper.send({value:7})
if(mode==="conflict") fs.writeFileSync("score.txt","parent")
""")
    (folder / "sub.mjs").write_text("""
import fs from 'node:fs'
const mode=process.argv[2]
process.once("message", ({value}) => {
  if(["wait","kill"].includes(mode)) {
    process.send({ready:true})
    setInterval(()=>{},1000)
    return
  }
  const result=value*6
  process.send({value:result,pid:process.pid})
  fs.writeFileSync('score.txt',String(result))
  process.exitCode=mode==="diagnostic" ? 3 : 0
})
""")
    args = ["build", main, "-e", "job.mjs --mode diagnostic"]
    strict, spec = build("fork-disabled", *args)
    assert "sub.mjs" not in spec["sources"]
    page.goto(strict.as_uri())
    page.locator("#run").click()
    page.locator("#run:enabled").wait_for()
    assert not page.locator("#save").is_visible()
    # A second CLI in a local project must not contribute unrelated forks.
    (folder / "package.json").write_text(
        json.dumps({"name": "@demo/job", "bin": {"job": "job.mjs", "other": "other.mjs"}})
    )
    (folder / "other.mjs").write_text(
        "import {fork} from 'node:child_process'; fork('./private.mjs')"
    )
    (folder / "private.mjs").write_text("throw Error('Unused script')")
    path, spec = build(
        "fork-worker",
        "build",
        folder,
        "--bin",
        "job",
        "-e",
        "job --mode diagnostic",
        "--js-codegen",
    )
    assert "sub.mjs" in spec["sources"], spec["sources"]
    assert not {"private.mjs", "other.mjs"} & set(spec["sources"]), spec["sources"]
    page.goto(path.as_uri())
    field = page.locator('[name="--mode"]')
    run = page.locator("#run")
    run.click()
    page.locator("#run:enabled").wait_for()
    assert downloads(page, ["score.txt", "output.txt"]) == {
        "score.txt": b"42",
        "output.txt": b"Reply 42 2\nChild status 3\n",
    }, page.locator("#log").text_content()
    field.fill("conflict")
    run.click()
    page.locator("#run:enabled").wait_for()
    assert "Conflicting child write" in page.locator("#log").text_content()
    field.fill("wait")
    run.click()
    page.locator("#cancel").wait_for()
    # Let the small nested module reach its live interval before cancelling.
    page.wait_for_timeout(450)
    assert not run.is_enabled()
    page.locator("#cancel").click()
    assert run.is_enabled() and not page.locator("#save").is_visible()
    field.fill("kill")
    run.click()
    assert download(page)[1] == b"Stopped SIGTERM\n"
    print("PASS fork IPC, child files and status, conflicts, cancellation and recovery")


def threaded_command(page, root):
    folder = root / "threads"
    folder.mkdir()
    main = folder / "main.mjs"
    main.write_text("""
import {Worker, isMainThread, threadId, BroadcastChannel} from 'node:worker_threads'
import {setTimeout, clearTimeout} from 'node:timers'
import {once, on, EventEmitter} from 'node:events'
const queue = new EventEmitter()
const replies = on(queue, 'value')
const future = replies.next()
queue.emit('value', 7)
queue.emit('value', 8)
if((await future).value[0] !== 7 || (await replies.next()).value[0] !== 8) throw Error('queue')
await replies.return()
const rejected = once(queue,'pending')
queue.emit('error',new Error('stop'))
await rejected.catch(()=>{})
if(queue.listenerCount('pending')) throw Error('listener leaked')
const timeout = setTimeout(() => {throw Error('watchdog')},4000)
timeout.refresh()
const bus = new BroadcastChannel('demo')
const url = new URL('./child.mjs',import.meta.url)
const child = new Worker(url,{workerData:{n:6}})
const exit = once(child,'exit')
const [next] = await once(child,'message')
const received = new Promise(resolve => {bus.onmessage = ({data})=>resolve(data)})
child.postMessage(7)
bus.postMessage({fruit:'lime'})
const result = await received
console.log(next,threadId,isMainThread,child.threadId,result.value,result.name,(await exit)[0])
bus.close()
clearTimeout(timeout)
const waiting = new Worker(url,{workerData:{n:2}})
await once(waiting,'message')
console.log('killed',await waiting.terminate())
""")
    (folder / "child.mjs").write_text("""
import {parentPort,threadId,isMainThread,workerData,BroadcastChannel} from 'node:worker_threads'
const bus = new BroadcastChannel('demo')
const fruit = new Promise(resolve=>{bus.onmessage=({data})=>resolve(data.fruit)})
const reply = new Promise(resolve=>parentPort.once('message',resolve))
parentPort.postMessage(isMainThread ? "wrong" : "child" + threadId)
bus.postMessage({value:workerData.n * (await reply),name:await fruit})
bus.close()
parentPort.close()
""")
    _, spec = build("thread-default", "build", main)
    assert "child.mjs" not in spec["sources"]
    path, spec = build("thread-linked", "build", main, "--js-codegen")
    assert "child.mjs" in spec["sources"]
    page.goto(path.as_uri())
    for _ in range(2):
        page.locator("#run").click()
        page.locator("#run:enabled").wait_for()
        assert page.locator("#save").is_visible(), page.locator("#log").text_content()
        assert download(page)[1] == b"child1 0 true 1 42 lime 0\nkilled 1\n"
    print("PASS worker threads, top-level await IPC, task-local messages, timers and termination")


def spawned_command(page, root):
    folder = root / "spawn"
    folder.mkdir()
    main = folder / "main.mjs"
    main.write_text("""
import {spawn} from 'node:child_process';
import {readFileSync} from 'node:fs';
const child=spawn(process.execPath,[new URL('./helper.mjs',import.meta.url).pathname,'citrus'])
child.stdin.end('raw input')
let out='',err=''
child.stdout.setEncoding('utf8').on('data',chunk=>{out+=chunk})
child.stderr.on('data',chunk=>{err+=chunk})
child.on('close',code=>{
  console.log(code,out,err,readFileSync('job.txt','utf8'))
})
let blocked=0
for(const args of [['bash',[]],['node',['/work/upload.js']],['node',['-e','1']]]) {
  try {spawn(...args)} catch {blocked++}
}
if(blocked!==3)throw Error('unexpected executable')
""")
    (folder / "helper.mjs").write_text(
        """
import {readFileSync,writeFileSync} from 'node:fs';
if(process.send)throw Error("unexpected IPC");
writeFileSync('job.txt',process.argv[2]);
process.stdout.write(readFileSync(0,'utf8').toUpperCase())
process.stderr.write('注意')
process.exitCode=3
""",
        encoding="utf-8",
    )
    path, spec = build("spawn-linked", "build", main, "--js-codegen")
    assert "helper.mjs" in spec["sources"]
    page.goto(path.as_uri())
    page.locator("#run").click()
    page.locator("#run:enabled").wait_for()
    assert page.locator("#zip").is_visible(), page.locator("#log").text_content()
    results = downloads(page, ["job.txt", "output.txt"])
    assert results["job.txt"] == b"citrus", results
    assert results["output.txt"].decode() == "3 RAW INPUT 注意 citrus\n", results
    print("PASS spawned Node command, pipes, child writes, exit status and unavailable shell")


def node_adapters(page, root):
    script = root / "calls.mjs"
    script.write_text("""
import { AsyncLocalStorage } from 'node:async_hooks'
import vm from 'node:vm'
import { createRequire,isBuiltin } from 'node:module'
import v8 from 'node:v8'
import tty from "node:tty"
import {isDeepStrictEqual} from "node:util"
import {buffer as collect} from "node:stream/consumers"
import {Readable} from "node:stream"
import {hash,createHash} from "node:crypto"
import { WASI } from 'node:wasi'
import { createServer,Server,ServerResponse } from 'node:http'
const store=new AsyncLocalStorage()
const pause=ms=>new Promise(r=>setTimeout(r,ms))
const jobs=["one","two"].map(async(name,i)=>{
  return store.run(name, async()=>{
    await pause(10-8*i)
    await store.run(name+'!',async()=>{
      await new Promise((resolve,reject)=>setTimeout(()=>{
        if(store.getStore()!==name+'!') reject(Error("wrong timer scope"))
        else resolve()
      },2))
    })
    if(store.getStore()!==name) throw Error("wrong outer scope")
    return store.getStore()
  })
})
const results=await Promise.all(jobs)
if(store.getStore()!==undefined) throw Error("leaked scope")
const unused=setTimeout(()=>{throw Error("unref kept CLI alive")},30000).unref()
if(unused.hasRef()) throw Error("unref")
const removed=setTimeout(()=>{throw Error("resurrected handle")},10)
clearTimeout(Number(removed))
removed.unref().ref().refresh()
clearInterval({close(){throw Error("invoked arbitrary method")},hasRef(){}})
await new Promise(done=>setTimeout(function(){this.unref().ref();done()},1))
if(!isBuiltin("node:fs")||!createRequire(import.meta.url)("node:fs").readFileSync) throw Error("module")
const inert=vm.createContext({}, {codeGeneration:{strings:false}})
try {vm.runInContext("1",inert);throw Error("not blocked")}catch(e){if(!/restricted VM/.test(e.message))throw e}
if(tty.WriteStream.prototype.hasColors() || console._stdout!==process.stdout || console._stderr!==process.stderr)throw Error("console")
if(!isDeepStrictEqual({k:[2]},{k:[2]}) || isDeepStrictEqual({k:[2]},{k:["2"]}))throw Error("comparison")
if(hash("sha256","sample")!==createHash("sha256").update("sample").digest("hex"))throw Error("hash")
const target=new Uint8Array(5)
Buffer.from([3,4]).copy(target.subarray(2,4))
if(String(target)!=="0,0,3,4,0")throw Error("typed array")
const bytes=await collect(Readable.from(["one","two"]))
if(bytes.toString()!=="onetwo")throw Error("stream collector")
const context=vm.createContext({offset:5})
const add=vm.compileFunction("return x+offset",["x"],{parsingContext:context})
if(add(2)!==7) throw Error("bad wrapper")
const values=v8.deserialize(v8.serialize({x:new TypeError("problem"),date:new Date(100),r:/abc/i}))
if(values.x.message!=="problem"||values.date.getTime()!==100||!values.r.test("ABC")) throw Error("v8")
if(!process.env.PATH||!process.binding('constants').fs.O_CREAT)throw Error("constants")
if(typeof Object.create(ServerResponse.prototype).write!=="function")throw Error("prototype")
try {new ServerResponse();throw Error("created socket")}catch(err){if(err.code!=="ERR_NOT_SUPPORTED")throw err}
const server=createServer((tag)=>results.push(tag))
if(!(server instanceof Server)||server.address()!==null)throw Error("server")
server.emit("request","local")
try {server.listen(0);throw Error("listening")}catch(err){if(err.code!=="ERR_NOT_SUPPORTED")throw err}
// Hand-encoded Wasm reactor exporting one page of memory, no _start.
const reactor=Uint8Array.from([0,97,115,109,1,0,0,0,5,3,1,0,1,7,10,1,6,109,101,109,111,114,121,2,0])
const wasi=new WASI({version:"preview1",args:["demo","value"]})
const instance=new WebAssembly.Instance(new WebAssembly.Module(reactor))
wasi.initialize(instance)
if(wasi.wasiImport.args_sizes_get(4,8)!==0||new Uint32Array(instance.exports.memory.buffer)[1]!==2)
  throw Error("WASI arguments")
new console.Console(process.stdout,process.stderr).log(results.join("/"))
console.warn("notice")
process.stdout.write("done")
""")
    path, _ = build(
        "node-adapters", "build", script, "--js-codegen", "--timeout", "12", "--merge-stderr"
    )
    page.goto(path.as_uri())
    page.locator("#run").click()
    page.locator("#run:enabled").wait_for()
    assert page.locator("#save").is_visible(), page.locator("#log").text_content()
    assert download(page)[1] == b"one/two/local\nnotice\ndone"
    print("PASS concurrent scopes, timers, WASI reactor, local middleware and trusted VM")


def compression(page, root):
    """Compare the optional codec to independent, native node:zlib."""
    raw = "逐行核对 🍎\n" * 500
    fixture = subprocess.check_output(
        [
            "node",
            "-e",
            'process.stdout.write(require("zlib").brotliCompressSync(require("fs").readFileSync(0)).toString("base64"))',
        ],
        input=raw.encode(),
    ).decode()
    script = root / "compress.mjs"
    script.write_text(
        """
import {promisify} from "node:util"
import {Readable} from "node:stream"
import {buffer} from "node:stream/consumers"
import {brotliCompressSync,brotliDecompressSync,brotliCompress,brotliDecompress,
        createBrotliCompress,createBrotliDecompress,constants} from "node:zlib"
const data=Buffer.from(FIXTURE, "base64")
const plain=brotliDecompressSync(data)
const opts={params:{[constants.BROTLI_PARAM_MODE]:constants.BROTLI_MODE_TEXT,
                    [constants.BROTLI_PARAM_LGWIN]:18,
                    [constants.BROTLI_PARAM_QUALITY]:3}}
const encoded=await promisify(brotliCompress)(plain,opts)
const decoded=await promisify(brotliDecompress)(encoded)
if(!plain.equals(decoded) || !encoded.equals(brotliCompressSync(plain,opts))) throw Error("buffer")
let rejected=0
try {brotliDecompressSync(data,{maxOutputLength:10})} catch {rejected++}
try {await promisify(brotliDecompress)(Buffer.of(0xff))} catch {rejected++}
try {brotliCompressSync(plain,{params:{1:12}})} catch {rejected++}
if(rejected!==3) throw Error("invalid input accepted")
const source=Readable.from([plain.subarray(0,15),plain.subarray(15)])
const packed=source.pipe(createBrotliCompress(opts))
const roundtrip=await buffer(packed.pipe(createBrotliDecompress()))
if(!roundtrip.equals(plain)) throw Error("stream")
process.stdout.write(encoded.toString('base64'))
""".replace("FIXTURE", json.dumps(fixture))
    )
    path, _ = build("brotli", "build", script)
    page.goto(path.as_uri())
    page.locator("#run").click()
    page.locator("#run:enabled").wait_for()
    assert page.locator("#save").is_visible(), page.locator("#log").text_content()
    encoded = download(page)[1]
    assert (
        subprocess.check_output(
            [
                "node",
                "-e",
                'process.stdout.write(require("zlib").brotliDecompressSync(Buffer.from(require("fs").readFileSync(0,"utf8"),"base64")))',
            ],
            input=encoded,
        )
        == raw.encode()
    )
    print("PASS native ↔ offline Brotli, limits, byte views, callbacks and buffered streams")


def compiler_service(page, root):
    script = root / "compile.mjs"
    script.write_text("""
import {transform,transformSync,buildSync,formatMessagesSync,analyzeMetafileSync} from 'esbuild';
const code='const birthday: number=2026; console.log(birthday)'
const opts={loader:'ts'}
const expected=await transform(code,opts)
for(let i=0;i<3;i++) if(transformSync(code,opts).code!==expected.code) throw Error('incorrect transform')
let errors=0
try {transformSync('let = = 5',opts)} catch(e) { if(e.errors?.length) errors++ }
try{buildSync({stdin:{contents:'let x'},plugins:[{name:'test',setup(){}}]})}catch(e){if(/plugins/i.test(e.message))errors++}
if(errors!==2) throw Error('incorrect error handling')
const result=buildSync({stdin:{contents:code,sourcefile:'entry.ts',loader:'ts'},bundle:true,write:false,metafile:true})
if(!result.outputFiles[0].text.includes('2026')) throw Error('invalid build')
if(!analyzeMetafileSync(result.metafile).includes('entry.ts'))throw Error('missing file analysis')
if(!formatMessagesSync([{text:'expected issue'}],{kind:'warning'})[0].includes('expected issue'))throw Error('bad message')
if((await transform(code,opts)).code!==expected.code) throw Error('async after sync')
console.log('compiled')
""")
    path, _ = build(
        "compiler-service", "build", script, "--with", "esbuild@npm:esbuild-wasm@0.28.2"
    )
    page.goto(path.as_uri())
    page.locator("#run").click()
    page.locator("#run:enabled").wait_for()
    assert page.locator("#save").is_visible(), page.locator("#log").text_content()
    assert download(page)[1] == b"compiled\n"
    print("PASS mixed sync and async compiler calls, malformed input and bundled code")


def registry_assets(page, root):
    """Keep the CLI manifest separate from the user's project and list real built-in checks."""
    source = root / "stock.xml"
    source.write_text("<stock><count>2</count><city>杭州</city></stock>", encoding="utf8")
    path, spec = build(
        "manifest-version",
        "build",
        "--npm",
        "fast-xml-parser@5.12.2",
        "-e",
        "fxparser stock.xml -o items.json",
        "-s",
        source,
    )
    assert any("version lookup" in note for note in spec["warnings"]), spec["warnings"]
    page.goto(path.as_uri())
    page.locator("#run").click()
    page.locator("#zip:visible").wait_for()
    data = downloads(page, ["items.json", "output.txt"])
    assert json.loads(data["items.json"])["stock"]["city"] == "杭州"
    query = root / "clear.sql"
    query.write_text("DELETE FROM stocks;\\n")
    path, _ = build("listed-assets", "build", "--npm", "sql-lint@1.0.2", "-s", query)
    page.goto(path.as_uri())
    page.locator("#run").click()
    page.locator("#save:visible").wait_for()
    data = downloads(page, ["output.txt"])["output.txt"]
    assert b"missing-where" in data and b"clear.sql" in data and b"WHERE" in data, data
    print("PASS installed manifest version fallback and directory-based check discovery")


def manifest_fields(page, root):
    """The manifest lives at a fixed path, never as an extra CLI argument."""
    directory = root / "project-props"
    directory.mkdir()
    source = directory / "package.json"
    source.write_text('{"name":"garden","version":"1.6.2","private":true}')
    invocation = "npm pkg get name version --json"
    path, spec = build(
        "manifest-fields",
        "build",
        "--npm",
        "npm@12.2.3",
        "-e",
        invocation,
        "-s",
        source,
        "--compact",
    )
    assert [f.get("command") for f in spec["fields"] if f.get("command")] == ["pkg", "get"]
    page.goto(path.as_uri())
    assert page.evaluate("invocation().config.argv") == invocation.split()
    assert page.locator("datalist option").count() == 6
    page.locator("#run").click()
    name, data = download(page)
    assert name == "output.json" and json.loads(data) == {"name": "garden", "version": "1.6.2"}
    page.locator('[name="manifest"]').set_input_files(
        {
            "name": "project.json",
            "mimeType": "application/json",
            "buffer": b'{"name":"basket","license":"MIT","<b>x</b>":"test"}',
        }
    )
    page.locator('datalist option[value="license"]').first.wait_for(state="attached")
    assert page.locator("datalist option").count() == 4
    assert not page.locator('datalist option[value="version"]').count()
    page.locator('[name="arg4"]').fill("license")
    page.locator("#run").click()
    assert json.loads(download(page)[1]) == {"name": "basket", "license": "MIT"}
    page.locator("#reset").click()
    page.locator("#run").click()
    assert download(page)[1] == data
    print("PASS dynamic command entry, manifest-only input, property choices and reset")


def loader_bridges(page, root):
    """The WASM alias is explicit and a partial input must never become output."""
    sample = root / "stock.xml"
    sample.write_text('<test id="map"><x>中文 &amp; pear</x></test>', encoding="utf-8")
    path, _ = build(
        "expat",
        "build",
        "--npm",
        "xml2json-cli@1.1.1",
        "--with",
        "node-expat@npm:expat-wasm@5.0.2",
        "-e",
        "xml2json stock.xml inventory.json",
        "-s",
        sample,
    )
    page.goto(path.as_uri())
    page.locator("#run").click()
    filename, data = download(page)
    assert filename == "inventory.json"
    assert json.loads(data) == {"test": {"id": "map", "x": "中文 & pear"}}
    for xml, error in [
        ("<test><a></test>", "mismatched tag"),
        ("<test><x>open", "no element found"),
        ("<!DOCTYPE root><test/>", "Document type declarations"),
    ]:
        page.locator(".file-text").fill(xml)
        page.locator("#run").click()
        page.locator("#message:visible").wait_for()
        assert error in page.locator("#log").text_content(), page.locator("#message").text_content()
        assert page.locator("#save").is_hidden()
    page.locator("#reset").click()
    page.locator("#run").click()
    assert download(page)[1] == data
    print("PASS explicit SAX adapter, malformed and truncated XML, DTD rejection and reset")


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
    cp.execFileSync(process.execPath, ["--version"]).toString().trim() !== process.version ||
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
    _, multi = build(
        "shared-destination",
        "build",
        source,
        "-s",
        sample,
        "-e",
        "node layout.cjs layout.css -F narrow.css",
        "-e",
        "node layout.cjs layout.css -F wide.css",
        "--adapt",
        "--expect",
        "COLOR:RED",
    )
    assert [v["files"][0]["path"] for v in multi["verification"]["tasks"]] == [
        "narrow.css",
        "wide.css",
    ]
    assert multi["verification"]["requests"] == 0
    print("PASS single and shared output roles proven by download, no host command access")


def runtime_loader(page, root):
    main = root / "crate.ts"
    main.write_text("""import { sum } from './add.js'
const values: number[] = [7, 19, 5]
console.log(process.argv[2], values.reduce(sum, 0))
""")
    util = root / "add.ts"
    util.write_text("export const sum = (a: number, b: number) => a + b")
    path, spec = build(
        "typescript-loader",
        "build",
        "--npm",
        "tsx@4.23.16",
        "--js-codegen",
        "-s",
        main,
        "-s",
        util,
        "-e",
        "tsx crate.ts total",
        "--compact",
    )
    engine = spec["engine"]
    assert engine["loader"] == "tsx/cjs/api"
    assert any(pkg["name"] == "esbuild-wasm" for pkg in engine["packages"])
    page.goto(path.as_uri())
    page.locator("#run").click()
    assert download(page)[1].strip() == b"total 31"
    field = page.locator("#form input[type=file]:not([multiple])").first
    field.set_input_files(
        {"name": "bad.ts", "mimeType": "text/plain", "buffer": b"const number: = 7"}
    )
    page.locator("#run").click()
    page.locator("#run:enabled").wait_for()
    assert not page.locator("#save").is_visible()
    assert "error" in page.locator("#log").text_content().lower()
    field.set_input_files(
        {
            "name": "new.ts",
            "mimeType": "text/plain",
            "buffer": b"const n: number=6; console.log(n*7)",
        }
    )
    page.locator("#run").click()
    assert download(page)[1].strip() == b"42"
    print("PASS public TypeScript loader, relative imports, diagnostics and fresh input")


def pdf_input(page, tmp):
    from pypdf import PdfWriter

    folder = tmp / "pdf-copy"
    folder.mkdir()
    script = folder / "copy.js"
    script.write_text(
        'const fs = require("node:fs"); const [src,,dst] = process.argv.slice(2);'
        "fs.copyFileSync(src, dst);",
        "utf8",
    )
    writer = PdfWriter()
    writer.add_blank_page(width=220, height=300)
    writer.add_blank_page(width=300, height=220)
    original = folder / "original.pdf"
    writer.write(original)
    path, spec = build(
        "pdf-copy",
        "build",
        script,
        "-e",
        "node copy.js original.pdf -o out.pdf",
        "-s",
        original,
    )
    assert spec["pdfPreview"]
    page.goto(path.as_uri())
    page.get_by_text("1 / 2", exact=True).wait_for()
    page.locator("#run").click()
    page.get_by_text("1 / 2", exact=True).wait_for()
    assert download(page) == ("out.pdf", original.read_bytes())
    writer.encrypt("sample")
    encrypted = folder / "private.pdf"
    writer.write(encrypted)
    picker = page.locator("#form input[type=file]")
    picker.set_input_files(encrypted)
    page.get_by_text("Password-protected PDF", exact=True).wait_for()
    picker.set_input_files(
        {"name": "broken.pdf", "mimeType": "application/pdf", "buffer": b"%PDF-x"}
    )
    page.get_by_text("PDF preview unavailable", exact=True).wait_for()
    page.locator("#run").click()
    assert download(page) == ("out.pdf", b"%PDF-x")
    page.locator("#reset").click()
    page.get_by_text("1 / 2", exact=True).wait_for()
    assert page.locator("#save").is_hidden()
    print("PASS PDF input, encrypted and damaged files, original downloads, reset")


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
        pdf_input(page, Path(temp))
        runtime_loader(page, Path(temp))
        project(page, Path(temp))
        nested_tasks(page, Path(temp))
        threaded_command(page, Path(temp))
        spawned_command(page, Path(temp))
        node_adapters(page, Path(temp))
        compression(page, Path(temp))
        compiler_service(page, Path(temp))
        registry_assets(page, Path(temp))
        manifest_fields(page, Path(temp))
        loader_bridges(page, Path(temp))
        codegen(page, Path(temp))
        executable_input(page, Path(temp))
        multiple_commands(page)
        file_roles(page, Path(temp))
        file_discovery(page, Path(temp))
        dynamic_dependencies(Path(temp))
        destination_probe(Path(temp))
        assert not errors and not external, (errors, external)
        browser.close()
