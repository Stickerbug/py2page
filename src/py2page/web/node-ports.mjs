// A browser worker can create isolated message ports. It cannot start Node threads.
// Add the listener and lifecycle methods expected by Node event queues.
function support(port) {
  const subscriptions = new Map();
  const add = (event, callback, once) => {
    const listeners = subscriptions.get(event) || [];
    const dispatch = (e) => {
      if (once) port.off(event, callback);
      callback.call(port, e.data);
    };
    listeners.push({ callback, dispatch });
    subscriptions.set(event, listeners);
    port.addEventListener(event, dispatch, { once });
    if (event === "message") port.start();
    return port;
  };
  port.on = port.addListener = (name, fn) => add(name, fn, false);
  port.once = (name, fn) => add(name, fn, true);
  port.off = port.removeListener = (event, callback) => {
    const listeners = subscriptions.get(event) ?? [];
    const index = listeners.findLastIndex((item) => item.callback === callback);
    if (index >= 0) port.removeEventListener(event, listeners.splice(index, 1)[0].dispatch);
    return port;
  };
  // Browser worker lifetime is controlled by the surrounding run, not Node's event loop.
  port.unref = port.ref = () => port;
}
export class MessageChannel extends globalThis.MessageChannel {
  constructor() {
    super();
    support(this.port1);
    support(this.port2);
  }
}
export const MessagePort = globalThis.MessagePort;
