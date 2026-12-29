// A narrow transport for child_process.fork and spawn(node, ...). A child owns a fresh copy of the
// linked program and its own workspace. There is no host Node or shell.
import { createBus, threadPort } from "./node-threads.mjs";
import { EventEmitter } from "./events.js";
import fs from "./fs.js";
import path from "./path.js";
import url from "./url.js";
import { Buffer } from "./buffer.js";
import { PassThrough, Writable } from "./stream.js";

const root = "/work";
const WebWorker = globalThis.Worker;
const limit = 16 << 20;
const channelError = () =>
  Object.assign(Error("Channel closed"), { code: "ERR_IPC_CHANNEL_CLOSED" });

function ipc(endpoint, port, advanced) {
  endpoint.connected = true;
  endpoint.send = (value, ...rest) => {
    const callback = typeof rest.at(-1) === "function" ? rest.pop() : undefined;
    if (rest[0] != null) throw Error("IPC handle passing is unavailable");
    if (!endpoint.connected) {
      queueMicrotask(() =>
        callback
          ? callback(channelError())
          : endpoint.emit("error", channelError()),
      );
      return false;
    }
    const message = advanced ? value : JSON.stringify(value);
    if (!advanced && (message === undefined || message.length > limit))
      throw RangeError("Invalid or oversized JSON IPC message");
    port.postMessage({ message });
    if (callback) queueMicrotask(() => callback(null));
    return true;
  };
  const detach = () => {
    if (!endpoint.connected) return;
    endpoint.connected = false;
    endpoint.emit("disconnect");
  };
  endpoint.disconnect = () => {
    if (!endpoint.connected) return;
    port.postMessage({ disconnect: true });
    detach();
  };
  return {
    detach,
    accept(packet) {
      if (packet.disconnect) detach();
      if (endpoint.connected && "message" in packet)
        endpoint.emit(
          "message",
          advanced ? packet.message : JSON.parse(packet.message),
        );
    },
  };
}

export function setupChild(proc, options) {
  const { port, advanced } = options;
  const peer = options.thread ? new EventEmitter() : proc;
  const channel = ipc(peer, port, advanced);
  let referenced = true,
    notify;
  if (options.thread) {
    globalThis.__threadInfo = {
      data: options.workerData,
      id: options.pid - 1,
      parent: threadPort(peer, port),
    };
    peer.close = peer.disconnect;
    peer.ref = () => {
      referenced = true;
      return peer;
    };
    peer.unref = () => {
      referenced = false;
      queueMicrotask(() => notify?.());
      return peer;
    };
  }
  // A module may use top-level await to wait for its first IPC event. Start
  // dispatching when the handler is attached, even during module evaluation.
  function receive({ data }) {
    if (typeof data.topic === "string")
      globalThis.__threadBus.publish(data.topic, data.payload, port);
    else channel.accept(data);
    notify?.();
  }
  function listen(event) {
    if (event !== "message" && event !== "disconnect") return;
    peer.off("newListener", listen);
    port.onmessage = receive;
  }
  peer.on("newListener", listen);
  return () =>
    new Promise((resolve) => {
      function check() {
        if (
          !peer.connected ||
          !referenced ||
          !(peer.listenerCount("message") || peer.listenerCount("disconnect"))
        )
          resolve();
      }
      notify = check;
      peer.on("removeListener", () => queueMicrotask(check));
      listen("message");
      check();
    });
}

function capture() {
  let visits = 0,
    size = 0;
  const files = new Map();
  function visit(prefix, depth) {
    if (depth > 32) throw Error("Child workspace too deep");
    for (const leaf of fs.readdirSync(root + "/" + prefix)) {
      if (++visits > 8192) throw Error("Too many child workspace entries");
      const name = prefix + leaf;
      const file = root + "/" + name;
      const stat = fs.lstatSync(file);
      if (stat.isDirectory()) visit(name + "/", depth + 1);
      else {
        if (!stat.isFile())
          throw Error("Cannot fork with links or special files");
        if ((size += stat.size) > 32 << 20)
          throw Error("Child input exceeds 32 MiB");
        files.set(name, fs.readFileSync(file));
      }
    }
  }
  visit("", 0);
  return files;
}

