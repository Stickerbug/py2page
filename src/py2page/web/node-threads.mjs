// A task-local bus. Never publish to the origin-wide BroadcastChannel.
// Native ports and the workspace snapshot come from the child transport.
export function createBus(parent) {
  const ports = new Set();
  const listeners = new Set();
  return {
    ports,
    listeners,
    publish(name, value, sender) {
      // Clone once at send time so later writes by the sender cannot race.
      const data = structuredClone(value);
      const packet = { topic: name, payload: data };
      if (parent && sender !== parent) parent.postMessage(packet);
      for (const port of ports) if (port !== sender) port.postMessage(packet);
      for (const listener of listeners) {
        if (listener !== sender && listener.name === name) {
          queueMicrotask(() => {
            if (!listeners.has(listener)) return;
            listener.dispatchEvent(
              new MessageEvent("message", { data: structuredClone(data) }),
            );
          });
        }
      }
    },
  };
}

export class ThreadChannel extends EventTarget {
  #listener = null;
  constructor(name) {
    super();
    this.name = String(name);
    globalThis.__threadBus.listeners.add(this);
  }
  get onmessage() {
    return this.#listener;
  }
  set onmessage(fn) {
    if (this.#listener) this.removeEventListener("message", this.#listener);
    this.#listener = typeof fn === "function" ? fn : null;
    if (this.#listener) this.addEventListener("message", fn);
  }
  postMessage(value) {
    if (!globalThis.__threadBus.listeners.has(this))
      throw new DOMException("Channel closed", "InvalidStateError");
    globalThis.__threadBus.publish(this.name, value, this);
  }
  ref() {
    return this;
  }
  unref() {
    return this;
  }
  close() {
    globalThis.__threadBus.listeners.delete(this);
  }
}

export function threadExports() {
  const thread = globalThis.__threadInfo;
  return {
    BroadcastChannel: ThreadChannel,
    isMainThread: !thread,
    threadId: thread?.id || 0,
    parentPort: thread?.parent || null,
    workerData: thread ? thread.data : null,
    Worker: class Worker {
      constructor(target, options) {
        return globalThis.__fork.thread(target, options);
      }
    },
  };
}

export function threadPort(endpoint, port) {
  endpoint.postMessage = (message, transfers) => {
    port.postMessage({ message }, transfers || []);
  };
  endpoint.ref = endpoint.unref = () => endpoint;
  return endpoint;
}
