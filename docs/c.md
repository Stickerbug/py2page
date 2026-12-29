# From C or C++ to an offline page

[中文](c.zh-CN.md) · [Try the app](try/horizon.zip?raw=1) · [Download the source starter](try/c-starter.zip?raw=1) · [Browser results](cli/c.json)

Open `horizon.html`, pick a color, change the seed and download a 960 × 540 BMP. The page runs the compiled [C program](../examples/commands/horizon.c). The browser needs neither the compiler nor a server.

![Two color controls, a seed input and a mountain scene drawn by the C program](cli/horizon.png)

## Build one

Run these in the repository with Python 3.11+ in a virtual environment.

~~~sh
python -m pip install ".[c]"
py2page build -c examples/commands/horizon.toml --open
~~~

The extra installs Zig 0.16.0 for the builder. A cold C++ build can spend several minutes compiling the standard library. Keep the compiler cache between builds. To use an installed [WASI SDK](https://github.com/WebAssembly/wasi-sdk/releases), set `WASI_SDK_PATH` to its root and install py2page without the extra. Discovery checks that explicit SDK first, then `zig` on PATH, then the `ziglang` distribution. An invalid explicit SDK produces an error.

For your own standard input filter try `py2page build filter.c --compact`. For a generator that needs no input stream, pass `--no-stdin`. The following commands run from the unpacked starter. Each build is independent.

~~~sh
py2page check -c md2html.toml --json
py2page build -c md2html.toml --open
py2page build -c brotli.toml --open
py2page build source/lodepng -e "example_bmp2png dusk.bmp dusk.png" \
  -s samples/dusk.bmp --notice notices/example_bmp2png.txt --compact --open
~~~

The starter ships Chinese examples. Set `--language en` and change `title`, `description` or `action` in the config to localize your own text. Read the source and notices before compiling or distributing anything.

## How much is automatic?

- A single `.c`, `.cc`, `.cpp`, `.cxx` or `.C` file builds on its own. For directories, py2page searches common locations including the root, `src`, `cmd`, `tools` and `examples` for ordinary main functions. The first example or `--bin` selects one of several programs. Library files in the root, `src` and the selected command directory can join the build. For exact control, use an entry file with repeated `--include` arguments. A directory adds a header search path. A source file or quoted pattern such as `'lib/*.c'` adds translation units. Wildcards only match a single directory. Explicit companion files replace the inferred set.
- A literal getopt string, common getopt_long initializers and embedded help text provide aliases, descriptions and groups. Examples decide which controls to show. A short cluster such as `-rs` stays together. A fixed positional output can be recognized from calls such as `fopen(argv[2], "wb")`. A supplied sample takes precedence. For unusual code, use saved `--help-file` text, or set `kind = "output"` under `[fields.arg2]`.
- `--more-options` or `more_options = true` adds up to 80 extra documented long switches, initially unchecked. Value options need an example. The toggle list is a heuristic. Check combinations, ordering and exclusions against your tool. The MD4C example has 28 recognized declarations, four main input controls including the file and 21 additional switches. Search for `fno-html` to find the HTML restrictions.
- `--define NAME=VALUE` accepts an identifier or a simple numeric or symbolic value. MD4C uses three definitions for version numbers usually supplied by CMake. The Brotli example uses a separate [compatibility header](../examples/commands/wasi-compat/unistd.h) that returns an unsupported-operation error for chown. It fixes `-n` on to skip metadata copies. Original Brotli sources are unchanged. The two commands select compression and decompression, and the config sets the quality range.
- Large embedded samples are stored as gzip when that saves over 10% of the encoded data. In one build with the 1,555,254-byte BMP sample, the page went from 2,386,671 to 508,322 bytes. The same optimization has little effect on many PNG files. Page size also depends on the linked code, toolchain and notices.

## What ran

The [record](cli/c.json) covers eight pages built with Zig 0.16.0 on Linux x86-64. Playwright opened each via `file://` in offline Chromium 158, downloaded the results and compared 15 files byte for byte with native commands. It also checked for HTTP requests and page errors and tested layout at 360 pixels. These observations cover the listed commands and inputs.

| Source | Tasks covered | Downloads compared |
| --- | --- | ---: |
| [MD4C 0.5.2](https://github.com/mity/md4c/tree/release-0.5.2) | Markdown to HTML, new source and HTML restriction | 2 |
| [Brotli 1.1.0](https://github.com/google/brotli/tree/v1.1.0) | Compress and decompress Markdown, then a CSV at a different level | 4 |
| [QOI](https://github.com/phoboslab/qoi/tree/ffb2d2cb74a1de60819b21b939f7209aa53e91c1) with [stb](https://github.com/nothings/stb/tree/21866938dc8288aec83f31bb02e655a0d3847cd7) | PNG to QOI and back | 2 |
| [LodePNG](https://github.com/lvandeve/lodepng/tree/e0ef5da96da641549292b5087f085d358c62f3bf) | BMP to PNG twice including reset, PNG to BMP, re-encode PNG, gzip | 5 |
| Horizon, included C example | Generate a wallpaper, change the seed and disable reflection | 2 |

The [Brotli UI](cli/brotli-zh.png) shows the size change. [MD4C](cli/md2html-zh.png) displays headings and tables using a restricted text preview. The downloaded HTML still contains the original output. QOI files can be downloaded and converted back to PNG for viewing.

## Reproduce

Review the [starter](try/c-starter.zip?raw=1) before unpacking it into `build/c-inputs`. It includes selected upstream sources, license text, notices, inputs and version information. From the repository root on Linux with cc and c++ installed, run the following commands. The optional tests execute the native reference binaries on your computer.

~~~sh
python -m pip install ".[c,test]"
python -m playwright install chromium
python tools/c_fixtures.py build/c-inputs
python tests/c_browser.py build/c-inputs
~~~

## Boundaries

`check` is static. `check --compile` invokes a compiler and inspects the WebAssembly interface. The builder uses a fixed compile command, without running Make, CMake, the native program or its help command. Compilation is a host operation. Review all sources and include paths, including headers that might read other files. Only build trusted projects. Never put private data into examples, macros or notices.

The target is a single-threaded WASI Preview 1 command with exceptions disabled for C++. The browser provides a temporary in-memory filesystem. It cannot preserve Unix ownership or run other programs. Threads, OS services, socket access, unported native libraries, generated source and complex build systems can require a separate port or a prebuilt `--wasm`. Process clock emulation reports elapsed time. Static discovery skips sources larger than 2 MiB. A build accepts at most 256 translation units and a 32 MiB module. The normal limits include 16 MiB per input and 32 MiB in the virtual workspace. Include the appropriate notices for your specific build.
