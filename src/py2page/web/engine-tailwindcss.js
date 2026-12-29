// The published CSS compiler can expand inline sources without a native
// directory scanner. Refuse unresolved imports instead of producing partial CSS.
async function execute({ glue }, argv, stdin) {
  const stylesheet = await glue.compile(stdin, {
    base: "/",
    async loadStylesheet(id) {
      const name =
        id === "tailwindcss"
          ? "index"
          : /^tailwindcss\/(theme|preflight|utilities|index)(?:\.css)?$/.exec(
              id,
            )?.[1];
      if (!name)
        throw Error("Only bundled Tailwind CSS imports are available: " + id);
      return {
        base: "/",
        path: "/" + name + ".css",
        content: glue.styles[name],
      };
    },
    async loadModule() {
      throw Error(
        "JavaScript plugins and configuration files are unavailable.",
      );
    },
  });
  if (
    stylesheet.sources.length ||
    (stylesheet.root && stylesheet.root !== "none")
  )
    throw Error(
      "Use @source inline() for utility classes. Folder scans require the native CLI.",
    );
  const text = stylesheet.build([]);
  if (!text.trim())
    throw Error("No CSS was generated. Add styles or @source inline().");
  return { text };
}
