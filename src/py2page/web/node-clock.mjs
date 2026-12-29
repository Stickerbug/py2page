// A finite CLI may finish in a stream handler, a promise, or a timer after its
// module returns. Only referenced handles keep the simulated event loop alive.
let active = false;
export function begin() {
  active = true;
}

function clock() {
  const schedule = self.setTimeout.bind(self);
  const cancel = self.clearTimeout.bind(self);
  const repeat = self.setInterval.bind(self);
  const pending = new Set();
  const live = new Map();
  const timers = new WeakMap();
  let epoch = 0;
  function clear(id) {
    if (!live.delete(id)) return;
    pending.delete(id);
    // Timeout and interval IDs share one pool in browser workers.
    cancel(id);
  }
  function timer(interval, callback, delay, args) {
    if (typeof callback !== "function")
      throw TypeError("Expected a timer callback");
    // The filesystem installs persistent watchers for /dev/stdout and
    // /dev/stderr during module initialization. They don't belong to the CLI.
    const tracked = active;
    const invoke = globalThis.__bindContinuation?.(callback) ?? callback;
    let id,
      referenced = true,
      closed = false;
    function fire() {
      if (tracked && referenced) ++epoch;
      if (!interval) {
        live.delete(id);
        pending.delete(id);
      }
      invoke.apply(handle, args);
    }
    function start() {
      id = (interval ? repeat : schedule)(fire, delay);
      live.set(id, handle);
      if (tracked && referenced) pending.add(id);
    }
    const handle = {
      [Symbol.toPrimitive]: () => id,
      ref() {
        if (!referenced && tracked && live.get(id) === handle) pending.add(id);
        referenced = true;
        return handle;
      },
      unref() {
        if (live.get(id) === handle) pending.delete(id);
        referenced = false;
        return handle;
      },
      hasRef: () => referenced,
      refresh() {
        if (!closed) {
          if (live.get(id) === handle) clear(id);
          start();
        }
        return handle;
      },
      close() {
        closed = true;
        if (live.get(id) === handle) clear(id);
        return handle;
      },
    };
    timers.set(handle, handle.close);
    if (Symbol.dispose) handle[Symbol.dispose] = handle.close;
    start();
    return handle;
  }
  self.setTimeout = (fn, delay, ...args) => timer(false, fn, delay, args);
  self.setInterval = (fn, delay, ...args) => timer(true, fn, delay, args);
  self.setImmediate = (fn, ...args) => timer(false, fn, 0, args);
  self.clearTimeout =
    self.clearInterval =
    self.clearImmediate =
      (id) => {
        if (id == null) return;
        const key =
          typeof id === "number" || typeof id === "string"
            ? live.get(Number(id))
            : id;
        timers.get(key)?.();
      };
  return async () => {
    for (;;) {
      const tick = epoch;
      await new Promise((resolve) => schedule(resolve, pending.size ? 4 : 0));
      if (tick === epoch && !pending.size) return;
    }
  };
}

// Some stream polyfills cache the timer functions at import time.
export const drain = clock();
