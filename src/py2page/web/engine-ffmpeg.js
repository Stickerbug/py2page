// The single-thread core runs the real FFmpeg CLI inside MEMFS. There are no
// host URLs or concat/playlist inputs. Only the selected file is made available.
async function execute({ glue, wasm }, argv, stdin, entry, [input]) {
  const core = await glue.default({ embedded: wasm });
  const args = argv.slice(1),
    name = args.at(-1);
  const idx = args.indexOf("-i");
  if (idx < 0 || args[idx + 1] !== input.path) throw Error("Expected one local media file");
  args.splice(
    idx,
    0,
    "-protocol_whitelist",
    "file",
    "-format_whitelist",
    "mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,wav,mp3,ogg,flac",
  );
  let logs = "";
  core.setLogger(({ message }) => {
    if (message && logs.length < 64000) logs += message + "\n";
  });
  // Stop the muxer before a long decode fills the worker heap. Never offer a
  // size-truncated clip as a successful conversion.
  args.splice(-1, 0, "-fs", String(maxOutput + 1));
  core.FS.writeFile(input.path, input.bytes);
  const rc = await core.exec("-hide_banner", "-loglevel", "error", ...args);
  if (rc) throw Error(logs || "FFmpeg exited with " + rc);
  const output = core.FS.readFile(name);
  if (!output.length) throw Error(logs || "No output. Check the selected time and streams.");
  return { name, output, logs };
}
