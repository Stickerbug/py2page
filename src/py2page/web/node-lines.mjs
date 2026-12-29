// Finite, non-interactive Node readline interfaces. Input is a bundled stream,
// never a terminal. Line boundaries may fall between UTF-8 or CRLF chunks.
import { EventEmitter } from "./events.js";

export class Interface extends EventEmitter {
  constructor(options, output) {
    super();
    const settings = options?.input ? options : { input: options, output };
    if (settings.terminal) throw Error("An interactive terminal is unavailable in this page");
    this.input = settings.input;
    this.output = settings.output;
    this.closed = false;
    this.terminal = false;
    this.line = "";
    let afterCR = false;
    this.receive = (chunk) => {
      if (afterCR && chunk.startsWith("\n")) chunk = chunk.slice(1);
      if (chunk === "") return;
      afterCR = chunk.endsWith("\r");
      const lines = chunk.split(/\r\n?|\n/);
      this.line += lines[0];
      for (let i = 1; i < lines.length && !this.closed; ++i) {
        const line = this.line;
        this.line = lines[i];
        this.emit("line", line);
      }
    };
    this.end = () => {
      if (this.line) this.emit("line", this.line);
      this.line = "";
      this.close();
    };
    this.error = (error) => this.emit("error", error);
    this.input.setEncoding("utf8");
    this.input.on("error", this.error);
    this.input.on("end", this.end);
    this.input.on("data", this.receive);
  }

  close() {
    if (this.closed) return;
    this.closed = true;
    this.input.removeListener("data", this.receive);
    this.input.removeListener("end", this.end);
    this.input.removeListener("error", this.error);
    this.input.pause();
    this.emit("close");
  }

  question() {
    throw Error("Interactive prompts are unavailable. Use a flag or pass lines on stdin.");
  }

  pause() {
    this.input.pause();
    return this;
  }
  resume() {
    this.input.resume();
    return this;
  }

  async *[Symbol.asyncIterator]() {
    let wake, failure;
    const queue = [];
    const add = (line) => {
      queue.push(line);
      wake?.();
    };
    const finish = () => wake?.();
    const fail = (error) => {
      failure = error;
      wake?.();
    };
    this.on("line", add);
    this.on("close", finish);
    this.on("error", fail);
    try {
      while (!this.closed || queue.length) {
        if (failure) throw failure;
        if (!queue.length) {
          await new Promise((resolve) => {
            wake = resolve;
          });
          wake = undefined;
        }
        // A document can have hundreds of thousands of short lines. Drain in
        // batches without repeated Array.shift() or a second full input copy.
        const batch = queue.splice(0);
        for (const line of batch) yield line;
      }
      if (failure) throw failure;
    } finally {
      this.removeListener("line", add);
      this.removeListener("close", finish);
      this.removeListener("error", fail);
      this.close();
    }
  }
}

export const createInterface = (...args) => new Interface(...args);
export const clearLine = (stream, dir, done) =>
  stream.write("\x1b[" + (dir < 0 ? 1 : dir > 0 ? 0 : 2) + "K", done);
export const clearScreenDown = (stream, done) => stream.write("\x1b[0J", done);
export function cursorTo(stream, x, y, done) {
  if (typeof y === "function") {
    done = y;
    y = undefined;
  }
  return stream.write(
    y === undefined ? "\x1b[" + (x + 1) + "G" : "\x1b[" + (y + 1) + ";" + (x + 1) + "H",
    done,
  );
}
export function moveCursor(stream, x, y, done) {
  const horizontal = x ? "\x1b[" + Math.abs(x) + (x < 0 ? "D" : "C") : "";
  const vertical = y ? "\x1b[" + Math.abs(y) + (y < 0 ? "A" : "B") : "";
  return stream.write(horizontal + vertical, done);
}
export const promises = { Interface, createInterface };
