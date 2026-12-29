// The official Go loader provides the CLI and fs shims. Supply stdin and
// capture both byte streams. Never import or evaluate the transformed source.
async function execute({ wasm }, argv, stdin, entry) {
  const go = new self.Go();
  go.argv = argv;
  let rc = 0,
    pos = 0,
    written = 0;
  go.exit = (code) => {
    rc = code;
  };
  self.process.cwd = () => "/";
  const bytes = encodeText.encode(stdin),
    decodeOut = new TextDecoder(),
    decodeErr = new TextDecoder();
  let text = "",
    logs = "";
  self.fs.read = (fd, buf, offset, length, position, done) => {
    if (fd !== 0) throw Error("Only stdin is available");
    const chunk = bytes.subarray(pos, pos + length);
    buf.set(chunk, offset);
    pos += chunk.length;
    done(null, chunk.length);
  };
  self.fs.writeSync = (fd, chunk) => {
    written += chunk.length;
    if (written > maxOutput) throw Error("Output exceeds 16 MiB");
    if (fd === 1) text += decodeOut.decode(chunk, { stream: true });
    else logs += decodeErr.decode(chunk, { stream: true });
    return chunk.length;
  };
  const instance = await WebAssembly.instantiate(wasm, go.importObject);
  await go.run(instance);
  const name = entry.autoName
    ? argv.includes("--loader=css")
      ? "output.css"
      : "output.js"
    : undefined;
  return { text: text + decodeOut.decode(), logs: logs + decodeErr.decode(), rc, name };
}
