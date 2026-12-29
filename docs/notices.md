# Distribution notes

py2page's own code is covered by the [MIT license](../LICENSE). The generated file contains additional software, and the author of each app must check its redistribution requirements.

For included Python extension wheels, native text and graphics libraries, Droid Sans Fallback and DejaVu fonts, see [browser libraries, license boundaries and corresponding source](ports.md). Keep the source kit available beside distributions that require it. The included [patch](../tools/layout/wasm.patch) and rebuild instructions cover changes to the text layout library.

The [C starter](try/c-starter.zip?raw=1) includes selected sources, revision information and notices for MD4C, Brotli, LodePNG, QOI, stb and the Zig toolchain libraries used by the demos. Upstream files retain their own licenses. The example compatibility header is a separate py2page file. Use `--notice FILE` for your own applications and review notices again when switching compilers.

| Component | Upstream source | Included notice |
| --- | --- | --- |
| PDF.js 6.5.438, optional | [Mozilla distribution](https://www.npmjs.com/package/pdfjs-dist/v/6.5.438) | [Apache 2.0](../src/py2page/licenses/pdfjs.txt), included in PDF preview apps |
| TypeScript 7.1.2 | [Sources](https://github.com/microsoft/TypeScript/tree/715a8bf8d11b6ffac48be74167ea8caefa09e7a7), [option sheet changes](../tools/typescript_options.py) | [Apache 2.0 and upstream notices](../src/py2page/licenses/typescript.txt). The fetched compiler carries its own license and NOTICE in the HTML. |
| nb-clean 6.0.0 | [Rust source](https://crates.io/crates/nb-clean/6.0.0), [filesystem changes](../tools/commands/nb-clean.patch) | Command, crates, Rust and WASI notices in the selected app |
| csvtotable 3.2.0 | [Tagged Go source and frontend](https://github.com/vividvilla/csvtotable/tree/v3.2.0) | Command, Go, libraries and frontend notices in the selected app |
| ONNX Runtime Web 1.31.1, optional | [Publisher's WebAssembly build](https://www.npmjs.com/package/onnxruntime-web/v/1.31.1) | [MIT and bundled notices](../src/py2page/licenses/onnxruntime-web.txt) |
| Pyodide 314.0.8 | [Source release](https://github.com/pyodide/pyodide/tree/314.0.8) | [MPL 2.0](../src/py2page/licenses/pyodide.txt) |
| CPython 3.14.2 | [Source release](https://github.com/python/cpython/tree/v3.14.2) | [Python licenses](../src/py2page/licenses/cpython.txt) |
| Emscripten 5.0.3 | [Source release](https://github.com/emscripten-core/emscripten/tree/5.0.3) | [Emscripten terms](../src/py2page/licenses/emscripten.txt) |
| fzstd 0.1.1, Compact only | [npm UMD build](https://www.npmjs.com/package/fzstd/v/0.1.1) | [MIT](../src/py2page/licenses/fzstd.txt) |
| Inter, Latin variable WOFF2 | [Inter](https://github.com/rsms/inter), distributed by [Fontsource](https://www.npmjs.com/package/@fontsource-variable/inter/v/6.0.0) | [SIL OFL 1.1](../src/py2page/licenses/inter.txt) |

The optional [startup cache](startup.md) in the builder contains CPython bytecode generated from the pinned Pyodide standard library. It carries the CPython license above. The [rebuild script](../tools/build_startup.py) documents the compilation step. Each fast-start page retains the corresponding library sources.

The builder fetches the reference runtime. Lite pages fetch the same five files in the browser. Inter and the fzstd decoder are included with the builder. The decoder is included only in Compact pages. The Python zstandard package is a build dependency. The HTML includes these notices and matching license, copyright, notice and copying files found in the selected wheels. The app's information dialog lists package versions, source URLs and digests. The list is automatic and may be incomplete. Check attribution, source availability and any additional terms with each project before sharing a build.

The [palette demo](try/palette.zip?raw=1) includes the py2page MIT notice, the runtime, decoder and font notices, and the [sample script](../examples/palette.py). It has no third-party Python packages. Review these notices from **About this app** in the generated page.

The [editable examples](../examples/starters.zip) and the offline [compatibility report](try/compatibility.zip?raw=1) include project configurations and small test inputs from [the case generators](../tests/compat/README.md). These files are distributed with the project. A package name, version and example command are instructions for the builder. Building the resulting HTML also embeds third-party software. Review its terms and the notices in the generated application before sharing it. The [three text tools](try/text-tools-en.zip?raw=1) use yamljs, marked and jq. See the [build inputs](cli/text-tools-en.json) and the embedded notices. A combined [toolbox](toolbox.md) includes the software for every tool, even when the menu starts on just one of them.

The [five-language example](try/mixed-en.zip?raw=1) builds the project’s C, Rust, Go and TypeScript programs alongside yamljs. The [example notices](../examples/commands/notices) cover these local examples, the Go standard library, the Rust build and the Zig 0.16.0 toolchain libraries used here. Recheck the relevant licenses if changing a compiler, target, dependency or entry point.

## Additional package profiles

The [runtime table](../src/py2page/runtimes.py) pins the Python interpreter, matching WebAssembly ABI and digest for each Pyodide release. Older profiles use Pyodide 0.29.5 (CPython 3.13.2), 0.27.8 (3.12.7) or 0.25.1 (3.11.3). Review the [Pyodide](https://github.com/pyodide/pyodide/releases) and [CPython](https://github.com/python/cpython/tags) releases for the selected profile.

[JavaScript builds](projects.md#javascript-typescript-and-npm) use reviewed, pinned builder resources and registry archives with SHA-512 integrity. See [the compiler inputs](../src/py2page/javascript.py) and [package processing](../src/py2page/npm.py). npm packages may depend on additional software with different terms. The builder collects available license and notice files. A package's metadata alone is not a redistribution grant. Keep any required notices and corresponding source available for the versions actually shipped.

The component dialog decodes compressed notices locally when opened. The Python profile includes notices for its own runtime, any embedded helper engines, packaged libraries, font and applicable decoder. The [example library](../examples/starters.zip) contains public sample documents and configurations. It does not contain the third-party packages. Check the actual app before redistributing it.

The [web tools](web-tools.md) embed the [Mermaid](https://github.com/mermaid-js/mermaid), [Tailwind CSS](https://github.com/tailwindlabs/tailwindcss) and [Biome](https://github.com/biomejs/biome) browser distributions. See [engine pins](../src/py2page/engines.py) and the [Biome license](../src/py2page/licenses/biome.txt). The [XML example](../examples/javascript/xml/page.toml) uses expat-wasm. Keep the component notices in the generated HTML when redistributing it.

Optional standard library supplements come from the same CPython source releases as the interpreter. The [reproduction script](../tools/stdlib_parts.py) verifies upstream digests and selects the pure modules. The generated pages include the Python license. Review the license and notices for any additional local wheel before distributing it.

## Git workspace

The [repository workspace](repository.md) and [GitHub workspace](github.md) embed [isomorphic-git 1.45.16](https://www.npmjs.com/package/isomorphic-git/v/1.45.16) and a browser distribution of Buffer. Retain the [combined notices](../src/py2page/notices/isomorphic-git.txt) and [fflate 0.8.2 notice](../src/py2page/notices/fflate.txt) for ZIP import and export. The page also carries the Inter and py2page notices. The REST page implements HTTP request templates without distributing GitHub CLI.

The builder verifies [the three embedded JavaScript digests](../src/py2page/browserapps.py) before building the Git workspace. To audit or refresh these files in a clean scratch directory run

~~~sh
npm pack --ignore-scripts isomorphic-git@1.45.16 fflate@0.8.2
sha256sum isomorphic-git-1.45.16.tgz fflate-0.8.2.tgz
tar -xOf isomorphic-git-1.45.16.tgz package/index.umd.min.js > isomorphic-git-1.45.16.js
tar -xOf fflate-0.8.2.tgz package/umd/index.js > fflate-full-0.8.2.js
npm install --ignore-scripts --no-fund --no-audit buffer@6.0.3 base64-js@1.5.1 ieee754@1.2.1 esbuild@0.25.12
echo 'export { Buffer } from "buffer"' > prelude.js
node_modules/.bin/esbuild prelude.js --bundle --minify --platform=browser --format=iife --global-name=gitBytes --legal-comments=inline --footer:js="self.Buffer=gitBytes.Buffer;" --outfile=buffer-6.0.3.js
sha256sum isomorphic-git-1.45.16.js fflate-full-0.8.2.js buffer-6.0.3.js
~~~

Expected archive digests in order are `a1d1091dcde135d5e6a85b8f79dab5cf15ba846df76eb1f957980a77a8159e12` and `61fd5061e2fc8e5e3e3129f7f2fec7bd78a313e1bf4becbf1cc1cc9998d141dc`. Check digests and license texts before copying reviewed files into `src/py2page/vendor`.

## Git patch and merge

The [Git file app](complex.md) embeds an import-free build of Git v2.56.1 xdiff. See the [source archive](../src/py2page/vendor/xdiff-2.56.1.zip) and [relinking instructions](../tools/xdiff/README.md). Retain the xdiff copyright notices, the LGPL 2.1 and Eclipse Distribution License texts, the runtime notices and the corresponding source and rebuild scripts. The same source archive is downloadable inside the generated HTML.

## Single-file tools

The optional [Tesseract engine](files.md#turn-a-photo-into-searchable-text) uses tesseract.js-core 6.1.2 and [tessdata_fast 4.1.0](https://github.com/tesseract-ocr/tessdata_fast/tree/4.1.0), both under Apache 2.0. The page includes the core package license, [third-party notices](../src/py2page/licenses/tesseract.txt) and Emscripten terms. The builder appends a default ES export to the loader. The WebAssembly module and language files are unchanged.

See [engine sources and redistribution requirements](files.md#source-and-redistribution) for SQLite, Pandoc, FFmpeg and ImageMagick. The SQLite README download uses the generated orders database. The other three examples fetch engine binaries only when built. Before redistributing a page with GPL or LGPL components, supply the applicable corresponding source and retain notices. The builder archive does not include all the engine sources.

## Browser media

The [standalone media app](browser-media.md) includes [yt-dlp 2026.12.12](https://github.com/yt-dlp/yt-dlp/tree/2026.12.12) under the Unlicense. It also includes [Mediabunny 1.66.8](https://registry.npmjs.org/mediabunny/-/mediabunny-1.66.8.tgz) under [MPL 2.0](../src/py2page/licenses/mediabunny.txt). The linked npm archive contains the corresponding TypeScript sources in `src/`. The vendored JS is an unmodified copy of `dist/bundles/mediabunny.min.mjs`. Keep the source link and license with redistributed builds.

The included bay scene, sound and captions are original fixtures. See the [generator](../tools/build_media_sample.py). Public web test videos are linked separately and are omitted from the app and source archive.

## Optional command editor and desktop adapter

The command editor includes Inter, the py2page UI and public option descriptions from the selected package. Review the upstream license for the text you share. The yt-dlp example uses [yt-dlp](https://github.com/yt-dlp/yt-dlp/tree/2026.12.12) under the Unlicense. The local sample consists of synthetic color bars, silence and an original WebVTT caption.

A native launcher has separate redistribution requirements. The [build script](../tools/freeze_native.py) uses [PyInstaller](https://pyinstaller.org/en/stable/license.html) with its bootloader exception. The native extra includes [yt-dlp-ejs](https://github.com/yt-dlp/ejs) with Unlicense, MIT and ISC terms, and [Mutagen](https://github.com/quodlibet/mutagen) under GPL-2.0-or-later. The executable also contains Python and other dependencies. The repository MIT license does not cover the complete binary. Before distributing a frozen build, review the specific dependency set, include all required license texts and supply corresponding sources as required. FFmpeg, ffprobe, Node and Deno are external tools installed separately.
