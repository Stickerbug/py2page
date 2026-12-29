// Run with node --test tests/node-compat.mjs. No network or package install.
import { test } from "node:test";
import { readFileSync } from "node:fs";
import { runInNewContext } from "node:vm";
import assert from "node:assert/strict";
import * as host from "node:v8";
import * as vm from "../src/py2page/web/node-vm.mjs";

test("VM wrappers never evaluate code in a restricted or timed scope", () => {
  const scope = vm.createContext(
    { count: 0 },
    { codeGeneration: { wasm: false } },
  );
  assert.equal(vm.isContext(scope), true);
  assert.throws(
    () => vm.compileFunction("count++", [], { parsingContext: scope }),
    /restricted VM/,
  );
  assert.throws(() => vm.runInNewContext("count++", scope), /restricted VM/);
  assert.throws(
    () =>
      vm.runInNewContext(
        "count++",
        {},
        { contextCodeGeneration: { strings: false } },
      ),
    /restricted VM/,
  );
  assert.throws(
    () => vm.runInThisContext("1", { timeout: 100 }),
    /outer worker timeout/,
  );
  assert.equal(scope.count, 0);
});
import * as worker from "../src/py2page/web/node-v8.mjs";

test("plain cache values interoperate with Node in both directions", () => {
  const ref = { name: "Fleur / 花 🌸", level: -12, id: 2147483648 };
  const sample = {
    ref,
    path: "café",
    note: "调".repeat(1100),
    z: "\udc00",
    absent: undefined,
    numbers: [
      NaN,
      -0,
      Infinity,
      -Infinity,
      0.125,
      0,
      1,
      2147483647,
      -2147483648,
    ],
    rows: [null, true, , false, ref],
    when: new Date(2015, 3, 5),
    re: /fleur|花/gimsu,
    failure: new RangeError("bad range", { cause: new SyntaxError("line 2") }),
    map: new Map([[ref, new Set([1, 2, 3])]]),
    data: Buffer.from("Kites"),
    bytes: Uint8Array.of(0, 127, 255),
  };
  sample.self = sample;
  for (const [from, to] of [
    [host, worker],
    [worker, host],
    [worker, worker],
  ]) {
    const result = to.deserialize(from.serialize(sample));
    assert.deepEqual(result, sample);
    assert.equal(result.self, result);
    assert.equal(result.ref, result.rows.at(-1));
    assert.deepEqual(result.map.get(result.ref), new Set([1, 2, 3]));
  }
});

test("truncated input and unsupported objects fail closed", () => {
  for (const value of [
    1n,
    new WeakSet(),
    () => 0,
    new Uint32Array(4),
    new Array(1000001),
  ])
    assert.throws(() => worker.serialize(value));
  const value = JSON.parse('{"__proto__":{"unwanted":1}}');
  const data = host.serialize(value);
  const out = worker.deserialize(data);
  assert.deepEqual(out, value);
  assert.equal(Object.getPrototypeOf(out), Object.prototype);
  for (let end = 0; end < data.length; end++)
    assert.throws(() => worker.deserialize(data.subarray(0, end)));
  for (const invalid of [
    [255, 15, 94, 0],
    [255, 15, 65, 255, 255, 255, 255, 15],
    [255, 15, 78],
    [255, 15, 34, 123],
  ])
    assert.throws(() => worker.deserialize(Buffer.from(invalid)));
});

test("a fatal interpreter rejection reaches both active and preloaded jobs", async () => {
  const events = {};
  const messages = [];
  const self = {
    addEventListener: (name, fn) => (events[name] = fn),
    postMessage: (packet) => messages.push(packet),
  };
  const source = readFileSync(new URL("../src/py2page/web/worker.js", import.meta.url), "utf8");
  runInNewContext(source, { self });
  const trap = new WebAssembly.RuntimeError("function signature mismatch");
  let prevented = false;
  const event = { reason: trap, preventDefault: () => (prevented = true) };
  events.unhandledrejection(event);
  assert.equal(messages.length, 0);
  assert.equal(prevented, false);
  trap.pyodide_fatal_error = true;
  events.unhandledrejection(event);
  assert.equal(prevented, true);
  assert.match(messages[0].error, /function signature mismatch/);
  await self.onmessage({ data: {} });
  assert.equal(messages[1].error, messages[0].error);
});