function merge(before, changes) {
  if (!changes.length) return;
  const current = capture();
  const staged = [];
  let size = 0;
  for (const { name, bytes } of changes) {
    const dest = root + "/" + name;
    if (
      typeof name !== "string" ||
      !name ||
      path.resolve(dest) !== dest ||
      name.includes("\\") ||
      name.includes("\0") ||
      staged.length === 1024 ||
      !(bytes instanceof Uint8Array) ||
      (size += bytes.length) > limit
    )
      throw Error("Invalid child result");
    const old = before.get(name),
      now = current.get(name);
    if (now ? !old || !old.equals(now) : old)
      throw Error("Conflicting child write to " + name);
    staged.push([dest, bytes]);
  }
  for (const [dest, bytes] of staged) {
    fs.mkdirSync(path.dirname(dest), { recursive: true });
    fs.writeFileSync(dest, Buffer.from(bytes));
  }
}

// Only trusted, statically linked JS entries can start a nested worker. One
// generation, bounded concurrency, no URL or source supplied by the caller.
export function createFork(module, payload, programs, canonical, parent) {
  const bus = (globalThis.__threadBus = createBus(parent));
  let count = 0,
    running = 0;
  function fork(file, args, options) {
    return launch(file, args, options, false);
  }
  fork.spawn = function spawn(command, args = [], options = {}) {
    if (
      !["node", process.execPath].includes(command) ||
      !Array.isArray(args) ||
      !args.length ||
      typeof args[0] !== "string" ||
      args[0].startsWith("-")
    )
      throw Error("Only a linked node script can be spawned");
    if (options.stdio && !["pipe", "inherit"].includes(options.stdio))
      throw Error("Use pipe or inherit for Node child streams");
    return launch(args[0], args.slice(1), options, true);
  };
  fork.thread = (file, options = {}) => {
    if (
      options.eval ||
      options.resourceLimits ||
      options.transferList?.length ||
      (options.argv !== undefined && !Array.isArray(options.argv))
    )
      throw Error(
        "Only a linked worker entry with structured data is supported",
      );
    return launch(
      file,
      options.argv || [],
      { ...options, serialization: "advanced" },
      false,
      true,
    );
  };
  return fork;
  function launch(file, args = [], options = {}, spawned, thread = false) {
    if (!Array.isArray(args)) {
      options = args;
      args = [];
    }
    const name = canonical(
      path.resolve(file instanceof URL ? url.fileURLToPath(file) : file),
    );
    if (!programs.includes(name)) throw Error("Unlinked child script: " + name);
    if (!module || running >= 2 || count >= 16)
      throw Error("Child worker budget exceeded");
    if (
      (options.cwd && path.resolve(options.cwd) !== process.cwd()) ||
      (options.execPath && options.execPath !== process.execPath) ||
      options.detached ||
      options.shell ||
      (!spawned && options.stdio) ||
      options.silent ||
      options.signal ||
      options.timeout ||
      ![undefined, "json", "advanced"].includes(options.serialization)
    )
      throw Error("Unsupported child process options");
    const execArgv = options.execArgv || process.execArgv;
    for (let i = 0; i < execArgv.length; i++) {
      const arg = execArgv[i];
      if (arg === "--conditions" && execArgv[i + 1] === "node") {
        ++i;
        continue;
      }
      if (
        ![
          "--conditions=node",
          "--no-warnings",
          "--enable-source-maps",
          "--unhandled-rejections=strict",
        ].includes(arg)
      )
        throw Error(
          "Cannot change Node startup flags in a worker: " + execArgv.join(" "),
        );
    }
    const before = capture();
    const advanced = options.serialization === "advanced";
    const job = {
      files: Array.from(before, ([path, bytes]) => ({ path, bytes })),
      argv: [name, ...args.map(String)],
      cwd: process.cwd(),
      env: options.env || process.env,
      payload,
      execArgv,
      advanced,
      spawned,
      thread,
      workerData: thread ? options.workerData : undefined,
      pid: 2 + count,
    };
    const child = new EventEmitter();
    const { port1, port2 } = new MessageChannel();
    const channel = spawned ? null : ipc(child, port1, advanced);
    if (thread) {
      threadPort(child, port1);
      child.threadId = job.pid - 1;
      child.terminate = async () => {
        if (closed) return child.exitCode;
        const done = new Promise((resolve) => child.once("exit", resolve));
        queueMicrotask(() => close(1, null));
        return done;
      };
    }
    const piped = (spawned && options.stdio !== "inherit") || thread;
    let length = 0;
    const chunks = [];
    if (piped) {
      // The virtual command consumes a finite buffer. Accept synchronous
      // writes made by the caller before handing the job to its worker.
      child.stdin = new Writable({
        write(chunk, encoding, done) {
          if ((length += chunk.length) > limit)
            return done(Error("Child stdin exceeds 16 MiB"));
          chunks.push(Buffer.from(chunk));
          done();
        },
      });
      child.stdout = new PassThrough();
      child.stderr = new PassThrough();
      child.stdio = [child.stdin, child.stdout, child.stderr];
    }
    // Blob workers opened from file: can have distinct opaque origins.
    // Create the module URL in the worker that will consume it.
    const boot = new Blob(
      [
        `
      self.onmessage=async({data})=>{
        self.onmessage=null;
        const url=URL.createObjectURL(data.module);
        try {
          const {runChild}=await import(url);
          await runChild(data);
        } catch(error) {
          data.port.postMessage({error:String(error.stack||error).slice(0,4000)});
        } finally {
          URL.revokeObjectURL(url);
        }
      };
    `,
      ],
      { type: "text/javascript" },
    );
    const workerUrl = URL.createObjectURL(boot);
    let worker,
      closed = false,
      finish,
      fail;
    function release() {
      URL.revokeObjectURL(workerUrl);
      bus.ports.delete(port1);
      port1.close();
      worker?.terminate();
    }
    try {
      worker = new WebWorker(workerUrl);
      if (thread) bus.ports.add(port1);
      if (!piped) worker.postMessage({ ...job, module, port: port2 }, [port2]);
    } catch (error) {
      release();
      throw error;
    }
    ++count;
    ++running;
    globalThis.__trackEntry(
      new Promise((resolve, reject) => {
        finish = resolve;
        fail = reject;
      }),
    );
    function close(rc, signal, error) {
      if (closed) return;
      closed = true;
      --running;
      release();
      child.exitCode = rc;
      child.signalCode = signal;
      try {
        channel?.detach();
        if (piped) {
          child.stdout.end();
          child.stderr.end();
        }
        if (error) child.emit("error", error);
        child.emit("exit", rc, signal);
        child.emit("close", rc, signal);
        finish();
      } catch (e) {
        fail(e);
      }
    }
    Object.assign(child, {
      pid: job.pid,
      killed: false,
      exitCode: null,
      signalCode: null,
      kill(signal = "SIGTERM") {
        if (closed) return false;
        child.killed = true;
        queueMicrotask(() => close(null, signal));
        return true;
      },
    });
    worker.onerror = (event) => {
      event.preventDefault();
      close(1, null, Error(event.message || "Child worker failed"));
    };
    port1.onmessage = ({ data }) => {
      try {
        if (data.error) throw Error(data.error);
        if (thread && typeof data.topic === "string")
          return bus.publish(data.topic, data.payload, port1);
        if (data.result) {
          const { output, logs, errorOutput, files, removed, rc } = data.result;
          if (removed) throw Error("Child file deletion is unsupported");
          merge(before, files);
          if (output.length)
            (piped && (!thread || options.stdout)
              ? child
              : process
            ).stdout.write(Buffer.from(output));
          if (errorOutput?.length)
            (piped && (!thread || options.stderr)
              ? child
              : process
            ).stderr.write(Buffer.from(errorOutput));
          else if (logs)
            (piped && (!thread || options.stderr)
              ? child
              : process
            ).stderr.write(logs);
          close(rc, null);
        } else channel?.accept(data);
      } catch (error) {
        close(1, null, error);
      }
    };
    queueMicrotask(() => {
      if (closed) return;
      child.emit(thread ? "online" : "spawn");
      if (!piped || closed) return;
      try {
        if (!child.stdin.writableEnded) child.stdin.end();
        if (length > limit) throw Error("Child stdin exceeds 16 MiB");
        worker.postMessage(
          {
            ...job,
            input: new Uint8Array(Buffer.concat(chunks)),
            module,
            port: port2,
          },
          [port2],
        );
      } catch (error) {
        close(1, null, error);
      }
    });
    return child;
  }
}
