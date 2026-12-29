// Middleware stacks use HTTP servers as in-memory request dispatchers. Expose
// the EventEmitter interface only. No socket, open port or network delegation.
import { EventEmitter } from "./events.js";
import { Writable } from "./stream.js";

// Frameworks such as Express derive their response object from the Node
// prototype even when only their static build command is being imported.
export class ServerResponse extends Writable {
  constructor() {
    throw Object.assign(Error("HTTP responses need a listening socket"), {
      code: "ERR_NOT_SUPPORTED",
    });
  }
}

export class Server extends EventEmitter {
  constructor(options, listener) {
    super();
    const handler = typeof options === "function" ? options : listener;
    if (handler) this.on("request", handler);
  }
  get listening() {
    return false;
  }
  address() {
    return null;
  }
  listen() {
    throw Object.assign(
      Error("HTTP listening sockets are unavailable in a browser worker"),
      {
        code: "ERR_NOT_SUPPORTED",
      },
    );
  }
  close(callback) {
    const err = Object.assign(Error("Server is not running"), {
      code: "ERR_SERVER_NOT_RUNNING",
    });
    queueMicrotask(() => {
      this.emit("close");
      callback?.call(this, err);
    });
    return this;
  }
}
export const createServer = (...args) => new Server(...args);
