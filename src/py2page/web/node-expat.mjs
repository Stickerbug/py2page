// Optional synchronous Node SAX API over the explicitly selected Expat Wasm.
// No filesystem resolver or entity loader is installed. Partial API only.
import { EventEmitter } from "./events.js";
let XmlParser, XmlParseError;
const pending = new Set();

// The native parser defaults to a nonfinal chunk. A caller can continue
// streaming, but a completed browser job must not publish truncated XML.
export function finish() {
  for (const parser of pending)
    if (!parser.parse("", true)) throw Error(parser.getError());
}
export async function initialize() {
  ({ XmlParser, XmlParseError } = await import("command:expat"));
}

export class Parser extends EventEmitter {
  constructor(encoding) {
    super();
    this.encoding = encoding || "UTF-8";
    this.error = "";
    this.writable = true;
    this.reader = new XmlParser({
      encoding: this.encoding,
      separator: XmlParser.NO_NAMESPACES,
      expandInternalEntities: false,
    });
    this.reader.on("startDoctypeDecl", () => {
      throw Error("Document type declarations are unsupported");
    });
    this.reader.on("error", (err) => {
      throw err instanceof Error ? err : new Error(String(err));
    });
    this.reader.on("*", (event, ...args) => {
      if (event === "startElement")
        this.emit(event, args[0], Object.fromEntries(Object.entries(args[1])));
      else this.emit(event === "characterData" ? "text" : event, ...args);
    });
  }
  parse(data, isFinal = false) {
    if (!this.writable) throw Error("XML parser is closed");
    try {
      const ok = this.reader.parse(data, isFinal ? 1 : 0) === 1;
      if (!isFinal && ok) pending.add(this);
      return ok;
    } catch (error) {
      if (!(error instanceof XmlParseError)) throw error;
      this.error = error.message;
      return false;
    } finally {
      if (isFinal || this.error) this.destroy();
    }
  }
  getError() {
    return this.error;
  }
  write(chunk) {
    if (this.parse(chunk)) return true;
    this.emit("error", Error(this.error));
    return false;
  }
  end(chunk) {
    if (this.parse(chunk ?? "", true)) this.emit("end");
    else this.emit("error", Error(this.error));
    this.emit("close");
  }
  destroy() {
    pending.delete(this);
    if (this.writable) this.reader.destroy();
    this.writable = false;
  }
}
export function createParser(callback) {
  const p = new Parser();
  if (callback) p.on("startElement", callback);
  return p;
}
