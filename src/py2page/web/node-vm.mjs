// Loaded only with --js-codegen. This is a scope for trusted CommonJS
// wrappers, NOT a sandbox or a separate JS realm. It shares the worker's
// language intrinsics. The outer worker owns cancellation and time limits.
const contexts = new WeakSet();
const inert = new WeakSet();
const globals = (
  "Object Function Array Number Boolean String Symbol Date Promise RegExp Map Set WeakMap WeakSet " +
  "Proxy Reflect Math JSON Intl ArrayBuffer DataView Error EvalError RangeError ReferenceError " +
  "SyntaxError TypeError URIError AggregateError BigInt BigInt64Array BigUint64Array Atomics " +
  "Uint8Array Uint8ClampedArray Uint16Array Uint32Array Int8Array Int16Array Int32Array " +
  "Float32Array Float64Array WeakRef FinalizationRegistry WebAssembly parseInt parseFloat " +
  "isFinite isNaN encodeURI decodeURI encodeURIComponent decodeURIComponent escape unescape performance scheduler __bindContinuation"
).split(" ");

export function createContext(scope = {}, options = {}) {
  if (
    options.codeGeneration?.strings === false ||
    options.codeGeneration?.wasm === false ||
    options.contextCodeGeneration?.strings === false ||
    options.contextCodeGeneration?.wasm === false
  ) {
    // A parser may allocate a restricted context for optional annotations
    // without reading any. Register an inert token. Never run its code
    // in the less restrictive worker scope.
    contexts.add(scope);
    inert.add(scope);
    return scope;
  }
  if (contexts.has(scope)) return scope;
  for (const name of globals) {
    if (Object.hasOwn(scope, name) || !(name in globalThis)) continue;
    Object.defineProperty(scope, name, {
      value: globalThis[name],
      writable: true,
      configurable: true,
    });
  }
  if (!Object.hasOwn(scope, "globalThis"))
    Object.defineProperty(scope, "globalThis", {
      value: scope,
      writable: true,
      configurable: true,
    });
  contexts.add(scope);
  return scope;
}

export const isContext = (scope) => contexts.has(scope);

// Direct eval preserves the completion value of a script, including a
// parenthesized function. 'with' is scoped to this non-strict host wrapper.
const evaluate = new Function("with(this) { return eval(arguments[0]) }");
export class Script {
  constructor(code) {
    this.code = String(code);
    if (this.code.length > 4 << 20) throw RangeError("Script exceeds 4 MiB");
  }
  runInContext(context, options) {
    if (!isContext(context)) throw TypeError("Expected vm.createContext()");
    if (inert.has(context))
      throw Error("Cannot execute in a restricted VM context in the browser");
    if (options?.timeout != null)
      throw Error("Use the outer worker timeout for trusted scripts");
    return evaluate.call(context, this.code);
  }
  runInThisContext(options) {
    if (options?.timeout != null)
      throw Error("Use the outer worker timeout for trusted scripts");
    return (0, eval)(this.code);
  }
  runInNewContext(scope, options) {
    return this.runInContext(createContext(scope, options), options);
  }
}

export const createScript = (code, options) => new Script(code, options);
export const runInContext = (code, scope, options) =>
  new Script(code, options).runInContext(scope, options);
export const runInNewContext = (code, scope, options) =>
  new Script(code, options).runInNewContext(scope, options);
export const runInThisContext = (code, options) =>
  new Script(code, options).runInThisContext(options);

export function compileFunction(code, params = [], options = {}) {
  if (
    typeof code !== "string" ||
    !Array.isArray(params) ||
    params.length > 128 ||
    params.some((p) => typeof p !== "string" || !/^[A-Za-z_$][\w$]*$/.test(p))
  )
    throw TypeError("Expected a function body and simple parameter names");
  if (
    options.contextExtensions?.length ||
    options.cachedData ||
    options.produceCachedData
  )
    throw Error(
      "Virtual scripts do not support context extensions or cached machine code",
    );
  const program = new Script(
    "(function (" + params.join(",") + ") {\n" + code + "\n})",
  );
  return options.parsingContext
    ? program.runInContext(options.parsingContext)
    : program.runInThisContext();
}
