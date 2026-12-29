// Node's v8.serialize wire format (version 15) for the plain structured
// values used in portable file caches. No snapshots, code, handles or host VM.
// With coverage disabled Node treats both calls as no-ops.
export function takeCoverage() {
  if (globalThis.process?.env.NODE_V8_COVERAGE)
    throw Error("V8 coverage collection is unavailable in browser workers");
}
export const stopCoverage = takeCoverage;

const limit = 16 << 20;
const errors = new Map([
  [69, EvalError],
  [70, ReferenceError],
  [82, RangeError],
  [83, SyntaxError],
  [84, TypeError],
  [85, URIError],
]);
const flagBits = ["g", "i", "m", "y", "u", "s", null, "d", "v"];
const unsupported = () => {
  throw TypeError("Unsupported value in V8 data stream");
};

export function serialize(value) {
  let buffer = Buffer.alloc(1024),
    offset = 0;
  const seen = new Map();
  let remaining = 1e6,
    slots = 1e6;
  function reserve(size) {
    if (size + offset > limit) throw RangeError("V8 data exceeds 16 MiB");
    if (size + offset <= buffer.length) return;
    const next = Buffer.alloc(
      Math.min(limit, Math.max(size + offset, buffer.length * 2)),
    );
    buffer.copy(next, 0, 0, offset);
    buffer = next;
  }
  function byte(v) {
    reserve(1);
    buffer[offset++] = v;
  }
  function uint(v) {
    while (v > 127) {
      byte(128 | (v & 127));
      v >>>= 7;
    }
    byte(v);
  }
  function raw(bytes) {
    uint(bytes.length);
    reserve(bytes.length);
    buffer.set(bytes, offset);
    offset += bytes.length;
  }
  function write(x, depth) {
    if (--remaining < 0 || depth > 128 || seen.size > 100000)
      throw RangeError("V8 data is too complex");
    const sub = (item) => write(item, depth + 1);
    if (x === undefined) return byte(95);
    if (x === null) return byte(48);
    if (typeof x === "boolean") return byte(x ? 84 : 70);
    if (typeof x === "number") {
      if ((x | 0) === x && !Object.is(x, -0)) {
        byte(73);
        return uint(((x << 1) ^ (x >> 31)) >>> 0);
      }
      byte(78);
      reserve(8);
      buffer.writeDoubleLE(x, offset);
      offset += 8;
      return;
    }
    if (typeof x === "string") {
      if (x.length > limit) throw RangeError("V8 data exceeds 16 MiB");
      if (/^[\x00-\xff]*$/.test(x)) {
        byte(34);
        return raw(Buffer.from(x, "latin1"));
      }
      const data = Buffer.from(x, "utf16le");
      let header = 2;
      for (let n = data.length; n > 127; n >>>= 7) header++;
      if ((offset + header) % 2) byte(0); // align two-byte characters
      byte(99);
      return raw(data);
    }
    if (typeof x !== "object")
      throw TypeError("Cannot serialize " + typeof x + " to V8 data");
    if (seen.has(x)) {
      byte(94);
      return uint(seen.get(x));
    }
    seen.set(x, seen.size);
    if (x instanceof Error) {
      byte(114);
      for (const [tag, Type] of errors)
        if (x.name === Type.name) {
          byte(tag);
          break;
        }
      if (Object.hasOwn(x, "message")) {
        byte(109);
        sub(String(x.message));
      }
      if (typeof x.stack === "string") {
        byte(115);
        sub(x.stack);
      }
      if (Object.hasOwn(x, "cause")) {
        byte(99);
        sub(x.cause);
      }
      return byte(46);
    }
    if (x instanceof Date) {
      byte(68);
      reserve(8);
      buffer.writeDoubleLE(x.getTime(), offset);
      offset += 8;
      return;
    }
    if (x instanceof RegExp) {
      byte(82);
      sub(x.source);
      let bits = 0;
      for (const flag of x.flags) {
        const i = flagBits.indexOf(flag);
        if (i < 0) unsupported();
        bits |= 1 << i;
      }
      return uint(bits);
    }
    if (Array.isArray(x)) {
      if ((slots -= x.length) < 0) unsupported();
      byte(65);
      uint(x.length);
      for (let i = 0; i < x.length; ++i) {
        if (Object.hasOwn(x, i)) sub(x[i]);
        else byte(45);
      }
      const extra = Object.keys(x).filter(
        (k) => !(/^(0|[1-9]\d*)$/.test(k) && Number(k) < x.length),
      );
      for (const k of extra) {
        sub(k);
        sub(x[k]);
      }
      byte(36);
      uint(extra.length);
      return uint(x.length);
    }
    if (x instanceof Map) {
      byte(59);
      for (const [k, v] of x) {
        sub(k);
        sub(v);
      }
      byte(58);
      return uint(x.size * 2);
    }
    if (x instanceof Set) {
      byte(39);
      for (const v of x) sub(v);
      byte(44);
      return uint(x.size);
    }
    if (x instanceof Uint8Array) {
      byte(92);
      byte(Buffer.isBuffer(x) ? 10 : 1);
      return raw(x);
    }
    if (
      Object.getPrototypeOf(x) !== Object.prototype &&
      Object.getPrototypeOf(x) !== null
    )
      throw TypeError(
        "Unsupported V8 object: " + Object.prototype.toString.call(x),
      );
    const keys = Object.keys(x);
    byte(111);
    for (const k of keys) {
      sub(k);
      sub(x[k]);
    }
    byte(123);
    uint(keys.length);
  }
  byte(255);
  byte(15);
  write(value, 0);
  return buffer.subarray(0, offset);
}

