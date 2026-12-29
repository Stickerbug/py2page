// A worker owns a single invocation. Scope async continuations at their
// call sites without changing Promise.prototype or leaving state on the worker.
let current;
let next = 1;
let stores = new Map();

export const executionAsyncId = () => current?.asyncId() || 0;
export const executionAsyncResource = () => current;
export const triggerAsyncId = () => current?.triggerAsyncId() || 0;

export class AsyncResource {
  #id = next++;
  #trigger;
  #stores = stores;
  #snapshot = globalThis.AsyncContext?.Snapshot && new AsyncContext.Snapshot();
  constructor(type, options = {}) {
    this.#trigger =
      typeof options === "number"
        ? options
        : (options.triggerAsyncId ?? executionAsyncId());
  }
  asyncId() {
    return this.#id;
  }
  triggerAsyncId() {
    return this.#trigger;
  }
  emitDestroy() {
    return this;
  }
  runInAsyncScope(fn, receiver, ...args) {
    const before = current;
    const outer = stores;
    try {
      current = this;
      stores = this.#stores;
      const invoke = () => fn.apply(receiver, args);
      return this.#snapshot ? this.#snapshot.run(invoke) : invoke();
    } finally {
      current = before;
      stores = outer;
    }
  }
  bind(fn, receiver) {
    const scope = this;
    return function (...args) {
      return scope.runInAsyncScope(fn, receiver ?? this, ...args);
    };
  }
  static bind(fn, name, receiver) {
    return new AsyncResource(name || fn.name || "bound").bind(fn, receiver);
  }
}

export class AsyncLocalStorage {
  constructor(options = {}) {
    this.defaultValue = options.defaultValue;
    if (globalThis.AsyncContext?.Variable)
      this.native = new AsyncContext.Variable(options);
  }
  getStore() {
    if (this.native) return this.native.get();
    return stores.has(this) ? stores.get(this) : this.defaultValue;
  }
  run(value, fn, ...args) {
    if (this.native) return this.native.run(value, fn, ...args);
    const before = stores;
    try {
      stores = new Map(stores).set(this, value);
      // Async functions in modules using AsyncLocalStorage are lowered by
      // the linker. Native async functions outside that graph still need
      // native AsyncContext, which cannot be emulated by a global store.
      if (fn?.constructor?.name === "AsyncFunction")
        throw Error(
          "This async callback needs browser AsyncContext or a compiled wrapper",
        );
      return fn(...args);
    } finally {
      stores = before;
    }
  }
  exit(fn, ...args) {
    return this.run(undefined, fn, ...args);
  }
  disable() {
    stores.delete(this);
  }
  static bind(fn) {
    return AsyncResource.bind(fn);
  }
  static snapshot() {
    const resource = new AsyncResource("snapshot");
    return (fn, ...args) => resource.runInAsyncScope(fn, undefined, ...args);
  }
}

globalThis.__bindContinuation = (fn) =>
  stores.size || current ? AsyncResource.bind(fn) : fn;

export function eventResource(EventEmitter) {
  return class EventEmitterAsyncResource extends EventEmitter {
    constructor(options = {}) {
      super(options);
      this.asyncResource = new AsyncResource(
        options.name || this.constructor.name,
        options,
      );
      this.asyncResource.eventEmitter = this;
    }
    get asyncId() {
      return this.asyncResource.asyncId();
    }
    get triggerAsyncId() {
      return this.asyncResource.triggerAsyncId();
    }
    emit(...args) {
      return this.asyncResource.runInAsyncScope(super.emit, this, ...args);
    }
    emitDestroy() {
      this.asyncResource.emitDestroy();
    }
  };
}

// Node returns a disposable listener, including for an already aborted signal.
export function addAbortListener(signal, listener) {
  if (
    !signal ||
    typeof signal.addEventListener !== "function" ||
    typeof listener !== "function"
  )
    throw new TypeError("Expected an AbortSignal and listener");
  if (signal.aborted) queueMicrotask(listener);
  else signal.addEventListener("abort", listener, { once: true });
  return {
    [Symbol.dispose]() {
      signal.removeEventListener("abort", listener);
    },
  };
}
