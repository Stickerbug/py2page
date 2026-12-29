async function execute(engine, argv, stdin, entry, [input]) {
  if (!input || argv[1] !== input.path) throw Error("Choose one image.");
  const dest = argv[2];
  const { files, logs } = await recognizeImage(
    engine,
    input.bytes,
    argv.slice(3),
  );
  const [ext, output] = files.entries().next().value;
  const name = (["stdout", "-"].includes(dest) ? "output" : dest) + "." + ext;
  return { name, output, logs };
}
