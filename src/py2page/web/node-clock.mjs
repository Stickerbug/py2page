// A finite CLI may finish in a stream handler, a promise, or a timer after its
// module returns. Track queued timers and let queued microtasks drain before exit.
let active = false;
export function begin() {
  active = true;
}

function clock() {
  const schedule = self.setTimeout.bind(self);
  const cancel = self.clearTimeout.bind(self);
  const pending = new Set();
  let epoch = 0;
  self.setTimeout = (callback, delay, ...args) => {
    if (typeof callback !== "function") throw Error("Expected a timer callback");
    // The filesystem installs persistent watchers for /dev/stdout and
    // /dev/stderr during module initialization. They don't belong to the CLI.
    if (!active) return schedule(callback, delay, ...args);
    const handle = schedule(() => {
      pending.delete(handle);
      ++epoch;
      callback(...args);
    }, delay);
    pending.add(handle);
    return handle;
  };
  self.clearTimeout = (id) => {
    pending.delete(id);
    cancel(id);
  };
  self.setImmediate = (callback, ...args) => setTimeout(callback, 0, ...args);
  self.clearImmediate = self.clearTimeout;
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
