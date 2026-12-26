# Distribution notes

py2page's own code is covered by the [MIT license](../LICENSE). The generated file contains additional software, and the author of each app must check its redistribution requirements.

| Component | Upstream source | Included notice |
| --- | --- | --- |
| Pyodide 314.0.8 | [Source release](https://github.com/pyodide/pyodide/tree/314.0.8) | [MPL 2.0](../src/py2page/licenses/pyodide.txt) |
| CPython 3.14.2 | [Source release](https://github.com/python/cpython/tree/v3.14.2) | [Python licenses](../src/py2page/licenses/cpython.txt) |
| Emscripten 5.0.3 | [Source release](https://github.com/emscripten-core/emscripten/tree/5.0.3) | [Emscripten terms](../src/py2page/licenses/emscripten.txt) |
| Inter, Latin variable WOFF2 | [Inter](https://github.com/rsms/inter), distributed by [Fontsource](https://www.npmjs.com/package/@fontsource-variable/inter/v/6.0.0) | [SIL OFL 1.1](../src/py2page/licenses/inter.txt) |

The runtime files are downloaded during a build. Inter is included with the builder. The HTML includes these notices and matching license, copyright, notice and copying files found in the selected wheels. The app's information dialog lists package versions, source URLs and digests. The list is automatic and may be incomplete. Check attribution, source availability and any additional terms with each project before sharing a build.

The [palette demo](try/palette.zip?raw=1) includes the py2page MIT notice, the runtime and font notices, and the [sample script](../examples/palette.py). It has no third-party Python packages. Review these notices from **About this app** in the generated page.
