# Rebuilding Git xdiff

The xdiff directory contains unmodified sources from Git v2.56.1.
The original [archive](https://codeload.github.com/git/git/tar.gz/refs/tags/v2.56.1)
had SHA-256 7352791502f1b9745e7414e15e4ae9b7bb4773428b9a1b4f7beb3fdd1073aba4.
See the file headers, COPYING and COPYING.LESSER for terms, including the
Eclipse Distribution License in xhistogram.c. The small host adapter and
build script are MIT licensed. WASI SDK 35 supplies libc.

From the extracted source download, modify any of the C files as desired
and run `WASI_SDK_PATH=/path/to/wasi-sdk-35 sh build.sh .`. This links
the entire module, including the adapter. The resulting xdiff.wasm has
no imports. The browser interface uses the exports in bridge.c.

In the py2page checkout run that command in tools/xdiff with the extracted
Git source directory in place of the dot. Run
`python pack.py /path/to/git /path/to/wasi-notices` on Linux with
the license files from wasi/ in the source download, update the module
and archive digests in gittools.py, then rebuild the HTML.