export function deserialize(input) {
  if (!ArrayBuffer.isView(input) || input.byteLength > limit) unsupported();
  const data = Buffer.from(input.buffer, input.byteOffset, input.byteLength);
  const objects = [];
  let offset = 0,
    remaining = 1e6,
    slots = 1e6;
  function take(n) {
    if (offset + n > data.length) unsupported();
    const start = offset;
    offset += n;
    return start;
  }
  function byte() {
    return data[take(1)];
  }
  function uint() {
    let n = 0;
    for (let shift = 0; shift <= 28; shift += 7) {
      const v = byte();
      if (shift === 28 && v > 15) unsupported();
      n |= (v & 127) << shift;
      if (v < 128) return n >>> 0;
    }
    unsupported();
  }
  function peek() {
    while (offset < data.length && data[offset] === 0) offset++;
    if (offset >= data.length) unsupported();
    return data[offset];
  }
  function raw() {
    const n = uint(),
      start = take(n);
    return data.subarray(start, offset);
  }
  function read(depth) {
    if (--remaining < 0 || depth > 128 || objects.length > 1e5) unsupported();
    const next = () => read(depth + 1);
    const kind = peek();
    offset++;
    switch (kind) {
      case 95:
        return undefined;
      case 48:
        return null;
      case 84:
        return true;
      case 70:
        return false;
      case 73: {
        const n = uint();
        return (n >>> 1) ^ -(n & 1);
      }
      case 85:
        return uint();
      case 78:
        return data.readDoubleLE(take(8));
      case 34:
        return raw().toString("latin1");
      case 83:
        return raw().toString("utf8");
      case 99: {
        const b = raw();
        if (b.length % 2) unsupported();
        return b.toString("utf16le");
      }
      case 94: {
        const index = uint();
        if (index >= objects.length) unsupported();
        return objects[index];
      }
      case 114: {
        const Type = errors.get(peek());
        if (Type) offset++;
        const err = new (Type || Error)();
        objects.push(err);
        const seen = new Set();
        while (peek() !== 46) {
          const field = byte();
          const name =
            field === 109
              ? "message"
              : field === 115
                ? "stack"
                : field === 99
                  ? "cause"
                  : "";
          if (!name || seen.has(field)) unsupported();
          seen.add(field);
          const value = next();
          if (field !== 99 && typeof value !== "string") unsupported();
          Object.defineProperty(err, name, {
            value,
            configurable: true,
            writable: true,
          });
        }
        offset++;
        if (!seen.has(115)) delete err.stack;
        return err;
      }
      case 68: {
        const x = new Date(data.readDoubleLE(take(8)));
        objects.push(x);
        return x;
      }
      case 82: {
        const source = next(),
          bits = uint();
        if (
          typeof source !== "string" ||
          source.length > 65536 ||
          bits >> flagBits.length ||
          bits & 64
        )
          unsupported();
        const x = new RegExp(
          source,
          flagBits.filter((flag, i) => bits & (1 << i)).join(""),
        );
        objects.push(x);
        return x;
      }
      case 92: {
        const type = uint();
        if (type !== 1 && type !== 10) unsupported();
        const bytes = raw();
        const x = type === 10 ? Buffer.from(bytes) : new Uint8Array(bytes);
        objects.push(x);
        return x;
      }
      case 59:
      case 39: {
        const map = kind === 59,
          x = map ? new Map() : new Set();
        objects.push(x);
        let count = 0;
        while (peek() !== (map ? 58 : 44)) {
          if (map) x.set(next(), next());
          else x.add(next());
          count += map ? 2 : 1;
        }
        offset++;
        if (uint() !== count) unsupported();
        return x;
      }
      case 111:
      case 65:
      case 97: {
        const array = kind !== 111,
          length = array ? uint() : 0;
        if ((slots -= length) < 0) unsupported();
        const x = array ? new Array(length) : {};
        objects.push(x);
        if (kind === 65)
          for (let i = 0; i < length; i++) {
            if (peek() === 45) offset++;
            else x[i] = next();
          }
        let count = 0;
        while (peek() !== (array ? (kind === 65 ? 36 : 64) : 123)) {
          const key = next();
          if (typeof key !== "string" && !Number.isInteger(key)) unsupported();
          if (
            array &&
            (key === "length" ||
              (/^(?:0|[1-9]\d*)$/.test(key) && Number(key) >= length))
          )
            unsupported();
          if (Object.hasOwn(x, key)) unsupported();
          Object.defineProperty(x, key, {
            value: next(),
            enumerable: true,
            writable: true,
            configurable: true,
          });
          count++;
        }
        offset++;
        if (uint() !== count || (array && uint() !== length)) unsupported();
        return x;
      }
      default:
        unsupported();
    }
  }
  if (byte() !== 255 || uint() !== 15) unsupported();
  const out = read(0);
  if (offset !== data.length) unsupported();
  return out;
}
