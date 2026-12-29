// A worker owns a single invocation. Support synchronous resource scopes without
// installing process-wide hooks. Only a native AsyncContext can cross awaits.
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
      typeof options === "number" ? options : (options.triggerAsyncId ?? executionAsyncId());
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
    if (globalThis.AsyncContext?.Variable) this.native = new AsyncContext.Variable(options);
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
      const result = fn(...args);
      if (typeof result?.then === "function")
        throw Error("AsyncLocalStorage across awaits needs browser AsyncContext");
      return result;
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

export function eventResource(EventEmitter) {
  return class EventEmitterAsyncResource extends EventEmitter {
    constructor(options = {}) {
      super(options);
      this.asyncResource = new AsyncResource(options.name || this.constructor.name, options);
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
